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

There is no derived "Reply ready" row: every reply of the session shows in the chat (chatthread.py), so no reply waits for a row to let it in.
"""

from __future__ import annotations

from . import chatturns as CT
from . import motion as MO
from . import outbox as OB

ASKED_MAX_MS = 30 * 60 * 1000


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
