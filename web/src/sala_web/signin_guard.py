"""Default-deny sign-in guard in front of every route (docs/web-proxy.md, *Require a sign-in*).

sala-web has no sign-in page of its own: a proxy in front of it signs people in, and a few routes ask the owner check (owner.py). A request that
reaches the server by a door that skips the proxy carried no identity and was still answered. With SALA_REQUIRE_SIGNIN on, this guard sits in front of
the whole app, so the HTTP routes and the websockets, and any route added later, are covered with no line of their own.

  - SALA_REQUIRE_SIGNIN (the environment, else sala's config file; 1, true, on or yes turns it on; read on each request, so no restart). Off by default:
    with it off the guard passes every request on untouched.
  - On: a request is served only when its method and path are on ALLOWED below, or the identity lookup the owner check uses (owner.Owner.email_of: the
    app's cookie, the forwarded header when SALA_OWNER_IDENTITY_HEADER names it, the gate's cookie asked of the sign-in proxy, which keeps its answer
    in memory for 60 s) finds an address. Whether SALA_OWNER_EMAILS is set does not matter: the guard asks only whether there is an identity.
  - Otherwise: HTTP 401 with a small JSON body and no redirect, and a websocket is closed before it is accepted (code 1008).

The allowed requests are the ones the sign-in proxy's own site file leaves open (GET and HEAD of the manifest, four icons and one script; POST of the
three app sign-in doors), plus the questions the sign-in screen asks: GET /api/account, GET /app-signin/verify (it answers 401 itself) and the
service worker file. Two more are open only on the app-only door (door.py: the proxy sets `X-Sala-Door: app` there and deletes it on every other door):
GET /app-update/latest and GET /app-update/apk. Paths are compared exactly, as the path the app sees (a strip-prefix proxy has removed its prefix).
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import sala_setting
from .door import is_app_door, is_key_door
from .owner import proxy_key_matches

SETTING = "SALA_REQUIRE_SIGNIN"
ON_VALUES = ("1", "true", "on", "yes")
WS_POLICY_CLOSE = 1008

_READ = ("GET", "HEAD")
ALLOWED: dict[str, tuple[str, ...]] = {
    "/manifest.webmanifest": _READ,
    "/sw.js": _READ,
    "/static/icons/icon-192.png": _READ,
    "/static/icons/icon-512.png": _READ,
    "/static/icons/icon-512-maskable.png": _READ,
    "/static/icons/apple-touch-icon.png": _READ,
    "/static/vendor/cm6-composer.min.js": _READ,
    "/api/account": ("GET",),
    "/app-signin/verify": ("GET",),
    "/app-signin/pickup": ("POST",),
    "/app-signin/nonce": ("POST",),
    "/app-signin/google": ("POST",),
}


# open only on the app-only door (door.py), or the key door (key_door_guard.py) with the proxy key: the public Android package and its version file. Keyed by path like ALLOWED, but a request passes only
# with the proxy's door header (and key); the same path on any other door is not allowed here.
APP_DOOR_ALLOWED: dict[str, tuple[str, ...]] = {
    "/app-update/latest": ("GET",),
    "/app-update/apk": ("GET",),
}


def required() -> bool:
    return sala_setting(SETTING).strip().lower() in ON_VALUES


def is_allowed(method: str, path: str) -> bool:
    return method in ALLOWED.get(path, ())


def is_allowed_at_door(method: str, path: str, headers) -> bool:
    return method in APP_DOOR_ALLOWED.get(path, ()) and (is_app_door(headers) or (is_key_door(headers) and proxy_key_matches(headers)))


class SigninGuard:
    """ASGI middleware. `email_of(conn)` is the owner check's identity lookup (blocking: it may ask the proxy), run in a thread."""

    def __init__(self, app: ASGIApp, email_of):
        self.app = app
        self.email_of = email_of

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in ("http", "websocket") or not required():
            await self.app(scope, receive, send)
            return
        if kind == "http" and (is_allowed(scope["method"], scope["path"]) or is_allowed_at_door(scope["method"], scope["path"], Headers(scope=scope))):
            await self.app(scope, receive, send)
            return
        if await run_in_threadpool(self.email_of, HTTPConnection(scope)):
            await self.app(scope, receive, send)
            return
        if kind == "websocket":
            await receive()   # the connect event; closing instead of accepting refuses the handshake
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        await JSONResponse({"error": "sign-in required"}, status_code=401, headers={"Cache-Control": "no-store"})(scope, receive, send)
