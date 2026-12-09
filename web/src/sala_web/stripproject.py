"""The strip's rows as a pure calculation: `project(facts, now)` returns the rows of the "in progress" panel from facts alone.

A row is a thing he asked for whose first answer his screen has not drawn yet. Nothing is stored and nothing is written: the same facts give the same rows, so a
restart gives the same rows. This module reads no file, no clock and no global, and imports nothing of the app. Only the shadow tick calls it (stripshadow.py); stripfacts.py reads the facts from the files.

Facts: one dict of plain data. Times are epoch seconds (float). A fact dated after `now` is not known yet and is ignored, so one fact set can be asked at several
moments. Missing keys read as empty.

  messages  list of {id, ts, text, turn?, sala?}   his messages: transcript lines of origin human, plus outbox entries. `id` is the dedupe key (a send that is
                                                   both in the outbox and in the transcript carries one id); the earliest copy wins. `turn` is the turn the
                                                   message starts (default: its id); two messages may share a turn. `sala: true` marks a line sala sent or
                                                   injected (a ready tap, an auto send): it is not his and makes no row.
  launched  list of {id, ts, turn, kind, item?}    work launched in a turn: `id` is the tool_use id; `kind` is "agent", "bash" or "message" (a stackshot
                                                   message to a peer). `item` is the board item a message names (truthy): its result travels with the item, so
                                                   it is not work for a row. `text` (optional) is the message's text; one that names a board item (ITEM_RE)
                                                   counts as `item`, unless it quotes his message of the turn (counts_as_work).
  ends      list of {id, ts, status, turn, waiting?} how a launched work ended: `id` is the task-notification tool-use-id (or the id of the message a peer
                                                   replied to); `status` is "done", "failed" or "stopped" (the reader maps the transcript's completed, killed and
                                                   anything else); `turn` is the turn the notice landed in. The same notice twice counts once (the earliest).
                                                   An end whose id is no launched work, an end dated before its launch, and an end flagged `waiting` (a notice that
                                                   says the agent waits on its own background work: it is not an end) are ignored.
  replies   list of {uuid, ts, turn, void?}        assistant lines of a turn; the digesting turn's replies are the ones at or after the end (by ts, then uuid); the first is the row's answer while none is drawn.
                                                   `void: true` marks a reply with no words to draw (empty, or the stub "nothing to say"): it is no answer, so a turn whose
                                                   replies at or after the end are all void leaves no row (nothing would ever draw it).
                                                   A reply the turn wrote before the notice (an answer in place for its own message) does not digest it, and an end
                                                   with no turn pairs with no reply.
  drawn     list of {uuid, ts}                     what chat-rendered.log says his screen drew (assistant and user uuids), and when.
  session   {state, background?}                  `state` is "alive", "asleep" or "dead"; `background` is the G1 reply-class record's flag (True or False, None when
                                                   unknown), used only as a cross-check on "work still running".

Row life, per message of his that has work launched in its turn:

  open     work launched, no end yet
  working  some end came (or all did) and the turn that digests it has not replied yet
  arrived  all work ended, the digesting turn has replied (at or after the end, with words) and no such reply is drawn (the 11:25 gap); gone ARRIVED_KEEP after the reply
  closed   any such reply is drawn (the earliest drawn one is the row's answer) (kept visible for ANSWERED_KEEP seconds, then gone); a row older than KEEP_OPEN closes the same way
  stuck    a work failed or stopped with no reply yet, or the session is asleep or dead with no reply yet

The digesting turn is the turn of the latest end; its replies are the ones written at or after that end. A message with no work launched in its turn makes no row (he was answered in place: the 13:43 case). Two asks in
one turn give one row each, sharing the state of the turn's work.
"""

from __future__ import annotations

import bisect
import math
import re
import unicodedata
from dataclasses import dataclass, replace

TEXT_CHARS = 80                 # row text: the first 80 characters of his message
ANSWERED_KEEP = 60.0            # a closed row stays visible for a minute (long enough to see it flip, then it leaves)
KEEP_OPEN = 24 * 3600.0         # a row not closed after a day closes (the canvas gives none; the simplest round value)
QUOTE_MIN = 12                  # a handed-over message that quotes his words: a shared run of this many characters
ARRIVED_KEEP = 2 * 3600.0       # an arrived row nothing closed leaves two hours after its answer was written (a held answer still draws at his next message)
ITEM_RE = re.compile(r"\b[A-Za-z][a-z-]{2,}#\d+\b")   # a board item: a board name of 3 letters or more (lowercase, its first letter may be a capital at a sentence start), then #N (not a PR such as PR#12, nor C#5, nor SomeThing#7)
NOT_ITEMS = frozenset({"issue", "issues", "pull", "pulls", "bug", "bugs", "ticket", "tickets"})   # words for a thing that take a number: `issue#4` is no board item

OPEN, WORKING, ARRIVED, CLOSED, STUCK = "open", "working", "arrived", "closed", "stuck"
BAD_ENDS = ("failed", "stopped")


@dataclass(frozen=True)
class Row:
    message: str                # id of his message
    text: str                   # its first TEXT_CHARS characters
    state: str                  # open, working, arrived, closed, stuck
    why: str = ""               # stuck: failed, stopped, dead, asleep; closed: drawn or aged
    since: float | None = None  # when the row entered its state, where a fact says so
    answer: str = ""            # uuid of the digesting turn's first reply (arrived), or its earliest drawn one (closed)
    cross: str = ""             # open, working: "agree", "differs" or "" (the G1 record's `background` against the computed work)
    replied: bool = False       # open, working: a reply of his own turn, written at or after his message, is drawn (a hand-off while the work runs); the state is not changed by it
    sent: float | None = None   # when he sent the message (the time its bubble shows); unlike `since` it never moves with the state


def names_item(text: str) -> bool:
    """Does a stackshot message's text name a board item such as `demo#12`."""
    return any(m.group().partition("#")[0].lower() not in NOT_ITEMS for m in ITEM_RE.finditer(text or ""))


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text or "").split()).lower()


def _grams(text: str) -> set:
    return {text[i:i + QUOTE_MIN] for i in range(len(text) - QUOTE_MIN + 1)}


def owner_texts(messages) -> dict:
    """{turn: [his texts]} of the messages that are his (not sala's), under the turn each starts or joins (default: its own id)."""
    out: dict = {}
    for m in messages:
        if not m.get("sala"):
            out.setdefault(m.get("turn") or m.get("id"), []).append(m.get("text") or "")
    return out


def counts_as_work(w: dict, owners: dict) -> bool:
    """Whether launch `w` is work for a row. Plain words: a launch with an `item` set is never work. A stackshot message that names a board item (`demo#12`) is
    the handing over of that item, so it is not work, unless it quotes him: his own message of the same turn (text lowercased, white space folded to one space) has a
    run of at least QUOTE_MIN (12) characters, in Korean or English, that also stands in the message's text (same folding). Then it is work, as the ask it carries
    is his. A run of 11 does not count. Everything else (an agent, a Bash, a message that names no item) is work. One rule, so `project`, `digests` and
    `open_at` agree."""
    if w.get("item"):
        return False
    text = w.get("text", "")
    if not names_item(text):
        return True
    have = _grams(_norm(text))
    return any(not have.isdisjoint(_grams(_norm(o))) for o in owners.get(w.get("turn"), ()))


def _joins(ch: str, prev: str) -> bool:
    """Whether `ch` continues the grapheme `prev` ends: a combining mark, a joiner (and the character after one), a variation selector, a skin tone, a tag,
    or the second of a flag's two regional indicators."""
    o = ord(ch)
    return (unicodedata.category(ch) in ("Mn", "Me", "Mc") or ch == "\u200d" or prev[-1] == "\u200d" or 0x1F3FB <= o <= 0x1F3FF or 0xE0020 <= o <= 0xE007F
            or (0x1F1E6 <= o <= 0x1F1FF and len(prev) == 1 and 0x1F1E6 <= ord(prev) <= 0x1F1FF))


def _cut(text: str) -> str:
    """His text as a row shows it: NFC, white space folded, the first TEXT_CHARS graphemes (a cut never splits an emoji sequence or a combining mark)."""
    out: list[str] = []
    for ch in " ".join(unicodedata.normalize("NFC", text).split()):
        if out and _joins(ch, out[-1]):
            out[-1] += ch
        elif len(out) < TEXT_CHARS:
            out.append(ch)
        else:
            break
    return "".join(out)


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
    launched = _earliest(_known(facts.get("launched"), now), "id")
    ends = _earliest([e for e in _known(facts.get("ends"), now)
                      if not e.get("waiting") and e.get("id") in launched and e.get("ts", 0) >= launched[e["id"]].get("ts", 0)], "id")
    replies = {}
    for r in sorted(_known(facts.get("replies"), now), key=lambda r: (r.get("ts", 0), r.get("uuid", ""))):
        if r.get("turn") is not None:
            replies.setdefault(r["turn"], []).append(r)
    drawn = {}
    for d in sorted(_known(facts.get("drawn"), now), key=lambda d: d.get("ts", 0)):
        drawn.setdefault(d.get("uuid"), d.get("ts", 0))
    session = facts.get("session") or {}
    state = session.get("state", "alive")
    background = session.get("background")

    owners = owner_texts(messages.values())
    work_of = {}
    for w in launched.values():
        if counts_as_work(w, owners):
            work_of.setdefault(w.get("turn"), []).append(w)

    rows = []
    for m in sorted(messages.values(), key=lambda m: (m.get("ts", 0), m.get("id", ""))):
        if m.get("sala"):
            continue
        work = work_of.get(m.get("turn") or m.get("id"))
        if not work:
            continue
        row = _row(m, work, ends, replies, drawn, state, background, now)
        if row is None:
            continue
        text = _cut(m.get("text") or "")      # only for a row that is drawn: most messages of a day are closed and gone
        if text:
            rows.append(replace(row, text=text, sent=m.get("ts")))
    return rows


def digests(facts: dict, now: float) -> dict:
    """{turn id: epoch second of the end it digests}, for the causal visibility rule (chatcausal.py). The digesting turn of a message of his that has work launched in
    its turn is the turn of the latest end, once every work of it has ended (the same ends, launches and pairing as `project`; an end whose turn is None, a work with
    no valid end, a stackshot message naming a board item and a sala-sent message give none). Two messages that digest in one turn give the earlier end. It does not
    depend on what is drawn, nor on the age of the row, so the answer of a turn stays the same after its row has closed."""
    messages = _earliest(_known(facts.get("messages"), now), "id")
    launched = _earliest(_known(facts.get("launched"), now), "id")
    ends = _earliest([e for e in _known(facts.get("ends"), now)
                      if not e.get("waiting") and e.get("id") in launched and e.get("ts", 0) >= launched[e["id"]].get("ts", 0)], "id")
    owners = owner_texts(messages.values())
    work_of = {}
    for w in launched.values():
        if counts_as_work(w, owners):
            work_of.setdefault(w.get("turn"), []).append(w)
    out: dict = {}
    for m in messages.values():
        if m.get("sala"):
            continue
        work = work_of.get(m.get("turn") or m.get("id"))
        if not work:
            continue
        mine = [ends[w["id"]] for w in work if w["id"] in ends]
        if len(mine) < len(work):
            continue
        digest = max(mine, key=lambda e: (e.get("ts", 0), e.get("id", "")))
        if digest.get("turn") is not None:
            out[digest["turn"]] = min(out.get(digest["turn"], float("inf")), digest.get("ts", 0))
    return out


def open_at(facts: dict):
    """A function `now -> bool`: whether `project(facts, now)` holds a row in state OPEN, for the same `facts`, without building a row (chatcausal.py asks it once per
    reply, `project` once per call is a pass over every fact). Exact, not an estimate: a row is open on one interval of `now` (his message known, its first work
    launched, none of its work ended, younger than KEEP_OPEN, a text left to show), so the intervals are found once and a query is a bisection. Raises ValueError
    for a fact whose time is no number: the caller then asks `project`."""
    if (facts.get("session") or {}).get("state", "alive") in ("dead", "asleep"):
        return lambda now: False        # every row with work and no end is stuck
    messages = _earliest(facts.get("messages") or [], "id")
    launched = _earliest(facts.get("launched") or [], "id")
    owners = owner_texts(messages.values())
    first: dict = {}        # turn -> when its first work was launched
    for w in launched.values():
        if counts_as_work(w, owners):
            first[w.get("turn")] = min(first.get(w.get("turn"), math.inf), _time(w))
    ended: dict = {}        # launch id -> when the first eligible end of it landed
    for e in facts.get("ends") or []:
        i = e.get("id")
        if not e.get("waiting") and i in launched and _time(e) >= _time(launched[i]):
            ended[i] = min(ended.get(i, math.inf), _time(e))
    over: dict = {}         # turn -> when the first of its work ended
    for w in launched.values():
        if w.get("turn") in first and counts_as_work(w, owners):
            over[w.get("turn")] = min(over.get(w.get("turn"), math.inf), ended.get(w.get("id"), math.inf))
    spans = []
    for m in messages.values():
        k = m.get("turn") or m.get("id")
        if m.get("sala") or k not in first:
            continue
        ts = _time(m)
        lo, hi = max(ts, first[k]), min(over[k], _aging(ts))
        if lo < hi and unicodedata.normalize("NFC", m.get("text") or "").split():       # `_cut` of it leaves something
            spans.append((lo, hi))
    spans.sort()
    los: list = []
    his: list = []
    for lo, hi in spans:
        if his and lo <= his[-1]:
            his[-1] = max(his[-1], hi)
        else:
            los.append(lo)
            his.append(hi)

    def is_open(now: float) -> bool:
        i = bisect.bisect_right(los, now) - 1
        return i >= 0 and now < his[i]
    return is_open


def _time(row: dict) -> float:
    t = row.get("ts", 0)
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t):
        raise ValueError("a fact with no usable time")
    return t


def _aging(ts: float) -> float:
    """The least `now` with `now - ts >= KEEP_OPEN` (the float subtraction's own threshold, so a bisection agrees with `project` on every `now`)."""
    h = ts + KEEP_OPEN
    while h - ts >= KEEP_OPEN:
        h = math.nextafter(h, -math.inf)
    while h - ts < KEEP_OPEN:
        h = math.nextafter(h, math.inf)
    return h


def _row(m, work, ends, replies, drawn, state, background, now):
    """The row of message `m` without its text (`project` sets it), or None for none."""
    text = ""
    mid = m.get("id", "")
    mine = [ends[w["id"]] for w in work if w["id"] in ends]
    pending = len(mine) < len(work)
    bad = [e for e in mine if e.get("status") in BAD_ENDS]
    digest = None if pending else max(mine, key=lambda e: (e.get("ts", 0), e.get("id", "")))
    after = []
    if digest is not None and digest.get("turn") is not None:
        after = [r for r in replies.get(digest["turn"], ()) if r.get("ts", 0) >= digest.get("ts", 0)]
        if after and all(r.get("void") for r in after):
            return None         # the turn answered with nothing to say: no reply will ever draw, so no row
        after = [r for r in after if not r.get("void")]
    reply = after[0] if after else None

    if reply is not None:
        seen = [(drawn[r["uuid"]], r["uuid"]) for r in after if r.get("uuid") is not None and r["uuid"] in drawn]   # a reply with no uuid is not drawn
        if seen:
            at, uuid = min(seen)
            if now - at >= ANSWERED_KEEP:
                return None
            return Row(mid, text, CLOSED, "drawn", at, uuid)
        if now - m.get("ts", 0) >= KEEP_OPEN:
            return _aged(mid, text, m, now, reply.get("uuid", ""))
        if now - reply.get("ts", 0) >= ARRIVED_KEEP:
            return None
        return Row(mid, text, ARRIVED, "", reply.get("ts"), reply.get("uuid", ""))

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
    # His own turn already answered him in a reply that is drawn (a hand-off written while the work runs): the row stays as it is, and only says so.
    replied = any(r.get("ts", 0) >= m.get("ts", 0) and not r.get("void") and r.get("uuid") is not None and r["uuid"] in drawn
                  for r in replies.get(m.get("turn") or mid, ()))
    since = min(w.get("ts", 0) for w in work)
    if not mine:
        return Row(mid, text, OPEN, "", since, "", cross, replied)
    return Row(mid, text, WORKING, "", max(e.get("ts", 0) for e in mine), "", cross, replied)


def _aged(mid, text, m, now, answer):
    at = m.get("ts", 0) + KEEP_OPEN
    if now - at >= ANSWERED_KEEP:
        return None
    return Row(mid, text, CLOSED, "aged", at, answer)
