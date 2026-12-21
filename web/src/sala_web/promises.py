"""The promise record: one small file per `[pre-answer]` reply, opened in the same locked write as the reply's store line.

A promise is the reply that says "I am on it". It is one record, opened with that reply and never by a guess from the transcript later. The panel of the chat
(promiserows.py) is a view of the open records; a record closes only when the answer shows in the chat, or, when no report of the drawing came for the fallback time, when the record holds that answer (promisewatch.py).

Shape. A record is <state>/chat-record/promises/<session stem>.<seq>.json, one JSON object:
  id         the store line's id (`r:<session>:<seq>`), fixed for life
  session    the session name the reply was written under
  sid        the stem the line was stored under (the session's id when it has a registry row)
  reply_id   the store line's id (the same as `id`: the record is the line's promise)
  opened_at  the line's time, in milliseconds
  text       the reply's first clause (`clause_of`)
  asked      the owner's message the reply answered, when the store holds one before it: {id (its store line), ts, title (his own words)}; `mid` is added when
             the transcript's copy of it is known (the uuid the thread draws it under)
  state      "open", "void" when the reply was refused, or "closed"
  closed_by  the chat message that showed the answer (why "shown"); absent for a timeout
  why        "shown" or "timeout"
  closed_at  milliseconds
  alert      only of a timeout: {state "due" | "sending" | "sent" | "failed", tries, next}

The reply comes first. `chatstore.append` writes the line, then calls `open_for` under the same lock: the record is written whole (a temporary file, then a rename; a
failed write removes its temporary file). The chat reply is never lost because of the record. When the record cannot be written (folder missing or not writable, disk
full) the line stays and the failure is logged once with the reply id; a line with no record is the visible sign of it, and a crash between the two writes leaves the
same state. A record never names a line that was not stored, so a later line never meets a record of another id. The file name carries the number, so a repeated open
of one id rewrites one file and never makes a second record."""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import json
import os
import re
from pathlib import Path

from . import chatrecord as RC

DIR_NAME = "promises"
OPEN, VOID, CLOSED = "open", "void", "closed"
SHOWN, FROM_RECORD, SETTLED = "shown", "record", "settled"
_MARK = re.compile(r"^\s*\[for [^\]\n]{1,40}\][ \t]*:?[ \t]*", re.I)
_CLAUSE_END = re.compile(r"(?<=[.!?\u3002])\s|\n")


def _dir(root: Path) -> Path:
    return Path(root) / RC.DIR_NAME / DIR_NAME


def _path(root: Path, session: str, seq: int) -> Path:
    from . import chatstore as CS      # the stem rule lives there; imported here because chatstore imports this module
    return _dir(root) / f"{CS._stem(session)}.{int(seq)}.json"


def _write(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, (json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, path)
    except BaseException:
        _unlink(tmp)      # no orphan temporary file after a failed write
        raise


def get(root: Path, session: str, seq: int) -> dict | None:
    """The record of the reply `r:<session>:<seq>`, or None."""
    try:
        return json.loads(_path(root, session, seq).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def all_records(root: Path) -> list[dict]:
    """Every readable record, oldest id first by file name."""
    return [r for _, r in entries(root)]


def open_for(root: Path, session: str, line: dict, stem: str):
    """Write the open record of the reply `line` (the dict `append` has just stored). Opening the same id twice is one record. A clause that cannot be made is "" and the record is written all the same: the promise is the reply, not its summary."""
    try:
        text = clause_of(line.get("body") or "")
    except Exception:      # noqa: BLE001 - the summary is a nicety; the record is not held back by it
        text = ""
    try:
        asked = _asked(root, session, line, stem)
    except Exception:      # noqa: BLE001 - the same for the words of the request
        asked = None
    path = _path(root, session, line["seq"])
    rec = {"id": line["id"], "session": session, "sid": stem, "reply_id": line["id"], "opened_at": line["ts"], "text": text, "state": OPEN if line.get("status") == "ok" else VOID, **({"asked": asked} if asked else {})}
    _write(path, rec)


def void_for(root: Path, session: str, ref: str) -> None:
    """Void the record of the reply `ref`, when there is one that is open. A reply with no record changes nothing."""
    try:
        seq = int(ref.rsplit(":", 1)[1])
    except (ValueError, IndexError, AttributeError):
        return
    rec = get(root, session, seq)
    if rec is not None and rec.get("state") == OPEN:
        _write(_path(root, session, seq), {**rec, "state": VOID})


def _unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def clause_of(text: str) -> str:
    """The first clause of a reply, the row's words when the asking message has none: the label and the owner's mark taken off, up to the first sentence end or line
    break, cut by stripproject.head_of (never inside a word or a Hangul syllable). "" when nothing is left."""
    from . import chatturns as CT, stripproject as SP
    body = _MARK.sub("", CT.split_label(text)[1], count=1).strip()
    return SP.head_of(_CLAUSE_END.split(body, maxsplit=1)[0].strip()) if body else ""


def _asked(root: Path, session: str, line: dict, stem: str) -> dict | None:
    """The owner's last message stored before the reply `line`, or None. Called under the store's append lock."""
    from . import chatstore as CS, stripproject as SP
    found = None
    for r in CS._raw(root, session, stem=stem):
        if r.get("id") == line["id"]:
            break
        if r.get("kind") == "text" and r.get("from") == "user" and isinstance(r.get("body"), str):
            found = r
    return None if found is None else {"id": found["id"], "ts": found.get("ts"), "title": SP.title_of(found["body"])}


@contextlib.contextmanager
def locked(root: Path):
    """One writer at a time for the changes after a record was opened (close, alert state)."""
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    fd = os.open(d / ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def update(root: Path, path: Path, change) -> dict | None:
    """Read the record at `path` under the lock, let `change(rec)` edit it (it returns False to leave it) and write it whole; the written record, else None."""
    with locked(root):
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if change(rec) is False:
            return None
        _write(path, rec)
        return rec


def close(root: Path, path: Path, why: str, now_ms: int, closed_by: str = "") -> bool:
    """Close an open record once; False when it was not open (a second close changes nothing)."""
    def change(rec):
        if rec.get("state") != OPEN:
            return False
        rec.update(state=CLOSED, why=why, closed_at=int(now_ms))
        if closed_by:
            rec["closed_by"] = closed_by
        return True
    return update(root, path, change) is not None


def _drawn_reply(root: Path, rec: dict, mid: str) -> bool:
    """Whether the delivered log holds `mid` as a reply drawn to the record's session at or after the record opened (the id `sala chat log` prints)."""
    from . import chatrendered as RN, chatstore as CS
    for name in (RN.LOG_NAME + ".1", RN.LOG_NAME):
        try:
            lines = (Path(root) / name).read_text("utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            cols = line.split("\t")
            if len(cols) >= 4 and cols[2] == mid and cols[3] == "assistant" and CS.write_stem(Path(root), cols[1]) == rec.get("sid"):
                if datetime.datetime.fromisoformat(cols[0]).timestamp() >= (rec.get("opened_at") or 0) // 1000:
                    return True
    return False


def settle(root: Path, record_id: str, mid: str, now_ms: int) -> str:
    """Close the open record `record_id` by naming the chat message `mid` that answered it (`why: "settled"`): for an answer that carried no `kept` mark, which no rule
    can find. `mid` is a reply to the owner stored after the promise, or the id of one the delivered log holds. "" when closed, else why it was refused."""
    from . import chatstore as CS
    hit = next(((p, r) for p, r in entries(root) if r["id"] == record_id), None)
    if hit is None:
        return "no such record"
    path, rec = hit
    if rec.get("state") != OPEN:
        return "the record is not open"
    later = mid != rec.get("reply_id") and any(
        d.get("id") == mid and d.get("kind") == "text" and d.get("from") != "user" and d.get("to") == "user" and d.get("status") == "ok" and d.get("ts", 0) >= (rec.get("opened_at") or 0)
        for d in CS.lines(root, str(rec.get("session") or "")))
    if not later and not _drawn_reply(root, rec, mid):
        return "that message is not an answer in the chat record: no reply to the owner with this id after the promise"
    return "" if close(root, path, SETTLED, now_ms, mid) else "the record is not open"


def entries(root: Path) -> list[tuple[Path, dict]]:
    """(path, record) of every readable record file."""
    out = []
    for p in sorted(_dir(root).glob("*.json")):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and isinstance(rec.get("id"), str):
            out.append((p, rec))
    return out


def of_session(root: Path, session: str) -> list[tuple[Path, dict]]:
    """`entries` of one session, by the stem its lines are stored under: its registry id (kept through a rename), else its name's own stem (a record made before it had one)."""
    from . import chatstore as CS
    stems = {CS.write_stem(Path(root), session), CS._stem(session)}
    return [(p, r) for p, r in entries(root) if r.get("sid") in stems]


def open_of(root: Path, name: str) -> list[tuple[Path, dict]]:
    return [(p, r) for p, r in of_session(root, name) if r.get("state") == OPEN]


def answered(rows: list[dict], records: list[dict]) -> dict[str, list[dict]]:
    """{record id: the store lines (oldest first) of the replies to the owner that carry its `kept` mark}; `rows`: the session's store lines (chatstore.lines)."""
    want = {r["id"] for r in records}
    out: dict[str, list[dict]] = {}
    for d in rows:
        if d.get("kind") == "text" and d.get("from") != "user" and d.get("to") == "user" and d.get("status") == "ok":
            for i in d.get("kept") or []:
                if i in want:
                    out.setdefault(i, []).append(d)
    return out
