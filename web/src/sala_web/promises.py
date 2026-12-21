"""The promise record: one small file per `[pre-answer]` reply, opened in the same locked write as the reply's store line.

A promise is the reply that says "I am on it". It is one record, opened with that reply and never by a guess from the transcript later. Nothing reads these records
yet; a later change closes one only when the answer shows in the chat.

Shape. A record is <state>/chat-record/promises/<session stem>.<seq>.json, one JSON object:
  id         the store line's id (`r:<session>:<seq>`), fixed for life
  session    the session name the reply was written under
  sid        the stem the line was stored under (the session's id when it has a registry row)
  reply_id   the store line's id (the same as `id`: the record is the line's promise)
  opened_at  the line's time, in milliseconds
  text       the reply's first clause (`chatledger.clause_of`)
  state      "open", or "void" when the reply was refused

One transaction. `chatstore.append` calls `open_for` under the lock the line is written under, before the line: the record is written whole (a temporary file, then a
rename), and when the line's write then fails the record is taken away again. So a failed write leaves neither; a record whose line never came (the process dying
between the two writes) is the one state a crash can leave, and it is told by its reply_id missing from the store. The file name carries the number, so a repeated open
of one id rewrites one file and never makes a second record."""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import chatrecord as RC

DIR_NAME = "promises"
OPEN, VOID = "open", "void"


def _dir(root: Path) -> Path:
    return Path(root) / RC.DIR_NAME / DIR_NAME


def _path(root: Path, session: str, seq: int) -> Path:
    from . import chatstore as CS      # the stem rule lives there; imported here because chatstore imports this module
    return _dir(root) / f"{CS._stem(session)}.{int(seq)}.json"


def _write(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(tmp, path)


def get(root: Path, session: str, seq: int) -> dict | None:
    """The record of the reply `r:<session>:<seq>`, or None."""
    try:
        return json.loads(_path(root, session, seq).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def all_records(root: Path) -> list[dict]:
    """Every record, oldest id first by file name. A file that does not read is skipped."""
    out = []
    try:
        names = sorted(n for n in os.listdir(_dir(root)) if n.endswith(".json"))
    except OSError:
        return []
    for n in names:
        try:
            out.append(json.loads((_dir(root) / n).read_text("utf-8")))
        except (OSError, ValueError):
            continue
    return out


def open_for(root: Path, session: str, line: dict, stem: str):
    """Write the open record of the reply `line` (the dict `append` is about to store). Returns the undo that takes it away again. Opening the same id twice is one
    record. A clause that cannot be made is "" and the record is written all the same: the promise is the reply, not its summary."""
    from . import chatledger as CL      # chatledger imports chatstore, so it is imported when used
    try:
        text = CL.clause_of(line.get("body") or "")
    except Exception:      # noqa: BLE001 - the summary is a nicety; the record is not held back by it
        text = ""
    path = _path(root, session, line["seq"])
    rec = {"id": line["id"], "session": session, "sid": stem, "reply_id": line["id"], "opened_at": line["ts"], "text": text, "state": OPEN if line.get("status") == "ok" else VOID}
    _write(path, rec)
    return lambda: _unlink(path)


def void_for(root: Path, session: str, ref: str):
    """Void the record of the reply `ref`, when there is one that is open. Returns the undo that opens it again, or None when nothing changed."""
    try:
        seq = int(ref.rsplit(":", 1)[1])
    except (ValueError, IndexError, AttributeError):
        return None
    path = _path(root, session, seq)
    rec = get(root, session, seq)
    if rec is None or rec.get("state") != OPEN:
        return None
    _write(path, {**rec, "state": VOID})
    return lambda: _write(path, rec)


def _unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass
