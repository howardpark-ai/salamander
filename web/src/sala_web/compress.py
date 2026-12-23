"""gzip for the static files, the pages and the JSON answers, when the request takes it. Nothing else is compressed or held back.

The two are told apart because they are sent differently. A static file goes out in pieces, so the /static mount is wrapped in
Starlette's GZipMiddleware (`static`), which compresses as the pieces pass. A JSON answer or a page is one body, so `BodyGzip`
compresses it whole, and only that: it decides by the response's Content-Type as soon as the headers come, and passes every other response
on message by message. An SSE stream (text/event-stream) and a download therefore leave as the route sent them, at the same
moment.
"""

from __future__ import annotations

import gzip

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LEVEL = 6             # near level 9's size at a fraction of its time
MINIMUM_BYTES = 500   # a smaller answer fits one packet as it is
JSON_TYPE = "application/json"
PAGE_TYPE = "text/html"


def static(app: ASGIApp) -> ASGIApp:
    """The static files, compressed (fonts and images that are compressed already are left as they are)."""
    return GZipMiddleware(app, minimum_size=MINIMUM_BYTES, compresslevel=LEVEL)


class BodyGzip:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or "gzip" not in Headers(scope=scope).get("accept-encoding", ""):
            await self.app(scope, receive, send)
            return
        start: Message | None = None   # a JSON answer's or a page's headers, until its body says whether it is compressed

        async def packed(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                headers = Headers(raw=message["headers"])
                kind = headers.get("content-type", "").partition(";")[0].strip()
                whole = kind == JSON_TYPE or (kind == PAGE_TYPE and message["status"] == 200)   # not a 206: a part is sent as it is
                if whole and "content-encoding" not in headers:
                    start = message
                    return
            elif start is not None:
                head, start = start, None
                body = message.get("body", b"")
                if not message.get("more_body") and len(body) >= MINIMUM_BYTES:
                    body = await run_in_threadpool(gzip.compress, body, LEVEL)
                    headers = MutableHeaders(raw=head["headers"])
                    headers["content-encoding"] = "gzip"
                    headers["content-length"] = str(len(body))
                    headers.add_vary_header("Accept-Encoding")
                    message = {**message, "body": body}
                await send(head)
            await send(message)

        await self.app(scope, receive, packed)
