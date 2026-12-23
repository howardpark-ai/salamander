"""The owner's profile sheet (static/v3-profile.js): the chat session's picture and name (profile.py stores them). Every route is the
owner's and about the one session SALA_CHAT_SESSION names; every write answers with the profile as it now is."""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import profile as PF
from .apphelpers import _cross_origin, _err, logged
from .config import chat_session

TYPES = ("image/jpeg", "image/png", "image/webp")
MAX_BYTES = 4 * 1024 * 1024   # the page sends a 512 px JPEG, far under this


def routes(settings, owned, read_json_post) -> list[Route]:
    registry = settings.sala_state_dir / "sessions.json"

    async def answer() -> Response:
        return JSONResponse(await run_in_threadpool(PF.doc, registry), headers={"Cache-Control": "no-store"})

    def refused(request: Request, write: bool = True) -> Response | None:
        if write and _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if not chat_session():
            return _err(404, "no chat session is set")
        return None

    async def store(change, *args) -> Response | object:
        try:
            return await run_in_threadpool(change, *args)
        except OSError as e:
            return _err(500, f"could not save: {e.strerror or e}")

    async def get_profile(request: Request) -> Response:
        return refused(request, write=False) or await answer()

    async def put_picture(request: Request) -> Response:
        if no := refused(request):
            return no
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if ctype not in TYPES:
            return _err(415, f"unsupported image type {ctype or '(none)'}")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BYTES:
                return _err(413, "that picture is too large")
        try:
            jpeg = await run_in_threadpool(PF.normalize_picture, bytes(body))
        except ValueError:
            return _err(400, "that file is not a picture this server can read")
        failed = await store(PF.set_picture, jpeg, registry)
        return failed if isinstance(failed, Response) else await answer()

    async def delete_picture(request: Request) -> Response:
        if no := refused(request):
            return no
        failed = await store(PF.remove_picture, registry)
        return failed if isinstance(failed, Response) else await answer()

    async def back(request: Request) -> Response:
        if no := refused(request):
            return no
        done = await store(PF.previous_picture, registry)
        if isinstance(done, Response):
            return done
        return await answer() if done else _err(409, "there is no earlier picture")

    async def put_name(request: Request) -> Response:
        if no := refused(request):
            return no
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        try:
            name = PF.clean_name(body.get("name") if isinstance(body, dict) else None)
        except ValueError as e:
            return _err(400, str(e))
        failed = await store(PF.set_name, name, registry)
        return failed if isinstance(failed, Response) else await answer()

    return [
        Route("/api/profile", owned(logged("profile", get_profile)), methods=["GET"]),
        Route("/api/profile/picture", owned(logged("profile", put_picture)), methods=["POST"]),
        Route("/api/profile/picture", owned(logged("profile", delete_picture)), methods=["DELETE"]),
        Route("/api/profile/picture/back", owned(logged("profile", back)), methods=["POST"]),
        Route("/api/profile/name", owned(logged("profile", put_name)), methods=["POST"]),
    ]
