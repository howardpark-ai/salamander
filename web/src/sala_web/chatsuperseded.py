"""The replies a click on a "Reply ready" row superseded (POST /api/chat/open, chatopen.py).

A click asks the chat session to write the answer fresh from the chat record. The held reply the row named is then superseded: it leaves the held queue
(chatcausal.groups_from), its row closes (stripproject) and it is never drawn, neither before nor after the fresh one. The set is a small log in sala's state
directory, written when the click is accepted with a live session: <sala state>/chat-superseded.log, one JSON line each, {"t": epoch seconds, "uuids": [...]},
under an exclusive lock (chat-superseded.lock), written whole to a temp file and renamed (the conventions of the old press log). Mode 600, never past
CAP bytes of them: a write that would pass it keeps the newest half. Release lines have a cap of their own, RELEASED_CAP, halved the same way, since a
reply or sent message the chat drew for a tap must stay drawn. A line may instead carry {"released": [...]}: the held replies of another session's turn that a tap on their ready row released (`released`; the chat draws them,
chatview). Only a click writes it; every reader takes the set (`uuids`) and the file's stamp (`stamp`: it
changes when a line is written, a key for what depends on the set). A missing or unreadable file is the empty set. Standard library only (stripsource imports it).
"""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path

FILE = "chat-superseded.log"
LOCK = "chat-superseded.lock"
CAP = 64 * 1024
RELEASED_CAP = 256 * 1024

_CACHE: dict = {}          # state dir -> (the file's stamp, the uuids it holds)


def read(state_dir) -> tuple:
    if state_dir is None:
        return None, frozenset()
    f = Path(state_dir) / FILE
    try:
        st = f.stat()
    except OSError:
        return None, frozenset()
    stamp = (st.st_size, st.st_mtime_ns, st.st_ino)
    return _entry(state_dir, f, stamp)[:2]


def _entry(state_dir, f: Path, stamp) -> tuple:
    """(the file's stamp, the superseded uuids, the released uuids), kept by stamp."""
    hit = _CACHE.get(str(state_dir))
    if hit is not None and hit[0] == stamp:
        return hit
    ids: set = set()
    rel: set = set()
    when: dict = {}
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and isinstance(d.get("uuids"), list):
                    ids.update(u for u in d["uuids"] if isinstance(u, str))
                if isinstance(d, dict) and isinstance(d.get("released"), list):
                    rel.update(u for u in d["released"] if isinstance(u, str))
                    if isinstance(d.get("t"), (int, float)) and not isinstance(d["t"], bool):
                        for u in d["released"]:
                            if isinstance(u, str):
                                when[u] = max(when.get(u, 0), d["t"])
    except OSError:
        return None, frozenset(), frozenset(), {}
    if len(_CACHE) >= 8:
        _CACHE.clear()
    _CACHE[str(state_dir)] = got = (stamp, frozenset(ids), frozenset(rel), when)
    return got


def stamp(state_dir):
    """The log's stamp (None for no file): it changes when a line is written."""
    return read(state_dir)[0]


def uuids(state_dir) -> frozenset:
    """The uuids of the replies a click superseded."""
    return read(state_dir)[1]


def released(state_dir) -> frozenset:
    """The store ids of the held replies of another session's turn that a tap on their ready row released: the chat draws them (chatview), no row lists them."""
    if state_dir is None:
        return frozenset()
    f = Path(state_dir) / FILE
    try:
        st = f.stat()
    except OSError:
        return frozenset()
    return _entry(state_dir, f, (st.st_size, st.st_mtime_ns, st.st_ino))[2]


def released_at(state_dir) -> dict:
    """{store id: epoch seconds of the tap that released it} (a line without a time names none): the chat draws a released reply at that time."""
    if state_dir is None:
        return {}
    f = Path(state_dir) / FILE
    try:
        st = f.stat()
    except OSError:
        return {}
    return dict(_entry(state_dir, f, (st.st_size, st.st_mtime_ns, st.st_ino))[3])


def last_tap(state_dir) -> float:
    """Epoch seconds of his newest tap on a ready row, of either kind; 0 for none, or when the log cannot be read.
    A line the server wrote on its own (`auto`) is no tap."""
    newest = 0.0
    try:
        with open(Path(state_dir) / FILE, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if (isinstance(d, dict) and not d.get("auto") and isinstance(d.get("t"), (int, float))
                        and not isinstance(d["t"], bool)):
                    newest = max(newest, d["t"])
    except OSError:
        return 0.0
    return newest


def _trimmed(old: bytes, more: int, released: bool) -> bytes:
    """The log `old` made ready for a line of `more` bytes that is a release or not: each kind past its cap keeps its newest half, the order kept."""
    rows = old.splitlines(keepends=True)
    for kind, cap in ((False, CAP), (True, RELEASED_CAP)):
        mine = [i for i, r in enumerate(rows) if (b'"released": [' in r) is kind]
        if sum(len(rows[i]) for i in mine) + (more if kind is released else 0) > cap:
            gone = set(mine[:(len(mine) + 1) // 2])
            rows = [r for i, r in enumerate(rows) if i not in gone]
    return b"".join(rows)


def add(state_dir, replies, now: float | None = None, key: str = "uuids", auto: bool = False) -> None:
    """Appends one line: the replies of one held group, superseded together (`key` "released": released together,
    see `released`). `auto`: no tap of his asked for it. Raises OSError when the file cannot be written (the route answers 500)."""
    root = Path(state_dir)
    root.mkdir(parents=True, exist_ok=True)
    mark = {"auto": True} if auto else {}
    line = json.dumps({"t": int(time.time() if now is None else now), key: sorted(replies), **mark}) + "\n"
    lock = os.open(root / LOCK, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        f = root / FILE
        try:
            old = f.read_bytes()
        except OSError:
            old = b""
        old = _trimmed(old, len(line), key == "released")
        tmp = root / (FILE + f".{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(old + line.encode("utf-8"))
        os.replace(tmp, f)
    finally:
        os.close(lock)
