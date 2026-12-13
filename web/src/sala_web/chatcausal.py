"""The causal visibility rule of the chat (stage G4b-2): which replies of a turn the owner did not start the chat draws, besides the ones it always drew.

THE RULE. A reply draws in the chat when

  1. the owner started its turn (or spoke into it): as before, no gate;
  2. it is a reply of a scheduled turn, or opens with the owner's mark `[for <owner>]`: as before, no gate, except that a marked reply that digests an open row's
     notice (rule 3), or that sits in a turn that digests no row (a peer's message starts it), goes through rule 3's gate like any digesting reply, and is held
     while the gate is closed. Only the urgent mark, `[for <owner>] urgent: <reason>`, draws at once whatever the gate says. A session that marks every reply it
     addresses to the owner is held to one reply after his last message;
  3. NEW: it DIGESTS an open row's notice: its turn is the digesting turn of a strip row (stripproject.digests: the turn the latest end of the row's work landed
     in, once every work of the row has ended; a background task's notice, or the reply of a peer the owner's session wrote to), and the reply was written at or after
     that end. The reply draws once, in its place in the file when nothing held it, and right below the owner's message that released it when it waited (HOLD AND
     PRESS), and the row closes by itself when the screen has drawn it (stripproject: closed, "drawn").

A reply that is none of these stays hidden and counted as a kept line, as before. In particular a notice that lands in a turn that is no digesting turn of a row
(its work was not launched in a turn of the owner's, or the notice names no launched work, or the work's other ends are still to come) makes no row, and the reply
to it is hidden as it was.

THE GATE. A digesting reply keeps the answer gate (deliveryqueue.py, the owner's rule of Dec 7th): it draws at once only while the chat's last message is
the owner's, a pre-answer, unknown, or there is none. When the last message is an answer, the reply is HELD: it loses only the tap (the strip shows it as an
"arrived" row, stripproject: the digesting turn has replied and nothing is drawn; a computed row carries no tap), and it draws, right below the owner's next
message (never above it, whatever the file's order), when that message opens the gate. The hold and the release are deliveryqueue.decide's, the one function in the
code that decides them: this module builds its facts (the chat's last message, the class of a reply, what the screen drew) and asks it. The class of a message comes from the strip's projection (`class_at`): a reply written while some row is still open (work launched, no end
yet) is a "pre-answer", any other an "answer". The Stop hook's record (replyclass.py, lib/hook.sh) is still written and its `background` field is kept; this rule does
not read it. A class that cannot be read leaves the gate open.

ARRIVED ROWS (the rule stated). An arrived row is a computed row whose notice has landed but whose answering reply is not yet drawn. The
digesting reply draws once (when the gate lets it, or at the owner's next message) and the row closes; a notice that landed in another turn makes no row, and its
reply is hidden as before.

HOLD AND PRESS. A held reply (the gate was closed) is kept out of the chat until the owner's next message (then it draws below that message: `Drawn.late`, and the
page moves it there), or until he PRESSES it: the answer-ready line
of the panel names the reply (its `answer`), and a press (`press`, POST /api/chat/press) writes the reply's uuids to the press log (<sala state>/chat-pressed.log,
one JSON line each, written under a lock). A pressed reply draws at the bottom of the chat, whatever the gate says, and no turn is
sent to the session: the press is only a line in sala's own log, and the session is never asked anything. Replies are held one at a time, oldest first: the groups
still held (`held`, in file order) are the line of the queue, and only the first can be pressed (the others wait for it, and become the first when it is drawn).
A press is never a delivery: the line leaves the panel only when the chat-rendered log says the page drew the reply (stripproject), and a pressed reply that the
page has not drawn yet is still an answer-ready line. The press reads the transcript and the logs and never the session, so a dead or asleep session's held reply
can be pressed too (the line does not wait for a process).

FAILURE. Reading the facts or the transcript fails: no reply is drawn by this rule (the chat is as if the rule were not there), logged at most once a minute. Reading a
class fails: the gate is open. Switch off: `draw` returns an empty set at once and nothing else in the chat changes (every reader takes the set as an optional
argument that defaults to empty).

COST (stage G4b-2b). The set is kept by the transcript's stamp (path, size, time, owner), so a quiet session costs a stat. A changed transcript costs the lines
appended to it, not the file: the strip's facts walk (stripfacts._Walk, in this module's own cache dict) is fed the appended lines and keeps the turns of the same
lines (chatturns.TurnBuilder), so there is no second read of the window; the class of a reply is a bisection on the intervals in which a row is open
(stripproject.open_at), not a projection of every fact. What is left per change is a pass over the facts (the digesting turns, the intervals) and over the turns
(the gate), none of it parsing.
The kept turns are exactly those of the read the rule always made (the end of the transcript back a day) when that read is the whole file: the file is no longer
than the first window (chatturns.WINDOW_FIRST), or it is no longer than the cap (WINDOW_CAP) and no turn in it starts more than a day back, since then the
window grows to the whole file. Any other file (a longer one, one with a turn older than a day) is read as before: turns from the window at its end, the facts
as before. State kept: the facts cache (`_FACTS`) holds at most TRANSCRIPTS transcripts, each with its facts and its turns (their texts), as large as the file's
text up to the cap; the set memo holds MEMO_ENTRIES sets of uuids.
"""

from __future__ import annotations

import fcntl
import json
import os
import threading
import time
from pathlib import Path

from . import chatkeep as CK
from . import chatsuperseded as CS
from . import chatturns as CT
from . import deliveryqueue as DQ
from . import readyauto as RA
from . import stripfacts as SF
from . import stripproject as SP
from . import stripsource as SS
from .apphelpers import log

DAY = 86400.0
MEMO_ENTRIES = 16
TRANSCRIPTS = 2              # transcripts whose walk and turns are kept between calls
LOG_EVERY = 60.0
PRESS_FILE = "chat-pressed.log"
PRESS_LOCK = "chat-pressed.lock"
PRESS_CAP = 64 * 1024        # the log keeps at most this many bytes: a write that would pass it keeps the newest half

_LOCK = threading.Lock()
_FACTS: dict = {}            # stripfacts.read_facts's cache, for this module alone
_MEMO: dict = {}
_PRESSED: dict = {}          # state dir -> (the log's stamp, the uuids it holds)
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
                     if r.get("text") and r.get("uuid") and isinstance(r.get("ts"), int) and r["ts"] / 1000 >= end and not CK.is_stub(CT.unlabeled(r["text"])))


def groups_from(turns: list, facts: dict, owner: str, digest: dict | None = None, pressed: frozenset = frozenset(),
                superseded: frozenset = frozenset()) -> tuple[frozenset, list]:
    """(the uuids of the replies of `turns` the causal rule draws (the module text), the groups still held at the end of `turns`, each the uuids of one turn's
    held replies, oldest first). `facts`: the strip's facts (stripsource.visible applied by the caller); `digest`: stripproject.digests(facts) (computed when not
    given); `pressed`: the uuids the owner pressed: a group with one of them draws at once, whatever the gate says. Turns in file order. Every hold and release
    is deliveryqueue.decide's: a held reply is asked about again at the next turn of the owner's, and one that waited is drawn AFTER that turn (`Drawn.late` maps
    its uuid to the uuid of the turn of the owner's that released it), never above it. Every question is asked on the facts as of its turn: what the screen has drawn
    (`facts["drawn"]`, read for the whole transcript) is not given to `decide`, since a reply the screen drew below the owner's message (it waited) must stay below it
    on the next read, not fall back to its place in the file. `superseded`: the uuids of the replies a click on their ready row replaced (chatsuperseded.py): such a
    reply is neither held nor drawn by this rule, whatever the gate says. The turn a click typed (`chatturns.is_click`) is no message of the owner's here: it
    releases no held reply and does not move `prompt`, and it is passed over as the chat's last message; its replies draw by rule 1, as the replies of any turn he started."""
    digest = SP.digests(facts, float("inf")) if digest is None else digest
    cls = _class_fn(facts)
    mark = CT._mark_re(owner)
    out: set = set()
    late: dict = {}
    held: list[frozenset] = []
    stamp: dict = {}          # uuid -> when the held reply was written
    prompt = None             # when the owner's newest message so far was written
    for i, t in enumerate(turns):
        if t.by == "human" and _click_turn(t):
            continue              # a click on a ready row asked for a fresh answer: it opens no gate and releases nothing (its replies draw by rule 1, `drawable_from`)
        if t.by == "human":
            prompt = t.start_ts if t.start_ts is not None else prompt
            ctx = DQ.Ctx({"by": "human", "ts": t.start_ts}, cls, prompt)       # his message opens the gate: what waited is asked about again
            for h in held:
                for u in h:
                    d = DQ.decide(DQ.ReplyFacts(u, stamp[u]), ctx)
                    out.add(u)
                    if d.kind == DQ.DELIVER and d.place == DQ.AFTER_PROMPT:
                        late[u] = t.uuid
            held = []
            continue
        end = digest.get(t.uuid)
        if end is None:           # a turn that digests no row: only its marked replies are the rule's (a scheduled turn draws whole, with no gate)
            if t.scheduled:
                continue
            got = frozenset(r["uuid"] for r in t.replies if r.get("uuid") and r.get("text") and not CK.is_stub(CT.unlabeled(r["text"]))
                            and CT.says(mark, CT.unlabeled(r["text"])))
        else:
            got = _candidates(t, end)
        got = got - superseded
        if not got:
            continue
        press = not got.isdisjoint(pressed)
        try:
            last = None if press else CT.last_message(turns[:i], owner, CT.is_click, CT.Drawn(out, frozenset().union(*held)))      # a reply still held is no message
        except Exception:
            last = None           # an unreadable last message leaves the gate open
        ctx = DQ.Ctx(last, cls, prompt)
        waits = set()
        for r in t.replies:
            u = r.get("uuid")
            if u not in got:
                continue
            at = r["ts"] if isinstance(r.get("ts"), (int, float)) else float("inf")      # no time: never older than his message
            d = DQ.decide(DQ.ReplyFacts(u, at, RA.urgent_mark(CT.unlabeled(r.get("text") or ""), owner), press), ctx)
            if d.kind == DQ.HOLD:
                waits.add(u)
                stamp[u] = at
            else:
                out.add(u)          # delivered (a reply with no words is not a candidate)
        if waits:
            held.append(frozenset(waits))
    return CT.Drawn(out, frozenset().union(*held), late), held


def _click_turn(t) -> bool:
    """Whether human turn `t` is only a click's turn: its first message is a click's and no later message of the turn is a person's own."""
    if not isinstance(t.user, dict) or not CT.is_click(t.user.get("text") or ""):
        return False
    return all(not isinstance(r.get("extra_user"), dict) or CT.is_click(r["extra_user"].get("text") or "") for r in t.replies)


def drawable_from(turns: list, owner: str, out: frozenset) -> frozenset:
    """The uuids of the replies of `turns` the chat draws by any rule of the module text, whatever the gate: the replies of a turn the owner started (rule 1) or a
    scheduled one and the ones that open with the owner's mark and say something after it (rule 2), whether or not they sit in a thread page, plus `out` (rule 3,
    released or pressed). A held reply is none of these until it is released or pressed. A stub (nothing to say) is not drawn by any rule."""
    mark = CT._mark_re(owner)
    got: set = set(out)
    for t in turns:
        for r in t.replies:
            uuid, text = r.get("uuid"), r.get("text")
            if not uuid or not text or CK.is_stub(CT.unlabeled(text)):
                continue
            said = CT.unlabeled(text)
            if t.by == "human" or t.scheduled or CT.says(mark, said, uuid, out):
                got.add(uuid)
    return frozenset(got)


def draws_from(turns: list, facts: dict, owner: str, digest: dict | None = None, pressed: frozenset = frozenset(), superseded: frozenset = frozenset()) -> frozenset:
    """The uuids of the replies of `turns` the causal rule draws (`groups_from`)."""
    return groups_from(turns, facts, owner, digest, pressed, superseded)[0]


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


def compute(path, size: int, owner: str, now: float, cache: dict, pressed: frozenset = frozenset(), superseded: frozenset = frozenset()) -> tuple[frozenset, list, frozenset]:
    """(the set, the groups still held, the replies drawable by any rule: `drawable_from`) for the transcript at `path` (`size` bytes): the causal rule over its last
    day. Raises on a read error (`draw` catches it)."""
    since = now - DAY
    got = SF.read_facts(path, [], now, since, cache, True)
    turns, floor, tsize = got.pop("turns", None), got.pop("turn_floor", None), got.pop("turn_size", None)
    facts = SS.visible(got)
    digest = SP.digests(facts, float("inf"))
    if turns is None or not _whole(tsize, floor, since):
        turns = _turns(path, size, since)
    out, held = groups_from(turns, facts, owner, digest, pressed, superseded)
    return out, held, drawable_from(turns, owner, out)


def _trim(cache: dict, keep: str) -> None:
    """Keeps the walks of at most TRANSCRIPTS transcripts in `cache` (the one just read, `keep`, first)."""
    others = [k for k in cache if isinstance(k, tuple) and k[0] == "t" and k[1] != keep]
    for k in others[:max(0, len(others) + 1 - TRANSCRIPTS)]:
        del cache[k]


def _pressed(state_dir) -> tuple:
    """(the press log's stamp, the uuids it holds) for `state_dir`; empty for none. Read again only when the file's size or time changed."""
    if state_dir is None:
        return None, frozenset()
    f = Path(state_dir) / PRESS_FILE
    try:
        st = f.stat()
    except OSError:
        return None, frozenset()
    stamp = (st.st_size, st.st_mtime_ns, st.st_ino)
    hit = _PRESSED.get(str(state_dir))
    if hit is not None and hit[0] == stamp:
        return hit
    ids: set = set()
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and isinstance(d.get("uuids"), list):
                    ids.update(u for u in d["uuids"] if isinstance(u, str))
    except OSError:
        return None, frozenset()
    if len(_PRESSED) >= 8:
        _PRESSED.clear()
    _PRESSED[str(state_dir)] = got = (stamp, frozenset(ids))
    return got


def pressed_stamp(state_dir):
    """The press log's stamp: it changes when a press is written (a key for what depends on the presses)."""
    return _pressed(state_dir)[0]


def pressed(state_dir) -> frozenset:
    """The uuids of the replies the owner has pressed (the press log of `state_dir`)."""
    return _pressed(state_dir)[1]


def press(state_dir, uuids, now: float | None = None) -> None:
    """Appends one line to the press log: the replies of one held group, pressed together. Under an exclusive lock, so two writers lose nothing. Raises OSError
    when the file cannot be written (the route answers 500). The file is mode 600 and never passes PRESS_CAP: a write that would pass it keeps the newest half."""
    root = Path(state_dir)
    root.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"t": int(time.time() if now is None else now), "uuids": sorted(uuids)}) + "\n"
    lock = os.open(root / PRESS_LOCK, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        f = root / PRESS_FILE
        try:
            old = f.read_bytes()
        except OSError:
            old = b""
        if len(old) + len(line) > PRESS_CAP:
            keep = old[len(old) // 2:]
            old = keep[keep.find(b"\n") + 1:] if b"\n" in keep else b""
        tmp = root / (PRESS_FILE + f".{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(old + line.encode("utf-8"))
        os.replace(tmp, f)
    finally:
        os.close(lock)


def _state(path, owner: str, state_dir, now: float | None) -> tuple[frozenset, list, frozenset]:
    """(the set, the held groups, the drawable replies) for the transcript at `path`: all empty with no file, and on any error (logged at most once a minute:
    the chat is then as if the rule were not there)."""
    if path is None:
        return frozenset(), [], frozenset()
    try:
        st = path.stat()
    except OSError:
        return frozenset(), [], frozenset()
    stamp, ids = _pressed(state_dir)
    gone_stamp, gone = CS.read(state_dir)
    key = (str(path), st.st_size, st.st_mtime_ns, owner, stamp, gone_stamp)
    with _LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            return hit
        t = time.time() if now is None else now
        try:
            out = compute(path, st.st_size, owner, t, _FACTS, ids, gone)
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


def draw(path, owner: str, now: float | None = None, *, state_dir=None) -> frozenset:
    """The uuids of the replies the causal rule draws in the transcript at `path`; empty with no file and on any error (logged at most once
    a minute: the chat is then as if the rule were not there). `state_dir`: sala's state directory, where the owner's presses are kept (None: no press is read)."""
    return _state(path, owner, state_dir, now)[0]


def late(path, owner: str, state_dir=None, now: float | None = None) -> dict:
    """{uuid: the uuid of the turn of the owner's that released it} for the replies of the transcript at `path` that waited and draw after that turn (the page puts
    each right below its turn: chatthread.answer). Empty on any error."""
    return dict(getattr(_state(path, owner, state_dir, now)[0], "late", {}))


def held(path, owner: str, state_dir=None, now: float | None = None) -> list:
    """The groups of replies still held in the transcript at `path`, oldest first: each is the uuids of one turn's replies (the line of the queue: only the first
    can be pressed). Empty on any error."""
    return _state(path, owner, state_dir, now)[1]


def drawable(path, owner: str, state_dir=None, now: float | None = None) -> frozenset:
    """The uuids of the replies of the transcript at `path` that the chat draws by some rule of the module text (the owner's turn, a scheduled turn, the owner's
    mark, a released or pressed digest), wherever they stand in the file. Empty on any error."""
    return _state(path, owner, state_dir, now)[2]
