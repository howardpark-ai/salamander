"""The path prefix per request, from a trusted proxy (web/readme/250-hosts.md).

SALA_WEB_PATH_PREFIX (config.path_prefix) is one value for the whole process. A front server that serves the app under a prefix on one door only
(and the root on the others) sends the prefix with each request in `X-Forwarded-Prefix` instead. The header counts only on a request that passes the
trusted-proxy key check (owner._proxy_state: SALA_TRUSTED_PROXY_KEY_FILE set and the key header matching); without that, or with a value that is not a
usable prefix (config.header_prefix), it is ignored and the setting stays in force. It is never an error.

This ASGI middleware sets the value around the whole call of the app, so every path_prefix() call of the request sees it, in threads and tasks the
request starts, and a streaming response (server-sent events, a websocket) keeps it for its whole life. The value is restored when the call ends, so
the next request, a concurrent one included, never sees it.
"""

from __future__ import annotations

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from . import owner
from .config import header_prefix, request_prefix

HEADER = "x-forwarded-prefix"
CHAT_ROOT_HEADER = "x-forwarded-chat-root"   # "1": the proxy also serves /chat and /s/<ref> at its own root (routes_pages.py)


def trusted_prefix(conn: HTTPConnection) -> str | None:
    raw = conn.headers.get(HEADER)
    if raw is None:
        return None
    value = header_prefix(raw)
    if value is None or owner._proxy_state(conn) != "ok":
        return None
    return value


def chat_root_prefix(conn: HTTPConnection) -> str | None:
    """The prefix when the request is trusted, carries a usable prefix and X-Forwarded-Chat-Root is exactly "1": the two-root mode. Else None (the old behavior)."""
    if conn.headers.get(CHAT_ROOT_HEADER) != "1":
        return None
    return trusted_prefix(conn)


class PrefixHeader:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        with request_prefix(trusted_prefix(HTTPConnection(scope))):
            await self.app(scope, receive, send)
