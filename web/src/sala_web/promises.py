"""The promise record: one small file per `[pre-answer]` reply to the owner in the chat (a `sala chat send --interim` too), opened in the same locked write as the reply's store line.

A promise is the reply that says "I am on it". It is one record, opened with that reply and never by a guess from the transcript later. The panel of the chat
(promiserows.py) is a view of the open records. Only a promise to be answered IN THE CHAT is one: a reply to other sessions, or of a session that has no chat screen,
opens none (chatstore.write_reply), and an open record of that kind made before this rule is voided (`void_outside`).

WHAT A ROW MEANS: an answer still owed in the chat, nothing else. `[pre-answer]` says the reply promises one, such as a cause to find, a lookup or a text to write; `[answer]` says
everything owed in the chat is in the reply, even when work goes on. Work on a board item is followed there and keeps no chat row open, and closing an item changes no record.
Only the written label opens a record: the count of background work at the Stop (`bg`, replyclass.py) never does.

CHAINS. A promise made by an interim send that answers others (`--to`) lists them in `after`: what was owed is now owed
by it. A record and those it continues are one row (promiserows.py), and closing it by an answer closes them with it,
whether or not the chat ever showed the newer promise. Naming only an older one leaves the newer one owed.

CLOSING. Three things close a record, and time is none of them:
  shown               the chat drew the reply that names the record in its `kept` mark (promisewatch.reconcile): an answer, or a `sala chat send --to`
                      with `--interim`, whose own open record then holds what is still owed
  settled             someone named the drawn reply that answered it, for an answer with no mark (`settle`: sala chat settle)
  purged_on_request   the owner asked for the row to go (`remove`: sala chat remove); it never comes back
"Drew" is the page's own report, the delivered log (`drawn`). A reply that is stored, held back or unread by the page is not drawn, and closes nothing.

Shape. A record is <state>/chat-record/promises/<session stem>.<seq>.json, one JSON object:
  id         the store line's id (`r:<session>:<seq>`), fixed for life
  session    the session name the reply was written under
  sid        the stem the line was stored under (the session's id when it has a registry row)
  reply_id   the store line's id (the same as `id`: the record is the line's promise)
  opened_at  the line's time, in milliseconds
  text       the reply's first clause (`clause_of`)
  asked      the owner's message that started the turn the reply came of: {id (its store line), ts, title (his own words)}; absent when his message did not start it
             or none is stored. `mid` is added when the transcript's copy of it is known (the uuid the thread draws it under)
  after      the ids of the open promises the reply that made this one kept (CHAINS); absent when it kept none
  item       the board item that tracks the request, when one does (promiselink.py); it changes no row of the panel
  state      "open", "closed", or "void" (the reply was refused, or `why` "not_in_chat")
  why        shown, settled, purged_on_request; not_in_chat or test of a void one
  closed_by  the chat message that showed the answer, or "owner" (purged_on_request)
  closed_at  milliseconds
  alert      only of an overdue one (promisewatch.py): {state "due" | "sent" | "failed", tries, next, since}

The reply comes first. `chatstore.append` writes the line, then calls `open_for` under the same lock: the record is written whole (a temporary file, then a rename; a
failed write removes its temporary file). The chat reply is never lost because of the record. When the record cannot be written (folder missing or not writable, disk
full) the line stays and the failure is logged once with the reply id; a line with no record is the visible sign of it, and a crash between the two writes leaves the
same state. A record never names a line that was not stored, so a later line never meets a record of another id. The file name carries the number, so a repeated open
of one id is one file, and a record that is closed stays closed."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
from pathlib import Path

from . import chatrecord as RC

DIR_NAME = "promises"
OPEN, VOID, CLOSED = "open", "void", "closed"
SHOWN, SETTLED, REMOVED = "shown", "settled", "purged_on_request"      # why a record is closed: these three and no other
NOT_IN_CHAT = "not_in_chat"      # why an open record was voided (`void_outside`)
TEST = "test"      # why an open record was voided (chatstore.mark_test); `restore_for` opens it again
OWNER = "owner"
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
    """Write the open record of the reply `line` (the dict `append` has just stored). Opening the same id twice is one record, left as it stands: a closed one is not opened again. A clause that cannot be made is "" and the record is written all the same: the promise is the reply, not its summary."""
    if line.get("test"):      # a test's reply leaves no answer waiting
        return
    try:
        text = clause_of(line.get("body") or "")
    except Exception:      # noqa: BLE001 - the summary is a nicety; the record is not held back by it
        text = ""
    try:
        asked = _asked(root, session, line, stem)
    except Exception:      # noqa: BLE001 - the same for the words of the request
        asked = None
    item = asked.pop("item", "") if asked else ""
    after = line.get("kept") or []
    path = _path(root, session, line["seq"])
    had = get(root, session, line["seq"])
    if had is not None and had.get("id") == line["id"] and had.get("sid") == stem:      # another `sid`: the name went to another session, whose lines count from one again
        return
    rec = {"id": line["id"], "session": session, "sid": stem, "reply_id": line["id"], "opened_at": line["ts"], "text": text, "state": OPEN if line.get("status") == "ok" else VOID, **({"after": after} if after else {}), **({"asked": asked} if asked else {}), **({"item": item} if item else {})}
    _write(path, rec)


def void_for(root: Path, session: str, ref: str, why: str = "") -> None:
    """Void the record of the reply `ref`, when there is one that is open. A reply with no record changes nothing."""
    try:
        seq = int(ref.rsplit(":", 1)[1])
    except (ValueError, IndexError, AttributeError):
        return
    rec = get(root, session, seq)
    if rec is not None and rec.get("state") == OPEN:
        _write(_path(root, session, seq), {**rec, "state": VOID, **({"why": why} if why else {})})


def restore_for(root: Path, session: str, line: dict, stem: str, opens: bool) -> bool:
    """Undo `void_for(..., TEST)` for the reply `line`: its record is open again. With no record and `opens`, one is
    opened as `open_for` does. True when a record is open now that was not."""
    path, rec = _path(root, session, line["seq"]), get(root, session, line["seq"])
    if rec is None or rec.get("sid") != stem:
        if opens:
            open_for(root, session, line, stem)
        return opens

    def reopen(r):
        if r.get("state") != VOID or r.get("why") != TEST:
            return False
        r["state"] = OPEN
        del r["why"]
    return update(root, path, reopen) is not None


def _unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def clause_of(text: str) -> str:
    """The first clause of a reply, the row's words when the asking message has none: the label, the owner's mark and the markers at the end taken off, up to the first
    sentence end or line break, cut by stripproject.head_of (never inside a word or a Hangul syllable). "" when nothing is left."""
    from . import chatturns as CT, stripproject as SP
    body = _MARK.sub("", CT.split_label(CT.strip_markers(text))[1], count=1).strip()
    return SP.head_of(_CLAUSE_END.split(body, maxsplit=1)[0].strip()) if body else ""


def _asked(root: Path, session: str, line: dict, stem: str) -> dict | None:
    """The owner's message that started the turn of the reply `line`: his last one stored before it, when it is what started the turn (chatstore.origin_of). None for a turn
    something else started: his last message is then another matter, and two promises made in such turns are not one request. A sent line (`sala chat send`) also has none after a turn_end with no input line behind it (a blocked Stop's too).
    Called under the store's append lock."""
    from . import chatstore as CS, promiselink as PL, stripproject as SP
    before, sent = [], False
    for r in CS._raw(root, session, stem=stem):
        if r.get("id") == line["id"]:
            sent = r.get("src") == "send"
            break
        before.append(r)
    if CS.origin_of(before) != "human" or (sent and CS.turn_ended(before)):
        return None
    tests = CS.marked_ids(CS._raw(root, session, stem=stem))
    found = [r for r in CS.taken_up(before)
             if r.get("from") == "user" and isinstance(r.get("body"), str) and r["id"] not in tests]
    return {"id": found[-1]["id"], "ts": found[-1].get("ts"), "title": SP.title_of(found[-1]["body"]), "item": PL.item_in(found[-1]["body"])} if found else None


def fill_asked(root: Path, name: str, tried: set) -> int:
    """Give each open record of session `name` that has no `asked` the one `open_for` would have written, read from its own stored turn: the records opened before
    records carried it. A record whose line is not in the store, or whose turn his message did not start, stays as it is (`tried`: not read again). Returns how many."""
    from . import chatstore as CS
    filled = 0
    for path, rec in open_of(root, name):
        if rec.get("asked") or rec["id"] in tried:
            continue
        tried.add(rec["id"])
        try:
            rows = CS._raw(root, rec["session"], stem=rec["sid"])
            asked = _asked(root, rec["session"], {"id": rec["id"]}, rec["sid"]) if any(r.get("id") == rec["id"] for r in rows) else None
        except Exception:      # noqa: BLE001 - the record stays without its request: its row says less
            continue
        if not asked:
            continue
        item = asked.pop("item", "")

        def note(r, asked=asked, item=item):
            if r.get("state") != OPEN:
                return False
            r.update(asked=asked, **({"item": item} if item else {}))
        filled += update(root, path, note) is not None
    return filled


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


def close(root: Path, path: Path, why: str, now_ms: int, closed_by: str) -> bool:
    """Close an open record once; False when it was not open (a second close changes nothing). Raises ValueError for a `why` that closes nothing.
    An answer closes the open records this one continues too (CHAINS), them first: a stop in between leaves this one
    open and the next round closes it."""
    if why not in (SHOWN, SETTLED, REMOVED):
        raise ValueError(f"not a reason to close a promise: {why!r}")
    if why != REMOVED:      # `remove` takes its whole row itself
        found = entries(root)
        rec = next((r for p, r in found if p == path), {})
        if rec.get("state") == OPEN:
            for p in _continued(found, rec):
                _end(root, p, CLOSED, why, now_ms, closed_by=closed_by)
    return _end(root, path, CLOSED, why, now_ms, closed_by=closed_by)


def _continued(found: list[tuple[Path, dict]], rec: dict) -> list[Path]:
    """The paths of the records `rec` continues, directly or through others (`after`), of its own `sid`."""
    by_id = {r["id"]: (p, r) for p, r in found if r.get("sid") == rec.get("sid")}
    out, todo, seen = [], list(rec.get("after") or []), {rec.get("id")}
    while todo:
        i = todo.pop()
        if i in by_id and i not in seen:
            seen.add(i)
            out.append(by_id[i][0])
            todo += by_id[i][1].get("after") or []
    return out


def _end(root: Path, path: Path, state: str, why: str, now_ms: int, **more) -> bool:
    def change(rec):
        if rec.get("state") != OPEN:
            return False
        rec.update(state=state, why=why, closed_at=int(now_ms), **more)
        return True
    return update(root, path, change) is not None


def drawn(root: Path, name: str) -> dict[str, float]:
    """{message id: when the page reported it, epoch seconds} of the replies the chat has drawn of session `name`, under any name it had (the delivered log's own lines). An id
    is the store line's or the transcript copy's, whichever the thread drew. What is not here is not in the chat, as far as anyone can tell."""
    from . import chatrendered as RN, chatstore as CS, sessionref as SR
    stems = CS.stems_of(root, name)
    return RN.drawn(root, lambda who: CS._safe_stem(who) in stems or any(SR.names_id(s, who) for s in stems))


def is_answer(d: dict) -> bool:
    """Whether the store line `d` is a reply that can answer a promise in the chat: the session's own words to the owner, not refused, and not itself a promise."""
    return d.get("kind") == "text" and d.get("from") != "user" and d.get("to") == "user" and d.get("status") == "ok" and d.get("label") != "pre-answer"


def _open_record(root: Path, record_id: str) -> tuple[Path, dict] | str:
    """The open record `record_id` as (path, record), else why there is none."""
    hits = [(p, r) for p, r in entries(root) if r["id"] == record_id]
    if not hits:
        return "no such record"
    return next(((p, r) for p, r in hits if r.get("state") == OPEN), "the record is not open")


def settle(root: Path, record_id: str, mid: str, now_ms: int, transcripts=()) -> str:
    """Close the open record `record_id` by naming the reply `mid` that answered it (`why: "settled"`), for an answer with no `kept` mark, which no rule can find. `mid` is an
    id `sala chat log` prints: a store line's, or that of the reply's copy in one of `transcripts` (the session's conversation files, newest first). Refused: a reply
    the chat has not drawn (held back, or not reached yet), a `[pre-answer]`, one older than the promise, and one that can be found in neither. "" when closed, else why not."""
    from . import chatrendered as RN, chatstore as CS
    hit = _open_record(root, record_id)
    if isinstance(hit, str):
        return hit
    path, rec = hit
    name, since = str(rec.get("session") or ""), rec.get("opened_at") or 0
    if RN.fold(mid) not in drawn(root, name):
        return "that reply is not shown in the chat: get it into the chat first, then name the id `sala chat log` prints for it"
    line = next((d for d in CS.lines(root, name, archive=True) if d.get("id") == mid), None)
    got = None if line is None else (line.get("ts") or 0, "" if is_answer(line) else "that message is no answer to the owner (an interim reply, a refused one or not a reply)")
    if got is None:
        got = _in_transcripts(transcripts, mid)
    if got is None:
        return "that reply is found in neither the chat record nor the session's conversation"
    at, no = got
    if no:
        return no
    if at < since:
        return "that reply is older than the promise"
    return "" if close(root, path, SETTLED, now_ms, mid) else "the record is not open"


def _in_transcripts(paths, uuid: str) -> tuple[int, str] | None:
    """(when it was written in ms, why it is no answer or "") of the reply `uuid` in the first of `paths` that holds it; None when none does."""
    from . import chatturns as CT
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for raw in f:
                    if uuid not in raw:
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(d, dict) or d.get("uuid") != uuid:
                        continue
                    r = CT.reply_of(d, False)
                    if r is None or CT.split_label(r["text"])[0] == "pre-answer":
                        return 0, "that message is no answer to the owner (an interim reply or not a reply)"
                    return r["ts"] or 0, ""
        except OSError:
            continue
    return None


def remove(root: Path, record_id: str, now_ms: int) -> str:
    """Take a row off the panel because the owner asked for it (`why: "purged_on_request"`): the open record `record_id` and the other open ones of its row, which are
    those of the same message of his and of the same chain (CHAINS). A removed record stays closed. "" when done, else why not."""
    hit = _open_record(root, record_id)
    if isinstance(hit, str):
        return hit
    path, rec = hit
    mine = [(p, r) for p, r in entries(root) if r.get("state") == OPEN and r.get("sid") == rec.get("sid")]

    def keys(r):
        return {r["id"], *(r.get("after") or []), (r.get("asked") or {}).get("id")} - {None}

    row, found = [path], keys(rec)
    while more := [(p, r) for p, r in mine if p not in row and keys(r) & found]:
        for p, r in more:
            row.append(p)
            found |= keys(r)
    done = [close(root, p, REMOVED, now_ms, OWNER) for p in row]
    return "" if done[0] else "the record is not open"


def void_outside(root: Path, name: str, now_ms: int) -> int:
    """Void (`why: "not_in_chat"`) each open record that promises the owner nothing in the chat of session `name`: one of another session, and one whose store line went to
    other sessions. They were opened before `chatstore.write_reply` left them out. Nothing is voided when `name` is no session the registry knows (a wrong setting says
    nothing about the others), nor a record whose line is not found. Returns how many."""
    from . import chatstore as CS, sessionref as SR
    if SR.find(CS._registry_rows(root), name) is None:
        return 0
    open_ones = [(p, r) for p, r in entries(root) if r.get("state") == OPEN]
    if not open_ones:
        return 0
    stems = CS.stems_of(root, name)
    mine = [(p, r) for p, r in open_ones if r.get("sid") in stems]
    out = [p for p, r in open_ones if r.get("sid") not in stems]
    if mine:
        to = {d["id"]: d.get("to") for d in CS.lines(root, name)}
        out += [p for p, r in mine if to.get(r["id"], "user") != "user"]
    return sum(_end(root, p, VOID, NOT_IN_CHAT, now_ms) for p in out)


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
    """`entries` of one session, whatever it was called when each was opened (chatstore.stems_of)."""
    from . import chatstore as CS
    stems = CS.stems_of(root, session)
    return [(p, r) for p, r in entries(root) if r.get("sid") in stems]


def open_of(root: Path, name: str) -> list[tuple[Path, dict]]:
    return [(p, r) for p, r in of_session(root, name) if r.get("state") == OPEN]


def answered(rows: list[dict], records: list[dict]) -> dict[str, list[dict]]:
    """{record id: the store lines (oldest first) of the replies that name it in their `kept` mark}; `rows`: the session's store lines (chatstore.lines). A reply
    counts when it is an answer (`is_answer`), or a send, interim ones too: its `--to` hands the debt to the promise the interim send opens."""
    want = {r["id"] for r in records}
    out: dict[str, list[dict]] = {}
    for d in rows:
        if d.get("kept") and is_answer({**d, "label": None} if d.get("src") == "send" else d):
            for i in d["kept"]:
                if i in want:
                    out.setdefault(i, []).append(d)
    return out
