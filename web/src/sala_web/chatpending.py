"""The strip's derived "On it" row: a message of the owner's that has no reply yet (GET /api/chat, chatpage.assemble).

sala adds this row itself, with no model call, and never stores it: it is worked out on each read from the turns the counts already read, so
nothing is written to the motion file (motion.py stays read-only apart from `confirm`).

THE RULE. The last turn the owner started (`Turn.by == "human"`, never a background task's notice) with no reply of text yet is "asked". One row at most
(only the last message can be unanswered), shaped like an open line of the session's own plus two fields:
  {"text": the message cut to one line (motion.MAX_CHARS), "at": the message's time in epoch seconds, "derived": "asked", "id": the message's uuid}
`id` is the page's redraw key part: the same message gives the same row on every poll. A turn the owner joined late (they spoke into a turn something else
started) is identified by the owner's own message, not by the turn's first line. The page draws it as it draws an open line (Working), by its text.

THE GUARD. An interrupt, or a `!` command, leaves an owner's turn with no reply for good (chatturns.build_turns, `stopped`), so a turn with no reply is
not enough. The row is shown only while

  - the session is busy (it is working on the message), and
  - the message is at most ASKED_MAX_MS old (30 minutes: a busy session with no reply after that is no longer "on" this message as far as the strip can
    tell, and a row that stays for hours is worse than none), and
  - no line of the session's own was set at or after the message's second: a real line covers the message and the derived one goes.

CASE B: a reply is ready and no "Reply ready" row (`unmarked` and `ready_row`, below).
"""

from __future__ import annotations

from . import chatturns as CT
from . import motion as MO
from . import outbox as OB

ASKED_MAX_MS = 30 * 60 * 1000
READY_MAX_MS = 24 * 3600 * 1000
READY_KINDS = ("task", "session")   # the turns whose reply the owner waits for: a background task's or a subagent's notice, another session's message


def asked(turns: list) -> dict | None:
    """The owner's last unanswered message among `turns`: {"uuid", "ts" (ms), "text" (one line)}, or None. No guard here (see `row`)."""
    last = next((t for t in reversed(turns) if t.by == "human" and not t.task), None)
    if last is None or last.user is None or any(r["text"] for r in last.replies):
        return None
    uuid = last.user.get("uuid") or last.uuid
    ts = last.user.get("ts") or last.start_ts
    raw = last.user.get("text") or ""
    if raw.lstrip().startswith(OB.READY_TAP):   # a tap on a ready row is the page's own turn (new shape or old), never a message of the owner's that waits for an answer: no row
        return None
    text = CT._clip(raw, MO.MAX_CHARS)
    if not uuid or not ts or not text:
        return None
    return {"uuid": uuid, "ts": ts, "text": text}


def row(ask: dict | None, busy: bool, lines: list[dict], now_ms: int) -> dict | None:
    """The derived row for `ask` (what `asked` found), or None when the guard (module docstring) drops it."""
    if ask is None or not busy or now_ms - ask["ts"] > ASKED_MAX_MS:
        return None
    if any(x["at"] >= ask["ts"] // 1000 for x in lines):
        return None
    return {"text": ask["text"], "at": ask["ts"] // 1000, "derived": "asked", "id": ask["uuid"]}


# ---------- case B: a reply ready for the owner with no "Reply ready" row ----------
#
# THE RULE. A reply of a turn something else started is held back from the chat thread unless it carries the owner's mark (chatthread.py, rule 4); the
# "Reply ready" row, which the session sets with `sala motion ready`, is how the owner lets it in. A session that forgets the command leaves the reply
# invisible. The newest turn of the transcript holds a reply ready (`unmarked`) when ALL of these hold, read from the shape of the record alone:
#
#   - it is the LAST turn of the transcript and something else started it (`Turn.by == "other"`; not the owner's, not one the owner spoke into): once the
#     owner wrote anything after it, the owner has moved on and no row is made. Only the newest turn gets a row (at most one row);
#   - what started it is a background task's notice or another session's message (READY_KINDS): a line sala typed, a hook, a board line or anything
#     unknown is no thing whose answer the owner waits for, and its reply makes no row;
#   - the turn ended with a reply of text (`open` is false), and that reply (the turn's last) does not carry the owner's mark with words after it
#     (such a reply is in the chat already). A reply that is only the mark says nothing and makes no row.
#
# THE GUARD (`ready_row`). The row is shown only while the session is not busy (a turn still running, or a hook that may send the turn back for one more
# reply, makes no row), the reply is at most READY_MAX_MS old, and no line of the session's own points at the turn already: a `ready` or a `done` line
# whose first reply at or after its time is a reply of this turn (chatpage.marked_uuids). A tap on the row sends the session a turn (outbox.READY_TAP); that turn
# is the newest, so the reply is no longer the last turn's and the row is not made again.
#
# THE ROW is shaped as a real ready line, which the page draws as one ("Reply ready", pressed to ask the session for the answer):
#   {"text": the reply cut to one line (motion.MAX_CHARS), "at": the reply's second, "ready": the same, "derived": "ready", "id": the reply's uuid}
# `id` is the same on every poll for the same reply. No model call; nothing is stored.

def unmarked(turns: list, owner: str) -> dict | None:
    """The newest turn's reply when it is a reply ready (the rule above): {"uuid", "ts" (ms), "text" (one line), "uuids" (every reply of the turn)}, or
    None. No guard here (see `ready_row`)."""
    t = turns[-1] if turns else None
    if t is None or t.by != "other" or t.open or not t.src or t.src.get("kind") not in READY_KINDS:
        return None
    last = next((r for r in reversed(t.replies) if r["text"]), None)
    if last is None or not last["uuid"] or not last["ts"]:
        return None
    mark = CT._mark_re(owner)
    words = mark.sub("", last["text"], count=1).strip()
    if mark.match(last["text"]) or not words:
        return None   # marked with words: the chat has it already; a mark alone says nothing
    return {"uuid": last["uuid"], "ts": last["ts"], "text": CT._clip(words, MO.MAX_CHARS), "uuids": frozenset(r["uuid"] for r in t.replies if r["uuid"])}


def ready_row(rep: dict | None, busy: bool, marked: set[str], now_ms: int) -> dict | None:
    """The derived row for `rep` (what `unmarked` found; `marked`: the reply uuids the session's own ready and done lines point at), or None when the guard
    (the rule above) drops it."""
    if rep is None or busy or now_ms - rep["ts"] > READY_MAX_MS or marked & rep["uuids"]:
        return None
    return {"text": rep["text"], "at": rep["ts"] // 1000, "ready": rep["ts"] // 1000, "derived": "ready", "id": rep["uuid"]}
