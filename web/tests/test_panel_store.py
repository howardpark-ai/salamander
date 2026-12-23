"""The chat panel reads the chat store (panelstore.py, stripsource.py, chatpage.assemble; stage P2f), on made-up transcripts and stores under tmp_path.

Held here:
  - the lines the panel's gate reads (the `messages` and `replies` facts) are the lines the screen draws (chatview.answer) for the same store: a reply to sessions
    only, a refused reply and a stub of a turn the owner did not start are no line; a line only the store holds (a relayed answer, a web message not delivered
    yet) is one;
  - a reply the store keeps off the screen is no answer of a row: the panel does not offer it as `deliver-now`;
  - the rows are still the ledger's: three open requests give three rows, and the header count is the length of the list;
  - SALA_CHAT_FROM=transcript gives the panel the transcript's lines again (the old path).
Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import shutil

import pytest

from sala_web import chatstore as CS
from sala_web import chatview as CV
from sala_web import panelstore as PS
from sala_web import sessions as S
from sala_web import stripfacts as SF
from sala_web import stripproject as SP
from test_strip_facts import T0, assistant, notice, say, use, user
from test_strip_source import ASK, NAME, SID, World

OWNER = "Rowan"
RELAY = "Another Claude session sent a message:\nfrom: demo-b\n\n"
DIGEST = "The agent found a slow test."


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv(CV.FLAG, raising=False)
    return World(tmp_path)


def at(sec: float) -> int:
    return int((T0 + sec) * 1000)


def turn_lines():
    """His ask, work handed to a background Agent, the turn ends, the Agent's notice, the digesting reply."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            assistant("a2", 2, say("I handed that to an agent.")),
            user("n1", 20, notice("toolu_A"), origin="task-notification"),
            assistant("a3", 21, say(DIGEST))]


def store_turn(w, digest: str = DIGEST, **kw):
    CS.write_input(w.state, NAME, ASK, "hook-prompt", ts_ms=at(0))
    CS.write_reply(w.state, NAME, "I handed that to an agent.", ts_ms=at(2.5))
    CS.write_reply(w.state, NAME, digest, ts_ms=at(21.5), **kw)


def states(w, now_s):
    return [(r["text"], r["state"]) for r in w.motion_at(now_s)]


def words(text: str) -> str:
    return CS._norm(text)


def panel_lines(w, now_s: float) -> set[tuple[str, str]]:
    """The lines the panel's gate reads: his messages and the replies that are not void, as (role, words)."""
    facts = SF.read_facts(w.transcript, [w.state / "chat-rendered.log"], T0 + now_s, None, {})
    facts = PS.apply(facts, PS.lines_of(w.state, NAME, {}), T0 + now_s - SP.DAY)
    return ({("user", words(m["text"])) for m in facts["messages"]}
            | {("assistant", words(r["text"])) for r in facts["replies"] if not r.get("void") and r.get("text")})


def screen_lines(w, now_s: float | None = None) -> set[tuple[str, str]]:
    sess = S.Session(pid=1, session_id=SID, name=NAME, cwd="/w", status="idle", tmux="")
    page = CV.answer(name=NAME, sess=sess, projects_dir=w.projects, owner=OWNER, n=100, before=None, after=None, host="", cache={}, state_dir=w.state, now=None if now_s is None else T0 + now_s)
    return {(m["role"], words("\n".join(b.get("text", "") for b in m["blocks"] if b.get("kind") == "text"))) for m in page["messages"]}


# ---------- the panel's lines are the screen's ----------

def test_the_panel_draws_the_lines_the_screen_draws_for_the_same_store(w, before_the_switch):
    w.lines(*turn_lines(),
            user("p1", 30, RELAY + "which option?", origin="peer"), assistant("a4", 31, say("Option two is ready.")),
            user("h2", 40, "and the other one?"), assistant("a5", 41, say("Second, refused.")),
            user("h3", 50, "once more"), assistant("a6", 51, say("ack, noted.")))
    CS.write_input(w.state, NAME, ASK, "hook-prompt", ts_ms=at(0))
    CS.write_reply(w.state, NAME, "I handed that to an agent.", ts_ms=at(2.5))
    CS.write_reply(w.state, NAME, DIGEST, ts_ms=at(21.5))
    CS.write_input(w.state, NAME, RELAY + "which option?", "hook-prompt", ts_ms=at(30))
    CS.write_reply(w.state, NAME, "Option two is ready.", ts_ms=at(31.5))
    CS.write_input(w.state, NAME, "and the other one?", "hook-prompt", ts_ms=at(40))
    CS.write_reply(w.state, NAME, "Second, refused.", ts_ms=at(41.5), status="refused")
    CS.write_input(w.state, NAME, "once more", "hook-prompt", ts_ms=at(50))
    CS.write_reply(w.state, NAME, "[sessions only] ack, noted.", ts_ms=at(51.5))
    CS.write_input(w.state, NAME, "typed on the web, not delivered yet", "web", ts_ms=at(60))
    CS.write_reply(w.state, NAME, "A relayed answer the transcript never held.", ts_ms=at(65))
    screen = screen_lines(w, 100)
    assert ("assistant", words("Option two is ready.")) not in screen and ("assistant", words("ack, noted.")) not in screen    # the store decides: a held reply waits
    assert panel_lines(w, 100) - {("assistant", words("Option two is ready."))} == screen    # the held reply is the strip's own row, not a line of the screen
    assert ("assistant", words("A relayed answer the transcript never held.")) in panel_lines(w, 100)


def test_a_session_with_no_store_line_keeps_the_transcript_lines(w):
    """No store line: the facts are the transcript's, untouched."""
    w.lines(*turn_lines())
    facts = SF.read_facts(w.transcript, [w.state / "chat-rendered.log"], T0 + 100, None, {})
    assert PS.apply(facts, [], T0 + 100 - SP.DAY) is facts


# ---------- a reply the screen does not draw is no answer ----------

@pytest.mark.parametrize("how", ["sessions", "refused"])
def test_a_reply_the_store_keeps_off_the_screen_is_not_offered_as_the_answer(w, how):
    w.lines(*turn_lines())
    store_turn(w, **({"status": "refused"} if how == "refused" else {}), digest=DIGEST if how == "refused" else "[sessions only] " + DIGEST)
    assert ("assistant", words(DIGEST)) not in screen_lines(w)
    assert states(w, 30) == []                                      # no line offers the digest as the answer


def test_a_sent_message_is_a_line_of_the_panel_and_the_final_reply_is_no_answer(w):
    """The chat session's final reply offers no row; what it sends is a line of the panel, and a send that waits has its own row (test_chat_send_queue.py)."""
    w.lines(*turn_lines())
    store_turn(w)
    rid, _ = CS.write_send(w.state, NAME, "The digest is ready.", send="answer", owner="Rowan", ts_ms=at(22))
    assert states(w, 24) == [(ASK, "working")]                        # not drawn yet: nothing has answered him, and the final reply is not offered
    w.draw(rid, 25)
    assert states(w, 30) == []
    assert ("assistant", words("The digest is ready.")) in panel_lines(w, 30)
    assert ("assistant", words(DIGEST)) not in panel_lines(w, 30)


def test_a_reply_the_store_draws_is_still_the_answer(w, before_the_switch):
    w.lines(*turn_lines())
    store_turn(w)
    assert states(w, 30) == [(ASK, "deliver-now")]


def test_a_stub_of_a_turn_the_owner_did_not_start_is_no_line_of_the_panel(w):
    stub = "No response requested."
    w.lines(user("p1", 5, RELAY + "FYI, the slides are drawn.", origin="peer"), assistant("a1", 6, say(stub)))
    CS.write_input(w.state, NAME, RELAY + "FYI, the slides are drawn.", "hook-prompt", ts_ms=at(5))
    CS.write_reply(w.state, NAME, stub, ts_ms=at(6.5))
    assert ("assistant", words(stub)) not in screen_lines(w)
    assert ("assistant", words(stub)) not in panel_lines(w, 100)


def test_the_reply_quoting_a_hidden_stub_keeps_its_own_transcript_copy_in_the_panel(w):
    """The stub has no copy of its own: the panel's pairing must leave the later reply's copy to that reply, as the screen's does, or lists a drawn reply as held."""
    stub = "No response requested."
    quoting = f"The worker replied {stub} to the ping, so the slides stand."
    w.lines(user("p1", 5, RELAY + "FYI, the slides are drawn.", origin="peer"), user("p2", 7, RELAY + "what did the worker say?", origin="peer"),
            assistant("a1", 8, say("[pre-answer] " + quoting)))
    CS.write_input(w.state, NAME, RELAY + "FYI, the slides are drawn.", "hook-prompt", ts_ms=at(5))
    CS.append(w.state, NAME, frm=NAME, to="user", body=stub, src="hook-stop", ts_ms=at(6.5))      # a line already on disk (write_reply writes none now)
    CS.write_input(w.state, NAME, RELAY + "what did the worker say?", "hook-prompt", ts_ms=at(7))
    CS.append(w.state, NAME, frm=NAME, to="user", label="pre-answer", body=quoting, src="hook-stop", ts_ms=at(8.5))
    facts = SF.read_facts(w.transcript, [w.state / "chat-rendered.log"], T0 + 100, None, {})
    lines, memo = PS.lines_of(w.state, NAME, {}), {}
    PS.apply(facts, lines, T0 + 100 - SP.DAY, memo)
    held, _past = PS.peer_held(lines, memo, facts["replies"], OWNER, T0 + 100, frozenset({"a1"}), frozenset())
    assert held == []      # the copy a1 is drawn, so the reply is not one the chat holds back


# ---------- a line per request ----------

def test_three_requests_of_one_turn_are_three_lines_on_both_paths(w, monkeypatch):
    asks = ["first ask", "second ask", "third ask"]      # three messages in one open turn: one row each, sharing the turn's work
    lines = [user(f"h{i}", i, a) for i, a in enumerate(asks)]
    lines += [assistant("w1", 3, use("toolu_A", "Agent", description="d", run_in_background=True), "tool_use"), assistant("r1", 4, say("handed over"))]
    for i, a in enumerate(asks):
        CS.write_input(w.state, NAME, a, "hook-prompt", ts_ms=at(i))
    CS.write_reply(w.state, NAME, "handed over", ts_ms=at(4.5))
    w.lines(*lines)
    got = states(w, 60)
    assert sorted(t for t, _ in got) == sorted(asks)
    monkeypatch.setenv(CV.FLAG, "transcript")
    w.cache = {}
    assert states(w, 60) == got      # same lines as the old path


# ---------- the old path ----------

def test_the_old_path_is_behind_the_flag(w, monkeypatch, before_the_switch):
    w.lines(*turn_lines())
    store_turn(w, digest="[sessions only] " + DIGEST)
    assert states(w, 30) == []
    monkeypatch.setenv(CV.FLAG, "transcript")
    w.cache = {}
    assert PS.active() is False
    assert states(w, 30) == [(ASK, "deliver-now")]             # the transcript's lines: the reply is the answer


def test_a_store_that_cannot_be_read_leaves_the_transcript_lines(w, monkeypatch, before_the_switch):
    w.lines(*turn_lines())
    store_turn(w, digest="[sessions only] " + DIGEST)

    def boom(*a, **k):
        raise RuntimeError("unreadable")

    monkeypatch.setattr(CS, "lines", boom)
    monkeypatch.setattr(PS, "_rows_of", boom)      # the panel's own read of the file's rows
    assert states(w, 30) == [(ASK, "deliver-now")]


# ---------- a row leaves only once something that answers it is drawn ----------

def send(w, sec: float, kind: str = "answer", draw: bool = True, **kw) -> None:
    rid, _ = CS.write_send(w.state, NAME, f"A send at {sec}.", send=kind, owner=OWNER, ts_ms=at(sec), **kw)
    if draw:
        w.draw(rid, sec + 1)


def test_a_closing_turn_that_sends_nothing_keeps_the_row(w):
    w.lines(*turn_lines())
    store_turn(w)
    assert states(w, 30) == [(ASK, "working")]


@pytest.mark.parametrize("kind, kw", [("answer", {"interim": True}), ("news", {})], ids=["interim", "news"])
def test_a_send_that_is_no_final_answer_keeps_the_row(w, kind, kw):
    w.lines(*turn_lines())
    send(w, 21.2, kind, **kw)
    store_turn(w)
    assert states(w, 30) == [(ASK, "working")]


@pytest.mark.parametrize("sec", [21.2, 60], ids=["in-the-closing-turn", "later"])
@pytest.mark.parametrize("kind", ["answer", "urgent"])
def test_a_final_send_closes_the_row_once_it_is_drawn(w, sec, kind):
    w.lines(*turn_lines())
    store_turn(w)
    rid, _ = CS.write_send(w.state, NAME, "The test was slow.", send=kind, owner=OWNER, reason="it broke" if kind == "urgent" else "", ts_ms=at(sec))
    assert states(w, sec + 5) == [(ASK, "working")]
    w.draw(rid, sec + 6)
    assert states(w, sec + 30) == []


def test_a_final_send_closes_the_row_of_a_closing_turn_with_no_words(w):
    w.lines(*turn_lines()[:-1])
    CS.write_input(w.state, NAME, ASK, "hook-prompt", ts_ms=at(0))
    assert states(w, 30) == [(ASK, "working")]
    send(w, 60)
    assert states(w, 90) == []


# ---------- after the switch: a turn's own words head no row ----------

@pytest.mark.parametrize("read", ["store", "stop-not-yet", "transcript"])
def test_after_the_switch_no_row_is_headed_by_a_turns_own_words(w, monkeypatch, read):
    """The first Stop is the switch. Then: the digest stored as unsent; in the transcript with its Stop not run yet; and read with SALA_CHAT_FROM=transcript."""
    CS.write_input(w.state, NAME, "hello", "hook-prompt", ts_ms=at(-20))
    CS.write_reply(w.state, NAME, "Hi.", ts_ms=at(-18))
    w.lines(*turn_lines())
    CS.write_input(w.state, NAME, ASK, "hook-prompt", ts_ms=at(0))
    CS.write_reply(w.state, NAME, "I handed that to an agent.", ts_ms=at(2.5))
    if read != "stop-not-yet":
        CS.write_reply(w.state, NAME, DIGEST, ts_ms=at(21.5))
    if read == "transcript":
        monkeypatch.setenv(CV.FLAG, "transcript")
    rows = w.motion_at(30)
    assert [(r["text"], r["state"]) for r in rows] == [(ASK, "working")]
    assert "reply_head" not in rows[0]
