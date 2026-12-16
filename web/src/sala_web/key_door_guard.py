"""The key door (docs/web-proxy.md, *The key door*): a request that came in by the relay's address is served only with the proxy key.

A reverse proxy may serve an address that only a relay on another box should use. On that address the proxy sets `X-Sala-Door: key` (header_up,
which overrides any value the client sent) and deletes any `X-Sala-Door` a client sent on every other address. So the header means "key door" only
because the proxy does that: a client-sent `key` on any other address never arrives, and with no such proxy nothing sends it.

On the key door a request is served only when the key header matches the key file (owner.proxy_key_matches: SALA_TRUSTED_PROXY_KEY_FILE, constant-time
compare, re-read on an mtime change). An unset setting, an empty or unreadable file and a missing or wrong header all refuse. The answer is a bare HTTP
401 with an empty body (no sign-in page, no JSON), and a websocket is closed before it is accepted. Every other door (the app door, the sign-in
doors, loopback) is passed on untouched. The guard is the outermost middleware, so it runs before every route, websockets included.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from .door import is_key_door
from .owner import proxy_key_matches

WS_POLICY_CLOSE = 1008


class KeyDoorGuard:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if not is_key_door(headers) or proxy_key_matches(headers):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await receive()   # the connect message
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})
