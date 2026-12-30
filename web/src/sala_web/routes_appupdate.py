"""GET /app-update/latest and GET /app-update/apk: the sala Android app asks which version of itself is published, and downloads it.

The sign-in is the one of the app's other calls (the gate's session cookie that the app sign-in hands the WebView, appsignin.py), and
the routes are the owner's (app.py's `owned`), as /api/call-record is, except on the app-only door: a request that the proxy marked
`X-Sala-Door: app` (door.py), or `key` with the right proxy key, is answered with no sign-in, as the package is public and the install re-checks its signature. Two files hold the publication, fixed names under sala's state
directory, so nothing in a request picks a file:

  app-update/latest.json   {"versionCode": int, "versionName": str, "size": int, "sha256": 64 hex digits}
  app-update/app.apk       the package

Both are read afresh on each request. /apk is served only when the file is the one latest.json describes (its size, and its SHA-256
taken from the very file it then streams, opened once), so a pair that is half published, or being replaced, is a 503 and not a download.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from starlette.concurrency import iterate_in_threadpool, run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from .apphelpers import log, logged
from .config import Settings
from .door import is_app_door, is_key_door
from .owner import proxy_key_matches

APK_TYPE = "application/vnd.android.package-archive"
FOLDER = "app-update"
LATEST = "latest.json"
APK = "app.apk"
CHUNK = 1024 * 1024
MAX_LATEST_BYTES = 4096
SHA_RE = re.compile(r"[0-9a-f]{64}")
HEADERS = {"Cache-Control": "no-store"}
RANGE_RE = re.compile(r"bytes=(\d{0,18})-(\d{0,18})")


def _reply(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status, headers=HEADERS)


NONE_PUBLISHED = "none published"
BROKEN = "the published update is incomplete"


def read_latest(folder: Path) -> dict | None:
    """The publication latest.json describes, or None when there is none (no file). Raises ValueError for a file that is no publication."""
    try:
        with (folder / LATEST).open("rb") as f:
            raw = f.read(MAX_LATEST_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise ValueError(f"unreadable: {e.strerror}") from e
    if len(raw) > MAX_LATEST_BYTES:
        raise ValueError("too large")
    try:
        doc = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("not JSON") from e
    if not isinstance(doc, dict):
        raise ValueError("not an object")
    code, name, size, sha = doc.get("versionCode"), doc.get("versionName"), doc.get("size"), doc.get("sha256")
    ints = all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in (code, size))
    if not (ints and isinstance(name, str) and name and isinstance(sha, str) and SHA_RE.fullmatch(sha)):
        raise ValueError("fields missing or of the wrong type")
    return {"versionCode": code, "versionName": name, "size": size, "sha256": sha}


def _digest(f) -> str:
    h = hashlib.sha256()
    while chunk := f.read(CHUNK):
        h.update(chunk)
    return h.hexdigest()


def _open_checked(folder: Path, meta: dict):
    """The apk, open and at its start, when its size and SHA-256 are the published ones; None when not. The caller streams from this
    same handle, so what was checked is what is sent even if a publisher replaces the path meanwhile."""
    try:
        f = (folder / APK).open("rb")
    except OSError:
        return None
    try:
        if os.fstat(f.fileno()).st_size != meta["size"] or _digest(f) != meta["sha256"]:
            f.close()
            return None
        f.seek(0)
        return f
    except BaseException:
        f.close()
        raise


def parse_range(header: str | None, size: int):
    """The one byte range a `Range` header asks of a file of `size` bytes: (first, last) inclusive, None for no usable header (the caller
    answers the whole file), or "unsatisfiable". Only one `bytes=a-b`, `bytes=a-` or `bytes=-n` is honored; anything else is ignored."""
    m = RANGE_RE.fullmatch((header or "").strip())
    if not m or not (m[1] or m[2]):
        return None
    if not m[1]:
        n = int(m[2])
        return "unsatisfiable" if n == 0 or size == 0 else (max(size - n, 0), size - 1)
    first = int(m[1])
    last = min(int(m[2]), size - 1) if m[2] else size - 1
    if m[2] and int(m[2]) < first:
        return None
    return "unsatisfiable" if first >= size else (first, last)


def routes(settings: Settings, owned) -> list[Route]:
    folder = settings.sala_state_dir / FOLDER

    async def latest(request: Request) -> Response:
        try:
            meta = await run_in_threadpool(read_latest, folder)
        except ValueError as e:
            log.warning("app update: latest.json is no publication: %s", type(e).__name__)
            return _reply(503, BROKEN)
        if meta is None:
            return _reply(404, NONE_PUBLISHED)
        if not (folder / APK).is_file():
            return _reply(503, BROKEN)
        return JSONResponse(meta, headers=HEADERS)

    async def apk(request: Request) -> Response:
        try:
            meta = await run_in_threadpool(read_latest, folder)
        except ValueError as e:
            log.warning("app update: latest.json is no publication: %s", type(e).__name__)
            return _reply(503, BROKEN)
        if meta is None:
            return _reply(404, NONE_PUBLISHED)
        size = meta["size"]
        want = parse_range(request.headers.get("range"), size)
        f = await run_in_threadpool(_open_checked, folder, meta)
        if f is None:
            log.warning("app update: the apk is missing or is not the one latest.json describes (version %d)", meta["versionCode"])
            return _reply(503, BROKEN)

        if want == "unsatisfiable":
            f.close()
            return Response(status_code=416, headers={**HEADERS, "Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"})
        first, last = want or (0, size - 1)
        if first:
            f.seek(first)

        def body():
            left = last - first + 1
            try:
                while left > 0 and (chunk := f.read(min(CHUNK, left))):
                    left -= len(chunk)
                    yield chunk
            finally:
                f.close()

        headers = {**HEADERS, "Accept-Ranges": "bytes", "Content-Length": str(last - first + 1)}
        if want:
            headers["Content-Range"] = f"bytes {first}-{last}/{size}"
        return StreamingResponse(iterate_in_threadpool(body()), status_code=206 if want else 200, media_type=APK_TYPE, headers=headers)

    def door_or_owned(handler):
        """A GET that came in by the app-only door (door.py), or by the key door with the proxy's key, needs no sign-in; any other door keeps the owner check."""
        guarded = owned(handler)

        async def view(request: Request) -> Response:
            if is_app_door(request.headers) or (is_key_door(request.headers) and proxy_key_matches(request.headers)):
                return await handler(request)
            return await guarded(request)
        return view

    return [
        Route("/app-update/latest", logged("app update", door_or_owned(latest)), methods=["GET"]),
        Route("/app-update/apk", logged("app update", door_or_owned(apk)), methods=["GET"]),
    ]
