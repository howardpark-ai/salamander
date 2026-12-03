"""The replies the owner has released into the chat thread by clicking a "Reply ready" row (POST /api/chat/released).

The state lives on the server, in `state_dir/released.json` (`$XDG_STATE_HOME/sala-web/released.json`), so two tabs and a refresh agree:
`{"v": 1, "sessions": {"<session name>": {"<reply uuid>": <epoch seconds it was released>}}}`. The thread selector (chatthread.py) shows every reply
in the set as a reply of the owner's own turn, an undone one too (its time is negative: the row is ready again, the shown reply stays). One writer lock (flock on `released.lock` beside the file) and a
temporary file renamed over the old one, as the other small state files of sala-web do. At most MAX_PER_SESSION replies are kept per session (the
oldest released go first), so the file does not grow with every answer ever released. Both calls are idempotent.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import tempfile
import time
from pathlib import Path

FILE_NAME = "released.json"
MAX_PER_SESSION = 200
MAX_FILE = 256 * 1024
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
UUID_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")   # a transcript line's uuid


def _clean(doc: object, session: str) -> dict[str, int]:
    """The session's {uuid: epoch seconds} from a parsed file; what is not the format is left out."""
    sessions = doc.get("sessions") if isinstance(doc, dict) else None
    mine = sessions.get(session) if isinstance(sessions, dict) else None
    out: dict[str, int] = {}
    for u, at in (mine.items() if isinstance(mine, dict) else []):
        if isinstance(u, str) and UUID_RE.fullmatch(u) and isinstance(at, int) and not isinstance(at, bool) and 0 < abs(at) < 10**11:
            out[u] = at
    return out


def _read(path: Path) -> dict:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return {}
    try:
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            return {}
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def read(state_dir: Path, session: str) -> dict[str, int]:
    """`session`'s released replies, {uuid: epoch seconds, negative for a release that was undone: the reply stays in the chat}; {} for no file, a file that is not the format, or a name that is no session name."""
    if not NAME_RE.fullmatch(session or ""):
        return {}
    return _clean(_read(state_dir / FILE_NAME), session)


def _write(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".released-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def set_released(state_dir: Path, session: str, uuid: str, released: bool, now: int | None = None) -> bool:
    """Put `uuid` in `session`'s set (released) or undo its release (not released: the time turns negative, the reply stays in the thread, and the row is ready again). Idempotent: a uuid already in the set keeps its first time, one not in it
    is left alone. Returns whether the set changed. A name or uuid that is no name or uuid changes nothing."""
    if not NAME_RE.fullmatch(session or "") or not UUID_RE.fullmatch(uuid or ""):
        return False
    path = state_dir / FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = os.open(path.parent / "released.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = _read(path)
        sessions = doc.get("sessions") if isinstance(doc.get("sessions"), dict) else {}
        mine = _clean(doc, session)
        if released == (mine.get(uuid, 0) > 0):
            return False
        if released:
            # a reply the owner undid keeps its place in the set (negative time) so it stays in the chat: shown text is never taken back
            mine[uuid] = -mine[uuid] if uuid in mine else int(time.time() if now is None else now)
            if len(mine) > MAX_PER_SESSION:
                # only a release that stands is trimmed: an undone one keeps its place, as dropping it would hide a reply that was shown while its row is ready again
                for old in sorted((u for u in mine if mine[u] > 0), key=lambda u: mine[u])[: len(mine) - MAX_PER_SESSION]:
                    del mine[old]
        else:
            mine[uuid] = -mine[uuid]   # undone: the row is "Reply ready" again, the reply stays where it was shown
        sessions[session] = mine
        _write(path, {"v": 1, "sessions": sessions})
        return True
    finally:
        os.close(lock)
