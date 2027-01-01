"""The facts of the chat session's transcript, projected (stripfacts.py reads them, stripproject.py projects them), and what callers take from that one read:

  rows     the projected lines of his own messages, newest first: the move-list handoff reads them (handoff.py)
  held     the replies the chat holds back, each with what a tap on its row does (POST /api/chat/open): the panel lists them (promiserows.py)
  replies  whether each stackshot message the chat session sent was replied to and drawn
  owed     the replies written and not drawn yet: the thread appends them at the bottom (chatthread.py)

A line, as `shape` gives it:

  text    the first 80 characters of his own message (stripproject builds it)
  state   open, working, deliver-now, answer-ready or stuck (stripproject's row life)
  why     stuck: failed, stopped, dead or asleep; else ""
  at      epoch seconds the row entered its state, where a fact says so (absent otherwise); for a ready state, when the reply was written
  sent    epoch seconds he sent the message
  reply_head  deliver-now, answer-ready: the first 60 characters of the reply (only when there is one)
  due_handoff answer-ready: true when the reply has been held 24 hours or more (only when true)
  answer  answer-ready: the uuid of the held reply
  mid     the message's transcript uuid

The "Answer in preparation" panel is not built here: it lists the open promise records and the held replies (promiserows.py).

The stackshot-message guard. A stackshot message to a peer is work only when its reply can be paired with it by the message's id (the sender's result says
`message id m-...`, stripfacts puts those ids on the launch as `ids`, and the peer's reply names the id in its header). A message whose result carried no id
can never end, so `visible` takes those launches out of the facts before the projection. A turn whose replies at or after the end have no words (the stub) makes
no line (stripproject).

The memo. `_read` keeps the last few results in the caller's cache dict, by (the transcript's stamp and how far back it was read, the drawn logs' stamp, the session
state, `now` in 5-second buckets), so a poll that finds the same files and the same session state in the same bucket costs the facts' stat and a dict lookup, not a
projection. A result is computed at the `now` of the first poll of its bucket.

Failure. Any error in this path returns None and logs at most once a minute (the time of the last log is kept in the caller's cache dict); the caller then
answers with nothing.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from pathlib import Path

from . import chatstore
from . import chatsuperseded as CS
from . import chatturns as CT
from . import config as CFG
from . import deliveryqueue as DQ
from . import panelstore as PS
from . import stripfacts as SF
from . import stripproject as SP
from . import transcript as TR

log = logging.getLogger("sala_web")      # apphelpers' own logger by name: this module (and so the strip's facts, chatkeep and chatpage) imports no third-party package, so lib/chatdelivered.py can load it

LOG_EVERY = 60.0
BUCKET = 5.0              # seconds: the `now` of the memo's key
MEMO_ENTRIES = 4
_MEMO_LOCK = threading.Lock()      # the threadpool serves several requests at once on ONE cache: a memo's eviction and insert are one step (_read)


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
    return {"mid": r.message, "text": r.text, "state": r.state, "why": r.why, **({"at": int(r.since)} if r.since else {}), **({"sent": int(r.sent)} if r.sent else {}), **({"replied": True} if r.replied else {}),
            **({"reply_head": r.reply_head} if r.reply_head else {}), **({"due_handoff": True} if r.due_handoff else {}),
            **({"answer": r.answer} if r.state == SP.ANSWER_READY and r.answer else {})}


def _with_store(facts: dict, state_dir: Path, name: str | None, now: float, cache: dict, tkey: tuple) -> dict:
    """`facts` with their lines as the chat store says the screen draws them (panelstore.apply); the facts as they are when no store is asked for, there is none, or
    it cannot be read (a store that fails must not blank the panel). A poll that finds the same files in the same hour as the last call, when that call changed
    nothing, costs a stat; any other call asks apply, whose work kept in the session's slot makes a call with the same match cheap.
    Nothing of the facts is kept from one call to the next: a transcript that grew gives new reply dicts on every call, and a kept answer held the last call's
    ones until the next call read past them, so they died where the collector could not count them against new ones (that, and not the match, made the
    panel's oldest-generation passes come every 19 calls where the transcript alone has them every 22).
    The threadpool serves several requests at once on ONE cache: a session's slot is worked on by one of them at a time (its lock), so what one request keeps
    is never read half made by another (panelstore.slot)."""
    stamp = PS.stamp(state_dir, name) if name else None
    if stamp is None:
        return facts
    since = now // 3600 * 3600 - SP.DAY      # by the hour: the memo of this part does not move with every 5-second bucket
    key = (str(state_dir), name, tkey, stamp, since)
    if cache.get("store") == key:      # the last call, on these files in this hour, changed nothing
        return facts
    try:
        mine = PS.slot(cache, state_dir, name, tkey[0])      # the work of this session's store and transcript: a round of sessions does not throw it out
        with mine["lock"]:
            done = PS.apply(facts, PS.lines_of(state_dir, name, mine), since, mine)
    except Exception as ex:      # noqa: BLE001 - the transcript's facts are still right for the rows
        log.warning("strip-source: store lines not applied: %s", type(ex).__name__)
        return facts
    cache["store"] = key if done is facts else None
    return done


def _sends_only(facts: dict, base: dict, since_ms: int | None) -> dict:
    """`facts` less the words of the transcript's replies (`base`: the facts as the transcript gave them) written from the chat session's switch on
    (chatstore.sends_only_since): the chat draws none of them (chatthread.without_free_words), so none is offered as a row's answer and none heads a row. Its row
    waits on, as for a final reply the store holds as unsent (panelstore.py). This holds with no store line yet (the Stop has not run) and with
    SALA_CHAT_FROM=transcript; the store's own lines, the sent ones, stay."""
    if since_ms is None:
        return facts
    theirs = {r.get("uuid") for r in base.get("replies", [])}
    late = lambda r: r.get("uuid") in theirs and not r.get("void") and chatstore.withheld(since_ms, r.get("ts", 0) * 1000)
    if not any(map(late, facts.get("replies", []))):
        return facts
    return {**facts, "replies": [{**{k: v for k, v in r.items() if k != "text"}, "void": True, "unsent": True} if late(r) else r for r in facts["replies"]]}


def _held(base: dict, rows: list[dict], state_dir: Path, name: str | None, now: float, cache: dict, path: Path, owner: str) -> list[dict]:
    """The replies the chat holds back, oldest first: a tap on the row of one is the only way to it. Three kinds, one shape:
      a digest     the reply to a message of his that he wrote past (a row of the projection, `rows`, that is answer-ready): a tap asks for it to be written fresh, and only
                   the oldest one can be opened (deliveryqueue.head)
      a peer's     the replies of a turn another session started (panelstore.peer_held), less the ones a row of the
                   projection stands for: a tap has them all written afresh
      a send's     a message `sala chat send` stored that waits behind an answer (deliveryqueue.send_states): a tap
                   has that one written afresh
    Each: {"answer": the id a tap names, "ids": every id its replies go by (the store line's, the transcript copy's), "mid": the uuid of his message ("" for a peer's), "text": his
    words (""), "head": the first words of the reply, "sent": epoch seconds, "pressable": whether a tap opens it now, "past": whether he has written since (a peer's: he
    went on without it), "release": the store ids of the drafts a tap on it names (a peer's and a send's),
    "writing": True while a tap is being answered}. `base`: the facts as the transcript gave them, which the store's
    work was paired with."""
    from . import chatcausal as CC     # here, not at the top: chatcausal builds on this module
    ready = [r for r in rows if r["state"] == SP.ANSWER_READY and r.get("answer")]
    first = DQ.head(CC.held(path, owner, state_dir, now)) if ready else frozenset()
    twin: dict[str, str] = {}
    groups, past = [], False
    if name and PS.stamp(state_dir, name):
        try:      # the digests are right without the store: one that fails leaves them alone
            drawable = CC.drawable(path, owner, state_dir, now)      # the causal rule's memo: no read of its own
            released = CS.released(state_dir)
            mine = PS.slot(cache, state_dir, name, str(path))
            with mine["lock"]:
                lines, replies = PS.lines_of(state_dir, name, mine), base.get("replies", [])
                groups, past = PS.peer_held(lines, mine, replies, owner, now, drawable, released, CS.uuids(state_dir))
                twin = PS.store_ids(lines, mine, replies, frozenset(r["answer"] for r in ready))
        except Exception as ex:      # noqa: BLE001
            log.warning("strip-source: held replies of a peer's turn not listed: %s", type(ex).__name__)
    known = {r.get("answer") for r in rows}
    out = [{"answer": r["answer"], "ids": [i for i in (r["answer"], twin.get(r["answer"])) if i], "mid": r["mid"], "text": r["text"], "head": r.get("reply_head", ""),
            "sent": r.get("sent") or r.get("at") or 0, "pressable": r["answer"] in first, "past": False} for r in ready]
    for g in groups:
        if any(m["id"] in known or m["copy"] in known for m in g):
            continue
        out.append({"answer": g[0]["id"], "ids": [i for m in g for i in (m["id"], m["copy"]) if i], "mid": "", "text": "", "head": SP.head_of(CT.unlabeled(CT.strip_markers(g[0]["text"]))),
                    "sent": int(g[0]["ts"] / 1000), "pressable": True, "past": past, "release": [m["id"] for m in g]})
    if name and PS.stamp(state_dir, name):
        try:
            out += _waiting_sends(state_dir, name, cache, path)
        except Exception as ex:      # noqa: BLE001 - the other rows are right without it
            log.warning("strip-source: waiting sends not listed: %s", type(ex).__name__)
    # a draft written afresh is never drawn again, so it has no row
    gone = CS.uuids(state_dir)
    out = [h for h in out if not (h.get("release") and set(h["release"]) <= gone)]
    if name:
        # the drafts a tap is having written afresh: their rows say so
        writing = chatstore.writing(state_dir, name, path, now)
        out = [{**h, "writing": True} if writing & set(h.get("release") or []) else h for h in out]
    return sorted(out, key=lambda h: h["sent"])


def _waiting_sends(state_dir: Path, name: str, cache: dict, path: Path) -> list[dict]:
    """`_held`'s rows for the sends that wait: from the store's lines in the session's slot (no read of its own past them)."""
    mine = PS.slot(cache, state_dir, name, str(path))
    with mine["lock"]:
        lines = PS.lines_of(state_dir, name, mine)
    if not any(lines.sent):
        return []
    states = chatstore.taken_in(
        DQ.send_states(zip(lines.ids, lines.ts, lines.code, strict=True), CS.released_at(state_dir)),
        zip(lines.ids, lines.folds, strict=True), zip(lines.ids, lines.merged, strict=True))
    return [{"answer": i, "ids": [i], "mid": "", "text": "", "head": SP.head_of(own or words), "sent": int(ts / 1000),
             "pressable": True, "past": False, "release": [i]}
            for i, ts, words, own in zip(lines.ids, lines.ts, lines.words, lines.own, strict=True)
            if states.get(i) == DQ.WAITING]


def _read(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None, facts_lock, owner: str | None = None) -> tuple[list[dict], frozenset, dict, list] | None:
    """(the shaped rows, the uuids of the replies of its ready rows, the reply status of each message id, the held replies (`_held`; none unless `owner` is given)) for chat session `sess`, or None when anything failed (logged at most once a minute).
    The result is memoised in `cache` (the module text, THE MEMO); a caller copies a row before it edits it."""
    try:
        if state_dir is None:
            return None        # no drawn-state record to read: no rows
        if sess is None:
            return [], frozenset(), {}, []
        path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id)
        if path is None:
            return [], frozenset(), {}, []
        fc = cache if facts_cache is None else facts_cache
        shared = facts_cache is not None
        with (facts_lock if facts_lock is not None else contextlib.nullcontext()):
            facts = gather(path, state_dir, sess, now, fc, shared, "drawn-strip" if shared else "drawn")
            t, d = fc.get(("t", str(path))), fc.get("drawn-strip" if shared else "drawn")
        gone_stamp, gone = CS.read(state_dir)      # the replies a click on their ready row superseded: their rows are closed (stripproject._row)
        facts["superseded"] = gone
        store_on = PS.active()      # SALA_CHAT_FROM=transcript: the facts as the transcript gave them (panelstore.py)
        name = CFG.chat_session() if store_on else None
        key = (str(path), t[:2] if t else None, d[0] if d else None, facts["session"]["state"], int(now // BUCKET), gone_stamp,
               PS.stamp(state_dir, name), owner)
        since = chatstore.sends_only_since(state_dir, CFG.chat_session())      # whichever place the chat reads from
        key += (since,)
        memo = cache.setdefault("memo", {})
        got = memo.get(key)
        if got is None:
            base = facts
            facts = _with_store(facts, state_dir, name, now, cache, (str(path), t[:2] if t else None))
            facts = _sends_only(facts, base, since)
            projected = SP.project(visible(facts), now)
            kept = list(reversed(projected))       # newest first, all of them
            out = [shape(r) for r in kept]
            owed = frozenset(r.answer for r in projected if r.state in (SP.DELIVER_NOW, SP.ANSWER_READY) and r.answer)
            held = _held(base, [{**d, "answer": r.answer} for d, r in zip(out, kept)], state_dir, name, now, cache, path, owner) if owner else []
            got = (out, owed, SP.reply_status(facts, now), held)
            with _MEMO_LOCK:      # two requests that both missed would drop the same oldest entry (KeyError: no rows) or drop the other's new one
                if key not in memo:
                    while len(memo) >= MEMO_ENTRIES:
                        del memo[next(iter(memo))]
                    memo[key] = got
                got = memo[key]      # the first answer of a key is the one every request of its bucket gets
        out, owed, replied, held = got
        return [dict(r) for r in out], owed, replied, [dict(h) for h in held]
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


def held(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None, facts_lock, owner: str) -> list[dict]:
    """The replies the chat holds back, oldest first (`_held`), from the same read and memo as `rows`; [] when there is none or the read failed."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock, owner)
    return [] if got is None else got[3]


def replies(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None) -> dict | None:
    """{message id: {"replied_at", "drawn", "drawn_at"}} for the stackshot messages the chat session sent that a peer replied to (stripproject.reply_status), from the
    same read and memo as `rows`; {} for no session, None when the read failed. Read only: nothing is recorded for it."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock)
    return None if got is None else got[2]


def owed(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None) -> frozenset:
    """The uuids of the replies that are written and not drawn yet (the `answer` of every deliver-now and answer-ready row of the capped projection, the answered
    ones the panel does not list included; a reply the conversation has passed is in no row, so never here), from the same read and memo as `rows`; empty when there is none or the read failed."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock)
    return frozenset() if got is None else got[1]
