"""The strip's rows as a pure calculation: `project(facts, now)` returns the rows of the "in progress" panel from facts alone.

A row is a thing he asked for whose first answer his screen has not drawn yet. Nothing is stored and nothing is written: the same facts give the same rows, so a
restart gives the same rows. This module reads no file, no clock and no global, and imports nothing of the app. Nothing calls it yet (stage G4a-2).

Facts: one dict of plain data. Times are epoch seconds (float). A fact dated after `now` is not known yet and is ignored, so one fact set can be asked at several
moments. Missing keys read as empty.

  messages  list of {id, ts, text, turn?, sala?}   his messages: transcript lines of origin human, plus outbox entries. `id` is the dedupe key (a send that is
                                                   both in the outbox and in the transcript carries one id); the earliest copy wins. `turn` is the turn the
                                                   message starts (default: its id); two messages may share a turn. `sala: true` marks a line sala sent or
                                                   injected (a ready tap, an auto send): it is not his and makes no row.
  launched  list of {id, ts, turn, kind, item?}    work launched in a turn: `id` is the tool_use id; `kind` is "agent", "bash" or "message" (a stackshot
                                                   message to a peer). `item` is the board item a message names (truthy): its result travels with the item, so
                                                   it is not work for a row. `text` (optional) is the message's text; one that names an item counts as `item`.
  ends      list of {id, ts, status, turn}         how a launched work ended: `id` is the task-notification tool-use-id (or the id of the message a peer
                                                   replied to); `status` is "done", "failed" or "stopped"; `turn` is the turn the notice landed in. The same
                                                   notice twice counts once (the earliest).
  replies   list of {uuid, ts, turn}               assistant lines of a turn; the first of a turn (by ts, then uuid) is the turn's first reply.
  drawn     list of {uuid, ts}                     what chat-rendered.log says his screen drew (assistant and user uuids), and when.
  session   {state, background?}                  `state` is "alive", "asleep" or "dead"; `background` is the G1 reply-class record's flag (True or False, None when
                                                   unknown), used only as a cross-check on "work still running".

Row life, per message of his that has work launched in its turn:

  open     work launched, no end yet
  working  some end came (or all did) and the turn that digests it has not replied yet
  arrived  all work ended, the digesting turn's first reply is in the transcript and not drawn (the 11:25 gap)
  closed   that first reply is drawn (kept visible for ANSWERED_KEEP seconds, then gone); a row older than KEEP_OPEN closes the same way
  stuck    a work failed or stopped with no reply yet, or the session is asleep or dead with no reply yet

The digesting turn is the turn of the latest end. A message with no work launched in its turn makes no row (he was answered in place: the 13:43 case). Two asks in
one turn give one row each, sharing the state of the turn's work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TEXT_CHARS = 80                 # row text: the first 80 characters of his message
ANSWERED_KEEP = 600.0           # a closed row stays visible for 10 minutes
KEEP_OPEN = 24 * 3600.0         # a row not closed after a day closes (the canvas gives none; the simplest round value)
ITEM_RE = re.compile(r"\b[A-Za-z][\w-]*#\d+\b")   # a board item such as demo#12

OPEN, WORKING, ARRIVED, CLOSED, STUCK = "open", "working", "arrived", "closed", "stuck"
BAD_ENDS = ("failed", "stopped")


@dataclass(frozen=True)
class Row:
    message: str                # id of his message
    text: str                   # its first TEXT_CHARS characters
    state: str                  # open, working, arrived, closed, stuck
    why: str = ""               # stuck: failed, stopped, dead, asleep; closed: drawn or aged
    since: float | None = None  # when the row entered its state, where a fact says so
    answer: str = ""            # uuid of the digesting turn's first reply (arrived, closed)
    cross: str = ""             # open, working: "agree", "differs" or "" (the G1 record's `background` against the computed work)


def names_item(text: str) -> bool:
    """Does a stackshot message's text name a board item such as `demo#12`."""
    return bool(ITEM_RE.search(text or ""))


def _earliest(rows, key):
    """The earliest fact per key (ties: first seen)."""
    out = {}
    for r in sorted(rows, key=lambda r: r.get("ts", 0)):
        out.setdefault(r.get(key), r)
    return out


def _known(rows, now):
    return [r for r in rows or [] if r.get("ts", 0) <= now]


def project(facts: dict, now: float) -> list[Row]:
    messages = _earliest(_known(facts.get("messages"), now), "id")
    ends = _earliest(_known(facts.get("ends"), now), "id")
    launched = _earliest(_known(facts.get("launched"), now), "id")
    first_reply = {}
    for r in sorted(_known(facts.get("replies"), now), key=lambda r: (r.get("ts", 0), r.get("uuid", ""))):
        first_reply.setdefault(r.get("turn"), r)
    drawn = {}
    for d in sorted(_known(facts.get("drawn"), now), key=lambda d: d.get("ts", 0)):
        drawn.setdefault(d.get("uuid"), d.get("ts", 0))
    session = facts.get("session") or {}
    state = session.get("state", "alive")
    background = session.get("background")

    work_of = {}
    for w in launched.values():
        if not (w.get("item") or names_item(w.get("text", ""))):
            work_of.setdefault(w.get("turn"), []).append(w)

    rows = []
    for m in sorted(messages.values(), key=lambda m: (m.get("ts", 0), m.get("id", ""))):
        if m.get("sala"):
            continue
        work = work_of.get(m.get("turn") or m.get("id"))
        if not work:
            continue
        row = _row(m, work, ends, first_reply, drawn, state, background, now)
        if row is not None:
            rows.append(row)
    return rows


def _row(m, work, ends, first_reply, drawn, state, background, now):
    text = " ".join((m.get("text") or "").split())[:TEXT_CHARS]
    mid = m.get("id", "")
    mine = [ends[w["id"]] for w in work if w["id"] in ends]
    pending = len(mine) < len(work)
    bad = [e for e in mine if e.get("status") in BAD_ENDS]
    digest = None if pending else max(mine, key=lambda e: (e.get("ts", 0), e.get("id", "")))
    reply = first_reply.get(digest.get("turn")) if digest else None

    if reply is not None:
        at = drawn.get(reply["uuid"])
        if at is not None:
            if now - at >= ANSWERED_KEEP:
                return None
            return Row(mid, text, CLOSED, "drawn", at, reply["uuid"])
        if now - m.get("ts", 0) >= KEEP_OPEN:
            return _aged(mid, text, m, now, reply["uuid"])
        return Row(mid, text, ARRIVED, "", reply.get("ts"), reply["uuid"])

    if now - m.get("ts", 0) >= KEEP_OPEN:
        return _aged(mid, text, m, now, "")
    if bad:
        e = max(bad, key=lambda e: (e.get("ts", 0), e.get("id", "")))
        return Row(mid, text, STUCK, e["status"], e.get("ts"))
    if state in ("dead", "asleep"):
        return Row(mid, text, STUCK, state)
    cross = ""
    if background is not None:
        cross = "agree" if background == pending else "differs"
    since = min(w.get("ts", 0) for w in work)
    if not mine:
        return Row(mid, text, OPEN, "", since, "", cross)
    return Row(mid, text, WORKING, "", max(e.get("ts", 0) for e in mine), "", cross)


def _aged(mid, text, m, now, answer):
    at = m.get("ts", 0) + KEEP_OPEN
    if now - at >= ANSWERED_KEEP:
        return None
    return Row(mid, text, CLOSED, "aged", at, answer)
