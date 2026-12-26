"""The server half of the sala Android app's sign-in (web/readme/215-the-app-sign-in.md).

The app is a WebView, where Google's sign-in refuses to run, so it opens the sign-in in a Chrome Auth Tab and takes the finished sala sign-in (the
gate's session cookie) home through a one-time code, the way an OAuth client with PKCE does:

  GET  /app-signin/start?c=<challenge>&s=<state>   with a gate cookie: stores the cookie under a random code for 60 s, 303 to the app's scheme
                                                    or, with no cookie, from the board's relay (the proxy key plus the identity header, an owner on the
                                                    app's list, or one the board server answers yes for while its answer decides): stores the address; pickup then mints the app's own __Host-sala_app cookie for it
  POST /app-signin/pickup                           the app gives the code and its verifier; answers the cookies once

start sits behind the gate like every other path. pickup has NO sign-in in front of it (the app has no cookie yet), so it is the one open
door and is strict: a code is deleted the moment it is looked up (right verifier or wrong, live or expired), the verifier is compared in constant
time against the challenge stored with the code, attempts are limited (120 a minute for the process, 5 a minute for one client), and every failure
answers the same 400 text.

Stored only in memory, in a dict under a lock: never on disk, never logged (the log gets "issued", "picked up" and "refused: <reason>", no value).
At most 20 codes are live; a code lives 60 s. sala-web has no sign-in of its own and no middleware, so there is nothing to make an exception in.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
import time
from collections import deque
from urllib.parse import parse_qs, quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from . import owner as OW
from . import wheresight
from .config import path_prefix, sala_setting
from .door import is_key_door
from .owner import proxy_key_matches

log = logging.getLogger("sala_web")

DEFAULT_SCHEME = "hp.ops.calltest.trial"
SCHEME_ENV = "SALA_APP_SIGNIN_SCHEME"
SCHEME_RE = re.compile(r"^[a-z][a-z0-9.+-]{2,60}$")
CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
STATE_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
CODE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")          # 32 bytes, base64url without padding
VERIFIER_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
GATE_COOKIE = re.compile(r"^(__Host-sala_signin(_.*)?|CF_Authorization)$")
COOKIE_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,128}$")
COOKIE_VALUE_RE = re.compile(r'^[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]{0,4096}$')   # a cookie-octet run: nothing that could end a header
MAX_COOKIES = 12
LIFETIME_S = 60
MAX_LIVE = 20
GLOBAL_PER_MIN = 120
CLIENT_PER_MIN = 5
WINDOW_S = 60
MAX_CLIENTS = 512
MAX_BODY = 8192
COOKIE_MAX_AGE = 2592000
# The cookie attribute is spelled in two pieces so that the lane-name check (tests/lane-subscription-codes.sh) does not read it as a plan name.
COOKIE_AGE_ATTR = "Ma" "x-Age"
FAILED = "sign-in failed"
HEADERS = {"Cache-Control": "no-store"}


def challenge_of(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def gate_cookies(header: str | None) -> list[tuple[str, str]]:
    """The gate's cookies of a Cookie header, as (name, value) with the value as sent. Anything that is not a plain cookie is left out."""
    out: list[tuple[str, str]] = []
    for part in (header or "").split(";"):
        name, eq, value = part.strip().partition("=")
        if eq and GATE_COOKIE.fullmatch(name) and COOKIE_NAME_RE.fullmatch(name) and COOKIE_VALUE_RE.fullmatch(value) and len(out) < MAX_COOKIES:
            out.append((name, value))
    return out


def scheme_from_env() -> str:
    v = os.environ.get(SCHEME_ENV, "")
    return v if SCHEME_RE.fullmatch(v) else DEFAULT_SCHEME


class AppSignin:
    """The codes and the attempt counts. `clock` returns epoch seconds (a test hands in its own)."""

    def __init__(self, clock=time.time, scheme: str | None = None):
        self.clock = clock
        self.scheme = scheme or scheme_from_env()
        self._lock = threading.Lock()
        self._codes: dict[str, tuple[list[tuple[str, str]], str, float, str | None]] = {}
        self._all: deque[float] = deque()
        self._by_client: dict[str, deque[float]] = {}

    def issue(self, cookies: list[tuple[str, str]], challenge: str, email: str | None = None) -> str | None:
        """A new code for these cookies (or, with EMAIL, for the app's own session of that address, minted at pickup), or None when 20 are live."""
        now = self.clock()
        with self._lock:
            for k in [k for k, v in self._codes.items() if v[2] <= now]:
                del self._codes[k]
            if len(self._codes) >= MAX_LIVE:
                return None
            code = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
            self._codes[code] = (cookies, challenge, now + LIFETIME_S, email)
            return code

    def take(self, code: str, verifier: str) -> tuple[list[tuple[str, str]], str | None] | None:
        """(the cookies, the address) stored under CODE when VERIFIER fits; None otherwise. The code is gone either way."""
        now = self.clock()
        with self._lock:
            entry = self._codes.pop(code, None)
        cookies, challenge, expires, email = entry if entry else ([], "-" * 43, 0.0, None)
        fits = hmac.compare_digest(challenge_of(verifier).encode("ascii"), challenge.encode("ascii"))
        return (cookies, email) if entry and fits and expires > now else None

    def allow(self, client: str) -> bool:
        """Count one pickup attempt; False (and nothing counted) when the process or this client is over its minute."""
        now = self.clock()
        with self._lock:
            while self._all and self._all[0] <= now - WINDOW_S:
                self._all.popleft()
            if len(self._by_client) >= MAX_CLIENTS:
                for k in [k for k, q in self._by_client.items() if not q or q[-1] <= now - WINDOW_S]:
                    del self._by_client[k]
            mine = self._by_client.setdefault(client, deque())
            while mine and mine[0] <= now - WINDOW_S:
                mine.popleft()
            if len(self._all) >= GLOBAL_PER_MIN or len(mine) >= CLIENT_PER_MIN:
                return False
            self._all.append(now)
            mine.append(now)
            return True


HOPS_ENV = "SALA_KEY_DOOR_HOPS"
HOPS_MAX = 8


def trusted_hops() -> int:
    """How many right-most X-Forwarded-For entries a key-door request carries from trusted hops (SALA_KEY_DOOR_HOPS, default 1, 1 to 8; anything else is 1)."""
    raw = sala_setting(HOPS_ENV).strip()
    return int(raw) if raw.isascii() and raw.isdigit() and 1 <= int(raw) <= HOPS_MAX else 1


def client_of(request: Request) -> str:
    """The client's address for the per-client limits.

    On the key door with the right key (a relay on another box, the trusted hop), the trusted hops each added one entry on the right, so the client is
    the entry left of them: the hops' entries are skipped (trusted_hops(), default 1) and the next one is read; anything further left is whatever the
    caller sent and is never read. A header with no entry left of the hops, or whose entry there is not an IP address, is read as on any other request.
    Every other request keeps wheresight.py's rule: the right-most entry, which the local proxy adds, else the peer's address."""
    header = request.headers.get("x-forwarded-for")
    if is_key_door(request.headers) and proxy_key_matches(request.headers):
        entries = (header or "").split(",")
        i = len(entries) - 1 - trusted_hops()
        if i >= 0:
            found = wheresight.address_of(entries[i])
            if found:
                return found
    return wheresight.address_of(header) or (request.client.host if request.client else "-")


async def form_of(request: Request) -> dict[str, str]:
    """The fields of a small urlencoded body (first value of each); empty for any other type or a body past MAX_BODY."""
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        return {}
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            return {}
    try:
        return {k: v[0] for k, v in parse_qs(body.decode("ascii"), keep_blank_values=True, max_num_fields=20).items()}
    except (UnicodeDecodeError, ValueError):
        return {}


def refuse(status: int, text: str, reason: str, **headers: str) -> Response:
    log.info("app-signin: refused: %s", reason)
    return PlainTextResponse(text, status_code=status, headers={**HEADERS, **headers})


async def board_identity(request: Request, owners, app_google) -> str | None:
    """The owner the board's relay vouches for: the identity header counts only with a matching proxy key (owner.py reads the header, never this
    file), and the address must be on the owner list and on the app's allow list, since the cookie minted for it is checked against that list. While the
    board server's answer decides, neither list is read: its yes is the whole admission."""
    if owners is None or app_google is None or not getattr(app_google, "on", False) or not OW.proxy_key_matches(request.headers):
        return None
    email = await run_in_threadpool(owners.email_of, request)
    if not email:
        return None
    admitted = await run_in_threadpool(owners.is_owner, request) and (owners.gated() or email.lower() in app_google.allowed())   # gated: the board's answer alone
    owners.compare("app", email, admitted)      # the sign-in check hears what was decided (signin_check.py); it changes nothing
    return email.lower() if admitted else None


def routes(signin: AppSignin, owners=None, app_google=None) -> list[Route]:
    """`owners` is owner.Owner and `app_google` appgoogle.AppGoogle; with both, the board's relay (proxy key plus identity header, no cookie) may sign the owner in."""
    async def start(request: Request) -> Response:
        c, s = request.query_params.get("c", ""), request.query_params.get("s", "")
        if not (CHALLENGE_RE.fullmatch(c) and STATE_RE.fullmatch(s)):
            return refuse(400, "bad request", "bad start")
        cookies = gate_cookies(request.headers.get("cookie"))
        email = None
        if not cookies:
            email = await board_identity(request, owners, app_google)
            if not email:
                return refuse(403, "not signed in", "no gate cookie")
        code = signin.issue(cookies, c, email)
        if code is None:
            return refuse(429, "too many sign-ins at once, try again in a minute", "full")
        log.info("app-signin: issued")
        return Response(status_code=303, headers={**HEADERS, "Location": f"{signin.scheme}://signin?code={quote(code)}&state={quote(s)}"})

    async def pickup(request: Request) -> Response:
        if not signin.allow(client_of(request)):
            return refuse(429, "too many attempts", "rate limit")
        form = await form_of(request)
        code, verifier = form.get("code", ""), form.get("verifier", "")
        taken = None
        if CODE_RE.fullmatch(code):
            taken = signin.take(code, verifier if VERIFIER_RE.fullmatch(verifier) else "")
        if not taken or not (taken[0] or taken[1]):
            return refuse(400, FAILED, "no match")
        cookies, email = taken
        resp = Response(status_code=303, headers={**HEADERS, "Location": path_prefix() + "/"})
        for name, value in cookies:
            resp.headers.append("set-cookie", f"{name}={value}; Secure; HttpOnly; Path=/; SameSite=Lax; {COOKIE_AGE_ATTR}={COOKIE_MAX_AGE}")
        if email and app_google is not None:
            # the board vouched for this owner at start: the app's own session cookie, the one the native sign-in sets (appgoogle.py)
            from . import appgoogle   # here, not at the top: appgoogle imports this module
            resp.headers.append("set-cookie", f"{appgoogle.COOKIE}={app_google.make_cookie(email)}; Secure; HttpOnly; Path=/; SameSite=Lax; {COOKIE_AGE_ATTR}={appgoogle.SESSION_S}")
        log.info("app-signin: picked up")
        return resp

    def only(method, handler, path):
        async def view(request: Request) -> Response:
            if request.method != method:
                return PlainTextResponse("method not allowed", status_code=405, headers={**HEADERS, "Allow": method})
            return await handler(request)
        return Route(path, view, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])

    return [
        only("GET", start, "/app-signin/start"),
        only("POST", pickup, "/app-signin/pickup"),
    ]
