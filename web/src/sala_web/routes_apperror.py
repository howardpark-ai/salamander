"""POST and GET /api/app-error: the Android app's page-load errors (a main-frame network error, an HTTP 5xx, a start timeout),
kept in one small file under sala's state directory so the owner can read why a screen failed.

The route is the owner's (app.py's `owned`; the sign-in guard's ALLOWED list does not name it). A stored line is rebuilt here from
checked fields only and everything else in the body is dropped: there is no free-text field, and the page address is cut down to
the shape of its route (no scheme, host, query or fragment; a segment is kept only when it is a fixed word of a route this app registers, else it is `:id`). The server
stamps the time. A report over the rate limit is answered 204 and not stored, so the app has nothing to retry.
"""

from __future__ import annotations

import json
import os
import re
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .apphelpers import _cross_origin, _err, logged
from .config import Settings

FILE = "app-errors.jsonl"
MAX_BODY = 1024                      # a report is a few dozen bytes; a body over 1 KB is no report
MAX_FILE = 1024 * 1024               # past this the file becomes FILE.1 (the one rotation) and a new one starts
MIN_GAP_S = 30                       # at most one stored report in this many seconds ...
MAX_PER_DAY = 20                     # ... and this many in 24 hours, counted from the stored ts
SUMMARY_DAYS = 7
LAST_LINES = 20
KINDS = ("load-error", "http-error", "start-timeout", "reload-after-send-failed")
CODE_RANGE = (-100, 599)             # Android's WebView errors are small negatives, HTTP statuses 100 to 599
SDK_RANGE = (1, 99)
T_CLIENT_MAX = 10**13                # milliseconds; bounded so no number is unreasonable
APP_RE = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
WORD_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")   # the shape of a route word; a segment is kept only when a registered route has it
NAMED_BY_NEXT = {"s", "sessions", "chat", "session"}   # the segment after these is a session's name, whatever it looks like
MAX_PATH = 80
MAX_SEGMENTS = 6
SCHEME_HOST_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]{0,15}://[^/?#]*")
KST = timezone(timedelta(hours=9))


def _now() -> datetime:
    return datetime.now(KST)


def route_words(routes) -> frozenset[str]:
    """The fixed words of the registered route templates (`/api/s/{name}/send` gives api, s, send), parameters left out."""
    found: set[str] = set()
    for r in routes:
        for seg in str(getattr(r, "path", "")).split("/"):
            if WORD_RE.fullmatch(seg):
                found.add(seg)
        found |= route_words(getattr(r, "routes", None) or [])
    return frozenset(found)


def _words_of(app) -> frozenset[str]:
    """The app's route words, collected on first use (every route is registered by then) and kept."""
    words = getattr(app.state, "app_error_words", None)
    if words is None:
        words = app.state.app_error_words = route_words(app.routes)
    return words


def path_shape(raw: object, words: frozenset[str]) -> str | None:
    """The route shape of a page address, or None when it is no string."""
    if not isinstance(raw, str):
        return None
    s = SCHEME_HOST_RE.sub("", raw[:2048], count=1)
    s = re.split(r"[?#]", s, maxsplit=1)[0]
    out: list[str] = []
    after_named = False
    for seg in [x for x in s.split("/") if x][:MAX_SEGMENTS]:
        keep = seg in words and not after_named
        out.append(seg if keep else ":id")
        after_named = seg in NAMED_BY_NEXT
    shape = "/" + "/".join(out)
    return shape[:MAX_PATH]


def _int_in(v: object, lo: int, hi: int) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None


def clean(body: object, now: datetime, words: frozenset[str]) -> dict | None:
    """The stored record for a report, built from its checked fields only; None when it has no valid kind."""
    if not isinstance(body, dict) or body.get("kind") not in KINDS:
        return None
    rec: dict = {"ts": now.isoformat(timespec="seconds"), "kind": body["kind"]}
    code = _int_in(body.get("code"), *CODE_RANGE)
    if code is not None:
        rec["code"] = code
    path = path_shape(body.get("path"), words)
    if path is not None:
        rec["path"] = path
    app = body.get("app")
    if isinstance(app, str) and APP_RE.fullmatch(app):
        rec["app"] = app
    sdk = _int_in(body.get("sdk"), *SDK_RANGE)
    if sdk is not None:
        rec["sdk"] = sdk
    if isinstance(body.get("retry"), bool):
        rec["retry"] = body["retry"]
    t_client = _int_in(body.get("t_client"), 0, T_CLIENT_MAX)
    if t_client is not None:
        rec["t_client"] = t_client
    return rec


def _lines(path: Path) -> list[str]:
    try:
        return path.read_text("utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _stamp(line: str) -> datetime | None:
    try:
        return datetime.fromisoformat(json.loads(line)["ts"])
    except (ValueError, KeyError, TypeError):
        return None


class AppErrorStore:
    """The file and its one rotation. Every method blocks (run it in a threadpool); one lock covers a read-decide-write."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.old = path.with_name(path.name + ".1")
        self.lock = threading.Lock()

    def stored_lines(self) -> list[str]:
        return [ln for ln in _lines(self.old) + _lines(self.path) if ln.strip()]

    def add(self, rec: dict) -> bool:
        """Write one record unless the rate limit refuses it; whether it was written."""
        now = datetime.fromisoformat(rec["ts"])
        data = (json.dumps(rec, separators=(",", ":")) + "\n").encode("ascii")
        with self.lock:
            stamps = [t for t in map(_stamp, self.stored_lines()) if t is not None]
            if any(abs((now - t).total_seconds()) < MIN_GAP_S for t in stamps):
                return False
            if sum(1 for t in stamps if (now - t) < timedelta(days=1)) >= MAX_PER_DAY:
                return False
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                size = self.path.stat().st_size
            except OSError:
                size = 0
            if size + len(data) > MAX_FILE:
                os.replace(self.path, self.old)
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                os.fchmod(fd, 0o600)
                os.write(fd, data)
            finally:
                os.close(fd)
        return True

    def summary(self, now: datetime) -> dict:
        with self.lock:
            lines = self.stored_lines()
        since = now - timedelta(days=SUMMARY_DAYS)
        kinds: Counter = Counter()
        codes: Counter = Counter()
        paths: Counter = Counter()
        total = 0
        for ln in lines:
            t = _stamp(ln)
            if t is None or t < since:
                continue
            rec = json.loads(ln)
            total += 1
            kinds[str(rec.get("kind"))] += 1
            if "code" in rec:
                codes[str(rec["code"])] += 1
            if "path" in rec:
                paths[str(rec["path"])] += 1
        return {"days": SUMMARY_DAYS, "total": total, "kinds": dict(kinds), "codes": dict(codes), "paths": dict(paths),
                "last": lines[-LAST_LINES:]}


def routes(settings: Settings, owned) -> list[Route]:
    store = AppErrorStore(settings.sala_state_dir / FILE)

    async def receive(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "an app error is sent as application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > MAX_BODY:
                return _err(413, f"an app error can be {MAX_BODY} bytes at most")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):      # deeply nested brackets can overflow the parser on some builds
            return _err(400, "body must be JSON")
        rec = clean(body, _now(), _words_of(request.app))
        if rec is None:
            return _err(400, "kind must be one of: " + ", ".join(KINDS))
        try:
            await run_in_threadpool(store.add, rec)
        except OSError as e:
            return _err(500, f"could not write the app error log: {e.strerror or e}")
        return Response(status_code=204)      # stored or over the limit: the same answer, so the app never retries

    async def read(request: Request) -> Response:
        out = await run_in_threadpool(store.summary, _now())
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    return [
        Route("/api/app-error", logged("app error", owned(receive)), methods=["POST"]),
        Route("/api/app-error", logged("app error", owned(read)), methods=["GET"]),
    ]
