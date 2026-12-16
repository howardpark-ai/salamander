"""The image and file upload route (POST /api/upload), moved out of app.py's create_app.

`routes(settings)` takes the settings (create_app's); the upload handler and the three helpers only it uses (`_human_bytes`,
`_free_bytes`, `upload_file`) moved with it. `upload_path`, which the send routes use too, stays in create_app. The route order in create_app is
unchanged: app.py splats this list where the Route line was.
"""

from __future__ import annotations

import os
import secrets
import shutil

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from .appconst import IMAGE_TYPES, UPLOAD_CHUNK, UPLOAD_DISK_CHECK_EVERY, UPLOAD_PARTIAL, VIDEO_TYPES
from .apphelpers import _cross_origin, _err, logged, safe_upload_name, valid_file_ref


def routes(settings, owned) -> list[Route]:
    def _human_bytes(n: int) -> str:
        """A byte count in plain words for a refusal: 20 MB, 512 KB, 900 bytes."""
        if n >= 1048576:
            return f"{n / 1048576:g} MB"
        return f"{n / 1024:g} KB" if n >= 1024 else f"{n} bytes"

    async def upload(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        ext = IMAGE_TYPES.get(ctype)
        if not ext:
            if "name" not in request.query_params:  # the page names every file it sends; a bare POST of a type is not one
                return _err(415, f"unsupported image type {ctype or '(none)'} (a file is sent with ?name=<its name>)")
            return await upload_file(request, request.query_params.get("name") or "")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > settings.max_upload_bytes:
                return _err(413, f"that image is over the limit of {_human_bytes(settings.max_upload_bytes)} for one image")
        if not body:
            return _err(400, "that image came through empty")
        settings.uploads_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        name = f"{secrets.token_hex(16)}.{ext}"
        dest = settings.uploads_dir / name
        await run_in_threadpool(dest.write_bytes, bytes(body))
        return JSONResponse({"ok": True, "name": name, "path": str(dest)})

    def _free_bytes() -> int:
        return shutil.disk_usage(settings.uploads_dir).free

    async def upload_file(request: Request, raw_name: str) -> Response:
        """Any file, streamed to uploads/<random folder>/<safe name> in pieces, never held whole in memory. Refused as soon
        as the running size passes the limit or the disk would be left under the free-space floor; the folder of a
        refused or broken upload is removed. The file is written under a temporary name and renamed when complete, so a
        reference that exists is a whole file."""
        limit, floor = settings.max_file_upload_bytes, settings.min_free_bytes
        mb = f"{limit / 1048576:g} MB"
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            return _err(413, f"file too large (limit {mb})")
        root = settings.uploads_dir
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if _free_bytes() - declared < floor:
            return _err(507, f"not enough disk space on the server for this file (it must leave {floor / 1073741824:g} GB free)")
        safe = safe_upload_name(raw_name)
        folder = root / secrets.token_hex(16)
        dest = folder / safe
        # a name made of safe characters cannot leave its folder; resolved and checked all the same
        if dest.resolve().parent != folder.resolve() or not folder.resolve().is_relative_to(root.resolve()):
            return _err(400, "bad file name")
        folder.mkdir(mode=0o700)
        part = folder / UPLOAD_PARTIAL
        size = checked = 0
        ok = False
        try:
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                buf = bytearray()
                async for chunk in request.stream():
                    buf += chunk
                    size += len(chunk)
                    if size > limit:
                        return _err(413, f"file too large (limit {mb})")
                    if len(buf) >= UPLOAD_CHUNK:
                        await run_in_threadpool(f.write, bytes(buf))
                        buf.clear()
                        if size - checked >= UPLOAD_DISK_CHECK_EVERY:
                            checked = size
                            if _free_bytes() < floor:
                                return _err(507, f"the server's disk is nearly full; stopped at {size // 1048576} MB")
                if buf:
                    await run_in_threadpool(f.write, bytes(buf))
            if not size:
                return _err(400, "empty file")
            os.replace(part, dest)
            ok = True
        finally:
            if not ok:  # refused, empty, a dropped connection or a write error: no partial file stays
                await run_in_threadpool(shutil.rmtree, folder, True)
        return JSONResponse({"ok": True, "name": f"{folder.name}/{safe}", "path": str(dest), "file": True,
                             "fileName": safe, "size": size})

    async def serve_upload(request: Request) -> Response:
        """GET /api/upload/<hex folder>/<name>: a stored file read back, so the chat can play a video and offer any file for download. The
        reference is checked as the upload route made it (valid_file_ref) and the resolved path must lie inside the uploads folder. A video
        (by its extension) is answered inline with its video type and byte ranges (FileResponse: 206, Accept-Ranges, 416), which is what a
        player seeks with; any other file is answered as a download of unknown type, never as a page, and with a policy that lets nothing run."""
        ref = f"{request.path_params['folder']}/{request.path_params['name']}"
        if not valid_file_ref(ref):
            return _err(400, "bad file reference")
        root = settings.uploads_dir.resolve()
        path = (root / ref).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return _err(404, "no such file")
        mt = VIDEO_TYPES.get(path.suffix.lower())
        headers = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox",
                   "Cache-Control": "private, max-age=300"}
        if mt:
            return FileResponse(path, media_type=mt, headers=headers, content_disposition_type="inline")
        return FileResponse(path, media_type="application/octet-stream", headers=headers, filename=path.name,
                            content_disposition_type="attachment")

    return [
        Route("/api/upload", logged("upload", upload), methods=["POST"]),
        Route("/api/upload/{folder}/{name}", owned(serve_upload), methods=["GET"]),
    ]
