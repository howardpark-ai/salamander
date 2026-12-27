"""How the emergency button knows who is asking without a sign-in proxy in front (web/docs/spec/emergency-link.md):
sala-web sends the browser to Google itself and keeps what Google says in a cookie of its own. The board server is not
asked, since the button is for when it does not answer.

It is the OpenID Connect flow that answers with an ID token in the address's "#" (no client secret). The client id and
the cookie secret are the app sign-in's (appgoogle.py), and the redirect address is `/oauth2/callback` on this site,
which must be registered on that client.

What is trusted, and why a client cannot make it up:
  - the ID token: Google's RS256 signature, checked against Google's published keys, for this client id, current and
    with a verified address;
  - its nonce: the SHA-256 of a random value in an HttpOnly __Host- cookie of the browser that started, so a token got
    anywhere else does not fit;
  - the cookie __Host-sala_owner: an HMAC, keyed from the server's secret for this purpose only, over the address and
    its end.
No request header is read. The cookie admits nothing by itself: it only says who is pressing the button, and the
button's own rules decide."""

from __future__ import annotations

import binascii
import hashlib
import hmac
import logging
import re
import secrets
import urllib.parse

from . import appgoogle as AG
from .appsignin import COOKIE_AGE_ATTR
from .config import path_prefix

log = logging.getLogger("sala_web")

ROUTE = "/oauth2/callback"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
COOKIE = AG.OWNER_COOKIE
TRY_COOKIE = "__Host-sala_owner_try"
SESSION_S = 2592000           # as the sign-in proxy's cookie: 30 days
TRY_S = 600                   # how long the person has at Google
TRY_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?$")


def cookie_of(header: str | None, wanted: str) -> str:
    for piece in (header or "").split(";"):
        name, eq, value = piece.strip().partition("=")
        if eq and name == wanted:
            return value
    return ""


def set_cookie(name: str, value: str, age: int) -> str:
    return f"{name}={value}; Secure; HttpOnly; Path=/; SameSite=Lax; {COOKIE_AGE_ATTR}={age}"


def nonce_for(tried: str) -> str:
    return AG.b64(hashlib.sha256(tried.encode("ascii")).digest())


class OwnerSignin:
    """`google` is appgoogle.AppGoogle: its client id, secret, Google's keys and the clock."""

    def __init__(self, google: AG.AppGoogle):
        self.google = google

    @property
    def ready(self) -> bool:
        return self.google.configured

    def start(self, request) -> tuple[str, str] | None:
        """(the address at Google, the Set-Cookie that goes with it), or None when it cannot be offered."""
        host = request.headers.get("host") or ""
        if not self.ready or not HOST_RE.fullmatch(host):
            return None
        tried = cookie_of(request.headers.get("cookie"), TRY_COOKIE)
        if not TRY_RE.fullmatch(tried):                 # kept while it lives, so a second tab does not undo the first
            tried = secrets.token_urlsafe(32)
        query = urllib.parse.urlencode({
            "client_id": self.google.client_id, "redirect_uri": f"https://{host}{path_prefix()}{ROUTE}",
            "response_type": "id_token",
            "scope": "openid email", "nonce": nonce_for(tried), "prompt": "select_account"})
        return f"{AUTH_URL}?{query}", set_cookie(TRY_COOKIE, tried, TRY_S)

    def finish(self, request, token: str) -> tuple[str | None, str]:
        """(email, "") for a token Google signed for the sign-in this browser started, else (None, reason). Blocking."""
        tried = cookie_of(request.headers.get("cookie"), TRY_COOKIE)
        if not self.ready or not TRY_RE.fullmatch(tried):
            return None, "no sign-in started here"
        return self.google.google_email(token, nonce_for(tried), frozenset())

    def _sign(self, part: str) -> str:
        return AG.b64(hmac.new(self.google.purpose_key(b"sala-owner-button"),
                               part.encode("ascii"), hashlib.sha256).digest())

    def make_cookie(self, email: str) -> str:
        part = AG.b64(f"{email}|{int(self.google.clock()) + SESSION_S}".encode())
        return f"{part}.{self._sign(part)}"

    def email_of(self, header: str | None) -> str | None:
        """The address of a good, unexpired __Host-sala_owner cookie, else None.
        Whether it is the owner's is the caller's question."""
        value = cookie_of(header, COOKIE)
        if not self.ready or len(value) > 1024 or not AG.COOKIE_PART_RE.fullmatch(value):
            return None
        part, _, sig = value.partition(".")
        if not hmac.compare_digest(self._sign(part).encode("ascii"), sig.encode("ascii")):
            return None
        try:
            email, _, exp = AG.unb64(part).decode("utf-8").rpartition("|")
            expiry = int(exp)
        except (ValueError, UnicodeDecodeError, binascii.Error):
            return None
        return email if expiry > self.google.clock() else None
