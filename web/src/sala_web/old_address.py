"""The old direct address sends a page request to the new one (web/docs/spec/hosts.md).

With SALA_REDIRECT_OLD_ADDRESS_TO set to a base URL (config.redirect_old_address_to; read on each request, so no restart), a GET or HEAD page request is
answered 302 to `<base>/sessions<path><?query>`. Off by default: with the setting empty the middleware passes every request on untouched.

Only an HTML page navigation is redirected: a GET or HEAD whose path is one of the app's page routes (PAGE_PATHS, PAGE_PREFIXES; routes_pages.py).
Everything else stays, so the new address's own proxy, the app and the tailnet keep working:
  - a websocket (any websocket scope, and any request with an Upgrade header) and any other method than GET and HEAD;
  - every path that is not a page route: /api/, /static/, /app-update/, /app-signin/, /tty, /ws, /sw.js, /manifest.webmanifest and any asset;
  - the app-only door (door.py);
  - the tailnet key door: the server's own listener on port 8445 (scope["server"]; never the client's Host header);
  - a request whose trusted-proxy key header holds the key read from SALA_TRUSTED_PROXY_KEY_FILE (owner.py): it came through the new address's proxy;
  - a request holding an emergency session (emergency.py): the new address may be the very server that does not answer.
"""

from __future__ import annotations

import hmac

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import HTTPConnection
from starlette.responses import RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import emergency, owner
from .config import redirect_old_address_to
from .door import is_app_door

KEY_DOOR_PORT = 8445
PAGE_PATHS = frozenset(("/", "/agents", "/overview", "/schedules", "/machines", "/usage", "/new", "/side", "/search", "/harness", "/board", "/jobs", "/list", "/chat", "/terminal", "/shell"))
PAGE_PREFIXES = ("/lane/", "/s/", "/jobs/")


def is_page(path: str) -> bool:
    return path in PAGE_PATHS or path.startswith(PAGE_PREFIXES)


def on_key_door(scope: Scope) -> bool:
    server = scope.get("server")
    return bool(server) and server[1] == KEY_DOOR_PORT


def _has_proxy_key(headers: Headers) -> bool:
    """True only when the key header's value equals the key in the key file (never logged, never printed); false when no key is set or the file is empty."""
    secret = owner._proxy_key()
    sent = headers.get(owner._key_header_name())
    if not secret or sent is None:
        return False
    return hmac.compare_digest(sent.strip().encode("latin-1", "replace"), secret)


def target(scope: Scope, base: str) -> str | None:
    """Where this request goes, or None when it stays."""
    if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
        return None
    path = scope["path"]
    if not is_page(path):
        return None
    headers = Headers(scope=scope)
    if headers.get("upgrade") is not None:
        return None
    if is_app_door(headers) or on_key_door(scope) or _has_proxy_key(headers):
        return None
    query = scope.get("query_string", b"").decode("latin-1")
    return f"{base}/sessions{path}" + (f"?{query}" if query else "")


class OldAddress:
    """`emergency_session(conn)` (blocking, run in a thread) is owner.Owner.emergency_session."""

    def __init__(self, app: ASGIApp, emergency_session=None):
        self.app = app
        self.emergency_session = emergency_session

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        base = redirect_old_address_to() if scope["type"] == "http" else ""
        where = target(scope, base) if base else None
        if where is not None and self.emergency_session is not None and emergency.cookie_value(Headers(scope=scope).get("cookie")) \
                and await run_in_threadpool(self.emergency_session, HTTPConnection(scope)):
            where = None
        if where is None:
            await self.app(scope, receive, send)
            return
        await RedirectResponse(where, status_code=302, headers={"Cache-Control": "no-store"})(scope, receive, send)
