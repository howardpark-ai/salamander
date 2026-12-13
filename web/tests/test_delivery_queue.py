"""The one hold-decision function (`deliveryqueue.decide`): its rule matrix, the replay of the reply that was drawn above the owner's message, and a source check
that no second copy of the rule exists.

The replay: a reply written while the chat's last message is an answer is held; the owner types a message later; the reply is then released. It must be drawn
AFTER his message (never above it), on a page that holds both and on a page too small to hold both.

All names are invented."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from sala_web import chatcausal as CC
from sala_web import deliveryqueue as DQ
from test_chat_hold_marked import SECOND, after_his_message, cold, marked, page, w  # noqa: F401  (w is the fixture)
from test_chat_causal import OWNER
from sala_web import stripfacts as SF
from sala_web import stripsource as SS
from test_strip_facts import T0, assistant, say, user

SRC = Path(DQ.__file__).parent


def R(ts=10, **kw):
    return DQ.ReplyFacts(kw.pop("uuid", "r"), ts, **kw)


def closed(**kw):
    return DQ.Ctx(last={"by": "reply", "ts": 5}, cls=lambda ts: "answer", **kw)


def opened(**kw):
    return DQ.Ctx(last={"by": "reply", "ts": 5}, cls=lambda ts: "pre-answer", **kw)


def boom(ts):
    raise RuntimeError("no class")


# ---------- the matrix ----------

@pytest.mark.parametrize("reply, ctx, want", [
    (R(), opened(), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),
    (R(), DQ.Ctx(), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),                                              # no last message: open
    (R(), DQ.Ctx(last={"by": "human", "ts": 5}, cls=lambda ts: "answer"), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),
    (R(), closed(), (DQ.HOLD, DQ.GATE, DQ.IN_ORDER)),
    (R(pressed=True), closed(), (DQ.DELIVER, DQ.PRESSED, DQ.IN_ORDER)),
    (R(urgent=True), closed(), (DQ.DELIVER, DQ.URGENT, DQ.IN_ORDER)),
    (R(), DQ.Ctx(last={"by": "reply", "ts": 5}), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),                 # no class function: open
    (R(), DQ.Ctx(last={"by": "reply", "ts": 5}, cls=boom), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),       # a class that raises: open
    (R(), DQ.Ctx(last={"by": "reply", "ts": 5}, cls=lambda ts: None), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),
    (R(final=False, pressed=True), opened(), (DQ.HOLD, DQ.HOOKS, DQ.IN_ORDER)),                           # hooks hold even a pressed reply
    (R(has_words=False), opened(), (DQ.DROP, DQ.NO_WORDS, DQ.IN_ORDER)),
    (R(), opened(drawn=frozenset({"r"})), (DQ.DROP, DQ.DRAWN, DQ.IN_ORDER)),
    (R(uuid=None), opened(drawn=frozenset({"r"})), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),
    (R(ts=10), closed(prompt=20), (DQ.HOLD, DQ.GATE, DQ.IN_ORDER)),
    (R(ts=10), DQ.Ctx(last={"by": "human", "ts": 20}, prompt=20), (DQ.DELIVER, DQ.OPEN_GATE, DQ.AFTER_PROMPT)),   # waited: drawn after his message
    (R(ts=10, pressed=True), closed(prompt=20), (DQ.DELIVER, DQ.PRESSED, DQ.AFTER_PROMPT)),
    (R(ts=10), DQ.Ctx(prompt=20, shown=15), (DQ.DROP, DQ.PASSED, DQ.IN_ORDER)),                          # he typed and a newer reply was drawn
    (R(ts=10), DQ.Ctx(prompt=20, shown=5), (DQ.DELIVER, DQ.OPEN_GATE, DQ.AFTER_PROMPT)),                  # the drawn reply is older: not passed
    (R(ts=10), DQ.Ctx(prompt=20), (DQ.DELIVER, DQ.OPEN_GATE, DQ.AFTER_PROMPT)),
    (R(ts=20), DQ.Ctx(prompt=20, shown=30), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),                    # a tie goes to the reply
    (R(ts=30), DQ.Ctx(prompt=20, shown=30), (DQ.DELIVER, DQ.OPEN_GATE, DQ.IN_ORDER)),
])
def test_decide_matrix(reply, ctx, want):
    d = DQ.decide(reply, ctx)
    assert (d.kind, d.reason, d.place) == want


def test_head_is_the_oldest_group_only():
    assert DQ.head([]) == frozenset()
    assert DQ.head([frozenset({"a"}), frozenset({"b"})]) == frozenset({"a"})


def test_a_press_is_not_blocked_by_a_closed_gate_but_is_by_the_hooks():
    assert DQ.decide(R(pressed=True), closed()).kind == DQ.DELIVER
    assert DQ.decide(R(pressed=True, final=False), closed()).kind == DQ.HOLD


# ---------- the replay ----------

def test_a_reply_held_behind_an_answer_and_released_by_his_next_message_is_drawn_after_it_never_above_it(w):
    w.lines(*after_his_message())                                       # rB (31) is the second reply: held behind the answer a3
    assert SECOND not in w.texts() and CC.held(w.path, OWNER, w.state) == [frozenset({"rB"})]
    cold()
    w.lines(*after_his_message(), user("h3", 50, "thanks"))
    ids = [m["uuid"] for m in page(w, 50)]
    assert ids.index("h3") < ids.index("rB"), ids                       # after his message
    assert ids[-2:] == ["h3", "rB"]
    small = [m["uuid"] for m in page(w, 1)]                              # a page too small for both: the reply is not above his message
    assert "rB" in small and ("h3" not in small or small.index("h3") < small.index("rB")), small
    assert "rB" in CC.drawable(w.path, OWNER, w.state)                  # unread counts and notices see the same set as before


def test_the_released_reply_is_answered_below_his_message_when_the_session_answers_it_too(w):
    w.lines(*after_his_message(), user("h3", 50, "thanks"), assistant("a4", 51, say("You are welcome.")))
    ids = [m["uuid"] for m in page(w, 50)]
    assert ids[-3:] == ["h3", "rB", "a4"], ids


# ---------- the replay with the screen's drawn log ----------

def replay(w, *lines, seen=()):
    """`groups_from` over the transcript with facts that carry the screen's drawn log (chat-rendered.log) as it stands: `seen` is [(uuid, second)] the page drew."""
    w.lines(*lines)
    for uuid, sec in seen:
        w.draw(uuid, sec)
    cold()
    cache: dict = {}
    got = SF.read_facts(w.path, [w.state / "chat-rendered.log"], T0 + 3000, None, cache, True)
    turns = got.pop("turns")
    facts = SS.visible(got)
    assert {d["uuid"] for d in facts["drawn"]} == {u for u, _ in seen}
    return CC.groups_from(turns, facts, OWNER)[0]


def test_a_held_reply_the_screen_drew_is_still_late_after_his_message(w):
    """The page drew the reply below his message (a first render); the next read must not move it back above it."""
    out = replay(w, *after_his_message(), user("h3", 50, "thanks"), seen=[("rB", 51)])
    assert "rB" in out and dict(out.late) == {"rB": "h3"}


def test_a_held_reply_is_still_late_when_a_newer_reply_was_drawn_too(w):
    """A newer reply was drawn as well (the screen's newest is later than the held reply): the held reply keeps its place below his message."""
    out = replay(w, *after_his_message(), user("h3", 50, "thanks"), assistant("a4", 52, say("You are welcome.")), seen=[("rB", 51), ("a4", 53)])
    assert "rB" in out and dict(out.late) == {"rB": "h3"}


def test_a_held_reply_with_no_drawn_log_is_late_after_his_message(w):
    out = replay(w, *after_his_message(), user("h3", 50, "thanks"))
    assert "rB" in out and dict(out.late) == {"rB": "h3"}


# ---------- one function ----------

def test_exactly_one_hold_decision_function_exists_and_every_caller_asks_it():
    text = {p.name: p.read_text() for p in SRC.glob("*.py")}
    assert [n for n, t in text.items() if re.search(r"^def decide\(", t, re.M)] == ["deliveryqueue.py"]
    old = re.compile(r"^\s*def (_gate|_free|gate_open|_gate_open|last_is_open|row_urgent|_passed_before)\(", re.M)
    assert {n: old.findall(t) for n, t in text.items() if old.search(t) and n != "deliveryqueue.py"} == {}
    assert old.findall(text["deliveryqueue.py"]) == ["gate_open"]       # the gate is a part of the one rule
    for name in ("chatcausal.py", "stripproject.py", "chatthread.py"):
        assert re.search(r"\bDQ\.decide\(", text[name]), name
    assert "def _urgent" not in text["chatcausal.py"]
