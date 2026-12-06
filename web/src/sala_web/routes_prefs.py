"""The saved page settings' two routes (GET and PUT /api/prefs), moved out of app.py's create_app.

`routes(st, owners)` takes the shared state as `st` (the file is `st.prefs_path`, the write lock `st.prefs_lock`) and create_app's `owners`
(owner.py: the owner check; the account-name routes use it and the prefs file too, so both stay where they are). The route order in
create_app is unchanged: app.py splats this list where the two Route lines were.
"""

from __future__ import annotations

import json

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import owner as OW
from .apphelpers import _cross_origin, _err, _read_prefs, _validate_prefs, _write_prefs
from .appconst import PREFS_MAX_BYTES


def routes(st, owners) -> list[Route]:
    async def get_prefs(request: Request) -> Response:
        prefs = {k: v for k, v in (await run_in_threadpool(_read_prefs, st.prefs_path)).items() if k != "displayNames"}   # the names are in /api/account, each for its own address
        if not await run_in_threadpool(owners.is_owner, request):
            prefs = {**prefs, "v3Advanced": False}   # Advanced is the owner's (owner.py): another account never reads it as on, whatever the file holds
        return JSONResponse(prefs, headers={"Cache-Control": "no-store"})

    async def put_prefs(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "prefs take application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > PREFS_MAX_BYTES:
                return _err(413, "prefs too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        patch = _validate_prefs(body)
        if isinstance(patch, str):
            return _err(400, patch)
        # the owner check is a thread hop: only a patch that sets Advanced waits on it before the write, so the saves of a quick run of moves (the
        # card order) keep the order they came in; the answer's own check comes after the write
        if "v3Advanced" in patch and not await run_in_threadpool(owners.is_owner, request):
            return OW.refusal()   # the saved Advanced setting is the owner's to change (owner.py)
        async with st.prefs_lock:
            prefs = await run_in_threadpool(_read_prefs, st.prefs_path)
            prefs.update(patch)
            if len(json.dumps(prefs, ensure_ascii=False).encode()) > PREFS_MAX_BYTES:
                return _err(413, "prefs too large")
            try:
                await run_in_threadpool(_write_prefs, st.prefs_path, prefs)
            except OSError as e:
                return _err(500, f"could not save prefs: {e.strerror or e}")
        is_owner = await run_in_threadpool(owners.is_owner, request)
        return JSONResponse({"ok": True, **{k: v for k, v in prefs.items() if k != "displayNames"}, **({} if is_owner else {"v3Advanced": False})})

    return [
        Route("/api/prefs", get_prefs, methods=["GET"]),
        Route("/api/prefs", put_prefs, methods=["PUT"]),
    ]
