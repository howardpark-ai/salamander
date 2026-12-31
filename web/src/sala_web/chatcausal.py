"""The causal visibility rule of the chat: which replies of a turn the owner did not start the chat draws, besides the ones it always drew.

THE RULE. A reply draws in the chat when

  1. the owner started its turn (or spoke into it): no gate;
  2. it is a reply of a scheduled turn, or opens with the owner's mark `[for <owner>]`: no gate, except that a marked reply that digests an open row's notice
     (rule 3), or sits in a turn that digests no row, goes through rule 3's gate and is held while it is closed. Only the urgent mark,
     `[for <owner>] urgent: <reason>`, draws at once whatever the gate says;
  3. it DIGESTS an open row's notice: its turn is the digesting turn of a strip row (stripproject.digests) and the reply was written at or after that end.
     It draws once, in its place in the file, whether or not something held it for a while. The row closes when the screen has
     drawn it (stripproject: closed, "drawn");
  4. it is labeled `[answer]` (chatturns.split_label) in a turn that digests no row (a peer's message started it and no work was launched): it goes through
     rule 3's gate as a digesting reply does, drawn at once or held as a ready row, never hidden. An unlabeled or `[pre-answer]` reply of such a turn stays hidden.

A reply that is none of these stays hidden and counted as a kept line.

THE GATE. A digesting reply draws at once only while the chat's last message is the owner's, a pre-answer, unknown, or there is none. When the last message
is an answer, the reply is HELD, and the owner's next message withdraws it (it is not drawn as written; the session writes the news fresh). deliveryqueue.decide is the one function that decides
holds and releases; this module builds its facts (the chat's last message, the class of a reply, what the screen drew) and asks it. The class of a message
is its own `[pre-answer]` / `[answer]` label when it has one, else the strip's projection (`class_at`): a reply written while some row is still open is a "pre-answer", any other an "answer". A class that cannot
be read leaves the gate open.

HOLD AND OPEN. A held reply stays out of the chat until the owner's next message (it is then withdrawn, never drawn as written, docs/principles.md SA-15 and SA-16: the answer to his prompt comes first and the session writes the held news fresh from what it received) or until he clicks the
answer-ready line of the panel (POST /api/chat/open, chatopen.py): the session is asked to write the answer fresh from the chat record and the held reply
is superseded. Replies are held one at a time, oldest first (`held`, in file order). The line leaves the panel only when the chat-rendered log says the page
drew the reply. Facts and logs are read from the transcript, never the session, so a dead or asleep session's held reply is listed too.

DRAWN STAYS DRAWN. A reply the chat-rendered logs name was on the screen, so it stays in the thread whatever the window at the end of the transcript still
holds, unless a click superseded it. The logs name it by its transcript uuid (`draw` and `drawable` count it) or, when the page drew it from the store line (the
transcript had no copy of it, or left a withdrawn one out), by the store line's id (`drawable` counts it, and chatview.holds releases that line). What is read is
the log, its one rotated copy and the kept file, which holds what rotated out of them (chatrendered.py).

FAILURE. If the facts or the transcript cannot be read, no reply is drawn by this rule, logged at most once a minute. `draw` returns an empty set when the
rule is switched off, and nothing else in the chat changes.

COST. The set is kept by the transcript's stamp (path, size, time, owner), so a quiet session costs a stat. A changed transcript costs only the appended
lines: the strip's facts walk (stripfacts._Walk, in this module's own cache dict) and the turns (chatturns.TurnBuilder) are fed them, and the class of a reply
is a bisection on the intervals in which a row is open (stripproject.open_at). The kept turns are those of the window at the end of the transcript back a
day, grown to the whole file when it fits chatturns.WINDOW_FIRST, or WINDOW_CAP with no turn older than a day. State kept: the facts cache (`_FACTS`) holds
at most TRANSCRIPTS transcripts; the set memo holds MEMO_ENTRIES sets of uuids.
"""

from __future__ import annotations

import logging
import threading
import time

from . import chatkeep as CK
from . import chatrendered as CR
from . import chatsuperseded as CS
from . import chatturns as CT
from . import deliveryqueue as DQ
from . import readyauto as RA
from . import stripfacts as SF
from . import stripproject as SP
from . import stripsource as SS

DAY = 86400.0
MEMO_ENTRIES = 16
TRANSCRIPTS = 2              # transcripts whose walk and turns are kept between calls
LOG_EVERY = 60.0
log = logging.getLogger("sala_web")      # apphelpers' logger by name: no web package here (lib/ loads this)

_LOCK = threading.Lock()
_FACTS: dict = {}            # stripfacts.read_facts's cache, for this module alone
_MEMO: dict = {}
_SHOWN: dict = {}            # state dir -> (the drawn logs' stamps, the ids they hold)
_LOGGED: dict = {}           # drawn log -> (its stamp, the ids it holds): one that did not change is not read again
_logged = [float("-inf")]


def class_at(facts: dict, ts_ms: int) -> str:
    """The class of a reply written at `ts_ms`, from the strip's projection: "pre-answer" when some row is still open just before it (work launched, no end yet),
    else "answer"."""
    return "pre-answer" if any(r.state == SP.OPEN for r in SP.project(facts, ts_ms / 1000 - 0.001)) else "answer"


def _class_fn(facts: dict):
    """`class_at` of `facts` as a function of the reply's time in ms: the same answers (stripproject.open_at is exact), a bisection instead of a projection."""
    try:
        is_open = SP.open_at(facts)
    except Exception:
        return lambda ts_ms: class_at(facts, ts_ms)        # a fact with no usable time: the projection itself, as before
    return lambda ts_ms: "pre-answer" if is_open(ts_ms / 1000 - 0.001) else "answer"


def _candidates(t: CT.Turn, end: float) -> frozenset:
    """The uuids of the replies of turn `t` written at or after `end` (epoch seconds) that have words to draw (a stub, "nothing to say", draws nothing)."""
    return frozenset(r["uuid"] for r in t.replies
                     if r.get("text") and r.get("uuid") and isinstance(r.get("ts"), int) and r["ts"] / 1000 >= end and not CK.is_void(r["text"], t.by))


def groups_from(turns: list, facts: dict, owner: str, digest: dict | None = None, superseded: frozenset = frozenset()) -> tuple[frozenset, list]:
    """(the uuids of the replies of `turns` the causal rule draws (the module text), the groups still held at the end of `turns`, each the uuids of one turn's
    held replies, oldest first). `facts`: the strip's facts (stripsource.visible applied by the caller); `digest`: stripproject.digests(facts) (computed when not
    given); Turns in file order. Every hold and release
    is deliveryqueue.decide's: a held reply is asked about again at the next turn of the owner's, and is then withdrawn: not drawn as written, above or below the
    answer to his prompt (SA-15, SA-16). Every question is asked on the facts as of its turn: what the screen has drawn
    (`facts["drawn"]`, read for the whole transcript) is not given to `decide`, since the reply is drawn in its place in the file on every read. `superseded`: the uuids of the replies a click on their ready row replaced (chatsuperseded.py): such a
    reply is neither held nor drawn by this rule, whatever the gate says. The turn a click typed (`chatturns.is_click`) is no message of the owner's here: it
    releases no held reply and does not move `prompt`, and it is passed over as the chat's last message; its replies draw by rule 1, as the replies of any turn he started."""
    digest = SP.digests(facts, float("inf")) if digest is None else digest
    base = _class_fn(facts)
    said = {r["ts"]: lab for t in turns for r in t.replies if isinstance(r.get("ts"), int) and r.get("text") and (lab := CT.split_label(r["text"])[0])}
    cls = lambda ts_ms: said.get(ts_ms) or base(ts_ms)      # a reply's own label first, the strip's projection when it has none
    mark = CT._mark_re(owner)
    out: set = set()
    held: list[frozenset] = []
    withdrawn: set = set()    # held replies his message released: never drawn as written (SA-15, SA-16), the session writes the answer fresh at his prompt
    prompt = None             # when the owner's newest message so far was written
    for i, t in enumerate(turns):
        if t.by == "human" and _click_turn(t):
            continue              # a click on a ready row asked for a fresh answer: it opens no gate and releases nothing (its replies draw by rule 1, `drawable_from`)
        if t.by == "human":
            prompt = t.start_ts if t.start_ts is not None else prompt
            for h in held:
                withdrawn.update(h)    # his message opens the gate: what waited is not drawn as written, neither above nor below the answer to his prompt
            held = []
            continue
        end = digest.get(t.uuid)
        if end is None:           # a turn that digests no row: only its marked or `[answer]`-labeled replies are the rule's (a scheduled turn draws whole, with no gate)
            if t.scheduled:
                continue
            got = frozenset(r["uuid"] for r in t.replies if r.get("uuid") and r.get("text") and not CK.is_void(r["text"], t.by)
                            and (CT.says(mark, CT.unlabeled(r["text"])) or CT.split_label(r["text"])[0] == "answer"))
        else:
            got = _candidates(t, end)
        got = got - superseded
        if not got:
            continue
        try:
            last = CT.last_message(turns[:i], owner, CT.is_click, CT.Drawn(out, frozenset().union(*held)))      # a reply still held is no message
        except Exception:
            last = None           # an unreadable last message leaves the gate open
        ctx = DQ.Ctx(last, cls, prompt)
        waits = set()
        for r in t.replies:
            u = r.get("uuid")
            if u not in got:
                continue
            at = r["ts"] if isinstance(r.get("ts"), (int, float)) else float("inf")      # no time: never older than his message
            d = DQ.decide(DQ.ReplyFacts(u, at, RA.urgent_mark(CT.unlabeled(r.get("text") or ""), owner)), ctx)
            if d.kind == DQ.HOLD:
                waits.add(u)
            else:
                out.add(u)          # delivered (a reply with no words is not a candidate)
        if waits:
            held.append(frozenset(waits))
    return CT.Drawn(out, frozenset().union(*held) | withdrawn), held


def _click_turn(t) -> bool:
    """Whether human turn `t` is only a click's turn: its first message is a click's and no later message of the turn is a person's own."""
    if not isinstance(t.user, dict) or not CT.is_click(t.user.get("text") or ""):
        return False
    return all(not isinstance(r.get("extra_user"), dict) or CT.is_click(r["extra_user"].get("text") or "") for r in t.replies)


def drawable_from(turns: list, owner: str, out: frozenset) -> frozenset:
    """The uuids of the replies of `turns` the chat draws by any rule of the module text, whatever the gate: the replies of a turn the owner started (rule 1) or a
    scheduled one and the ones that open with the owner's mark and say something after it (rule 2), whether or not they sit in a thread page, plus `out` (rule 3,
    released). A held reply is none of these until it is released. A stub (nothing to say) is not drawn by any rule."""
    mark = CT._mark_re(owner)
    got: set = set(out)
    for t in turns:
        for r in t.replies:
            uuid, text = r.get("uuid"), r.get("text")
            if not uuid or not text or CK.is_void(text, t.by):
                continue
            said = CT.unlabeled(text)
            if t.by == "human" or t.scheduled or CT.says(mark, said, uuid, out):
                got.add(uuid)
    return frozenset(got)


def draws_from(turns: list, facts: dict, owner: str, digest: dict | None = None, superseded: frozenset = frozenset()) -> frozenset:
    """The uuids of the replies of `turns` the causal rule draws (`groups_from`)."""
    return groups_from(turns, facts, owner, digest, superseded)[0]


def _turns(path, size: int, since: float) -> list:
    """The turns at the end of the transcript, from the end back until the window reaches `since` (epoch seconds), the file's start or the window cap."""
    window = CT.WINDOW_FIRST
    while True:
        turns = CT.build_turns(CT._read_window(path, size, window), True)
        first = next((t.start_ts for t in turns if t.start_ts), None)
        if window >= size or window >= CT.WINDOW_CAP or (first is not None and first / 1000 <= since):
            return turns
        window = min(window * 4, CT.WINDOW_CAP)


def _whole(size: int, floor: int | None, since: float) -> bool:
    """Whether `_turns` would read the whole file of `size` bytes, whose least turn start is `floor` ms: the first window holds it, or it is within the cap and no
    turn starts at or before `since`, so no window stops before the whole."""
    return size <= CT.WINDOW_FIRST or (size <= CT.WINDOW_CAP and (floor is None or floor / 1000 > since))


def compute(path, size: int, owner: str, now: float, cache: dict, superseded: frozenset = frozenset()) -> tuple[frozenset, list, frozenset]:
    """(the set, the groups still held, the replies drawable by any rule: `drawable_from`) for the transcript at `path` (`size` bytes): the causal rule over its last
    day. Raises on a read error (`draw` catches it)."""
    since = now - DAY
    got = SF.read_facts(path, [], now, since, cache, True)
    turns, floor, tsize = got.pop("turns", None), got.pop("turn_floor", None), got.pop("turn_size", None)
    facts = SS.visible(got)
    digest = SP.digests(facts, float("inf"))
    if turns is None or not _whole(tsize, floor, since):
        turns = _turns(path, size, since)
    out, held = groups_from(turns, facts, owner, digest, superseded)
    return out, held, drawable_from(turns, owner, out)


def _trim(cache: dict, keep: str) -> None:
    """Keeps the walks of at most TRANSCRIPTS transcripts in `cache` (the one just read, `keep`, first)."""
    others = [k for k in cache if isinstance(k, tuple) and k[0] == "t" and k[1] != keep]
    for k in others[:max(0, len(others) + 1 - TRANSCRIPTS)]:
        del cache[k]


def _state(path, owner: str, state_dir, now: float | None) -> tuple[frozenset, list, frozenset]:
    """(the set, the held groups, the drawable replies) for the transcript at `path`: all empty with no file, and on any error (logged at most once a minute:
    the chat is then as if the rule were not there)."""
    if path is None:
        return frozenset(), [], frozenset()
    try:
        st = path.stat()
    except OSError:
        return frozenset(), [], frozenset()
    gone_stamp, gone = CS.read(state_dir)
    key = (str(path), st.st_size, st.st_mtime_ns, owner, gone_stamp)
    with _LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            return hit
        t = time.time() if now is None else now
        try:
            out = compute(path, st.st_size, owner, t, _FACTS, gone)
            _trim(_FACTS, str(path))
        except Exception as ex:
            if t - _logged[0] >= LOG_EVERY or t < _logged[0]:
                _logged[0] = t
                log.warning("chat-causal: the causal rule could not be read, no reply is drawn by it: %s", type(ex).__name__)
            out = (frozenset(), [], frozenset())
        while len(_MEMO) >= MEMO_ENTRIES:
            del _MEMO[next(iter(_MEMO))]
        _MEMO[key] = out
        return out


def _shown(state_dir) -> frozenset:
    """The ids the chat-rendered logs in `state_dir` hold, less the superseded ones; read again only when a log changes."""
    if state_dir is None:
        return frozenset()
    paths = [state_dir / CR.KEPT_NAME, state_dir / (CR.LOG_NAME + ".1"), state_dir / CR.LOG_NAME]
    stamp = []
    for p in paths:
        try:
            st = p.stat()
            stamp.append((st.st_size, st.st_mtime_ns))
        except OSError:
            stamp.append(None)
    hit = _SHOWN.get(str(state_dir))
    if hit is None or hit[0] != stamp:
        parts = []
        for p, at in zip(paths, stamp):
            got = _LOGGED.get(str(p))
            if got is None or got[0] != at:
                got = _LOGGED[str(p)] = (at, frozenset(x["uuid"] for x in CR.drawn_lines([p])))
            parts.append(got[1])
        hit = _SHOWN[str(state_dir)] = (stamp, frozenset().union(*parts))
    return hit[1] - CS.uuids(state_dir)


def draw(path, owner: str, now: float | None = None, *, state_dir=None) -> frozenset:
    """The uuids of the replies the causal rule draws in the transcript at `path`; empty with no file and on any error (logged at most once
    a minute: the chat is then as if the rule were not there, but for what the page has drawn). `state_dir`: sala's state directory, where the superseded
    replies and the drawn logs are kept (None: neither is read)."""
    out, _, known = _state(path, owner, state_dir, now)
    if path is None:
        return out
    past = _shown(state_dir) - known      # drawn once, and the window no longer counts it: a report of a reply it does count changes nothing
    return CT.Drawn(out | past, getattr(out, "held", frozenset()) - past) if past else out


def held(path, owner: str, state_dir=None, now: float | None = None) -> list:
    """The groups of replies still held in the transcript at `path`, oldest first: each is the uuids of one turn's replies (the line of the queue: only the first
    can be opened). Empty on any error."""
    return _state(path, owner, state_dir, now)[1]


def drawable(path, owner: str, state_dir=None, now: float | None = None) -> frozenset:
    """The uuids of the replies of the transcript at `path` that the chat draws by some rule of the module text (the owner's turn, a scheduled turn, the owner's
    mark, a released digest), wherever they stand in the file, and the ones the page has drawn (`_shown`). Empty with no file."""
    known = _state(path, owner, state_dir, now)[2]
    return known if path is None else known | _shown(state_dir)
