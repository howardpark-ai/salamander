"""Who is the owner: the accounts allowed the fleet pieces (web/readme/046-the-owner.md).

Advanced is an admin feature. The switch, the Schedules and Machines rows of the menu and the routes behind them (schedules, machines, usage analysis, and
the saved Advanced setting) are for the owner's accounts only; a trial user or an invited person, signed in through the same gate,
gets a 403 from those routes and a page without the switch.

The owner set is SALA_OWNER_EMAILS: addresses split by commas, spaces or newlines, case-insensitive, in the environment or in sala's config file
(`NAME=value`; the environment wins). Read on each request, so no restart. No address is in this repository.

  - SALA_OWNER_EMAILS unset or empty: every request is the owner's. That is the single-user install (no list to be on), and it cannot lock the
    owner out of his own machine. Set the list when a second account can sign in.
  - SALA_OWNER_EMAILS set: a request is the owner's only when its identity is on the list. A request with no identity is not.

The identity of a request, first one that answers:
  1. the app's own session cookie (`__Host-sala_app`, appgoogle.py): its HMAC and expiry are checked here, and its address must still be on the app's
     allow list;
  2. the identity header the gate forwards, only when SALA_OWNER_IDENTITY_HEADER names it (for example X-Auth-Request-Email). Off by default: a gate
     that does not set that header itself would let any client write it. Turn it on only behind a gate that overwrites it on every request;
  3. the gate's own cookie, asked of the sign-in proxy (account.py, the way the menu's account row is).
A source that fails or is not set is "no identity", never an error.

A browser signed in by the emergency link (`sala sign-in-link`, routes_emergency.py) is the owner's and counts as signed in, with no address.

With SALA_SIGNIN_CHECK_DECIDES on (signin_gate.py) the board server's answer for that identity decides instead of the list and the app's allow list, for
every request: an identity is the owner's only while the answer is yes. An emergency session stays the owner's and nothing is asked for it.

Each identity 2 or 3 answers is also told to the sign-in check (signin_check.py, off unless set), which compares it with the board server's answer off this
path and decides no sign-in.

The admin pages (the Machines and Usage analysis pages and their data: access.ADMIN) ask one question more, `is_admin`, whether or not the gate decides: with
a board server named (SALA_SIGNIN_CHECK_URL) the owner's rule above and the board server's yes with the reason "admin". With none named there are no roles.

A trusted proxy on another box can send the identity header together with a shared secret. SALA_TRUSTED_PROXY_KEY_FILE names a file that holds
the secret (read at startup and again whenever its mtime changes); SALA_TRUSTED_PROXY_KEY_HEADER names the header that carries it (default
X-Stackshot-Proxy-Key). With the file setting on, the identity header counts only on a request whose key header matches (constant-time compare).
A request that carries the identity header or a key header without a matching key has the identity header ignored and is not the owner, even
when SALA_OWNER_EMAILS is unset. A request that carries neither header (the sign-in doors with their own cookie) is judged as before. An empty
or unreadable key file lets no request pass the key check. With the file setting unset, nothing here changes.
"""

from __future__ import annotations

import hmac
import logging
import os
import re

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from .config import sala_setting

OWNERS_ENV = "SALA_OWNER_EMAILS"
HEADER_ENV = "SALA_OWNER_IDENTITY_HEADER"
HEADER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}$")
EMAIL_RE = re.compile(r"[^\s\x00-\x1f\x7f@<>\"']{1,64}@[A-Za-z0-9.-]{1,190}")
REFUSED = "owner only"
KEY_FILE_ENV = "SALA_TRUSTED_PROXY_KEY_FILE"
KEY_HEADER_ENV = "SALA_TRUSTED_PROXY_KEY_HEADER"
KEY_HEADER_DEFAULT = "X-Stackshot-Proxy-Key"

log = logging.getLogger("sala_web.owner")
_key_cache: dict[str, tuple[int, bytes]] = {}   # path -> (mtime_ns, secret); (-1, b"") after a failed read
_key_warned: set[tuple[str, int]] = set()


def _proxy_key() -> bytes | None:
    """The trusted-proxy secret: None when the setting is off, b"" when the file is empty or unreadable (no request passes). Re-read on an mtime change."""
    path = sala_setting(KEY_FILE_ENV).strip()
    if not path:
        return None
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        mtime = -1
    cached = _key_cache.get(path)
    if cached is not None and cached[0] == mtime:
        return cached[1]
    secret = b""
    if mtime != -1:
        try:
            with open(path, "rb") as f:
                secret = f.read(4096).strip()
        except OSError:
            mtime = -1
    _key_cache[path] = (mtime, secret)
    if not secret and (path, mtime) not in _key_warned:
        _key_warned.add((path, mtime))
        log.warning("%s is empty or unreadable: no request passes the trusted-proxy key check", KEY_FILE_ENV)
    return secret


def _key_header_name() -> str:
    name = sala_setting(KEY_HEADER_ENV).strip() or KEY_HEADER_DEFAULT
    return name if HEADER_RE.fullmatch(name) else KEY_HEADER_DEFAULT


def _proxy_state(request: Request) -> str:
    """"off" (no key setting), "none" (key setting on, the request carries neither the identity header nor a key header), "ok" or "bad"."""
    secret = _proxy_key()
    if secret is None:
        return "off"
    sent = request.headers.get(_key_header_name())
    name = sala_setting(HEADER_ENV).strip()
    has_identity = bool(name and HEADER_RE.fullmatch(name) and (request.headers.get(name) or "").strip())
    if sent is None and not has_identity:
        return "none"
    if sent is None or not secret:
        return "bad"
    return "ok" if hmac.compare_digest(sent.strip().encode("latin-1", "replace"), secret) else "bad"


def proxy_key_matches(headers) -> bool:
    """True only when the key header carries the key file's secret (constant-time compare). Unlike `_proxy_state`, an unset setting, an empty or
    unreadable file, and a missing header are all False: the key door (key_door_guard.py) refuses anything that is not a match."""
    secret = _proxy_key()
    if not secret:
        return False
    sent = headers.get(_key_header_name())
    if sent is None:
        return False
    return hmac.compare_digest(sent.strip().encode("latin-1", "replace"), secret)


def owners() -> frozenset[str] | None:
    """The configured owner addresses (lower case), or None when no list is set (every request is the owner's)."""
    found = frozenset(x for x in (p.strip().lower() for p in re.split(r"[,\s]+", sala_setting(OWNERS_ENV))) if x)
    return found or None


class Owner:
    """`account` is account.Account (the gate's cookie, asked of the proxy); `app_google` is appgoogle.AppGoogle (the app's cookie). `check` is
    signin_check.SignInCheck; `emergency` says whether a Cookie header holds a live emergency session (emergency.py); `gate` is signin_gate.SignInGate.
    Unset = not there."""

    def __init__(self, account, app_google, check=None, emergency=None, gate=None):
        self.account = account
        self.app_google = app_google
        self.check = check
        self.emergency = emergency
        self.gate = gate

    def gated(self) -> bool:
        """The board server's answer decides (signin_gate.py)."""
        return self.gate is not None and self.gate.on()

    def verdict(self, request: Request):
        """While gated: (signin_gate.Decision, the door); the decision is None for a request with no identity. Blocking: call it in a thread."""
        if self.emergency_session(request):
            return self.gate.EMERGENCY, "emergency"
        return self.gate.for_request(request, self.email_of(request))

    def holds(self, request: Request, what: str) -> bool:
        """Whether something already open (`what`) may go on. True while not gated: its own checks decide then. Blocking."""
        if not self.gated():
            return True
        decision, door = self.verdict(request)
        if decision is not None and decision.allowed is True:
            return True
        self.gate.refused(door, decision, what)
        return False

    def email_of(self, request: Request) -> str | None:
        cookie = request.headers.get("cookie")
        ag = self.app_google
        if getattr(ag, "on", False):
            from . import appgoogle
            value = appgoogle.cookie_value(cookie)
            if value:
                email = ag.email_of_cookie(value)
                if email:
                    return email.lower()
        name = sala_setting(HEADER_ENV).strip()
        if name and HEADER_RE.fullmatch(name) and _proxy_state(request) in ("off", "ok"):
            v = (request.headers.get(name) or "").strip()
            if EMAIL_RE.fullmatch(v):
                return self._carried(request, v.lower())
        email = self.account.email_of(cookie)
        return self._carried(request, email.lower()) if email else None

    def _carried(self, request: Request, email: str) -> str:
        if self.check is not None:
            self.check.request_identity(request, email)
        return email

    def compare(self, door: str, email: str, admitted: bool) -> None:
        """Tell the sign-in check of one decision made at a sign-in."""
        if self.check is not None:
            self.check.observe(door, email, admitted)

    def emergency_session(self, request: Request) -> bool:
        return self.emergency is not None and self.emergency(request.headers.get("cookie"))

    def signed_in(self, request: Request) -> bool:
        """An identity or an emergency session: what the require-a-sign-in guard asks. Blocking: call it in a thread."""
        return self.emergency_session(request) or self.email_of(request) is not None

    def has_roles(self) -> bool:
        """A board server is named (SALA_SIGNIN_CHECK_URL), so a person's role can be asked."""
        return self.gate is not None and bool(self.gate.url())

    def is_admin(self, request: Request) -> bool:
        """The one rule of the admin pages (access.ADMIN). The owner's rule first, so never wider than it. Then, where a board server is named, its answer
        for this identity must be yes with the reason "admin": no identity, no answer and any other answer are no. An emergency session is the owner's and
        an admin's, and nothing is asked for it. With no board server named there are no roles and the owner's rule is all. Blocking: call it in a thread."""
        if not self.is_owner(request):
            return False
        if self.emergency_session(request) or not self.has_roles():
            return True
        decision, _ = self.gate.for_request(request, self.email_of(request))
        return decision is not None and decision.allowed is True and decision.reason == "admin"

    def is_owner(self, request: Request) -> bool:
        """True for an emergency session; else True when no list is configured, else when the request's identity is on it. Blocking (may ask the proxy): call
        it in a thread."""
        if self.emergency_session(request):
            return True
        if self.gated():
            decision, _ = self.gate.for_request(request, self.email_of(request))
            return decision is not None and decision.allowed is True
        listed = owners()
        if listed is None:
            return _proxy_state(request) != "bad"
        email = self.email_of(request)
        return email is not None and email in listed


def refusal() -> Response:
    return PlainTextResponse(REFUSED, status_code=403, headers={"Cache-Control": "no-store"})
