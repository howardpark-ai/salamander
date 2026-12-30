"""GET /api/server-status: what the web server's update last did (docs/web-server.md), for a watch on another machine.

The route exists only while SALA_STATUS_KEY_FILE is set: without it this middleware is not added. Its own key is its
whole gate, so it answers before the sign-in, owner and screen-role checks. A missing or wrong key is a bare 401.

SALA_STATUS_FILE names the file lib/server_follow.py writes. Nothing of it is passed on as written: the answer is
built anew from five fields, each checked, so no log line, path, setting value or address can leave.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import stat

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from . import owner as OW
from .config import sala_setting

PATH = "/api/server-status"
HEADER = "x-sala-status-key"
KEY_FILE_ENV = "SALA_STATUS_KEY_FILE"
FILE_ENV = "SALA_STATUS_FILE"
FILE_MAX = 65536
UNITS_MAX = 50
RESULTS = frozenset((
    "ok", "updating", "ref-missing", "ref-not-on-main", "ref-older", "fetch-failed", "checkout-failed", "sync-failed",
    "restart-failed", "probe-failed", "rollback-failed",
))
_KINDS = "service|socket|timer|target|path|mount|automount|swap|device|scope|slice"
_UNIT = re.compile(r"([A-Za-z0-9:_.\\@-]{1,200})\.(" + _KINDS + ")")
_PATH_UNITS = ("mount", "automount", "swap", "device")   # their names spell a path


def enabled() -> bool:
    return bool(sala_setting(KEY_FILE_ENV).strip())


def unit_name(name: str) -> str:
    """A failed unit's name with nothing address-like or path-like: an instance is dropped (`job@.service`), and a name
    that spells a path or carries an escape keeps its kind alone (`*.mount`)."""
    m = _UNIT.fullmatch(name)
    if not m:
        return "unknown"
    stem, kind = m.groups()
    if kind in _PATH_UNITS or "\\" in stem:
        return "*." + kind
    head, at, _ = stem.partition("@")
    return f"{head}{at}.{kind}"


def _count(v: object) -> int:
    return v if type(v) is int and v >= 0 else 0


def read_status() -> dict | None:
    path = sala_setting(FILE_ENV).strip()
    if not path:
        return None
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            raw = os.read(fd, FILE_MAX + 1)
        finally:
            os.close(fd)
        doc = json.loads(raw) if len(raw) <= FILE_MAX else None
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(doc, dict):
        return None
    commit, result, checked = doc.get("commit"), doc.get("result"), doc.get("checked")
    units = doc.get("units_failed")
    units = units if isinstance(units, list) else []
    failures = doc.get("failures")
    failures = failures if isinstance(failures, dict) else {}
    return {
        "commit": commit if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit) else None,
        "result": result if isinstance(result, str) and result in RESULTS else "unknown",
        "checked": checked if type(checked) is int else None,
        "units_failed": [unit_name(u) for u in units[:UNITS_MAX] if isinstance(u, str)],
        "failures": {"total": _count(failures.get("total")), "in_a_row": _count(failures.get("in_a_row"))},
    }


def _keyed(headers: Headers) -> bool:
    sent = headers.getlist(HEADER)
    secret = OW.file_key(KEY_FILE_ENV, "the server status is refused")
    if not secret or len(sent) != 1:
        return False
    return hmac.compare_digest(sent[0].strip().encode("latin-1", "replace"), secret)


class ServerStatus:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].removeprefix(scope.get("root_path", "")) != PATH:
            await self.app(scope, receive, send)
            return
        headers = {"Cache-Control": "no-store"}
        if not _keyed(Headers(scope=scope)):
            response = Response(status_code=401, headers=headers)
        elif scope["method"] not in ("GET", "HEAD"):
            response = Response(status_code=405, headers=headers)
        else:
            doc = await run_in_threadpool(read_status)
            response = JSONResponse(doc or {"ok": False}, status_code=200 if doc else 503, headers=headers)
        await response(scope, receive, send)
