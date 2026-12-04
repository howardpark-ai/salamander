"""The second list of the chat session's strip ("On it") and its "my turn" list: the lines a session set for itself with `sala motion` (lib/motion.py, docs/subcommands.md).

One small JSON file per session, <sala state>/motion/<session>.json: {"v": 1, "lines": [{"text": str, "at": epoch seconds, "done": epoch seconds
(absent while open), "link": str (absent unless `motion done --link` gave one), "item": str (absent unless `motion add --item` named the board item), "ready": epoch seconds (absent unless `motion ready` marked an open line: the line stays open and carries it), and the marks `motion notify` leaves, "told": str and "nudged": epoch seconds (the page ignores them; a rewrite keeps them)}]}. The CLI is the writer (an exclusive lock, a temporary file renamed
into place). This module reads, and it writes in two cases, each under the same lock and the same way, removing the line: the owner's acknowledgement of a done line or a ready one (`confirm`, for the Confirm tap, for a reply to
the line and for the turn a tap on a ready row sends), and an open line the chat has answered (`drop_answered`, chatanswer.py). An open line stays until the session marks it done or clears it, a
done one (the CLI keeps one only for the chat session) until the owner acknowledges it: nothing here ages one out.
`at` is when the line was first set; `done` is when the session marked it done. Every open line and every done one waiting is shown (at most 8 are open, so no open line sits behind done ones; MAX_STORED is a safety bound), each at most 120 characters (a longer one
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

from . import itemref as IR

MAX_STORED = 64   # the same safety bound as lib/motion.py: the open lines (at most 8) and the done ones waiting for the owner
MAX_CHARS = 120
MAX_FILE = 64 * 1024
LINK_MAX = 500
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ITEM_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9#._-]{0,79}")   # the same rule as lib/motion.py: a board item's shown id
# the board's own host (the host of the web address, settings.stackshot_web): only an item or a canvas (the same rule as lib/motion.py; a made-up path there is a "not found" on the board)
AUTH_RE = re.compile(r"https://([^/?#@\s]+)", re.I)
STACK_PATH_RE = re.compile(r"(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?/(?:items|canvas)/[0-9]+/?")
# an https address; a path on this site ("//host", and "/\host" which a browser reads the same way, are another site); or one of the page's own "#..." views,
# the forms static/address.js reads (any other anchor would open the app's root)
LINK_RE = re.compile(r"https://\S+|/(?![/\\])\S*|#(?:sessions|schedules|machines|usage|new|search(?:\?\S*)?|side=\S*|(?:s|lane)=[^&\s]+)")


def _link_ok(raw: object, web_base: str = "") -> bool:
    """The same rule as lib/motion.py: an https address, an in-app path or one of the page's own anchors, no white space, at most LINK_MAX characters;
    on the board's host (the one of web_base, none when empty) only an item or a canvas."""
    if not isinstance(raw, str) or len(raw) > LINK_MAX or LINK_RE.fullmatch(raw) is None:
        return False
    b = AUTH_RE.match(web_base.strip())
    m = AUTH_RE.match(raw)
    if b is None or m is None or m.group(1).lower() != b.group(1).lower():
        return True
    return STACK_PATH_RE.fullmatch(raw[m.end():]) is not None


ITEM_PATH_RE = re.compile(r"(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?/items/([0-9]+)/?")


def board_item(raw: object, web_base: str) -> str | None:
    """The item's number when `raw` is an item address of this machine's board (the host of web_base), else None: the page opens such a link in
    its item sheet, which reads the number on this board. An address under another listed board's web address (itemref.py; on the same host
    it differs by its path) is that board's item, not this board's item of the same number: None, so it opens on its own board."""
    b = AUTH_RE.match(web_base.strip())
    m = AUTH_RE.match(raw) if isinstance(raw, str) else None
    if b is None or m is None or m.group(1).lower() != b.group(1).lower():
        return None
    home = web_base.strip().rstrip("/").lower()
    low = raw.lower()
    for o in IR.other_boards().values():
        w = o.web.lower()
        if w and low.startswith(w + "/") and not (low.startswith(home + "/") and len(home) >= len(w)):   # the longest web address that holds the link wins
            return None
    p = ITEM_PATH_RE.fullmatch(raw[m.end():])
    return p.group(1) if p else None


def _rows(doc: object, web_base: str = "") -> list[dict]:
    """The rows of a parsed file, each a dict with its text and at (and done, link when marked); a malformed row is skipped."""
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
        ready = r.get("ready")
        done = r.get("done")
        if done is None and ready is not None and not isinstance(ready, bool) and isinstance(ready, int) and 0 < ready < 10**11:
            row["ready"] = ready   # an open line marked ready (`sala motion ready`): still open, the answer is there
        if done is not None:
            if isinstance(done, bool) or not isinstance(done, int) or not 0 < done < 10**11:
                continue
            row["done"] = done
            if _link_ok(r.get("link"), web_base):
                row["link"] = r["link"]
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


def read_lines(root: Path, session: str, web_base: str = "") -> list[dict]:
    """`session`'s lines, oldest first: [{"text", "at"}] for an open line (plus "ready" when marked ready), plus "done" (and "link") for a done one; [] for no file, a file that is
    not the format, or a name that is no session name. The file is opened without following a link and read only when it is a regular file of
    a sane size."""
    return _rows(_load(root, session), web_base)


def confirm(root: Path, session: str, text: str, at: int) -> str:
    """The owner's acknowledgement of a done line (a confirm, or a reply to it) or of a ready one (the session has read the turn a tap on its row sent):
    the line whose text and `at` match and that is done or marked ready is removed from the file, under the CLI's lock, the file replaced whole. Returns
    "ok", or "unknown" for no such line (an open line not marked ready, one already acknowledged, or no file)."""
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
            if isinstance(r, dict) and r.get("text") == text and r.get("at") == at and (r.get("done") is not None or r.get("ready") is not None):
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
    """The chat page's own removal of an OPEN line whose answer is in the chat (chatanswer.py): the line whose text and `at` match, that is not done, not
    marked ready and names no board item, is removed, under the CLI's lock, the file replaced whole, and one `answered` line goes to motion.log.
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
                    and r.get("done") is None and r.get("ready") is None and not r.get("item")):
                hit = k
                break
        if hit is None:
            return "unknown"
        gone = rows.pop(hit)
        _write(root, session, {"v": 1, "lines": rows})
        _event(root, "answered", session, gone.get("text"), None)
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
