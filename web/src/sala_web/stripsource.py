"""The strip's rows from sala's own facts, for GET /api/chat (stage G4b-1): `rows(...)` gathers the chat session's facts (stripfacts.py), projects them
(stripproject.py) and returns the rows of the "in progress" panel as the page draws them. chatpage.assemble calls it on every read of GET /api/chat.

A row, as the page gets it:

  text    the first 80 characters of his own message (stripproject builds it)
  state   open, working, deliver-now, answer-ready, closed (aged) or stuck (stripproject's row life); open and working are both drawn "Working", the two ready
          states "Arrived" until the page has words for them
  why     stuck: failed, stopped, dead or asleep; closed: aged; else ""
  at      epoch seconds the row entered its state, where a fact says so (absent otherwise); for a ready state, when the reply was written
  sent    epoch seconds he sent the message: the time the page draws on the row, the same as its bubble's
  reply_head  deliver-now, answer-ready: the first 60 characters of the reply (only when there is one)
  due_handoff answer-ready: true when the reply has been held 24 hours or more (only when true)
  answer  answer-ready: the uuid of the held reply, what a press names (POST /api/chat/press; chatcausal.press)

A computed row never carries `ready`, `tapped` or `item`. A message that is answered has no row: once all its work ended and the reply to it is written and
free to draw, `rows` leaves it out (stripproject's `answered`), whether or not the screen has reported the reply drawn. A "deliver-now" row is listed only while
that reply handed the work on and the new work still runs. A held answer stays an "answer-ready" row (it draws after his next message, or at a press). A row whose
reply is drawn is gone at once. So is one whose reply the conversation has passed (stripproject's "passed"): it has no row and `owed` does not name its reply,
so the thread never appends it at the bottom.

The stackshot-message guard. A stackshot message to a peer is work only when its reply can be paired with it by the message's id (the sender's result says
`message id m-...`, stripfacts puts those ids on the launch as `ids`, and the peer's reply names the id in its header). A message whose result carried no id
(sent before the ids existed, or a result the transcript lacks) can never end, so a row whose only evidence is such a message would stay open until the
24-hour aging closes it. `visible` takes those launches out of the facts before the projection: the row is not drawn at all (not drawn and then closed wrongly,
not drawn for a day). A turn that also launched an Agent or a background Bash keeps its row, for that work. A message with ids stays work, and a row of it closes
as the reply arrives.

The cap. The rows come newest first (by his message's time), at most ROWS_MAX; a live row (open, working, arrived, stuck) is kept before a closed one (a row
drawn in the last minute, or aged), so eight newer closed rows cannot hide it (`cap`). A turn whose
replies at or after the end have no words (the stub) makes no row (stripproject).

The memo. `rows` keeps the last few results in the caller's cache dict, by (the transcript's stamp and how far back it was read, the drawn logs' stamp, the session
state, `now` in 5-second buckets), so a poll that finds the same files and the same session state in the same bucket costs the facts' stat and a dict lookup, not a
projection. A result is computed at the `now` of the first poll of its bucket, so a change that comes with time alone (a row aged a day, the Answered line gone
ten minutes after it was drawn) shows up to 5 seconds late; a change of a file or of the session state has a new key and shows at once.

Failure. Any error in this path returns None and logs at most once a minute (the time of the last log is kept in the caller's cache dict); the caller then
answers with no rows, so GET /api/chat never fails here.
"""

from __future__ import annotations

import contextlib
import logging
from pathlib import Path

from . import stripfacts as SF
from . import stripproject as SP
from . import transcript as TR

log = logging.getLogger("sala_web")      # apphelpers' own logger by name: this module (and so the strip's facts, chatkeep and chatpage) imports no third-party package, so lib/chatdelivered.py can load it

LOG_EVERY = 60.0
BUCKET = 5.0              # seconds: the `now` of the memo's key
MEMO_ENTRIES = 4
ROWS_MAX = 8              # the panel shows at most this many rows, newest first (by his message's time)


def session_state(s) -> str:
    """The session fact of stripproject: "asleep", "alive" (it has a process) or "dead"."""
    return "asleep" if s.sleeping else ("alive" if s.pid else "dead")


def gather(path: Path, state_dir: Path, s, now: float, cache: dict, turns: bool = False, drawn_key: str = "drawn") -> dict:
    """The facts of session `s` from its transcript `path` and sala's chat-rendered logs in `state_dir`, with the session fact set. Blocking; the transcript
    read is cached in `cache` by size and time, so an unchanged transcript costs a stat. `turns`: the one walk also keeps the turns (chatcausal.compute reads them
    from the same cache entry, over the same window, so a cold read parses the file once); they are not part of the returned facts."""
    facts = SF.read_facts(path, [state_dir / "chat-rendered.log.1", state_dir / "chat-rendered.log"], now, None, cache, turns, drawn_key)
    for k in ("turns", "turn_floor", "turn_size"):
        facts.pop(k, None)
    facts["session"] = {"state": session_state(s)}
    return facts


def visible(facts: dict) -> dict:
    """`facts` without the stackshot messages that carry no message id (see the guard in the module text)."""
    out = dict(facts)
    out["launched"] = [w for w in facts.get("launched", []) if w.get("kind") != "message" or w.get("ids")]
    return out


def shape(r: SP.Row) -> dict:
    return {"text": r.text, "state": r.state, "why": r.why, **({"at": int(r.since)} if r.since else {}), **({"sent": int(r.sent)} if r.sent else {}), **({"replied": True} if r.replied else {}),
            **({"reply_head": r.reply_head} if r.reply_head else {}), **({"due_handoff": True} if r.due_handoff else {}),
            **({"answer": r.answer} if r.state == SP.ANSWER_READY and r.answer else {})}


def cap(projected: list[SP.Row]) -> list[SP.Row]:
    """At most ROWS_MAX of `projected` (oldest first, as `project` gives them), newest first. A live row (open, working, arrived, stuck) is kept before a closed
    one: the live rows come first by age, the newest closed rows fill what is left, and the kept rows are returned in one newest-first order."""
    newest = list(reversed(projected))
    if len(newest) <= ROWS_MAX:
        return newest
    live = [r for r in newest if r.state != SP.CLOSED][:ROWS_MAX]
    closed = iter(r for r in newest if r.state == SP.CLOSED)
    keep = {id(r) for r in live} | {id(r) for r, _ in zip(closed, range(ROWS_MAX - len(live)))}
    return [r for r in newest if id(r) in keep]


def _read(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None, facts_lock) -> tuple[list[dict], frozenset, list, dict] | None:
    """(the shaped rows, the uuids of the replies of its ready rows, each row's hand-off message ids as (ids, only), the reply status of each message id) for chat session `sess`, or None when anything failed (logged at most once a minute).
    The result is memoised in `cache` (the module text, THE MEMO); a caller copies a row before it edits it."""
    try:
        if state_dir is None:
            return None        # no drawn-state record to read: no rows
        if sess is None:
            return [], frozenset(), [], {}
        path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id)
        if path is None:
            return [], frozenset(), [], {}
        fc = cache if facts_cache is None else facts_cache
        shared = facts_cache is not None
        with (facts_lock if facts_lock is not None else contextlib.nullcontext()):
            facts = gather(path, state_dir, sess, now, fc, shared, "drawn-strip" if shared else "drawn")
            t, d = fc.get(("t", str(path))), fc.get("drawn-strip" if shared else "drawn")
        key = (str(path), t[:2] if t else None, d[0] if d else None, facts["session"]["state"], int(now // BUCKET))
        memo = cache.setdefault("memo", {})
        if key not in memo:
            projected = SP.project(visible(facts), now)
            kept = cap([r for r in projected if not r.answered])
            out = [shape(r) for r in kept]
            links = [(r.handoffs, r.only_handoffs) for r in kept]
            owed = frozenset(r.answer for r in cap(projected) if r.state in (SP.DELIVER_NOW, SP.ANSWER_READY) and r.answer)
            while len(memo) >= MEMO_ENTRIES:
                del memo[next(iter(memo))]
            memo[key] = (out, owed, links, SP.reply_status(facts, now))
        out, owed, links, replied = memo[key]
        return [dict(r) for r in out], owed, links, replied
    except Exception as ex:
        if now - cache.get("logged", float("-inf")) >= LOG_EVERY or now < cache.get("logged", float("-inf")):
            cache["logged"] = now
            log.warning("strip-source: facts failed, no rows shown: %s", type(ex).__name__)
        return None


def rows(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None) -> list[dict] | None:
    """The computed rows for chat session `sess` (None: it is absent, so no rows), or None when anything failed (logged at most once a minute; the caller
    answers with no rows). `cache` is a dict the caller keeps for this module alone. `facts_cache`: the dict the transcript walk is kept in, when the caller shares
    it with chatcausal (one parse for both); default `cache`. `facts_lock`: the lock every user of `facts_cache` holds while it reads or changes it (the
    walk is fed in place); held here for the one read only, not for the projection."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock)
    return None if got is None else got[0]


def linked(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None) -> tuple[list[dict], list, dict] | None:
    """`rows`, with what stripitems needs to put the board's items beside them: (the rows, each row's hand-off message ids as (ids, only), the reply status of each
    message id (`replies`)); None when the read failed."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock)
    return None if got is None else (got[0], got[2], got[3])


def replies(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None) -> dict | None:
    """{message id: {"replied_at", "drawn", "drawn_at"}} for the stackshot messages the chat session sent that a peer replied to (stripproject.reply_status), from the
    same read and memo as `rows`; {} for no session, None when the read failed. Read only: nothing is recorded for it."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock)
    return None if got is None else got[3]


def owed(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None) -> frozenset:
    """The uuids of the replies that are written and not drawn yet (the `answer` of every deliver-now and answer-ready row of the capped projection, the answered
    ones the panel does not list included; a reply the conversation has passed is in no row, so never here), from the same read and memo as `rows`; empty when there is none or the read failed."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock)
    return frozenset() if got is None else got[1]
