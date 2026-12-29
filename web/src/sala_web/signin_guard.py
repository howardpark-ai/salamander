"""Default-deny sign-in guard in front of every route (docs/web-proxy.md, *Require a sign-in*).

sala-web has no sign-in page of its own: a proxy in front of it signs people in, and a few routes ask the owner check (owner.py). A request that
reaches the server by a door that skips the proxy carried no identity and was still answered. With SALA_REQUIRE_SIGNIN on, this guard sits in front of
the whole app, so the HTTP routes and the websockets, and any route added later, are covered with no line of their own.

  - SALA_REQUIRE_SIGNIN (the environment, else sala's config file; 1, true, on or yes turns it on; read on each request, so no restart). Off by default:
    with it off the guard passes every request on untouched, save one that names the emergency cookie (next).
  - A request whose Cookie headers name the emergency cookie (emergency.py) is judged as if the setting were on. A front server may keep such a
    request here on the cookie's name alone, so a value that is no live session must open nothing, whatever else is set.
  - On: a request is served only when its method and path are on ALLOWED below, or the identity lookup the owner check uses (owner.Owner.email_of: the
    app's cookie, the forwarded header when SALA_OWNER_IDENTITY_HEADER names it, the gate's cookie asked of the sign-in proxy, which keeps its answer
    in memory for 60 s) finds an address, or the request holds an emergency session (owner.Owner.signed_in). Whether SALA_OWNER_EMAILS is set does not
    matter: the guard asks only whether there is an identity.
  - Otherwise the answer is the board server's: a browser navigation (GET, Accept holds text/html, no websocket upgrade) is redirected (302) to the
    board's `/ui/login?next=<this path and query, URL-encoded>`, a local path only; any other request gets 401, `text/plain`, the body BODY and
    `Cache-Control: no-store`, with no Location. A websocket is closed before it is accepted (code 1008). With no board address set
    (SALA_BOARD_URL) there is nowhere to send a browser, so it gets the 401 too. The login is on this host's own origin when the board's address
    names the Host the request came in on (a relative Location), else on the board's origin.

With SALA_SIGNIN_CHECK_DECIDES on (signin_gate.py) the guard stands whether SALA_REQUIRE_SIGNIN is set or not, and an identity is not enough: the board
server's answer for it must be yes. A no gets 403 "owner only", no answer 503 "unavailable" (a websocket is closed, 1008); a request with no identity is
answered as above. GET /app-signin/signout is then allowed too, so a refused account can still sign the app out. A browser's Sign out and Switch account
(that path with `?to=`, account.py) is allowed whether the gate stands or not, with no identity too: it must always reach the proxy's sign-out.

The allowed requests are the ones the sign-in proxy's own site file leaves open (GET and HEAD of the manifest, five icons and one script; POST of the
three app sign-in doors), the app link's two GETs (/app-signin/done and /.well-known/assetlinks.json, fixed public answers), the emergency link's page and its POST (routes_emergency.py), plus the questions the sign-in screen asks: GET /api/account, GET /app-signin/verify (it answers 401 itself) and the
service worker file. Two more are open only on the app-only door (door.py: the proxy sets `X-Sala-Door: app` there and deletes it on every other door):
GET /app-update/latest and GET /app-update/apk. Paths are compared exactly, as the path the app sees (a strip-prefix proxy has removed its prefix).
"""

from __future__ import annotations

from urllib.parse import quote

from starlette.datastructures import Headers, QueryParams
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from . import emergency, refusal_log
from .account import BROWSER_ROWS
from .config import board_url, path_prefix, sala_setting
from .door import is_app_door, is_key_door
from .owner import proxy_key_matches
from .peer_guard import is_peer
from .prefix_header import chat_root_prefix
from .routes_pages import root_address

SETTING = "SALA_REQUIRE_SIGNIN"
SIGNOUT = "/app-signin/signout"
ON_VALUES = ("1", "true", "on", "yes")
WS_POLICY_CLOSE = 1008
BODY = "signed out: open the board in the browser to sign in again"
LOGIN_PATH = "/ui/login"

_READ = ("GET", "HEAD")
ALLOWED: dict[str, tuple[str, ...]] = {
    "/manifest.webmanifest": _READ,
    "/sw.js": _READ,
    "/static/icons/icon-192.png": _READ,
    "/static/icons/icon-512.png": _READ,
    "/static/icons/icon-512-maskable.png": _READ,
    "/static/icons/apple-touch-icon.png": _READ,
    "/static/icons/stackshot-apple-touch-icon.png": _READ,
    "/static/vendor/cm6-composer.min.js": _READ,
    "/api/account": ("GET",),
    "/app-signin/verify": ("GET",),
    "/app-signin/pickup": ("POST",),
    "/app-signin/nonce": ("POST",),
    "/app-signin/google": ("POST",),
    "/app-signin/link": ("GET", "POST"),
    "/app-signin/done": ("GET",),
    "/.well-known/assetlinks.json": ("GET",),
    "/oauth2/callback": ("GET", "POST"),
}


# open only on the app-only door (door.py), or the key door (key_door_guard.py) with the proxy key: the public Android package and its version file. Keyed by path like ALLOWED, but a request passes only
# with the proxy's door header (and key); the same path on any other door is not allowed here.
APP_DOOR_ALLOWED: dict[str, tuple[str, ...]] = {
    "/app-update/latest": ("GET",),
    "/app-update/apk": ("GET",),
}


def required() -> bool:
    return sala_setting(SETTING).strip().lower() in ON_VALUES


def stands(headers: Headers) -> bool:
    """Whether this request needs an identity or an emergency session while the board server does not decide."""
    return required() or emergency.named(headers.getlist("cookie"))


def is_allowed(method: str, path: str) -> bool:
    return method in ALLOWED.get(path, ())


def is_allowed_at_door(method: str, path: str, headers) -> bool:
    return method in APP_DOOR_ALLOWED.get(path, ()) and (is_app_door(headers) or (is_key_door(headers) and proxy_key_matches(headers)))


def is_navigation(scope: Scope, headers: Headers) -> bool:
    return scope["method"] == "GET" and "text/html" in headers.get("accept", "").lower() and headers.get("upgrade") is None


def local_next(scope: Scope) -> str:
    """The request's path and query as a local path: one leading "/", never "//" or "/\\" (a browser reads both as a host), no scheme.
    With the pages at the root of the address, a page is named by its address there."""
    query = scope.get("query_string", b"").decode("latin-1")
    path = None
    if chat_root_prefix(HTTPConnection(scope)) and "arg" not in QueryParams(query):   # ?arg= is the terminal's link of before, under the prefix
        path = root_address(scope["path"][1:])
    path = (path or path_prefix() + scope["path"]).lstrip("/\\")
    return "/" + path + ("?" + query if query else "")


def login_redirect(scope: Scope, headers: Headers) -> str | None:
    """Where the board's login is, with `next` set; None when no board address is set."""
    board = board_url()
    if not board:
        return None
    netloc = board.split("/")[2]
    base = "" if headers.get("host", "").lower() == netloc.lower() else board.split("/")[0] + "//" + netloc
    return f"{base}{LOGIN_PATH}?next={quote(local_next(scope), safe='')}"


class SigninGuard:
    """ASGI middleware. `email_of(conn)` is the owner check's identity lookup (blocking: it may ask the proxy), run in a thread. `owners` is owner.Owner,
    for the board server's answer (signin_gate.py)."""

    def __init__(self, app: ASGIApp, email_of, owners=None):
        self.app = app
        self.email_of = email_of
        self.owners = owners

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        gated = kind in ("http", "websocket") and self.owners is not None and self.owners.gated()
        if kind not in ("http", "websocket") or is_peer(scope) or not (gated or stands(Headers(scope=scope))):
            await self.app(scope, receive, send)
            return
        if kind == "http" and (is_allowed(scope["method"], scope["path"]) or is_allowed_at_door(scope["method"], scope["path"], Headers(scope=scope))
                               or (scope["method"] == "GET" and scope["path"] == SIGNOUT
                                   and (gated or QueryParams(scope.get("query_string", b"")).get("to") in BROWSER_ROWS))):
            await self.app(scope, receive, send)
            return
        refusal = None
        if gated:
            decision, _ = await run_in_threadpool(self.owners.verdict, HTTPConnection(scope))
            if decision is not None and decision.allowed is True:
                await self.app(scope, receive, send)
                return
            self.owners.gate.refused(decision, refusal_log.route_of(scope["path"]))
            if decision is not None:          # the board server's no, or no answer; no identity at all is answered as the sign-in guard answers it
                refusal = self.owners.gate.refusal(decision)
        elif await run_in_threadpool(self.email_of, HTTPConnection(scope)):
            await self.app(scope, receive, send)
            return
        else:
            refusal_log.refused(refusal_log.NO_IDENTITY, refusal_log.route_of(scope["path"]))
        if kind == "websocket":
            await receive()   # the connect event; closing instead of accepting refuses the handshake
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        if refusal is not None:
            await refusal(scope, receive, send)
            return
        headers = Headers(scope=scope)
        to = login_redirect(scope, headers) if is_navigation(scope, headers) else None
        response: Response = RedirectResponse(to, status_code=302, headers={"Cache-Control": "no-store"}) if to else PlainTextResponse(BODY, status_code=401, headers={"Cache-Control": "no-store"})
        await response(scope, receive, send)
