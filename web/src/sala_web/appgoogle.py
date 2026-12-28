"""The server half of the sala Android app's native Google sign-in (web/docs/spec/app-google-sign-in.md).

The app shows Google's own account picker (Credential Manager), gets a Google ID token and sends it here; this module verifies it and answers its own
signed session cookie, which the app puts in its WebView. The gate (oauth2-proxy) cannot mint a cookie from a token, so the gate asks /app-signin/verify
(forward_auth) and accepts this cookie as well as its own.

  POST /app-signin/nonce    a server-made nonce (32 random bytes, base64url), single use, 300 s, at most 50 live, in memory only
  POST /app-signin/google   form id_token + nonce: verifies the token the way Google documents, answers 204 with the cookie __Host-sala_app
  GET  /app-signin/verify   the gate's forward_auth target: 200 with X-Auth-Request-Email and X-Auth-Request-Expires (the cookie's own expiry, epoch seconds) for a good cookie, else 401 with no body

nonce and google are open doors (the app has no cookie yet), so they are strict: the same rate limits as pickup, one 400 text for every failure, the
nonce consumed whether the token is right or wrong. Nothing but a short reason is logged; a token, nonce, secret or cookie never is.

The feature is OFF (all three routes answer 404) unless the files named by SALA_APP_GOOGLE_CLIENT_ID_FILE (the web client id) and
SALA_APP_SESSION_SECRET_FILE (at least 32 bytes) are there at start, and either the file named by SALA_APP_ALLOWED_EMAILS_FILE (one address per line) was
there at start too or the board server's answer decides (signin_gate.py, read on each request). With neither, nothing is admitted.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path
from typing import Callable

import jwt
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from . import account as ACC
from . import appsignin, emergency, refusal_log
from .config import path_prefix, sala_setting

log = logging.getLogger("sala_web")

CLIENT_ID_ENV = "SALA_APP_GOOGLE_CLIENT_ID_FILE"
ALLOWED_ENV = "SALA_APP_ALLOWED_EMAILS_FILE"
AZP_ENV = "SALA_APP_GOOGLE_AZP_FILE"      # optional: one authorized party (client id) per line; unset or empty = no azp check
SECRET_ENV = "SALA_APP_SESSION_SECRET_FILE"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
COOKIE = "__Host-sala_app"
# the emergency button's own (owner_signin.py); named here so a sign-out can clear it
OWNER_COOKIE = "__Host-sala_owner"
NONCE_LIFETIME_S = 300
MAX_NONCES = 50
SESSION_S = 2592000
NO_ANSWER = "no answer"      # check_token's reason when the board server gave none (signin_gate.py)
IAT_LEEWAY_S = 60
NBF_LEEWAY_S = 60
MIN_SECRET = 32
MAX_TOKEN = 4096
JWKS_DEFAULT_TTL = 3600
JWKS_MIN_TTL = 60
JWKS_MAX_TTL = 86400
JWKS_RETRY_S = 60            # an unknown key id triggers a refetch at most this often
NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
EMAIL_RE = re.compile(r"^[^\s@|]{1,64}@[^\s@|]{1,255}$")
COOKIE_PART_RE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")


def real(x) -> bool:
    """True for a finite int or float; a bool (an int in Python), NaN, infinity and any other type are not."""
    return not isinstance(x, bool) and isinstance(x, (int, float)) and math.isfinite(x)


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def fetch_jwks() -> tuple[dict, int]:
    """Google's published keys and how long to keep them (from Cache-Control max-age). Raises on any failure."""
    req = urllib.request.Request(JWKS_URL, headers={"User-Agent": "sala-web"})
    with urllib.request.urlopen(req, timeout=5) as r:     # noqa: S310 (a fixed https URL)
        body = r.read(200_000)
        cc = r.headers.get("Cache-Control", "")
    m = re.search(r"max-age=(\d+)", cc)
    ttl = int(m.group(1)) if m else JWKS_DEFAULT_TTL
    return json.loads(body), min(max(ttl, JWKS_MIN_TTL), JWKS_MAX_TTL)


class Limiter:
    """The attempt counts of pickup: JUST the numbers (120 a minute for the process, 5 for one client)."""

    def __init__(self, clock: Callable[[], float]):
        self.clock = clock
        self._lock = threading.Lock()
        self._all: deque[float] = deque()
        self._by_client: dict[str, deque[float]] = {}

    def allow(self, client: str) -> bool:
        now = self.clock()
        win = appsignin.WINDOW_S
        with self._lock:
            while self._all and self._all[0] <= now - win:
                self._all.popleft()
            if len(self._by_client) >= appsignin.MAX_CLIENTS:
                for k in [k for k, q in self._by_client.items() if not q or q[-1] <= now - win]:
                    del self._by_client[k]
            mine = self._by_client.setdefault(client, deque())
            while mine and mine[0] <= now - win:
                mine.popleft()
            if len(self._all) >= appsignin.GLOBAL_PER_MIN or len(mine) >= appsignin.CLIENT_PER_MIN:
                return False
            self._all.append(now)
            mine.append(now)
            return True


def _read(env: str) -> bytes | None:
    path = sala_setting(env)
    try:
        return Path(path).read_bytes() if path else None
    except OSError:
        return None


class AppGoogle:
    """Nonces, the key cache, the allow list and the cookie. `clock` is epoch seconds, `fetch` returns (jwks, ttl); a test hands in its own."""

    def __init__(self, clock=time.time, fetch=fetch_jwks, record: Callable[[str], None] | None = None, gate=None):
        self.gate = gate                        # signin_gate.SignInGate: while it is on, the board server's answer replaces the allow list
        self.clock = clock
        self.fetch = fetch
        self.record = record or (lambda email: None)
        self._lock = threading.Lock()
        self._nonces: dict[str, float] = {}
        self._keys: dict[str, dict] = {}
        self._keys_until = 0.0
        self._keys_tried = -1e18
        self._allowed: frozenset[str] = frozenset()
        self._allowed_stamp: tuple[int, int] | None = None
        self.limit_nonce = Limiter(lambda: self.clock())
        self.limit_google = Limiter(lambda: self.clock())
        cid = _read(CLIENT_ID_ENV)
        secret = _read(SECRET_ENV)
        self.client_id = cid.decode("utf-8", "replace").strip() if cid is not None else ""
        self._secret = secret.strip() if secret is not None else b""
        self._allowed_file = sala_setting(ALLOWED_ENV) or None
        self.azp: frozenset[str] = frozenset()
        azp_ok = True
        if sala_setting(AZP_ENV):
            raw = _read(AZP_ENV)
            if raw is None:
                azp_ok = False                  # a list that was asked for but cannot be read fails closed (the feature stays off)
            else:
                self.azp = frozenset(x for x in (ln.strip() for ln in raw.decode("utf-8", "replace").splitlines()) if x and not x.startswith("#"))
        self._configured = azp_ok and bool(self.client_id) and len(self._secret) >= MIN_SECRET
        self._listed = bool(self._allowed_file) and Path(self._allowed_file).is_file()

    @property
    def on(self) -> bool:
        """Read on each request: the gate is turned on and off without a restart, and it stands in for the allow list only while it is on."""
        return self._configured and (self._listed or self.decides())

    @property
    def configured(self) -> bool:
        """The client id and the cookie secret were there at start (owner_signin.py needs these two, no allow list)."""
        return self._configured

    def purpose_key(self, purpose: bytes) -> bytes:
        """A key for another kind of cookie: nothing signed with it passes as the app's cookie,
        nor the other way round."""
        return hmac.new(self._secret, purpose, hashlib.sha256).digest()

    # --- nonces ---------------------------------------------------------------------------------------------------------------------------

    def new_nonce(self) -> str | None:
        now = self.clock()
        with self._lock:
            for k in [k for k, exp in self._nonces.items() if exp <= now]:
                del self._nonces[k]
            if len(self._nonces) >= MAX_NONCES:
                return None
            nonce = b64(secrets.token_bytes(32))
            self._nonces[nonce] = now + NONCE_LIFETIME_S
            return nonce

    def take_nonce(self, nonce: str) -> bool:
        """True when NONCE was issued and is still live. It is gone either way."""
        now = self.clock()
        with self._lock:
            exp = self._nonces.pop(nonce, None)
        return exp is not None and exp > now

    # --- the allow list -------------------------------------------------------------------------------------------------------------------

    def allowed(self) -> frozenset[str]:
        """The addresses on the list, re-read when the file's stamp changes; a file that cannot be read allows nobody."""
        path = self._allowed_file
        try:
            st = os.stat(path) if path else None
        except OSError:
            st = None
        stamp = (st.st_mtime_ns, st.st_size) if st else None
        with self._lock:
            if stamp == self._allowed_stamp:
                return self._allowed
        try:
            lines = Path(path).read_text("utf-8", errors="replace").splitlines() if st and path else []
        except OSError:
            lines, stamp = [], None
        found = frozenset(x for x in (ln.strip().lower() for ln in lines) if x and not x.startswith("#") and EMAIL_RE.fullmatch(x))
        with self._lock:
            self._allowed, self._allowed_stamp = found, stamp
        return found

    # --- Google's keys --------------------------------------------------------------------------------------------------------------------

    def key_for(self, kid: str):
        """The public key for KID, fetching Google's set when the cache is old or the kid is new (at most once a minute). Raises when it cannot."""
        now = self.clock()
        with self._lock:
            fresh = now < self._keys_until
            jwk = self._keys.get(kid) if fresh else None
            may_try = now - self._keys_tried >= JWKS_RETRY_S
        if jwk is None:
            if not may_try:
                raise LookupError("no key")
            with self._lock:
                self._keys_tried = now
            doc, ttl = self.fetch()
            keys = {k["kid"]: k for k in doc.get("keys", []) if isinstance(k, dict) and isinstance(k.get("kid"), str) and k.get("kty") == "RSA"}
            with self._lock:
                self._keys, self._keys_until = keys, now + ttl
            jwk = keys.get(kid)
        if jwk is None:
            raise LookupError("no key")
        return jwt.PyJWK(jwk).key

    # --- the token ------------------------------------------------------------------------------------------------------------------------

    def check_token(self, token: str, nonce: str) -> tuple[str | None, str]:
        """(email, "") for a good token, (None, reason) otherwise. The nonce is consumed first, whatever the token turns out to be."""
        live = self.take_nonce(nonce)
        if len(token) > MAX_TOKEN or not TOKEN_RE.fullmatch(token):
            return None, "malformed"
        if not live:
            return None, "nonce"
        email, reason = self.google_email(token, nonce, self.azp)
        if email is None:
            return None, reason
        if self.decides():
            decision = self.gate.decide(email, "app")
            if decision.allowed is True:
                return email, ""
            self.gate.refused(decision, "/app-signin/google")
            return None, NO_ANSWER if decision.allowed is None else "not allowed"
        if email not in self.allowed():
            return None, "not allowed"
        return email, ""

    def google_email(self, token: str, nonce: str, azp_allowed: frozenset[str]) -> tuple[str | None, str]:
        """(email, "") when Google signed TOKEN for this client id with this NONCE, it is current and the address is
        verified; else (None, reason). Says nothing about who that address may be: the caller does. `azp_allowed` empty
        means no azp check."""
        if len(token) > MAX_TOKEN or not TOKEN_RE.fullmatch(token):
            return None, "malformed"
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
                return None, "alg"
            key = self.key_for(header["kid"])
        except LookupError:
            return None, "key"
        except Exception:
            return None, "keys unavailable"
        try:
            claims = jwt.decode(token, key, algorithms=["RS256"], options={
                "verify_signature": True, "verify_exp": False, "verify_iat": False, "verify_nbf": False, "verify_aud": False, "verify_iss": False})
        except jwt.PyJWTError:
            return None, "signature"
        now = self.clock()
        exp, iat, nbf, email = claims.get("exp"), claims.get("iat"), claims.get("nbf"), claims.get("email")
        if claims.get("iss") not in ISSUERS:
            return None, "iss"
        aud = claims.get("aud")
        if aud != self.client_id:
            return None, "aud"
        if not real(exp) or exp <= now:
            return None, "exp"
        if not real(iat) or iat > now + IAT_LEEWAY_S:
            return None, "iat"
        if "nbf" in claims and (not real(nbf) or nbf > now + NBF_LEEWAY_S):
            return None, "nbf"
        if azp_allowed:
            azp = claims.get("azp")
            if not isinstance(azp, str) or azp not in azp_allowed:
                return None, "azp"
        if claims.get("email_verified") is not True:
            return None, "email_verified"
        claim_nonce = claims.get("nonce")
        if not isinstance(claim_nonce, str) or not hmac.compare_digest(claim_nonce.encode("utf-8"), nonce.encode("utf-8")):
            return None, "nonce claim"
        if not isinstance(email, str):
            return None, "not allowed"
        return email.strip().lower(), ""

    def decides(self) -> bool:
        """The board server's answer decides who may use the app (signin_gate.py)."""
        return self.gate is not None and self.gate.on()

    # --- the cookie -----------------------------------------------------------------------------------------------------------------------

    def _sign(self, part: str) -> str:
        return b64(hmac.new(self._secret, part.encode("ascii"), hashlib.sha256).digest())

    def make_cookie(self, email: str) -> str:
        part = b64(f"{email}|{int(self.clock()) + SESSION_S}".encode("utf-8"))
        return f"{part}.{self._sign(part)}"

    def email_of_cookie(self, value: str) -> str | None:
        """The address of a good, unexpired cookie whose address is still on the list; None otherwise."""
        good = self.session_of_cookie(value)
        return good[0] if good else None

    def session_of_cookie(self, value: str) -> tuple[str, int] | None:
        """(address, expiry in epoch seconds) of a good, unexpired cookie whose address is still on the list; None otherwise. While the board server
        decides, the list is not asked: whoever uses the address asks the gate."""
        if not COOKIE_PART_RE.fullmatch(value) or len(value) > 1024:
            return None
        part, _, sig = value.partition(".")
        if not hmac.compare_digest(self._sign(part).encode("ascii"), sig.encode("ascii")):
            return None
        try:
            email, _, exp = unb64(part).decode("utf-8").rpartition("|")
            expiry = int(exp)
        except (ValueError, UnicodeDecodeError):
            return None
        if expiry <= self.clock() or (not self.decides() and email not in self.allowed()):
            return None
        return email, expiry


def cookie_value(header: str | None) -> str:
    for piece in (header or "").split(";"):
        name, eq, value = piece.strip().partition("=")
        if eq and name == COOKIE:
            return value
    return ""


def refuse(status: int, text: str, reason: str) -> Response:
    log.info("app-google: refused: %s", reason)
    return PlainTextResponse(text, status_code=status, headers=appsignin.HEADERS)


def routes(g: AppGoogle, on_signout: Callable[[Request], None] | None = None) -> list[Route]:
    """`on_signout` runs (blocking, in a thread) on each sign-out; it decides by itself whether the request is an identified owner's."""
    def off() -> Response:
        return PlainTextResponse("not found", status_code=404, headers=appsignin.HEADERS)

    async def nonce(request: Request) -> Response:
        if not g.on:
            return off()
        if not g.limit_nonce.allow(appsignin.client_of(request)):
            return refuse(429, "too many attempts", "rate limit")
        n = g.new_nonce()
        if n is None:
            return refuse(429, "too many sign-ins at once, try again in a minute", "nonce full")
        return PlainTextResponse(n, headers=appsignin.HEADERS)

    async def google(request: Request) -> Response:
        if not g.on:
            return off()
        if not g.limit_google.allow(appsignin.client_of(request)):
            return refuse(429, "too many attempts", "rate limit")
        form = await appsignin.form_of(request)
        token, n = form.get("id_token", ""), form.get("nonce", "")
        email, reason = await run_in_threadpool(g.check_token, token, n if NONCE_RE.fullmatch(n) else "")
        if not email:
            if reason == NO_ANSWER:
                return refuse(503, "unavailable", reason)
            return refuse(400, appsignin.FAILED, reason)
        g.record(email)
        log.info("app-google: signed in")
        return Response(status_code=204, headers={**appsignin.HEADERS, "Set-Cookie":
                        f"{COOKIE}={g.make_cookie(email)}; Secure; HttpOnly; Path=/; SameSite=Lax; {appsignin.COOKIE_AGE_ATTR}={SESSION_S}"})

    async def verify(request: Request) -> Response:
        if not g.on:
            return off()
        good = await run_in_threadpool(g.session_of_cookie, cookie_value(request.headers.get("cookie")))
        if not good:
            refusal_log.refused(refusal_log.NO_IDENTITY, "/app-signin/verify")
            return Response(status_code=401, headers=appsignin.HEADERS)
        email, expiry = good
        if g.decides():          # this is a proxy's forward_auth target: the board server's answer, not the cookie alone
            decision, door = await run_in_threadpool(g.gate.for_request, request, email)
            if decision.allowed is not True:
                g.gate.refused(decision, "/app-signin/verify")
                return g.gate.refusal(decision)
        return Response(status_code=200, headers={**appsignin.HEADERS, "X-Auth-Request-Email": email, "X-Auth-Request-Expires": str(expiry)})

    async def signout(request: Request) -> Response:
        # the app's Sign out and Switch account: the WebView cannot take the gate's sign-in (Google refuses it there), so both end the app's own session and
        # land on "/", where the gate answers 401 and the app shows its own sign-in. Nothing is stored; a cookie that is not good clears the same way. The
        # browser sign-in leaves the gate's cookies in the WebView instead (HttpOnly: only this answer can expire them), so each one the request carries goes too.
        # It needs no app Google sign-in: it only expires cookies, and drops the app's push subscription when the request is an identified owner's.
        # A browser's two menu rows come here too (`?to=`, account.py): sign-in and terminals end here, then the configured proxy path clears the proxy's
        # session. The gate's cookies are left for the proxy, which may need them to end it.
        target = ACC.proxy_target(request.query_params.get("to"))
        if on_signout is not None:
            try:
                await run_in_threadpool(on_signout, request)
            except Exception:
                log.warning("app-google: sign-out: cleanup failed (push subscription, web terminals)")
        resp = Response(status_code=303, headers={**appsignin.HEADERS, "Location": target or path_prefix() + "/"})
        names = [COOKIE] + ([] if target else [n for n, _ in appsignin.gate_cookies(request.headers.get("cookie"))])
        if emergency.cookie_value(request.headers.get("cookie")):
            names.append(emergency.COOKIE)
        if f"{OWNER_COOKIE}=" in (request.headers.get("cookie") or ""):
            names.append(OWNER_COOKIE)       # or a signed-out browser could press the button again
        which = request.query_params.get("to") if target else "sign-out or switch account"
        log.info("app-google: signed out (%s): this browser's sign-in cookies expired", which)
        for name in dict.fromkeys(names):
            resp.headers.append("set-cookie", f"{name}=; Secure; HttpOnly; Path=/; SameSite=Lax; {appsignin.COOKIE_AGE_ATTR}=0")
        return resp

    def only(method, handler, path):
        async def view(request: Request) -> Response:
            if request.method != method:
                return PlainTextResponse("method not allowed", status_code=405, headers={**appsignin.HEADERS, "Allow": method})
            return await handler(request)
        return Route(path, view, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])

    return [
        only("POST", nonce, "/app-signin/nonce"),
        only("POST", google, "/app-signin/google"),
        only("GET", verify, "/app-signin/verify"),
        only("GET", signout, "/app-signin/signout"),
    ]
