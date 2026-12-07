"""Who is the owner: the accounts allowed the fleet pieces (web/readme/046-the-owner.md).

Advanced is an admin feature. The switch, the Fleet tools in the menu and the routes behind them (schedules, machines, usage analysis, the
full session list (the Session list view), and the saved Advanced setting) are for the owner's accounts only; a trial user or an invited person, signed in through the same gate,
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
"""

from __future__ import annotations

import re

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from .config import sala_setting

OWNERS_ENV = "SALA_OWNER_EMAILS"
HEADER_ENV = "SALA_OWNER_IDENTITY_HEADER"
HEADER_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,63}$")
EMAIL_RE = re.compile(r"[^\s\x00-\x1f\x7f@<>\"']{1,64}@[A-Za-z0-9.-]{1,190}")
REFUSED = "owner only"


def owners() -> frozenset[str] | None:
    """The configured owner addresses (lower case), or None when no list is set (every request is the owner's)."""
    found = frozenset(x for x in (p.strip().lower() for p in re.split(r"[,\s]+", sala_setting(OWNERS_ENV))) if x)
    return found or None


class Owner:
    """`account` is account.Account (the gate's cookie, asked of the proxy); `app_google` is appgoogle.AppGoogle (the app's cookie)."""

    def __init__(self, account, app_google):
        self.account = account
        self.app_google = app_google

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
        if name and HEADER_RE.fullmatch(name):
            v = (request.headers.get(name) or "").strip()
            if EMAIL_RE.fullmatch(v):
                return v.lower()
        email = self.account.email_of(cookie)
        return email.lower() if email else None

    def is_owner(self, request: Request) -> bool:
        """True when no list is configured, else when the request's identity is on it. Blocking (may ask the proxy): call it in a thread."""
        listed = owners()
        if listed is None:
            return True
        email = self.email_of(request)
        return email is not None and email in listed


def refusal() -> Response:
    return PlainTextResponse(REFUSED, status_code=403, headers={"Cache-Control": "no-store"})
