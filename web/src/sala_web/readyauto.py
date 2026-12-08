"""A "Reply ready" row of the chat session is sent to the session by sala itself, with no tap.

The owner's tap on a ready row sends the session a turn (outbox.READY_TAP, tapReady in static/app.js, `POST /api/outbox/<name>` with `reply`
{text, at, ready}); the session answers it from live reads and the row leaves the list once the session has read the turn. This module is the
decision of doing the same by itself: which row, when. The delivery is the tap's own (readyloop.py `_ready_auto_tick` calls the outbox path the tap
uses, with the text `outbox.ready_tap_text` makes), so the session gets the same words and the row leaves the same way.

THE RULES (`pick`), in the order they are asked:
  - one row at a time, oldest ready first: no row is sent while a tap's turn (the owner's or this module's) is still waiting to be read;
  - exactly once per row: a row is identified by `row_key` (its ready time, its time and its text); a row whose key the marker file holds is never
    sent, whatever became of the turn (a cancelled or failed one is not sent again either: the row is then a plain ready row for the owner's tap);
  - a row that already has a turn of the outbox, in any state (the owner tapped it), counts as sent and is marked, never sent again;
  - a row that became ready before the marker file was made (the first cycle of this feature on this machine) is left for the owner's tap, so
    that switching it on does not send the whole old list;
  - the row is sent only while the session is idle (the caller's check: the session is live, has its pane, and runs no turn and no dialog);
  - the answer gate (`gate_open`, the owner's rule of Dec 7th): a row is sent only while the gate is OPEN, so that answers do not pile up in the chat. It
    is open when the chat's last message is the owner's, or is a pre-answer, or the row is urgent. Otherwise it is closed and the row stays a ready row
    for his own tap. A last message whose class is not known (no record, an unreadable one, no transcript) leaves the gate open: an answer is never lost.
    The class of a reply is the Stop hook's record of its turn (replyclass.py: the first record at or after the reply), and `label_of` is the seam for the
    writer's own label. Urgent: the line opens with `[for <owner>] urgent: <reason>` (the hooks' convention), or it names a board item whose wait is a
    decision (`needs`) or a due date (`due`) with an `expected_by` within the hour, as the board feed (board.py `wait_fields`) says; no other source is read.

THE MARKER FILE, `<state dir>/ready-auto.json`: {"since": <epoch s>, "sent": {<row_key>: <epoch s>}}, written whole to a temporary file and renamed
into place, so a restart or a second cycle reads what the first one wrote. A key stays 14 days (a row that old has long left the list), at most MAX_KEYS.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Callable

from . import replyclass as RC

KEEP_S = 14 * 86400
MAX_KEYS = 500


def row_key(row: dict) -> str:
    """The identity of a ready row: the same on every poll of the same row, another for another line or another ready time."""
    digest = hashlib.sha256(str(row.get("text", "")).encode("utf-8")).hexdigest()[:16]
    return f"{row.get('ready')}:{row.get('at')}:{digest}"


class Marker:
    """The rows already sent, on disk. Read whole on every call (a few lines; the file is written by this process only)."""

    def __init__(self, path: Path, clock=time.time):
        self.path, self._clock = path, clock
        self._mem: set[str] = set()   # what this process marked: a marker that cannot be written still stops a second send until a restart

    def _read(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = None
        if not isinstance(d, dict) or not isinstance(d.get("sent"), dict) or isinstance(d.get("since"), bool) or not isinstance(d.get("since"), (int, float)):
            d = {"since": int(self._clock()), "sent": {}}
            self._write(d)
        return d

    def _write(self, d: dict) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self.path)
        except OSError:
            pass   # not kept on disk: `_mem` still holds it for this run

    def since(self) -> float:
        return self._read()["since"]

    def has(self, key: str) -> bool:
        return key in self._mem or key in self._read()["sent"]

    def mark(self, key: str) -> None:
        self._mem.add(key)
        d = self._read()
        now = self._clock()
        sent = {k: t for k, t in d["sent"].items() if isinstance(t, (int, float)) and now - t < KEEP_S}
        sent[key] = int(now)
        if len(sent) > MAX_KEYS:
            sent = dict(sorted(sent.items(), key=lambda kv: kv[1])[-MAX_KEYS:])
        d["sent"] = sent
        self._write(d)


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


def candidates(rows: list[dict], marker: Marker, tapped: set[tuple[str, int]]) -> tuple[list[dict], list[str]]:
    """(the rows that pass every filter before the gate, oldest first, the keys of rows that already have a turn and are to be marked). A row the
    marker holds, one that became ready before the marker's `since` and one without a ready time is in neither."""
    since = marker.since()
    mark = []
    todo = []
    for r in sorted((r for r in rows if isinstance(r.get("ready"), int)), key=lambda r: (r["ready"], r.get("at") or 0, str(r.get("text")))):
        key = row_key(r)
        if marker.has(key):
            continue
        if (r.get("text"), r.get("at")) in tapped:
            mark.append(key)
            continue
        if r["ready"] < since:
            continue
        todo.append(r)
    return todo, mark


def record_sig(session_id: str, folder: Path | None = None) -> tuple[int, int] | None:
    """(size, mtime_ns) of the session's reply class file, None when it is not there: the key of a read that depends on its lines."""
    try:
        st = ((folder or RC._folder()) / f"{session_id}.jsonl").stat()
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns


def pick(rows: list[dict], marker: Marker, tapped: set[tuple[str, int]], waiting: bool, gate: Callable[[dict], bool] | None = None) -> tuple[dict | None, list[str]]:
    """(the row to send now or None, the keys of rows that already have a turn and are to be marked). `rows`: the chat's ready rows (`ready` in the
    row), `tapped`: the (text, at) of every row the outbox holds a tap's turn for, in any state, `waiting`: whether a tap's turn still waits to be read,
    `gate`: whether the answer gate is open for a row (None: always, and called only for a row `candidates` lets through, while none waits); the oldest
    row it lets through is sent, a closed row stays and is not marked."""
    todo, mark = candidates(rows, marker, tapped)
    if waiting or not todo:
        return None, mark
    return next((r for r in todo if gate is None or gate(r)), None), mark
