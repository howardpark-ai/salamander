"""The strip's rows as a pure calculation: `project(facts, now)` returns the rows of the "in progress" panel from facts alone.

A row is the state of a thing he asked for whose first answer his screen has not drawn yet. The panel does not list these rows (it lists promise records, promiserows.py); they drive the handoff-due notice (handoff.py). Nothing is stored and nothing is written: the same facts give the same rows, so a
restart gives the same rows. This module reads no file, no clock and no global, and imports nothing of the app but deliveryqueue (pure as well). Only stripsource.py calls it; stripfacts.py reads the facts from the files.

Facts: one dict of plain data. Times are epoch seconds (float). A fact dated after `now` is not known yet and is ignored, so one fact set can be asked at several
moments. Missing keys read as empty.

  messages  list of {id, ts, text, turn?, sala?}   his messages: transcript lines of origin human, plus outbox entries. `id` is the dedupe key (a send that is
                                                   both in the outbox and in the transcript carries one id); the earliest copy wins. `turn` is the turn the
                                                   message starts (default: its id); two messages may share a turn. `sala: true` marks a line sala sent or
                                                   injected (a ready tap, an auto send): it is not his and makes no row.
  launched  list of {id, ts, turn, kind, item?}    work launched in a turn: `id` is the tool_use id; `kind` is "agent", "bash", "message" (a stackshot
                                                   message to a peer) or "create" (a board item the session made with a mover: the request is open while the item is). `item` is the board item a message names (truthy): its result travels with the item, so
                                                   it is not work for a row. `text` (optional) is the message's text; one that names a board item (ITEM_RE)
                                                   counts as `item`, unless it quotes his message of the turn (counts_as_work).
  ends      list of {id, ts, status, turn, waiting?} how a launched work ended: `id` is the task-notification tool-use-id (or the id of the message a peer
                                                   replied to); `status` is "done", "failed" or "stopped" (the reader maps the transcript's completed, killed and
                                                   anything else); `turn` is the turn the notice landed in. The same notice twice counts once (the earliest).
                                                   An end whose id is no launched work, an end dated before its launch, and an end flagged `waiting` (a notice that
                                                   says the agent waits on its own background work: it is not an end) are ignored.
  replies   list of {uuid, ts, turn, void?, unsent?, answers?, text?}  assistant lines of a turn (`text`: the first words of the reply, white space folded, for `reply_head`); the digesting turn's replies are the ones at or after the end (by ts, then uuid); the first is the row's answer while none is drawn.
                                                   `void: true` marks a reply with no words to draw (empty, or the stub "nothing to say"): it is no answer, so a turn whose
                                                   replies at or after the end are all void leaves no row (nothing would ever draw it).
                                                   `unsent: true` (beside `void`): words the chat did not show (the chat session's own final reply): they answer
                                                   nothing, so the row waits on. `answers: true`: a sent message that is a final answer; a drawn one at or after
                                                   the end closes the row, whichever turn it is filed under.
                                                   A reply the turn wrote before the notice (an answer in place for its own message) does not digest it, and an end
                                                   with no turn pairs with no reply.
  drawn     list of {uuid, ts}                     what chat-rendered.log says his screen drew (assistant and user uuids), and when.
  session   {state, background?}                  `state` is "alive", "asleep" or "dead"; `background` is the G1 reply-class record's flag (True or False, None when
                                                   unknown), used only as a cross-check on "work still running".

Row life, per message of his that has work launched in its turn (the state names are the page's):

  open         work launched, no end yet ("received")
  working      some end came (or all did) and the turn that digests it has not replied yet
  deliver-now  all work ended, the digesting turn has replied (at or after the end, with words), no such reply is drawn, and the chat is free to draw it: the
               chat's last message is his, a pre-answer, or none (the gate of deliveryqueue.py, read from the facts: his messages and the drawn replies, and
               decided by deliveryqueue.decide, the one function that holds or releases a reply). A reply written before the work ended
               (an acknowledgement, "handed to X") is no answer
  answer-ready the same, but the chat's last message is a drawn answer: the reply is held and draws after his next message (never above it). Nothing is stored or sent. Held for
               HANDOFF_AFTER (24 h) or more, counted from the reply's time (not from the row's last change), the row says `due_handoff`
  delivered    any such reply is drawn (chat-rendered.log says so): the row is gone at once (no row is returned). The board item the request turned into is no row either,
               open or not (the item's own life stays on the board). A reply labelled pre-answer
               (such as "this became item N") does not end the request while its item is open
  passed       a deliver-now or answer-ready reply, never drawn, after which he typed a message AND the screen drew a newer reply (deliveryqueue.decide, reason "passed"): the
               conversation has moved on, so no row is returned and nothing delivers it late. It stays in its own place in the history. If work that grew from his
               message still runs, the row stays, as `working`, with no reply to deliver
  (a day)      a message older than DAY is outside the day the panel covers: it makes no row, whatever its work did (there is no "closed" or "aged" row, nothing
               lingers after it is finished); an answer-ready row is not cut by his message's age
  stuck        a work failed or stopped with no reply yet, or the session is asleep or dead with no reply yet

The digesting turn is the turn of the latest end; its replies are the ones written at or after that end. A message with no work launched in its turn makes no row (he was answered in place: the 13:43 case). Two asks in
one turn give one row each, sharing the state of the turn's work.
"""

from __future__ import annotations

import bisect
import math
import re
import unicodedata
from dataclasses import dataclass, replace

from . import deliveryqueue as DQ

TEXT_CHARS = 80                 # row text: the first 80 characters of his message
DAY = 24 * 3600.0               # the day the panel covers: a message older than this makes no row (the facts walk reads that far back; older work is not listed)
QUOTE_MIN = 12                  # a handed-over message that quotes his words: a shared run of this many characters
HANDOFF_AFTER = 24 * 3600.0     # an answer-ready row whose reply has been held this long is due to become a board item (`due_handoff`)
HEAD_CHARS = 60                 # reply_head: the first 60 characters of the reply
HEAD_MIN = 30                   # a cut at a word boundary leaves at least this many characters (else the cut is at the character)
ELLIPSIS = chr(0x2026)
ITEM_RE = re.compile(r"\b[A-Za-z][a-z-]{2,}#\d+\b")   # a board item: a board name of 3 letters or more (lowercase, its first letter may be a capital at a sentence start), then #N (not a PR such as PR#12, nor C#5, nor SomeThing#7)
NOT_ITEMS = frozenset({"issue", "issues", "pull", "pulls", "bug", "bugs", "ticket", "tickets"})   # words for a thing that take a number: `issue#4` is no board item

OPEN, WORKING, DELIVER_NOW, ANSWER_READY, STUCK = "open", "working", "deliver-now", "answer-ready", "stuck"
HANDOFF_KINDS = ("message", "create")     # the launches a board item can stand in for: a stackshot message, and a create the session made as an item (it carries `ids`)
PASSED = "passed"                # only inside `_row` and `project`: no row is ever returned in it
BAD_ENDS = ("failed", "stopped")


@dataclass(frozen=True)
class Row:
    message: str                # id of his message (the transcript uuid;)
    text: str                   # its first TEXT_CHARS characters
    state: str                  # open, working, deliver-now, answer-ready, stuck
    why: str = ""               # stuck: failed, stopped, dead, asleep
    since: float | None = None  # when the row entered its state, where a fact says so
    answer: str = ""            # uuid of the digesting turn's first reply (deliver-now, answer-ready)
    cross: str = ""             # open, working: "agree", "differs" or "" (the G1 record's `background` against the computed work)
    replied: bool = False       # open, working: a reply of his own turn, written at or after his message, is drawn (a hand-off while the work runs); the state is not changed by it
    reply_head: str = ""        # deliver-now, answer-ready: the first HEAD_CHARS characters of the reply, one line, an ellipsis when cut ("" when the reply has no text fact)
    due_handoff: bool = False   # answer-ready: the reply has been held HANDOFF_AFTER or more (from the reply's time)
    sent: float | None = None   # when he sent the message (the time its bubble shows); unlike `since` it never moves with the state
    handoffs: tuple = ()        # the ids of the stackshot messages the row's work sent
    only_handoffs: bool = False  # every work of the row is such a message


def named_items(text: str) -> list[str]:
    """The board items a text names, lowercased `board#N`, each once, in the order named."""
    return list(dict.fromkeys(m.group().lower() for m in ITEM_RE.finditer(text or "") if m.group().partition("#")[0].lower() not in NOT_ITEMS))


def names_item(text: str) -> bool:
    """Does a stackshot message's text name a board item such as `demo#12`."""
    return bool(named_items(text))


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


def _take(text: str, limit: int) -> tuple[list[str], bool]:
    """(the first `limit` graphemes of `text` (NFC, white space folded to one space; a cut never splits an emoji sequence or a combining mark), whether more follow)."""
    folded = " ".join(unicodedata.normalize("NFC", text or "").split())
    if folded.isascii():        # no mark, joiner or emoji in it: every character is a grapheme
        return list(folded[:limit]), len(folded) > limit
    out: list[str] = []
    for ch in folded:
        if out and _joins(ch, out[-1]):
            out[-1] += ch
        elif len(out) < limit:
            out.append(ch)
        else:
            return out, True
    return out, False


def _cut(text: str) -> str:
    """His text as a row shows it: NFC, white space folded, the first TEXT_CHARS graphemes."""
    return "".join(_take(text, TEXT_CHARS)[0])


_QUOTED = re.compile(r"^ {0,3}>")


def own_words(text: str) -> str:
    """The words of a message that are his own: its lines that do not start with ">" (a quoted line or the block a reply-quote puts first, markdown's own mark, up
    to three spaces in). "" when the message is only a quote."""
    return "\n".join(line for line in (text or "").splitlines() if not _QUOTED.match(line))


def title_of(text: str) -> str:
    """A row's title: his own words (own_words), cut as a row shows them (_cut). "" when the message is only a quote or has no words."""
    return _cut(own_words(text))


def head_of(text: str) -> str:
    """A reply's first words for the answer-ready line: NFC, one line, at most HEAD_CHARS graphemes. A longer reply is cut at the last space when that leaves HEAD_MIN
    or more, else at the character, and ends with an ellipsis. A short one is whole."""
    got, more = _take(text, HEAD_CHARS + 1)
    if len(got) <= HEAD_CHARS and not more:
        return "".join(got)
    body = got[:HEAD_CHARS]
    if got[HEAD_CHARS] != " " and " " in body:
        at = len(body) - 1 - body[::-1].index(" ")
        if at >= HEAD_MIN:
            body = body[:at]
    return "".join(body).rstrip() + ELLIPSIS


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

    ctx = _ctx(messages, work_of, ends, replies, drawn, state)
    answered = max((r.get("ts", 0) for rs in replies.values() for r in rs if r.get("answers") and r.get("uuid") in drawn), default=-math.inf)
    gone = frozenset(facts.get("superseded") or ())      # replies a click on their ready row replaced: no row for them (chatsuperseded.py)
    rows = []
    for m in sorted(messages.values(), key=lambda m: (m.get("ts", 0), m.get("id", ""))):
        if m.get("sala"):
            continue
        work = work_of.get(m.get("turn") or m.get("id"))
        if not work:
            continue
        row = _row(m, work, ends, replies, drawn, state, background, now, ctx, gone, answered)
        if row is None or (row.state in (OPEN, WORKING, STUCK, DELIVER_NOW) and now - m.get("ts", 0) >= DAY):
            continue            # no row, or a message older than the day the panel covers (a held answer and a passed reply are not cut by his message's age)
        if row.state == PASSED:      # later turns passed the reply: it stays where it is in the history
            if not _still_running(m.get("turn") or m.get("id"), work_of, ends):
                continue
            row = replace(row, state=WORKING, answer="", reply_head="", due_handoff=False)
        said = m.get("text") or ""      # cut only for a row that is drawn: most messages of a day are closed and gone
        own = own_words(said)
        text = _cut(own)
        if text or (own != said and _cut(said)):      # a message that is only a quote still owes an answer: its row has no title of its own (the panel names it by another prompt's words)
            rows.append(replace(row, text=text, sent=m.get("ts"), handoffs=tuple(dict.fromkeys(i for w in work if w.get("kind") in HANDOFF_KINDS for i in w.get("ids") or ())),
                                only_handoffs=all(w.get("kind") in HANDOFF_KINDS for w in work)))
    return rows


def handoffs_of(facts: dict, mid: str, now: float) -> tuple:
    """The ids of the stackshot messages and created items (`create:board#N`) the work of message `mid`'s turn sent."""
    messages = _earliest(_known(facts.get("messages"), now), "id")
    m = messages.get(mid)
    if m is None:
        return ()
    owners, turn = owner_texts(messages.values()), m.get("turn") or m.get("id")
    return tuple(dict.fromkeys(i for w in _earliest(_known(facts.get("launched"), now), "id").values()
                               if w.get("turn") == turn and w.get("kind") in HANDOFF_KINDS and counts_as_work(w, owners) for i in w.get("ids") or ()))


def reply_status(facts: dict, now: float) -> dict:
    """{message id: {"replied_at", "drawn", "drawn_at"}} for each stackshot message a peer has replied to (the `replied` facts): `replied_at` is when the peer's
    reply landed; `drawn` is whether the session's own reply of that turn (at or after it, with words) was drawn on his screen, and `drawn_at` when (the earliest
    such), else None. A message nobody replied to is not in it. Facts dated after `now` are not known yet."""
    replies: dict = {}
    for r in _known(facts.get("replies"), now):
        if r.get("turn") is not None and not r.get("void"):
            replies.setdefault(r["turn"], []).append(r)
    drawn: dict = {}
    for d in sorted(_known(facts.get("drawn"), now), key=lambda d: d.get("ts", 0)):
        drawn.setdefault(d.get("uuid"), d.get("ts", 0))
    out: dict = {}
    for r in sorted(_known(facts.get("replied"), now), key=lambda r: r.get("ts", 0)):
        seen = [drawn[x["uuid"]] for x in replies.get(r.get("turn"), ()) if x.get("ts", 0) >= r.get("ts", 0) and x.get("uuid") in drawn]
        out.setdefault(r.get("id"), {"replied_at": r.get("ts", 0), "drawn": bool(seen), "drawn_at": min(seen) if seen else None})
    return out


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
    launched, none of its work ended, younger than DAY, a text left to show), so the intervals are found once and a query is a bisection. Raises ValueError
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
    """The least `now` with `now - ts >= DAY` (the float subtraction's own threshold, so a bisection agrees with `project` on every `now`)."""
    h = ts + DAY
    while h - ts >= DAY:
        h = math.nextafter(h, -math.inf)
    while h - ts < DAY:
        h = math.nextafter(h, math.inf)
    return h


def _still_running(turn, work_of, ends) -> bool:
    """Whether work launched in `turn`, or in a turn where such work's end landed (and so on), has no end yet."""
    todo, seen = [turn], set()
    while todo:
        t = todo.pop()
        if t is None or t in seen:
            continue
        seen.add(t)
        for w in work_of.get(t, ()):
            if w["id"] not in ends:
                return True
            todo.append(ends[w["id"]].get("turn"))
    return False


def _row(m, work, ends, replies, drawn, state, background, now, ctx, gone=frozenset(), answered=-math.inf):
    """The row of message `m` without its text (`project` sets it), or None for none. A row whose reply the conversation has passed comes back in the state PASSED
    (not one the page draws: `project` turns it into a working row or none). `gone`: the uuids of the replies a click superseded (chatsuperseded.py). `ctx`: a function that gives deliveryqueue.Ctx (`_ctx`).
    `answered`: the time of the newest drawn reply marked `answers`."""
    text = ""
    mid = m.get("id", "")
    mine = [ends[w["id"]] for w in work if w["id"] in ends]
    pending = len(mine) < len(work)
    bad = [e for e in mine if e.get("status") in BAD_ENDS]
    digest = None if pending else max(mine, key=lambda e: (e.get("ts", 0), e.get("id", "")))
    after = []
    if digest is not None and answered >= digest.get("ts", 0):
        return None             # a sent answer written since the end is drawn
    if digest is not None and digest.get("turn") is not None:
        after = [r for r in replies.get(digest["turn"], ()) if r.get("ts", 0) >= digest.get("ts", 0)]
        if after and all(r.get("void") and not r.get("unsent") for r in after):
            return None         # the turn answered with nothing to say: no reply will ever draw, so no row
        after = [r for r in after if not r.get("void")]
        if gone and after and all(r.get("uuid") in gone for r in after):
            return None         # a click on the row's ready line superseded the reply (chatsuperseded.py): the row is closed
        after = [r for r in after if r.get("uuid") not in gone]
    reply = after[0] if after else None

    if reply is not None:
        chat = ctx()
        # the strip asks the one decision function with no urgent mark: an urgent reply is still a ready row until the screen has drawn it
        said = [DQ.decide(DQ.ReplyFacts(r.get("uuid"), r.get("ts", 0)), chat) for r in after]
        if any(d.reason == DQ.DRAWN for d in said):
            return None         # delivered: the chat-rendered log says the screen drew it, and the row is gone at once
        at, uuid, head = reply.get("ts", 0), reply.get("uuid", ""), head_of(reply.get("text") or "")
        if said[0].reason == DQ.PASSED:
            return Row(mid, text, PASSED, "", at)
        if said[0].kind == DQ.DELIVER:
            return Row(mid, text, DELIVER_NOW, "", at, uuid, reply_head=head)
        return Row(mid, text, ANSWER_READY, "", at, uuid, reply_head=head, due_handoff=now - at >= HANDOFF_AFTER)     # held: the age is the reply's, and it never ages by his message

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


def _ctx(messages, work_of, ends, replies, drawn, state):
    """A function `() -> deliveryqueue.Ctx`: the chat as the facts alone show it now, for the one decision function (deliveryqueue.decide). The chat's last message is
    the newest of his messages (not sala's) and the replies drawn so far: `last` is None when it is his or there is none (the gate is open), else the newest drawn
    reply written at or after his newest message (a tie goes to the reply), whose class is "pre-answer" when a row was open just before it and "answer" otherwise.
    `prompt` is his newest message and `shown` the newest drawn reply, any time: a reply older than both is passed. An unreadable class leaves the gate open.
    Computed on the first ask, so a panel with no ready reply pays nothing."""
    got: list = []

    def build() -> DQ.Ctx:
        human = max((m.get("ts", 0) for m in messages.values() if not m.get("sala")), default=None)
        best = None         # the newest drawn reply written at or after his newest message
        shown = None        # the newest drawn reply
        for rs in replies.values():
            for r in rs:
                ts = r.get("ts", 0)
                if r.get("uuid") is None or r["uuid"] not in drawn or r.get("void"):
                    continue
                if shown is None or ts > shown:
                    shown = ts
                if (human is None or ts >= human) and (best is None or ts > best):
                    best = ts
        last = None if best is None else {"by": "reply", "ts": best}
        return DQ.Ctx(last, lambda _ts: "pre-answer" if _open_before(messages, work_of, ends, best - 0.001, state) else "answer", human, frozenset(drawn), shown)

    def ctx() -> DQ.Ctx:
        if not got:
            got.append(build())
        return got[0]
    return ctx


def _open_before(messages, work_of, ends, t, state) -> bool:
    """Whether some row is OPEN at `t` (the same answer as `open_at(facts)(t)`, one pass over his messages, newest first, from the first one that is already a day old
    nothing more is read): his message is known, its first work launched, none of its work ended, it is younger than DAY and has a text to show. A dead or
    asleep session leaves no row open."""
    if state in ("dead", "asleep"):
        return False
    for m in reversed(messages.values()):       # `messages` is in the order of the earliest copy's time
        ts = m.get("ts", 0)
        if ts > t:
            continue
        if t - ts >= DAY:
            return False
        work = work_of.get(m.get("turn") or m.get("id"))
        if m.get("sala") or not work:
            continue
        if min(w.get("ts", 0) for w in work) <= t and all(w["id"] not in ends or ends[w["id"]].get("ts", 0) > t for w in work) \
                and unicodedata.normalize("NFC", m.get("text") or "").split():
            return True
    return False
