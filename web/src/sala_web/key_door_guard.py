"""The key door (docs/web-proxy.md, *The key door*): a request that came in by the relay's address is served only with the proxy key.

A reverse proxy may serve an address that only a relay on another box should use. On that address the proxy sets `X-Sala-Door: key` (header_up,
which overrides any value the client sent) and deletes any `X-Sala-Door` a client sent on every other address. So the header means "key door" only
because the proxy does that: a client-sent `key` on any other address never arrives, and with no such proxy nothing sends it.

On the key door a request is served only when the key header matches the key file (owner.proxy_key_matches: SALA_TRUSTED_PROXY_KEY_FILE, constant-time
compare, re-read on an mtime change). An unset setting, an empty or unreadable file and a missing or wrong header all refuse. The answer is a bare HTTP
401 with an empty body (no sign-in page, no JSON), and a websocket is closed before it is accepted. Every other door (the app door, the sign-in
doors, loopback) is passed on untouched. The guard is the outermost middleware, so it runs before every route, websockets included.

A refusal leaves one WARNING line: method, path (no query string), the reason (`no key header` or `key header does not match`) and the answer (the 401, or
the websocket close code). Never the key, a header value, a cookie, the query string, a client address or a body. At most one line per (method, path,
reason) per 60 seconds; the next line after the window says how many refusals it stands for. The table of keys is capped at 200.
"""

from __future__ import annotations

import logging
import time

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from .door import is_key_door
from .owner import _key_header_name as key_header_name, proxy_key_matches

WS_POLICY_CLOSE = 1008
LOG_WINDOW = 60.0
LOG_KEYS_MAX = 200

log = logging.getLogger("sala_web.key_door_guard")
_seen: dict[tuple[str, str, str], list] = {}   # (method, path, reason) -> [window start (monotonic), refusals since the last line]


def _log_refusal(scope: Scope, headers: Headers, status: int) -> None:
    reason = "key header does not match" if headers.get(key_header_name()) is not None else "no key header"
    method = "WS" if scope["type"] == "websocket" else str(scope.get("method", "?"))
    path = str(scope.get("path", ""))[:200]
    key = (method, path, reason)
    now = time.monotonic()
    entry = _seen.get(key)
    if entry is not None and now - entry[0] < LOG_WINDOW:
        entry[1] += 1
        return
    count = entry[1] + 1 if entry is not None else 1
    if entry is None and len(_seen) >= LOG_KEYS_MAX:
        for k in [k for k, v in _seen.items() if now - v[0] >= LOG_WINDOW] or [next(iter(_seen))]:
            del _seen[k]
    _seen[key] = [now, 0]
    if count > 1:
        log.warning("key door refused %s %s: %s, answered %d (%d refusals since the last line)", method, path, reason, status, count)
    else:
        log.warning("key door refused %s %s: %s, answered %d", method, path, reason, status)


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
            _log_refusal(scope, headers, WS_POLICY_CLOSE)
            await receive()   # the connect message
            await send({"type": "websocket.close", "code": WS_POLICY_CLOSE})
            return
        _log_refusal(scope, headers, 401)
        await send({"type": "http.response.start", "status": 401, "headers": [(b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})
