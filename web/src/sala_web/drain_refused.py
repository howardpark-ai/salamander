"""A refusal never leaves the request body unread.

A route that answers 4xx or 5xx before it has read the body (a foreign origin, a wrong content type, a size cap) leaves the body on its way. uvicorn
finishes the response and closes the connection (Connection: close, or a keep-alive that ends); the kernel answers body bytes that arrive at, or sit
unread in, a closed socket with a TCP reset, and a client that has not yet read the status gets ConnectionResetError instead of it. A browser can lose
the status the same way. After the response completes, uvicorn's `receive` only returns http.disconnect, so the body has to be read before that.

This ASGI middleware holds the response start of a status of 400 or more until the rest of the request body has been read and dropped, then forwards it.
It reads up to MAX_BYTES and for up to SECONDS; a body that is bigger, or a client that stalls, ends the wait and the response goes as it would have.
A response below 400, a request that carries no body, and a body the app has already read in full are not touched and wait for nothing. Only http
scopes are wrapped: websocket and lifespan pass straight through.
"""

from __future__ import annotations

import asyncio

from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BYTES = 1 << 20
SECONDS = 5.0


def _may_have_body(scope: Scope) -> bool:
    """False for a request whose head says no body follows (no Transfer-Encoding, no Content-Length or a zero one); decided without any await."""
    for name, value in scope.get("headers") or ():
        if name == b"transfer-encoding":
            return True
        if name == b"content-length" and value.strip() not in (b"", b"0"):
            return True
    return False


class DrainRefused:
    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BYTES, seconds: float = SECONDS):
        self.app = app
        self.max_bytes = max_bytes
        self.seconds = seconds

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not _may_have_body(scope):
            await self.app(scope, receive, send)
            return
        done = False      # the body is all in, or the client is gone: nothing is left to read

        async def tracked_receive() -> Message:
            nonlocal done
            message = await receive()
            if message["type"] == "http.disconnect" or (message["type"] == "http.request" and not message.get("more_body", False)):
                done = True
            return message

        async def drain() -> None:
            seen = 0
            while not done and seen <= self.max_bytes:
                message = await tracked_receive()
                seen += len(message.get("body") or b"")

        async def tracked_send(message: Message) -> None:
            if message["type"] == "http.response.start" and message["status"] >= 400 and not done:
                try:
                    await asyncio.wait_for(drain(), self.seconds)
                except asyncio.TimeoutError:
                    pass
            await send(message)

        await self.app(scope, tracked_receive, tracked_send)
