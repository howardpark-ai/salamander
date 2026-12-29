"""The image and file upload routes (POST /api/upload, and the chunked flow under /api/upload/chunked), moved out of app.py's create_app.

`routes(settings)` takes the settings (create_app's); the upload handler and the three helpers only it uses (`_human_bytes`,
`_free_bytes`, `upload_file`) moved with it. `upload_path`, which the send routes use too, stays in create_app. The route order in create_app is
unchanged: app.py splats this list where the Route line was.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import secrets
import shutil
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from .appconst import (IMAGE_HEADERS, IMAGE_TYPES, PEER_FILE_MAX, UPLOAD_RE, UPLOAD_CHUNK, UPLOAD_DIR_RE, UPLOAD_DISK_CHECK_EVERY, UPLOAD_META, UPLOAD_PART_MAX, UPLOAD_PARTIAL,
                       VIDEO_TYPES)
from .apphelpers import _cross_origin, _err, image_type_of, logged, safe_upload_name, valid_file_ref
from .peer_guard import is_peer

log = logging.getLogger("sala_web.routes_upload")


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
        # another machine's upload (peer_guard.UPLOAD): an image with no query, or a file as octet-stream with its name alone
        peer = is_peer(request.scope)
        query = [k for k, _ in request.query_params.multi_items()]
        if peer and query != ([] if ext else ["name"]):
            return _err(415, "another machine sends an image with no query, or a file with ?name= alone",
                        code="imageType", type=ctype)
        if peer and not ext and ctype != "application/octet-stream":
            return _err(415, "another machine sends a file as application/octet-stream", code="imageType", type=ctype)
        if not ext:
            if "name" not in request.query_params:  # the page names every file it sends; a bare POST of a type is not one
                return _err(415, f"unsupported image type {ctype or '(none)'} (a file is sent with ?name=<its name>)",
                            code="imageType", type=ctype)
            return await upload_file(request, request.query_params.get("name") or "", peer)
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > settings.max_upload_bytes:
                return _err(413,
                            f"that image is over the limit of {_human_bytes(settings.max_upload_bytes)} for one image",
                            code="imageTooBig", limit=settings.max_upload_bytes)
        if not body:
            return _err(400, "that image came through empty", code="empty")
        if peer and image_type_of(bytes(body[:16])) != ctype:
            return _err(415, f"the bytes are not a {ctype} image", code="imageType", type=ctype)
        settings.uploads_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if peer and _free_bytes() - len(body) < settings.min_free_bytes:
            return _err(507, "not enough disk space on the server for this image", code="diskFloor",
                        limit=settings.min_free_bytes)
        name = f"{secrets.token_hex(16)}.{ext}"
        dest = settings.uploads_dir / name
        await run_in_threadpool(dest.write_bytes, bytes(body))
        if peer:
            log.info("peer upload accepted: by the peer key, %s, %d bytes", ctype, len(body))
            return JSONResponse({"ok": True, "name": name})   # no path of this machine goes back
        return JSONResponse({"ok": True, "name": name, "path": str(dest)})

    def _free_bytes() -> int:
        return shutil.disk_usage(settings.uploads_dir).free

    def _new_folder(raw_name: str, declared: int, limit: int) -> tuple[Path, Path, str] | Response:
        """The rules every stored file starts under, for the single POST and the chunked one: over the limit (413), too little disk
        left (507), a name made safe and kept inside its own random folder (400), the folder made. Returns (folder, dest, safe name)."""
        floor = settings.min_free_bytes
        if declared > limit:
            return _err(413, f"file too large (limit {limit / 1048576:g} MB)", code="fileTooBig", limit=limit)
        root = settings.uploads_dir
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if _free_bytes() - declared < floor:
            return _err(507,
                        f"not enough disk space on the server for this file (it must leave {floor / 1073741824:g} GB free)",
                        code="diskFloor", limit=floor)
        safe = safe_upload_name(raw_name)
        folder = root / secrets.token_hex(16)
        dest = folder / safe
        # a name made of safe characters cannot leave its folder; resolved and checked all the same
        if dest.resolve().parent != folder.resolve() or not folder.resolve().is_relative_to(root.resolve()):
            return _err(400, "bad file name", code="badName")
        folder.mkdir(mode=0o700)
        return folder, dest, safe

    async def upload_file(request: Request, raw_name: str, peer: bool) -> Response:
        """Any file, streamed to uploads/<random folder>/<safe name> in pieces, never held whole in memory. Refused as soon
        as the running size passes the limit or the disk would be left under the free-space floor; the folder of a
        refused or broken upload is removed. The file is written under a temporary name and renamed when complete, so a
        reference that exists is a whole file."""
        limit = min(settings.max_file_upload_bytes, PEER_FILE_MAX) if peer else settings.max_file_upload_bytes
        mb = f"{limit / 1048576:g} MB"
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        made = _new_folder(raw_name, declared, limit)
        if isinstance(made, Response):
            return made
        folder, dest, safe = made
        floor = settings.min_free_bytes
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
                        return _err(413, f"file too large (limit {mb})", code="fileTooBig", limit=limit)
                    if len(buf) >= UPLOAD_CHUNK:
                        await run_in_threadpool(f.write, bytes(buf))
                        buf.clear()
                        if size - checked >= UPLOAD_DISK_CHECK_EVERY:
                            checked = size
                            if _free_bytes() < floor:
                                return _err(507, f"the server's disk is nearly full; stopped at {size // 1048576} MB",
                                            code="diskStopped", size=size)
                if buf:
                    await run_in_threadpool(f.write, bytes(buf))
            if not size:
                return _err(400, "empty file", code="empty")
            if peer and _free_bytes() < floor:   # a body with no declared length passed the check at the start
                return _err(507, "not enough disk space on the server for this file", code="diskFloor", limit=floor)
            os.replace(part, dest)
            ok = True
        finally:
            if not ok:  # refused, empty, a dropped connection or a write error: no partial file stays
                await run_in_threadpool(shutil.rmtree, folder, True)
        if peer:
            log.info("peer upload accepted: by the peer key, a file, %d bytes", size)
            return JSONResponse({"ok": True, "name": f"{folder.name}/{safe}"})   # no path of this machine goes back
        return JSONResponse({"ok": True, "name": f"{folder.name}/{safe}", "path": str(dest), "file": True,
                             "fileName": safe, "size": size})

    # ---- a big file in pieces: the page sends one past a threshold as start -> pieces at their offsets -> finish, each piece a request of
    # its own (a proxy in front may refuse a body over 100 MB). The folder is the one a single POST makes, with the declared size and safe
    # name in UPLOAD_META; the pieces are appended to UPLOAD_PARTIAL, which finish renames to the file, so a reference that exists is a
    # whole file, and prune_uploads (app.py) sweeps a folder whose temporary file has sat for a day. The access rule is the single POST's.

    def _held(part: Path) -> int:
        try:
            return part.stat().st_size
        except OSError:
            return 0

    def _chunked(request: Request):
        """The folder, temporary file and meta of the upload this request names, or a 404 Response."""
        ident = request.path_params["folder"]
        if not UPLOAD_DIR_RE.match(ident):
            return _err(404, "no such upload", code="noUpload")
        root = settings.uploads_dir
        folder = root / ident
        try:
            meta = json.loads((folder / UPLOAD_META).read_text())
            size, safe = int(meta["size"]), str(meta["name"])
        except (OSError, ValueError, KeyError, TypeError):
            return _err(404, "no such upload", code="noUpload")
        if folder.is_symlink() or not (folder / UPLOAD_PARTIAL).is_file() or not folder.resolve().is_relative_to(root.resolve()):
            return _err(404, "no such upload", code="noUpload")
        return folder, size, safe

    def _out_of_step(held: int, size: int, why: str) -> Response:
        return JSONResponse({"ok": False, "code": "outOfStep", "error": why, "held": held, "size": size},
                            status_code=409)

    async def chunk_start(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        try:
            size = int(request.query_params.get("size") or "")
        except ValueError:
            return _err(400, "size must be the file's size in bytes")
        if size <= 0:
            return _err(400, "empty file", code="empty")
        made = _new_folder(request.query_params.get("name") or "", size, settings.max_file_upload_bytes)
        if isinstance(made, Response):
            return made
        folder, _dest, safe = made
        try:
            (folder / UPLOAD_META).write_text(json.dumps({"size": size, "name": safe}))
            os.close(os.open(folder / UPLOAD_PARTIAL, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        except OSError:
            await run_in_threadpool(shutil.rmtree, folder, True)
            raise
        return JSONResponse({"ok": True, "id": folder.name, "size": size, "held": 0, "partMax": UPLOAD_PART_MAX})

    async def chunk_status(request: Request) -> Response:
        found = _chunked(request)
        if isinstance(found, Response):
            return found
        folder, size, _safe = found
        return JSONResponse({"ok": True, "size": size, "held": _held(folder / UPLOAD_PARTIAL)})

    async def chunk_put(request: Request) -> Response:
        """One piece, at ?offset=<bytes held so far>: a piece at any other offset is a 409 that says how many bytes the server holds, so a
        page that lost an answer asks where to go on from. A piece that passes the declared size or the cap, or leaves the disk under the
        floor, ends the whole upload (its folder is removed); a piece that breaks off half way is cut back to the offset."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        found = _chunked(request)
        if isinstance(found, Response):
            return found
        folder, size, _safe = found
        part = folder / UPLOAD_PARTIAL
        try:
            offset = int(request.query_params.get("offset") or "")
        except ValueError:
            return _err(400, "offset must be the bytes the server holds")
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > UPLOAD_PART_MAX:
            await run_in_threadpool(shutil.rmtree, folder, True)
            return _err(413, f"piece too large (limit {UPLOAD_PART_MAX // 1048576} MB)", code="pieceTooBig",
                        limit=UPLOAD_PART_MAX)
        try:
            fd = os.open(part, os.O_WRONLY)
        except OSError:
            return _err(404, "no such upload", code="noUpload")
        ok = writing = False
        refused: Response | None = None
        end = offset
        try:
            with os.fdopen(fd, "r+b") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    return _out_of_step(_held(part), size, "another piece of this upload is still arriving")
                held = _held(part)
                if offset != held:
                    return _out_of_step(held, size, f"the server holds {held} bytes; send from there")
                limit, floor = settings.max_file_upload_bytes, settings.min_free_bytes
                writing = True
                f.seek(offset)
                buf = bytearray()
                async for piece in request.stream():
                    buf += piece
                    end += len(piece)
                    if end > size or end > limit or end - offset > UPLOAD_PART_MAX:
                        refused = (_err(413, "more bytes than the upload declared",
                                   code="overDeclared") if end > min(size, limit)
                                   else _err(413, f"piece too large (limit {UPLOAD_PART_MAX // 1048576} MB)",
                                             code="pieceTooBig", limit=UPLOAD_PART_MAX))
                        return refused
                    if len(buf) >= UPLOAD_CHUNK:
                        await run_in_threadpool(f.write, bytes(buf))
                        buf.clear()
                if buf:
                    await run_in_threadpool(f.write, bytes(buf))
                if end == offset:
                    return _err(400, "empty piece")
                f.flush()
                if _free_bytes() < floor:
                    refused = _err(507, f"the server's disk is nearly full; stopped at {end // 1048576} MB",
                                   code="diskStopped", size=end)
                    return refused
                ok = True
        finally:
            if refused is not None:   # the whole upload ends: no partial file stays
                await run_in_threadpool(shutil.rmtree, folder, True)
            elif writing and not ok and _held(part) > offset:   # a dropped connection or a write error: back to the last whole piece
                try:
                    os.truncate(part, offset)
                except OSError:
                    pass
        try:
            os.utime(folder)   # the sweep goes by the folder's age: a live upload keeps it fresh
        except OSError:
            pass
        return JSONResponse({"ok": True, "held": end, "size": size})

    async def chunk_finish(request: Request) -> Response:
        """The file is whole when the server holds the declared size: renamed to uploads/<folder>/<safe name>, answered as the single POST answers."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        found = _chunked(request)
        if isinstance(found, Response):
            return found
        folder, size, safe = found
        part, dest = folder / UPLOAD_PARTIAL, folder / safe
        try:
            fd = os.open(part, os.O_RDONLY)
        except OSError:
            return _err(404, "no such upload", code="noUpload")
        with os.fdopen(fd, "rb") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return _out_of_step(_held(part), size, "a piece of this upload is still arriving")
            held = _held(part)
            if held != size:
                return _out_of_step(held, size, f"the server holds {held} of {size} bytes")
            os.replace(part, dest)
        try:
            (folder / UPLOAD_META).unlink()
        except OSError:
            pass
        return JSONResponse({"ok": True, "name": f"{folder.name}/{safe}", "path": str(dest), "file": True, "fileName": safe, "size": size})

    async def chunk_abort(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        found = _chunked(request)
        if isinstance(found, Response):
            return found
        await run_in_threadpool(shutil.rmtree, found[0], True)
        return JSONResponse({"ok": True})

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

    async def serve_image(request: Request) -> Response:
        """GET /api/upload-image/<flat image name>: an image the composer stored (its random name and image extension, as upload_path accepts it) read back
        as the picture it is, so that a page that did not send the message (another device, a reload) draws the thumbnail of a message still waiting in
        the outbox. Only a name the image upload could have made, and only a file inside the uploads folder."""
        name = request.path_params["name"]
        if not UPLOAD_RE.fullmatch(name):   # fullmatch: match lets a trailing newline through
            return _err(400, "bad image name")
        root = settings.uploads_dir.resolve()
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return _err(404, "no such image")
        mt = {ext: ctype for ctype, ext in IMAGE_TYPES.items()}[name.rsplit(".", 1)[1]]
        return FileResponse(path, media_type=mt, headers={"Cache-Control": "private, max-age=300", **IMAGE_HEADERS})

    def owned_or_peer(handler):
        """The owner's route, and the peer key's where the peer guard let it through (it marks the request)."""
        guarded = owned(handler)

        async def view(request: Request) -> Response:
            return await (handler if is_peer(request.scope) else guarded)(request)

        return view

    return [
        Route("/api/upload", owned_or_peer(logged("upload", upload)), methods=["POST"]),
        # every upload route is the owner's (owned(), as the call-record and push routes are), not only the read-back; the chunked paths come before the read-back, whose pattern they also fit
        Route("/api/upload/chunked", owned(logged("upload", chunk_start)), methods=["POST"]),
        Route("/api/upload/chunked/{folder}", owned(logged("upload", chunk_status)), methods=["GET"]),
        Route("/api/upload/chunked/{folder}", owned(logged("upload", chunk_put)), methods=["PUT"]),
        Route("/api/upload/chunked/{folder}", owned(logged("upload", chunk_finish)), methods=["POST"]),
        Route("/api/upload/chunked/{folder}", owned(logged("upload", chunk_abort)), methods=["DELETE"]),
        Route("/api/upload/{folder}/{name}", owned(serve_upload), methods=["GET"]),
        Route("/api/upload-image/{name}", owned(serve_image), methods=["GET"]),
    ]
