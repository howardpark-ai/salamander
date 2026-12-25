"""The page's scripts and style sheets, minified as they are served: whitespace, comments and the names inside functions go, with esbuild, and
a request that takes Brotli gets it (about a sixth smaller than gzip on these files; a request without it is left to gzip, compress.py).

There is no build step and nothing generated in the repository: the first request for a file minifies it and the result is kept in memory
until the file changes. Only the request a served page makes (by the current version of the file, pageversion.py) is minified; any other
address answers the file as it is on disk. Each file is minified on its own, never bundled, so the names at its top level, which the other
scripts of the page use, stay as written. When esbuild cannot run, the file is served as it is and the failure is logged.

esbuild comes from the `esbuild-bin` wheel (the upstream binary, hash-pinned by uv.lock), so `uv sync` on the server installs it.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
from pathlib import Path

import brotli
from starlette.datastructures import Headers
from starlette.responses import Response
from starlette.staticfiles import NotModifiedResponse

log = logging.getLogger(__name__)

LOADERS = {".js": "js", ".css": "css"}
TYPES = {".js": "text/javascript", ".css": "text/css"}
TIMEOUT = 30


def applies(path: str) -> bool:
    """A script or style sheet of ours: vendor/ and *.min.* files come minified."""
    p = Path(path)
    return p.suffix in LOADERS and "vendor" not in p.parts and not p.stem.endswith(".min")


def minify(source: bytes, loader: str) -> bytes | None:
    """`source` minified, or None when esbuild did not do it."""
    try:
        from esbuild_bin import find_esbuild_bin

        done = subprocess.run([str(find_esbuild_bin()), f"--loader={loader}", "--minify", "--charset=utf8", "--log-level=error"],
                              input=source, capture_output=True, timeout=TIMEOUT, check=True)
    except (ImportError, OSError, subprocess.SubprocessError) as e:
        log.warning("serving a %s file unminified: %s", loader, getattr(e, "stderr", None) or e)
        return None
    return done.stdout


def compressed(body: bytes) -> bytes | None:
    """`body` in Brotli, or None when that failed: the answer is then left to gzip (compress.py)."""
    try:
        return brotli.compress(body)
    except brotli.error as e:
        log.warning("serving a file without Brotli: %s", e)
        return None


def takes_brotli(accept: str) -> bool:
    """Whether an Accept-Encoding header names br and does not refuse it (q=0)."""
    for part in accept.lower().split(","):
        coding, _, q = part.replace(" ", "").partition(";")
        if coding == "br":
            return q not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


class Minified:
    def __init__(self) -> None:
        self._kept: dict[Path, tuple[tuple[int, int], tuple[bytes, bytes | None] | None]] = {}

    def get(self, path: Path) -> tuple[bytes, bytes | None] | None:
        """(minified, the same in Brotli or None when that failed) of the file at `path`, or None to serve the file itself. Blocking: call it off
        the event loop."""
        st = path.stat()
        at = (st.st_mtime_ns, st.st_size)
        kept = self._kept.get(path)
        if kept is None or kept[0] != at:
            small = minify(path.read_bytes(), LOADERS[path.suffix])
            kept = self._kept[path] = (at, None if small is None else (small, compressed(small)))
        return kept[1]

    def response(self, path: Path, asked: Headers) -> Response | None:
        """The answer with the minified file, its ETag being the minified bytes' own; None to answer with the file itself. Blocking."""
        got = self.get(path)
        if got is None:
            return None
        coded = got[1] is not None and takes_brotli(asked.get("accept-encoding", ""))
        body = got[coded]
        etag = '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
        headers = {"ETag": etag, "Vary": "Accept-Encoding", **({"Content-Encoding": "br"} if coded else {})}
        if etag in (t.strip().removeprefix("W/") for t in asked.get("if-none-match", "").split(",")):
            return NotModifiedResponse(Headers(headers))
        return Response(body, media_type=TYPES[path.suffix], headers=headers)


MINIFIED = Minified()
