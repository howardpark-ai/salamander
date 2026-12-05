"""The second list of the chat session's strip ("On it"): the lines a session set for itself with `sala motion` (lib/motion.py, docs/subcommands.md).

One small JSON file per session, <sala state>/motion/<session>.json: {"v": 1, "lines": [{"text": str, "at": epoch seconds, "item": str (absent unless `motion add --item` named the board item), "ready": epoch seconds (absent unless `motion ready` marked the line: it stays open and carries it), and the marks `motion notify` leaves, "told": str and "nudged": epoch seconds (the page ignores them; a rewrite keeps them)}]}. The CLI is the writer (an exclusive lock, a temporary file renamed
into place). This module reads, and it writes in two cases, each under the same lock and the same way, removing the line: a ready line whose tap the session has read (`confirm`, for the turn a tap on a ready row sends), and a line the chat has answered (`drop_answered`, chatanswer.py). A line stays until the session marks it done
(the CLI then takes it off, in every session: a done line is never kept, so none waits for the owner) or clears it: nothing here ages one out. A row that a file from before holds as done is not read.
`at` is when the line was first set. Every line is shown (at most 8; MAX_STORED is a safety bound), each at most 120 characters (a longer one
in a hand-made file is cut, with an ellipsis; a non-string, a time no clock says or a malformed row is skipped). No model writes or filters these
lines: what the session set is what the page shows.
"""

from __future__ import annotations

import datetime
import fcntl
import json
import os
import re
import stat
import tempfile
from pathlib import Path

MAX_STORED = 64   # the same safety bound as lib/motion.py
MAX_CHARS = 120
MAX_FILE = 64 * 1024
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ITEM_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9#._-]{0,79}")   # the same rule as lib/motion.py: a board item's shown id


def _rows(doc: object) -> list[dict]:
    """The rows of a parsed file, each a dict with its text and at (and item, ready when set); a malformed row, and a row a file from before marked done, are skipped."""
    rows = doc.get("lines") if isinstance(doc, dict) else None
    out: list[dict] = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("text"), str):
            continue
        at = r.get("at")
        # the bounds keep out what no clock says (and what a browser's date cannot hold): the page words `at` as a day and a time
        if isinstance(at, bool) or not isinstance(at, int) or not 0 < at < 10**11:
            continue
        text = " ".join(r["text"].split())
        if not text:
            continue
        if len(text) > MAX_CHARS:
            text = text[: MAX_CHARS - 1].rstrip() + "…"
        row: dict = {"text": text, "at": at}
        if isinstance(r.get("item"), str) and ITEM_RE.fullmatch(r["item"]):
            row["item"] = r["item"]
        if r.get("done") is not None:
            continue   # the CLI no longer keeps a done line (the chat session's `done` takes it off): one from a file of before is not shown
        ready = r.get("ready")
        if ready is not None and not isinstance(ready, bool) and isinstance(ready, int) and 0 < ready < 10**11:
            row["ready"] = ready   # a line marked ready (`sala motion ready`): still open, the answer is there
        out.append(row)
    return out[:MAX_STORED]


def _open(root: Path, session: str, flags: int):
    """The file's descriptor (no link followed), or None when there is none to read."""
    if not NAME_RE.fullmatch(session or ""):
        return None
    try:
        return os.open(root / f"{session}.json", flags | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None


def _load(root: Path, session: str) -> object:
    """The parsed file, or None for no file, a file that is not the format, or one that is too large."""
    fd = _open(root, session, os.O_RDONLY)
    if fd is None:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE:
            return None
        with os.fdopen(fd, "rb", closefd=False) as f:
            raw = f.read(MAX_FILE + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def read_lines(root: Path, session: str) -> list[dict]:
    """`session`'s lines, oldest first: [{"text", "at"}] (plus "item", and "ready" when marked ready); [] for no file, a file that is
    not the format, or a name that is no session name. The file is opened without following a link and read only when it is a regular file of
    a sane size."""
    return _rows(_load(root, session))


def confirm(root: Path, session: str, text: str, at: int) -> str:
    """The removal of a ready line whose tap the session has read (the turn a tap on its row sends): the line whose text and `at` match and that is marked
    ready is removed from the file, under the CLI's lock, the file replaced whole. Returns "ok", or "unknown" for no such line (a line not marked ready,
    one already removed, or no file)."""
    if not NAME_RE.fullmatch(session or ""):
        return "unknown"
    try:
        lock = os.open(root / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError:
        return "unknown"
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = _load(root, session)
        rows = doc.get("lines") if isinstance(doc, dict) else None
        if not isinstance(rows, list):
            return "unknown"
        hit = None
        for k, r in enumerate(rows):
            if isinstance(r, dict) and r.get("text") == text and r.get("at") == at and r.get("done") is None and r.get("ready") is not None:
                hit = k
                break
        if hit is None:
            return "unknown"
        gone = rows.pop(hit)
        _write(root, session, {"v": 1, "lines": rows})
        _event(root, "confirm", session, gone.get("text"), gone.get("item"))
        return "ok"
    finally:
        os.close(lock)


def drop_answered(root: Path, session: str, text: str, at: int) -> str:
    """The chat page's own removal of an OPEN line whose answer is in the chat (chatanswer.py): the line whose text and `at` match, that is not done and
    not marked ready (a line with a board item too), is removed, under the CLI's lock, the file replaced whole, and one `answered` line goes to motion.log.
    Returns "ok", or "unknown" for no such line (already gone, done, ready, or no file)."""
    if not NAME_RE.fullmatch(session or ""):
        return "unknown"
    try:
        lock = os.open(root / ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError:
        return "unknown"
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = _load(root, session)
        rows = doc.get("lines") if isinstance(doc, dict) else None
        if not isinstance(rows, list):
            return "unknown"
        hit = None
        for k, r in enumerate(rows):
            if (isinstance(r, dict) and isinstance(r.get("text"), str) and " ".join(r["text"].split()) == text and r.get("at") == at
                    and r.get("done") is None and r.get("ready") is None):
                hit = k
                break
        if hit is None:
            return "unknown"
        gone = rows.pop(hit)
        _write(root, session, {"v": 1, "lines": rows})
        _event(root, "answered", session, gone.get("text"), gone.get("item"))
        return "ok"
    finally:
        os.close(lock)


LOG_CAP = 1024 * 1024  # the same 1 MB x 2 cap as lib/motion.py's event()


def _event(root: Path, action: str, session: str, text: object, item: object) -> None:
    """One line in <state>/motion.log, the format lib/motion.py event() writes (tab-separated: time, action, session, item or -, text cut at 120, who);
    the owner's tap is `web`. Never fails the confirm."""
    try:
        def one(v: object) -> str:
            return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str(v)).split())
        t = one(text or "")[:MAX_CHARS]
        path = root.parent / "motion.log"
        try:
            if path.stat().st_size >= LOG_CAP:
                os.replace(path, str(path) + ".1")
        except OSError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write("\t".join((datetime.datetime.now().astimezone().isoformat(timespec="seconds"), one(action), one(session),
                               one(item) if item else "-", t, "web")) + "\n")
    except Exception:
        pass


def _write(root: Path, session: str, doc: dict) -> None:
    """The file written whole: a temporary file in the same folder, flushed, then renamed over the old one (as lib/motion.py does)."""
    fd, tmp = tempfile.mkstemp(dir=str(root), prefix=session + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, root / f"{session}.json")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
