"""Who each route answers, decided here and nowhere else (web/docs/spec/owner.md).

With `SALA_OWNER_EMAILS` set, or where the board server decides (signin_gate.py), sala-web answers only the owner (owner.py), except the routes declared OPEN or APP_DOOR below. A route that is not
declared is the owner's, and tests/test_access.py fails until it is declared. With no list and no board server deciding, every request is the owner's, so this gate passes all.

ADMIN routes, the Machines and Usage analysis pages, the lane pages, the lane cards and API spend, and their data, ask owner.Owner.is_admin: the owner's rule and, where a board server is named, its
answer "admin" for the identity, so an ordinary member and a person whose role is not known are refused. It is asked with no owner list too. The Runners
page is the board's own: the board refuses it and its data to anyone but its admin, and this server has no route of it.

A request with the peer key (peer_guard.py) was already held to its own short list and passes here.

The sign-in guard (signin_guard.py) is a separate, earlier question, "is there an identity at all"; this one is "is it the owner's".
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import HTTPConnection
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send

from . import owner as OW
from . import refusal_log
from .door import is_app_door, is_key_door
from .peer_guard import is_peer

OPEN = "open"            # anyone the proxy and the sign-in guard let through: the pages and doors a sign-in itself needs, and the app's public files
APP_DOOR = "app-door"    # open on the app-only door and on the key door with the proxy's key (door.py), else the owner's: the app's update
OWNER = "owner"
ADMIN = "admin"          # owner.Owner.is_admin: the owner's rule and, where a board server is named, the admin role

WS_POLICY_CLOSE = 1008

# by the route's path as app.routes writes it
LEVELS: dict[str, str] = {
    **dict.fromkeys((
        "/manifest.webmanifest", "/sw.js", "/static",
        "/api/account",   # the signed-out screen asks it; it says only who the caller is
        "/app-signin/start", "/app-signin/pickup", "/app-signin/nonce", "/app-signin/google", "/app-signin/verify",
        "/app-signin/signout", "/app-signin/link", "/oauth2/callback",
        "/app-signin/done", "/.well-known/assetlinks.json",
    ), OPEN),
    **dict.fromkeys(("/app-update/latest", "/app-update/apk"), APP_DOOR),
    **dict.fromkeys(("/machines", "/usage", "/api/machines", "/api/usage", "/api/usage/digest", "/api/usage/replies",
                    "/api/peers", "/api/peers/{key}/transcript", "/api/peers/{key}/send",
                    "/api/moved-unsent",
                    "/lane/{id}", "/api/quota", "/api/credit", "/api/spend", "/api/bedrock-key", "/api/lanes/{lane}",
                    "/api/vmtty/{host}/{pid:int}/{sid}/", "/api/vmtty/{host}/{pid:int}/{sid}/token",
                    "/api/vmtty/{host}/{pid:int}/{sid}/ws"), ADMIN),
    **dict.fromkeys((
        "/", "/agents", "/overview", "/jobs/{name}", "/jobs/{name}/on/{machine}", "/new", "/side", "/harness", "/board",
        "/jobs", "/search", "/find", "/list", "/schedules", "/s/{name:path}", "/old", "/old/{rest:path}", "/v3", "/v3/{rest:path}", "/terminal", "/shell",
        "/chat", "/sessions", "/mockup", "/mockup/{n:path}", "/op", "/op/{id:path}",
        "/api/tty-auth",
        "/api/chat", "/api/chat/open", "/api/chat/ready", "/api/chat/rendered", "/api/chat/replies", "/api/chat/session", "/api/chat/thread",
        "/api/config", "/api/page-version", "/api/avatar/{name}", "/api/account/name",
        "/api/sessions", "/api/resolve/{ref:path}", "/api/overview", "/api/lane-names", "/api/schedules", "/api/schedules/{job}/runs", "/api/harness",
        "/api/jobs", "/api/jobs/{job}/runs", "/api/jobs/{job}/switch", "/api/jobs/{job}/run",
        "/api/search",
        "/api/board-items", "/api/v3/item/{key}/answer", "/api/v3/item/{key:path}", "/api/v3/canvas/{n}", "/api/colors/combos",
        "/api/colors/combos/delete",
        "/api/s/{pid:int}/transcript", "/api/sleeping/{name}/transcript", "/api/s/{pid:int}/stream", "/api/stream",
        "/api/s/{pid:int}/send", "/api/s/{pid:int}/stop", "/api/s/{pid:int}/send-now", "/api/s/{pid:int}/dialog",
        "/api/s/{pid:int}/logincard", "/api/s/{pid:int}/logincard/open", "/api/s/{pid:int}/logincard/code", "/api/s/{pid:int}/logincard/rearm",
        "/api/s/{pid:int}/usagecard", "/api/s/{pid:int}/tty",
        "/api/outbox/{name}", "/api/outbox/{name}/{mid}/cancel", "/api/outbox/{name}/{mid}/edit",
        "/api/image/{sid}/{uuid}/{i:int}/{j}", "/api/file-image/{sid}/{uuid}/{i:int}/{k:int}", "/api/md-image/{sid}/{uuid}/{i:int}/{n:int}",
        "/api/upload", "/api/upload/chunked", "/api/upload/chunked/{folder}", "/api/upload/{folder}/{name}", "/api/upload-image/{name}",
        "/api/profile", "/api/profile/picture", "/api/profile/picture/back", "/api/profile/name",
        "/api/call-record", "/api/app-error",
        "/api/shell/open", "/api/shell/keys", "/api/shell/keylog",
        "/api/prefs",
        "/api/push", "/api/push/gone", "/api/push/key", "/api/push/subscribe", "/api/push/unsubscribe", "/api/push/presence",
        "/api/read",
        "/api/spawn", "/api/spawn/options", "/api/spawn/suggest", "/api/spawn/status", "/api/spawn/item", "/api/spawn/projects",
        "/api/spawn/project", "/api/spawn/project/job", "/api/spawn/project-list", "/api/spawn/project-agent", "/api/wake",
        "/api/debug/{kind}",
    ), OWNER),
}


def may_see(owners: OW.Owner, conn) -> bool:
    """True for the owner, and for everyone while no owner list is set and the board server does not decide (signin_gate.py). Blocking (may ask the
    proxy): call it in a thread."""
    return (not owners.gated() and OW.owners() is None) or owners.is_owner(conn)


def level_of(routes, scope: Scope) -> str:
    """The declared level of the route this request reaches: the router's own choice (the first full match, else the first that knows the path but not
    the method). No route, or one not declared, is the owner's."""
    partial = None
    for route in routes:
        match, _ = route.matches(scope)
        if match is Match.FULL:
            return LEVELS.get(route.path, OWNER)
        if match is Match.PARTIAL and partial is None:
            partial = route
    return LEVELS.get(partial.path, OWNER) if partial is not None else OWNER


def app_door(headers) -> bool:
    """The request came in by a door the app's update answers with no identity."""
    return is_app_door(headers) or (is_key_door(headers) and OW.proxy_key_matches(headers))


class AccessGate:
    """ASGI middleware, the innermost: a request for a route that is not open to it gets 403 "owner only" (a websocket is refused before it is
    accepted) and no handler runs."""

    def __init__(self, app: ASGIApp, routes: list, owners: OW.Owner):
        self.app = app
        self.routes = routes
        self.owners = owners

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in ("http", "websocket") or is_peer(scope) or (not self.owners.gated() and OW.owners() is None):
            await self.app(scope, receive, send)
            return
        level = level_of(self.routes, scope)
        if level == ADMIN:
            passes = await run_in_threadpool(self.owners.is_admin, HTTPConnection(scope))
        else:
            passes = level == OPEN or (level == APP_DOOR and app_door(Headers(scope=scope))) or await run_in_threadpool(may_see, self.owners, HTTPConnection(scope))
        if passes:
            await self.app(scope, receive, send)
            return
        reason = refusal_log.NOT_ADMIN if level == ADMIN else refusal_log.NOT_OWNER
        refusal_log.refused(reason, refusal_log.route_of(scope["path"]))
        if kind == "websocket":
            await receive()   # the connect event; closing instead of accepting refuses the handshake
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        await OW.refusal()(scope, receive, send)
