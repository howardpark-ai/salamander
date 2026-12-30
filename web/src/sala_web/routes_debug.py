"""The temporary debug logs' two routes (GET and POST /api/debug/{kind}), moved out of app.py's create_app.

`routes(st, owned)` takes the shared state as `st` (the logs are `st.debug_logs`, the write lock `st.debug_lock`) and `owned`, create_app's
owner-only wrapper (other groups use it too, so it stays there). The route order in create_app is unchanged: app.py splats this list where
the two Route lines were.
"""

from __future__ import annotations

import json

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from . import debuglog as DL
from . import timingdebug as TD
from .apphelpers import _cross_origin, _err


def routes(st, owned) -> list[Route]:
    async def post_debug(request: Request) -> Response:
        log = st.debug_logs.get(request.path_params["kind"])
        if not log:
            return _err(404, "no such debug log")
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "a debug log takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > DL.MAX_BODY:
                return _err(413, "debug body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        events = DL.events_of(body)
        if isinstance(events, str):
            return _err(400, events)
        if request.path_params["kind"] == "timing":
            events = TD.with_server(events)
        async with st.debug_lock:
            try:
                await run_in_threadpool(log.append, events)
            except OSError as e:
                return _err(500, f"could not write the debug log: {e.strerror or e}")
        return Response(status_code=204)

    async def get_debug(request: Request) -> Response:
        kind = request.path_params["kind"]
        log = st.debug_logs.get(kind)
        if not log:
            return _err(404, "no such debug log")
        try:
            n = max(1, min(int(request.query_params.get("n", DL.TAIL_LINES)), DL.TAIL_MAX))
        except ValueError:
            return _err(400, "n must be a number")
        text = await run_in_threadpool(log.tail, n)
        if kind == "timing" and request.query_params.get("raw") != "1":
            text = TD.summary(text)
        return Response(text, media_type="text/plain", headers={"Cache-Control": "no-store"})

    return [
        # the debug logs (temporary): the timing log by kind
        Route("/api/debug/{kind}", owned(get_debug), methods=["GET"]),
        Route("/api/debug/{kind}", owned(post_debug), methods=["POST"]),
    ]
