"""The causal visibility rule of the chat (stage G4b-2): which replies of a turn the owner did not start the chat draws, besides the ones it always drew.

THE RULE. With SALA_WEB_CHAT_CAUSAL=on (config.chat_causal; default off) a reply draws in the chat when

  1. the owner started its turn (or spoke into it): as before, no gate;
  2. it is a reply of a scheduled turn, or opens with the owner's mark `[for <owner>]`: as before, no gate (the mark stays the optional urgent mark: it draws at
     once, whatever the gate says);
  3. NEW: it DIGESTS an open row's notice: its turn is the digesting turn of a strip row (stripproject.digests: the turn the latest end of the row's work landed
     in, once every work of the row has ended; a background task's notice, or the reply of a peer the owner's session wrote to), and the reply was written at or after
     that end. The reply draws once, in its place in the file, and the row closes by itself when the screen has drawn it (stripproject: closed, "drawn").

A reply that is none of these stays hidden and counted as a kept line, as before. In particular a notice that lands in a turn that is no digesting turn of a row
(its work was not launched in a turn of the owner's, or the notice names no launched work, or the work's other ends are still to come) makes no row, and the reply
to it is hidden as it was.

THE GATE. A digesting reply keeps the answer gate of readyauto (`last_is_open`, the owner's rule of Dec 7th): it draws at once only while the chat's last message is
the owner's, a pre-answer, unknown, or there is none. When the last message is an answer, the reply is HELD: it loses only the tap (the strip shows it as an
"arrived" row, stripproject: the digesting turn has replied and nothing is drawn; a computed row carries no tap), and it draws, in its place, when the owner's next
message opens the gate. The class of a message comes from the strip's projection (`class_at`): a reply written while some row is still open (work launched, no end
yet) is a "pre-answer", any other an "answer". The Stop hook's record (replyclass.py, lib/hook.sh) is still written and its `background` field is kept; this rule does
not read it. A class that cannot be read leaves the gate open.

ARRIVED ROWS (the rule stated). An arrived row is a computed row whose notice has landed but whose answering reply is not yet drawn. With the switch on, the
digesting reply draws once (when the gate lets it, or at the owner's next message) and the row closes; a notice that landed in another turn makes no row, and its
reply is hidden as before.

FAILURE. Reading the facts or the transcript fails: no reply is drawn by this rule (the chat is as with the switch off), logged at most once a minute. Reading a
class fails: the gate is open. Switch off: `draw` returns an empty set at once and nothing else in the chat changes (every reader takes the set as an optional
argument that defaults to empty).

COST. The set is kept by the transcript's stamp (path, size, time, owner), so a quiet session costs a stat. A changed transcript is read again from its end as far
back as a day (turns, as chatturns reads them, and the strip's facts, which keep their own walk between calls).
"""

from __future__ import annotations

import threading
import time

from . import chatkeep as CK
from . import chatturns as CT
from . import config as CFG
from . import readyauto as RA
from . import stripfacts as SF
from . import stripproject as SP
from . import stripsource as SS
from .apphelpers import log

DAY = 86400.0
MEMO_ENTRIES = 16
LOG_EVERY = 60.0

_LOCK = threading.Lock()
_FACTS: dict = {}            # stripfacts.read_facts's cache, for this module alone
_MEMO: dict = {}
_logged = [float("-inf")]


def class_at(facts: dict, ts_ms: int) -> str:
    """The class of a reply written at `ts_ms`, from the strip's projection: "pre-answer" when some row is still open just before it (work launched, no end yet),
    else "answer"."""
    return "pre-answer" if any(r.state == SP.OPEN for r in SP.project(facts, ts_ms / 1000 - 0.001)) else "answer"


def _candidates(t: CT.Turn, end: float) -> frozenset:
    """The uuids of the replies of turn `t` written at or after `end` (epoch seconds) that have words to draw (a stub, "nothing to say", draws nothing)."""
    return frozenset(r["uuid"] for r in t.replies
                     if r.get("text") and r.get("uuid") and isinstance(r.get("ts"), int) and r["ts"] / 1000 >= end and not CK.is_stub(CT.unlabeled(r["text"])))


def _gate_open(prefix: list, out: set, owner: str, cls) -> bool:
    """The answer gate before the next turn of `prefix`'s end: readyauto.last_is_open of the chat's last message there. Any error leaves it open."""
    try:
        return RA.last_is_open(CT.last_message(prefix, owner, None, frozenset(out)), "", None, cls)
    except Exception:
        return True


def draws_from(turns: list, facts: dict, owner: str, digest: dict | None = None) -> frozenset:
    """The uuids of the replies of `turns` the causal rule draws (the module text). `facts`: the strip's facts (stripsource.visible applied by the caller); `digest`:
    stripproject.digests(facts) (computed when not given). Turns in file order; a held reply is released at the next turn of the owner's."""
    digest = SP.digests(facts, float("inf")) if digest is None else digest
    if not digest:
        return frozenset()
    cls = lambda ts_ms: class_at(facts, ts_ms)
    out: set = set()
    held: list[frozenset] = []
    for i, t in enumerate(turns):
        if t.by == "human":
            for h in held:        # the owner's message opens the gate: what waited draws, in its place
                out |= h
            held = []
            continue
        end = digest.get(t.uuid)
        if end is None:
            continue
        got = _candidates(t, end)
        if not got:
            continue
        if _gate_open(turns[:i], out, owner, cls):
            out |= got
        else:
            held.append(got)
    return frozenset(out)


def _turns(path, size: int, since: float) -> list:
    """The turns at the end of the transcript, from the end back until the window reaches `since` (epoch seconds), the file's start or the window cap."""
    window = CT.WINDOW_FIRST
    while True:
        turns = CT.build_turns(CT._read_window(path, size, window), True)
        first = next((t.start_ts for t in turns if t.start_ts), None)
        if window >= size or window >= CT.WINDOW_CAP or (first is not None and first / 1000 <= since):
            return turns
        window = min(window * 4, CT.WINDOW_CAP)


def compute(path, size: int, owner: str, now: float, cache: dict) -> frozenset:
    """The set for the transcript at `path` (`size` bytes): the causal rule over its last day. Raises on a read error (`draw` catches it)."""
    since = now - DAY
    facts = SS.visible(SF.read_facts(path, [], now, since, cache))
    digest = SP.digests(facts, float("inf"))
    if not digest:
        return frozenset()
    return draws_from(_turns(path, size, since), facts, owner, digest)


def draw(path, owner: str, now: float | None = None) -> frozenset:
    """The uuids of the replies the causal rule draws in the transcript at `path`; empty with the switch off, with no file, and on any error (logged at most once
    a minute: the chat is then as with the switch off)."""
    if not CFG.chat_causal() or path is None:
        return frozenset()
    try:
        st = path.stat()
    except OSError:
        return frozenset()
    key = (str(path), st.st_size, st.st_mtime_ns, owner)
    with _LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            return hit
        t = time.time() if now is None else now
        try:
            out = compute(path, st.st_size, owner, t, _FACTS)
        except Exception as ex:
            if t - _logged[0] >= LOG_EVERY or t < _logged[0]:
                _logged[0] = t
                log.warning("chat-causal: the causal rule could not be read, no reply is drawn by it: %s", type(ex).__name__)
            out = frozenset()
        while len(_MEMO) >= MEMO_ENTRIES:
            del _MEMO[next(iter(_MEMO))]
        _MEMO[key] = out
        return out
