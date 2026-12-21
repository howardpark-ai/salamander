"""The strip's rows from sala's own facts, for GET /api/chat (stage G4b-1): `rows(...)` gathers the chat session's facts (stripfacts.py), projects them
(stripproject.py) and returns the rows of the "in progress" panel as the page draws them. chatpage.assemble calls it on every read of GET /api/chat.

A row, as the page gets it:

  text    the first 80 characters of his own message (stripproject builds it)
  state   open, working, deliver-now, answer-ready or stuck (stripproject's row life); open and working are both drawn "Working", the two ready
          states "Arrived" until the page has words for them
  why     stuck: failed, stopped, dead or asleep; else ""
  at      epoch seconds the row entered its state, where a fact says so (absent otherwise); for a ready state, when the reply was written
  sent    epoch seconds he sent the message: the time the page draws on the row, the same as its bubble's
  reply_head  deliver-now, answer-ready: the first 60 characters of the reply (only when there is one)
  due_handoff answer-ready: true when the reply has been held 24 hours or more (only when true)
  answer  answer-ready: the uuid of the held reply, what a click names (POST /api/chat/open)

A computed row never carries `ready`, `tapped` or `item`. These are the states the request ledger's open rows show (panelrows.compute): which messages have a row is
the ledger's say, not this module's. A held answer stays an "answer-ready" row (it draws after his next message, or when he clicks its row). A line whose reply is drawn
or whose reply the conversation has passed (stripproject's "passed") is no line, and `owed` does not name a passed reply, so the thread never appends it at the bottom.
Each line carries `mid`, its message's transcript uuid, the ledger's join key (`p:<mid>`); panelrows drops it from the page's rows.

The stackshot-message guard. A stackshot message to a peer is work only when its reply can be paired with it by the message's id (the sender's result says
`message id m-...`, stripfacts puts those ids on the launch as `ids`, and the peer's reply names the id in its header). A message whose result carried no id
(sent before the ids existed, or a result the transcript lacks) can never end, so a row whose only evidence is such a message would stay open until the
day's end drops it. `visible` takes those launches out of the facts before the projection: the row is not drawn at all (not drawn for a day). A turn that also launched an Agent or a background Bash keeps its row, for that work. A message with ids stays work, and a row of it closes
as the reply arrives.

The cap is not here: `rows` and `linked` give every row, newest first, and panelrows.compute keeps those the ledger holds open (none the board tracks) and orders them
with PR.newest. A turn whose replies at or after the end have no words (the stub) makes no row (stripproject).

The memo. `rows` keeps the last few results in the caller's cache dict, by (the transcript's stamp and how far back it was read, the drawn logs' stamp, the session
state, `now` in 5-second buckets), so a poll that finds the same files and the same session state in the same bucket costs the facts' stat and a dict lookup, not a
projection. A result is computed at the `now` of the first poll of its bucket, so a change that comes with time alone (a message a day old) shows up to 5 seconds late; a change of a file or of the session state has a new key and shows at once.

Failure. Any error in this path returns None and logs at most once a minute (the time of the last log is kept in the caller's cache dict); the caller then
answers with no rows, so GET /api/chat never fails here.
"""

from __future__ import annotations

import contextlib
import logging
import re
import threading
from pathlib import Path

from . import chatsuperseded as CS
from . import chatstore as CST
from . import chatturns as CT
from . import config as CFG
from . import panelstore as PS
from . import panelrows as PR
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


WATCH_MAX = 20            # the board items the strip asks the item reader to follow at once (requestitems.RequestItemsCache.watch)


def closed_ends(facts: dict, done: dict, now: float) -> list[dict]:
    """The ends the board gives a message launch that names board items: every item it names is done on the board (`done`: item `board#N`, lowercased -> the
    time it closed, None when that is not known), and closed no earlier than the launch (a message that names an old, long closed item is not ended by it).
    The end has no turn: it ends the launch and digests nothing."""
    out = []
    for w in facts.get("launched", []):
        refs = SP.named_items(w.get("text", "")) if w.get("kind") == "message" else []
        if not refs or not all(r in done for r in refs):
            continue
        at = [done[r] for r in refs]
        if any(a is not None and a < w.get("ts", 0) for a in at):
            continue
        out.append({"id": w["id"], "ts": min(now, max([a for a in at if a is not None] + [w.get("ts", 0)])), "turn": None, "status": "done"})
    return out


def watch_refs(facts: dict) -> list[str]:
    """The board items the open launches of the facts name or made, newest first, at most WATCH_MAX: the items whose state the strip needs from the board (a create
    the session made with a mover, the items a message names). A launch that already has an end is left out."""
    ended = {e.get("id") for e in facts.get("ends", [])}
    out: list[str] = []
    for w in sorted(facts.get("launched", []), key=lambda w: -w.get("ts", 0)):
        if w.get("id") in ended:
            continue
        for r in [f'create:{w["ref"]}'] if w.get("kind") == "create" and w.get("ref") else SP.named_items(w.get("text", "")) if w.get("kind") == "message" else []:
            if r not in out:
                out.append(r)
    return out[:WATCH_MAX]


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


def _peers(base: dict, state_dir: Path, name: str, now: float, cache: dict, path: Path, owner: str, answers: frozenset) -> list[list[dict]]:
    """The groups of held replies of a turn another session started (panelstore.peer_held), less the ones a row of the projection already stands for (a digest reply:
    its row's `answer` is the reply's transcript uuid). `base`: the facts as the transcript gave them, which the store's work was paired against."""
    from . import chatcausal as CC     # here, not at the top: chatcausal builds on this module
    try:      # the rows of the transcript's work are right without these: a store that fails leaves them alone
        drawable = CC.drawable(path, owner, state_dir, now)      # the causal rule's memo: no read of its own
        released = CS.released(state_dir)
        mine = PS.slot(cache, state_dir, name, str(path))
        with mine["lock"]:
            groups = PS.peer_held(PS.lines_of(state_dir, name, mine), mine, base.get("replies", []), owner, now, drawable, released)
        groups = _with_triggers(groups, state_dir, name)
    except Exception as ex:      # noqa: BLE001
        log.warning("strip-source: held replies of a peer's turn not listed: %s", type(ex).__name__)
        return []
    return [g for g in groups if not any(m["id"] in answers or m["copy"] in answers for m in g)]


def _with_triggers(groups: list[list[dict]], state_dir: Path, name: str) -> list[list[dict]]:
    """`groups` with the first reply of each given the "trigger": the body of the delivered message (a store line `from` "other") nearest before it, the one that
    started the turn ('' for none). A failed read gives the groups as they are."""
    if not groups:
        return groups
    try:
        other = sorted(((int(r.get("ts") or 0), r["body"]) for r in CST.lines(state_dir, name) if r.get("from") == "other" and isinstance(r.get("body"), str)),
                       key=lambda x: x[0])
    except Exception as ex:      # noqa: BLE001 - the rows are right without a label from it
        log.warning("strip-source: delivered messages not read: %s", type(ex).__name__)
        return groups
    out = []
    for g in groups:
        before = [b for ts, b in other if ts <= g[0]["ts"]]
        out.append([{**g[0], "trigger": before[-1] if before else ""}, *g[1:]])
    return out


_ITEM_REF = re.compile(r"\b[a-z][a-z0-9-]*#\d+\b")
_SENDER = re.compile(r"(?m)^\s*from: *([A-Za-z0-9][A-Za-z0-9._-]*)|\bfrom-name=\"([^\"\n]+)\"|\[stackshot message\] from ([A-Za-z0-9][A-Za-z0-9._-]*)")
LABEL_MAX = 80


def _plain_words(text: str, n: int) -> str:
    """The first line of `text` with no markup: a link keeps its text, an address and the marks of code and emphasis go, cut at `n` characters."""
    line = next((ln for ln in text.split("\n") if ln.strip()), "")
    line = CT._MD_LINK.sub(r"\1", line)
    line = re.sub(r"https?://\S+|\]\(|[`*_<>]+", "", line)
    line = re.sub(r"^[#>\-\s]+", "", " ".join(line.split()))
    return line if len(line) <= n else line[:n - 1].rstrip() + "\u2026"


def peer_label(body: str, reply_text: str) -> str:
    """The words of a held reply's row, plain text: the delivered message `body` that started the turn gives "<item ref like demo-a#12, else the sender> <its first line
    past the header>"; with none, the first line of the reply (`reply_text`). Never a link or an address."""
    body = body or ""
    ref = _ITEM_REF.search(CT._MD_LINK.sub(r"\1", body))
    sent = _SENDER.search(body)
    who = ref.group(0) if ref else next((g for g in sent.groups() if g), "") if sent else ""
    subject = _plain_words(CT._phrase({"text": body}), 50) if body.strip() else ""
    if subject.startswith(("from:", "[stackshot")) or subject == who:
        subject = ""      # the phrase found no line past the header
    label = " ".join(x for x in (who, subject.removeprefix(who).strip()) if x) or _plain_words(reply_text, LABEL_MAX)
    return label if len(label) <= LABEL_MAX else label[:LABEL_MAX - 1].rstrip() + "\u2026"


def peer_row(group: list[dict]) -> dict:
    """The strip's answer-ready row of one group of held replies (`_peers`): the words of the delivered message that started the turn (`peer_label`; the reply's first
    words when the store has none), under them the oldest reply's first words (`reply_head`), the time it was written, and its store id as `answer` (what a tap names,
    POST /api/chat/open)."""
    m = group[0]
    at = int(m["ts"] / 1000)
    head = _plain_words(m["text"], 60)
    return {"text": peer_label(m.get("trigger", ""), m["text"]), "state": SP.ANSWER_READY, "why": "", "at": at, "sent": at, "answer": m["id"],
            **({"reply_head": head} if head else {})}


def _read(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None, facts_lock, done: dict | None = None,
          owner: str | None = None) -> tuple[list[dict], frozenset, list, dict, list, list] | None:
    """(the shaped rows, the uuids of the replies of its ready rows, each row's hand-off message ids as (ids, only), the reply status of each message id, the board items to follow, the groups of held replies of another session's turn (`_peers`; none unless `owner` is given)) for chat session `sess`, or None when anything failed (logged at most once a minute).
    `done`: the items the board says are done (`closed_ends`), {`board#N` lowercased: when it closed or None}.
    The result is memoised in `cache` (the module text, THE MEMO); a caller copies a row before it edits it."""
    try:
        if state_dir is None:
            return None        # no drawn-state record to read: no rows
        if sess is None:
            return [], frozenset(), [], {}, [], []
        path = TR.transcript_path(projects_dir, sess.cwd, sess.session_id)
        if path is None:
            return [], frozenset(), [], {}, [], []
        fc = cache if facts_cache is None else facts_cache
        shared = facts_cache is not None
        with (facts_lock if facts_lock is not None else contextlib.nullcontext()):
            facts = gather(path, state_dir, sess, now, fc, shared, "drawn-strip" if shared else "drawn")
            t, d = fc.get(("t", str(path))), fc.get("drawn-strip" if shared else "drawn")
        gone_stamp, gone = CS.read(state_dir)      # the replies a click on their ready row superseded: their rows are closed (stripproject._row)
        facts["superseded"] = gone
        done = done or {}
        store_on = PS.active()      # SALA_CHAT_FROM=transcript: the facts as the transcript gave them (panelstore.py)
        name = CFG.chat_session() if store_on else None
        key = (str(path), t[:2] if t else None, d[0] if d else None, facts["session"]["state"], int(now // BUCKET), gone_stamp, frozenset(done.items()),
               PS.stamp(state_dir, name), owner)
        memo = cache.setdefault("memo", {})
        got = memo.get(key)
        if got is None:
            facts = {**facts, "ends": facts["ends"] + closed_ends(facts, done, now)} if done else facts
            base = facts
            facts = _with_store(facts, state_dir, name, now, cache, (str(path), t[:2] if t else None))
            projected = SP.project(visible(facts), now)
            kept = list(reversed(projected))       # newest first, all of them: panelrows puts the ledger's rows, the lines and the items together and caps once
            out = [shape(r) for r in kept]
            links = [(r.handoffs, r.only_handoffs) for r in kept]
            owed = frozenset(r.answer for r in PR.newest(list(reversed(projected)), key=lambda r: r.sent or 0) if r.state in (SP.DELIVER_NOW, SP.ANSWER_READY) and r.answer)
            held = _peers(base, state_dir, name, now, cache, path, owner, frozenset(r.answer for r in projected if r.answer)) if owner and name and PS.stamp(state_dir, name) else []
            got = (out, owed, links, SP.reply_status(facts, now), watch_refs(visible(facts)), held)
            with _MEMO_LOCK:      # two requests that both missed would drop the same oldest entry (KeyError: no rows) or drop the other's new one
                if key not in memo:
                    while len(memo) >= MEMO_ENTRIES:
                        del memo[next(iter(memo))]
                    memo[key] = got
                got = memo[key]      # the first answer of a key is the one every request of its bucket gets
        out, owed, links, replied, watch, held = got
        return [dict(r) for r in out], owed, links, replied, watch, [[dict(m) for m in g] for g in held]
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
    return None if got is None else PR.compute(got[0], got[2], None)


def linked(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None = None, facts_lock=None, done: dict | None = None,
           owner: str | None = None) -> tuple[list[dict], list, list[str]] | None:
    """The lines, newest first and not capped, with what panelrows needs to tell which request a board item tracks: (the lines, each one's hand-off message ids as
    (ids, only), the board items the open launches name or made: the ones whose state the caller asks the board for); None when the read failed. `done`: the items
    the board says are done, which end a message that names them (`closed_ends`). `owner`: the owner's name, so that the read is the one `peers` makes (the same memo)."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock, done, owner)
    return None if got is None else (got[0], got[2], got[4])


def peers(sess, projects_dir: Path, state_dir: Path | None, now: float, cache: dict, facts_cache: dict | None, facts_lock, owner: str, done: dict | None = None) -> list[list[dict]]:
    """The groups of replies held back that came of a turn another session started, oldest first (panelstore.peer_held; each reply {"id", "ts", "text", "copy"}), from
    the same read and memo as `linked` called with the same `owner` and `done`; [] when there is none or the read failed. Each group is one answer-ready row (`peer_row`)."""
    got = _read(sess, projects_dir, state_dir, now, cache, facts_cache, facts_lock, done, owner)
    return [] if got is None else got[5]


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
