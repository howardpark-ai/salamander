"""POST /api/call-record: a phone app's record of one voice call, a zip, kept under sala's state directory.

The sign-in is the proxy's, as for every route, and the route is the owner's (app.py's `owned`). Nothing in the request names
the file: the name is the time it arrived and a digest of what the zip holds, so a record sent again (the app did not hear the
first answer) is found and not stored twice. The zip is listed, never unpacked.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import time
import zipfile
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .appconst import UPLOAD_PARTIAL
from .apphelpers import _cross_origin, _err, log, logged
from .config import Settings

CONTENT_TYPE = "application/zip"   # not a type a cross-site form can send, so a browser has to preflight it
EVENT_LOG = "events.log"           # the one file every call record has


def record_digest(path: Path) -> str | None:
    """A digest of what a call record holds (each entry's name, size and CRC, so the same run zipped again has the same one);
    None when the file is not a zip with an event log in it."""
    try:
        with zipfile.ZipFile(path) as z:
            entries = z.infolist()
    except (OSError, ValueError, NotImplementedError, zipfile.BadZipFile):
        return None
    if not any(e.filename.rsplit("/", 1)[-1] == EVENT_LOG for e in entries):
        return None
    held = sorted(f"{e.filename}\0{e.file_size}\0{e.CRC}" for e in entries)
    return hashlib.sha256("\n".join(held).encode("utf-8", "surrogateescape")).hexdigest()[:32]


def routes(settings: Settings, owned) -> list[Route]:
    folder = settings.sala_state_dir / "call-records"

    async def receive(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != CONTENT_TYPE:
            return _err(415, f"a call record is sent as {CONTENT_TYPE}")
        limit = settings.max_file_upload_bytes
        too_large = f"a call record can be {limit // (1024 * 1024)} MB at most"
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            return _err(413, too_large)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        if shutil.disk_usage(folder).free - declared < settings.min_free_bytes:
            return _err(507, "not enough free disk space to store the call record")
        part = folder / f".{secrets.token_hex(8)}{UPLOAD_PARTIAL}"
        try:
            size = 0
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        return _err(413, too_large)
                    await run_in_threadpool(f.write, chunk)
            digest = await run_in_threadpool(record_digest, part)
            if digest is None:
                return _err(400, f"not a call record: a zip with an {EVENT_LOG} in it")
            kept = next(folder.glob(f"call-*-{digest}.zip"), None)
            if kept is not None:
                log.info("call record already stored: %s", kept.name)
            else:
                kept = folder / f"call-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{digest}.zip"
                os.replace(part, kept)
                log.info("call record stored: %s %d bytes", kept.name, size)
            return JSONResponse({"ok": True, "name": kept.name})
        finally:
            part.unlink(missing_ok=True)

    return [Route("/api/call-record", logged("call record", owned(receive)), methods=["POST"])]
