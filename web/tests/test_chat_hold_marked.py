"""The hold keeps a marked reply too: after the owner's last message at most one reply of a session is drawn, and every further one waits as an answer-ready
row (`chatcausal.groups_from`, `chatturns.last_message`, `chatkeep.Keeper`, `chatthread.Selector`), on made-up transcripts under tmp_path, read through the
thread's own answer.

The case: a session writes `[for <owner>]` on every reply it addresses to him. A reply that digests an open row's notice and opens with that mark used to draw at
once whatever the gate said (the mark was read as the urgent mark), so the second and the third reply after his last message were all drawn and nothing was held.
Only `[for <owner>] urgent: <reason>` is the urgent mark.

Held here:
  - the first reply after his message draws; a second, marked reply of a digesting turn is held: not in the thread, an answer-ready row, a held group a press draws;
  - the urgent mark still draws at once, and a marked reply that comes while the gate is open (after a pre-answer) still draws;
  - the held replies draw in file order, after his next message, which opens the gate;
  - a reload (every cache cold, the thread read again) releases nothing;
  - what the thread's last message and the unread count see is the same: a held marked reply is none of them.

All names are invented."""

from __future__ import annotations

import json

import pytest

from sala_web import chatcausal as CC
from sala_web import chatthread as CTH
from sala_web import chatturns as CT
from sala_web import chatunread as CU
from test_chat_causal import ASK, NAME, OTHER, OWNER, World, task
from test_strip_facts import T0, assistant, peer, say, use, user

FIRST = "The first agent found a slow test."
SECOND = "The second agent found a slow fixture."


def marked(text: str, label: str = "[answer] ") -> str:
    return f"[for {OWNER}] {label}{text}"


def launch(uuid: str, sec: int, ident: str, text: str):
    return [user(uuid, sec, text),
            assistant(uuid + "a", sec + 1, use(ident, "Agent", description=ident, run_in_background=True), "tool_use"),
            assistant(uuid + "b", sec + 2, use(ident + "x", "Agent", description=ident + "x", run_in_background=True), "tool_use"),
            assistant(uuid + "c", sec + 3, say("I handed that to two agents."))]


def after_his_message(second: str = marked(SECOND)):
    """One message of his launched two agents and one has ended (no row is open); he asks something else and is answered (Lima: an answer); then the other agent
    ends and the reply to its notice arrives: the second reply after his last message."""
    return [*launch("h1", 0, "toolu_A", ASK), task("nA", 10, "toolu_A"), assistant("rA", 11, say("The first agent is done.")),
            user("h2", 20, OTHER), assistant("a3", 21, say("Lima.")),
            task("nB", 30, "toolu_Ax"), assistant("rB", 31, say(second))]


def after_his_message_twice():
    """As above with a second message of his before it, whose own late notice's reply is the third reply: both are held, oldest first."""
    return [*launch("h0", 0, "toolu_C", "and check the cache too"), task("nC", 5, "toolu_C"), assistant("rC", 6, say("The third agent is done.")),
            *launch("h1", 7, "toolu_A", ASK), task("nA", 12, "toolu_A"), assistant("rA", 13, say("The first agent is done.")),
            user("h2", 20, OTHER), assistant("a3", 21, say("Lima.")),
            task("nB", 30, "toolu_Ax"), assistant("rB", 31, say(marked(FIRST))),
            task("nD", 40, "toolu_Cx"), assistant("rD", 41, say(marked(SECOND)))]


def cold():
    for c in (CC._MEMO, CC._FACTS, CC._PRESSED, CTH._PINNED, CTH._MISSED):
        c.clear()


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setattr(CTH, "_now", lambda: T0 + 3000)
    cold()
    yield World(tmp_path)
    cold()


def page(w, n):
    return CTH.answer(name=NAME, sess=w.sess, projects_dir=w.projects, owner=OWNER, n=n, before=None, around=None, after=None, host="h", cache={},
                      state_dir=w.state)["messages"]


def turns(w):
    return CT.build_turns([json.loads(x) for x in w.path.read_text().splitlines()], True)


# ---------- the second reply is held ----------

def test_a_second_reply_after_his_message_that_opens_with_the_mark_is_held_not_drawn(w):
    w.lines(*after_his_message())
    assert [m["uuid"] for m in page(w, 50)][-2:] == ["h2", "a3"]
    assert SECOND not in w.texts()                        # the first reply after his message is Lima; the marked one waits
    w.draw("a3", 22)
    [row] = w.rows(60)
    assert (row["state"], row["answer"]) == ("answer-ready", "rB")
    assert CC.held(w.path, OWNER, w.state) == [frozenset({"rB"})]
    assert "rB" not in CC.drawable(w.path, OWNER, w.state)


def test_a_press_draws_the_held_marked_reply_and_his_next_message_releases_it_after_that_message(w):
    w.lines(*after_his_message())
    w.draw("a3", 22)
    CC.press(w.state, ["rB"])
    assert [m["uuid"] for m in page(w, 50)][-1] == "rB"      # a press draws it at the bottom, the mark off
    (w.state / CC.PRESS_FILE).unlink()
    cold()
    w.lines(*after_his_message(), user("h3", 50, "thanks"), assistant("a4", 51, say("You are welcome.")))
    assert w.texts()[-3:] == ["thanks", SECOND, "You are welcome."]       # it waited, so it is drawn after his message, never above it


def test_the_urgent_mark_still_draws_at_once_with_the_gate_closed(w):
    w.lines(*after_his_message(marked("the build is down", "urgent: ")))
    assert w.texts()[-1] == "the build is down"


def test_a_marked_reply_with_the_gate_open_still_draws(w):
    w.lines(user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="one", run_in_background=True), "tool_use"),
            assistant("a2", 3, say("I handed that to an agent.")), task("nA", 10, "toolu_A"), assistant("rA", 11, say(marked(FIRST))))
    assert w.texts()[-1] == FIRST                         # the last message is a pre-answer: the gate is open, the mark comes off
    assert CC.held(w.path, OWNER, w.state) == []


# ---------- the order, and a reload ----------

def test_held_marked_replies_draw_in_file_order_when_he_types_next(w):
    w.lines(*after_his_message_twice())
    assert CC.held(w.path, OWNER, w.state) == [frozenset({"rB"}), frozenset({"rD"})]
    assert FIRST not in w.texts() and SECOND not in w.texts()
    w.lines(*after_his_message_twice(), user("h3", 50, "thanks"), assistant("a4", 51, say("You are welcome.")))
    assert [t for t in w.texts() if t in (FIRST, SECOND)] == [FIRST, SECOND]        # oldest first, never reversed
    assert [m["uuid"] for m in page(w, 50)][-4:] == ["h3", "rB", "rD", "a4"]      # after his message, oldest first


def test_a_reload_releases_nothing(w):
    w.lines(*after_his_message_twice())
    before, held = w.texts(), CC.held(w.path, OWNER, w.state)
    assert held and FIRST not in before and SECOND not in before
    for _ in range(3):
        cold()                                        # a restart, or the first read after one: every cache is empty
        assert w.texts() == before
        assert CC.held(w.path, OWNER, w.state) == held
    assert [m["uuid"] for m in page(w, 2)] == ["h2", "a3"]


# ---------- what reads the thread agrees ----------

def test_a_held_marked_reply_is_not_the_last_message_and_not_unread(w):
    w.lines(*after_his_message())
    draw = CC.draw(w.path, OWNER, state_dir=w.state)
    assert CT.last_message(turns(w), OWNER, None, draw)["turn"].uuid == "h2"      # Lima (a reply of the turn h2 started), not the held reply
    assert CU.count_since(w.path, OWNER, int((T0 + 25) * 1000), True, draw=draw) == 0


# ---------- a marked reply of a turn that digests no row is held too ----------

def peer_replies(n: int, with_rows: bool = True):
    """His last message is answered (Lima, an answer); then `n` peer messages arrive, each starts a turn that digests no row's notice, and each is answered with a
    marked `[answer]` reply (a session that writes the mark on every reply it addresses to him)."""
    head = after_his_message(marked("the second agent is done")) if with_rows else [user("h2", 20, OTHER), assistant("a3", 21, say("Lima."))]
    more = [x for i in range(n) for x in (peer(f"p{i}", 40 + 10 * i, "", f"news {i}"), assistant(f"q{i}", 41 + 10 * i, say(marked(f"Reply {i}."))))]
    return [*head, *more]


@pytest.mark.parametrize("with_rows", [True, False])
def test_marked_replies_of_peer_turns_after_his_last_message_are_held_and_a_page_open_draws_none(w, with_rows):
    w.lines(*peer_replies(3, with_rows))
    for _ in range(3):                                    # the page opens (and opens again after a reload): every cache cold, the thread read from the file
        cold()
        assert not any(f"Reply {i}." in w.texts() for i in range(3))
    queue = [g for g in CC.held(w.path, OWNER, w.state) if g & {"q0", "q1", "q2"}]
    assert queue == [frozenset({"q0"}), frozenset({"q1"}), frozenset({"q2"})]
    assert not CC.drawable(w.path, OWNER, w.state) & {"q0", "q1", "q2"}


def test_held_marked_replies_of_peer_turns_draw_in_file_order_when_he_types_next(w):
    w.lines(*peer_replies(2), user("h3", 90, "thanks"), assistant("a4", 91, say("You are welcome.")))
    t = w.texts()
    assert t[-3:] == ["Reply 0.", "Reply 1.", "You are welcome."]
    assert t.index("thanks") < t.index("Reply 0.") < t.index("Reply 1.")      # after his message, in file order


def test_the_urgent_mark_of_a_peer_turn_still_draws_at_once(w):
    w.lines(*peer_replies(1), peer("pu", 80, "", "build"), assistant("qu", 81, say(marked("the build is down", "urgent: "))))
    assert w.texts()[-1] == "the build is down" and "Reply 0." not in w.texts()
