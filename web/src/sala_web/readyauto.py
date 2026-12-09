"""The answer gate and the urgent mark, shared by the chat's causal rule (chatcausal.py) and the strip's projection (stripproject.py).

THE GATE (`last_is_open`, the owner's rule of Dec 7th): an answer is drawn at once only while the gate is OPEN, so that answers do not pile up in the chat. It
is open when the chat's last message is the owner's, or is a pre-answer, or the reply is urgent. Otherwise it is closed and the reply is held. A last message whose class is
not known (no record, an unreadable one, no transcript) leaves the gate open: an answer is never lost. The class of a reply is the Stop hook's record of its
turn (replyclass.py: the first record at or after the reply), or, with `cls`, the strip's own projection; `label_of` is the seam for the writer's own label.

THE URGENT MARK: the line opens with `[for <owner>] urgent: <reason>` (the hooks' convention), or it names a board item whose wait is a decision (`needs`) or a
due date (`due`) with an `expected_by` within the hour, as the board feed (board.py `wait_fields`) says; no other source is read.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from . import replyclass as RC

URGENT_WITHIN_S = 3600
RECORD_WITHIN_S = 300      # a reply's Stop record is written when its turn ends: seconds later, a minute at most with slow hooks
URGENT_WAITS = ("needs", "due")


def _urgent_re(owner: str) -> re.Pattern:
    """`[for <owner>] urgent: <reason>`, the owner's mark spelled as the chat view spells it (chatturns._mark_re: the name, "owner", "the owner")."""
    names = sorted((n for n in {owner.strip(), "owner", "the owner"} if n), key=len, reverse=True)
    return re.compile(r"\s*\[for (?:%s)\][ \t]*urgent[ \t]*:(.*)" % "|".join(re.escape(n) for n in names), re.I)


def label_of(turn) -> str | None:
    """The writer's own label of a turn ("pre-answer" or "answer"), when it wrote one. None for now: the label is a later stage; the facts decide."""
    return None


def urgent_mark(text: object, owner: str) -> bool:
    """Whether the first non-empty line opens `[for <owner>] urgent: <reason>` (the owner's own mark, no other name) with a reason of 3 or more non-space characters (the hooks' rule)."""
    first = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    m = _urgent_re(owner).match(first)
    return bool(m) and len(re.sub(r"\s", "", m.group(1))) >= 3


def ask_by(item_id: object, board_doc: object) -> int | None:
    """The time (epoch seconds) a board item's decision is wanted by, from the board feed: `expected_by` of an item whose `wait` is one of URGENT_WAITS.
    None for an item the feed does not hold, one with another wait or no date."""
    sessions = board_doc.get("sessions") if isinstance(board_doc, dict) else None
    for entry in sessions.values() if isinstance(sessions, dict) else []:
        for it in entry.get("items", []) if isinstance(entry, dict) else []:
            if isinstance(it, dict) and it.get("id") == item_id and it.get("wait") in URGENT_WAITS and isinstance(it.get("expected_by"), int):
                return it["expected_by"]
    return None


def row_urgent(row: dict, board_doc: object, now: float, owner: str) -> bool:
    """The row's own urgency: the mark on its line, or its item's ask-by within the hour (past counts)."""
    if urgent_mark(row.get("text"), owner):
        return True
    item = row.get("item")
    by = ask_by(item.get("id"), board_doc) if isinstance(item, dict) else None
    return by is not None and by - now <= URGENT_WITHIN_S


def last_is_open(last: dict | None, session_id: str, folder: Path | None = None, cls: Callable[[int], str | None] | None = None) -> bool:
    """Whether the chat's last message leaves the gate open (`last`: chatturns.last_message). The owner's message, a pre-answer and anything unknown do.
    `cls` (the causal rule, chatcausal.py): a function from the reply's time in ms to its class, "pre-answer" or "answer" (None: unknown), read from the strip's
    projection; given, it takes the place of the Stop hook's record. A `cls` that raises leaves the gate open, as any read error does."""
    if not isinstance(last, dict) or last.get("by") == "human":
        return True
    label = label_of(last.get("turn"))
    if label in RC.CLASSES:
        return label == "pre-answer"
    ts = last.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, int):
        return True
    if cls is not None:
        try:
            got = cls(ts)
        except Exception:
            return True
        return got != "answer"
    until = last.get("until")
    within = RECORD_WITHIN_S
    if isinstance(until, int) and not isinstance(until, bool):   # the next turn began: the record is of this turn, so before it started (the hook runs ahead of the next turn)
        within = min(within, max(0, until // 1000 + 1 - ts // 1000))
    rec = RC.first_at_or_after(session_id, ts // 1000, within, folder)
    return rec is None or rec["class"] == "pre-answer"


def gate_open(last: dict | None, session_id: str, row: dict, board_doc: object, now: float, owner: str, folder: Path | None = None) -> bool:
    """The answer gate for one ready row: open when the last chat message leaves it open (`last_is_open`) or the row is urgent (`row_urgent`)."""
    return last_is_open(last, session_id, folder) or row_urgent(row, board_doc, now, owner)
