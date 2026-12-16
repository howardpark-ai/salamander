"""The chat screen holds a reply to a turn another session started (chatview.answer, the owner's rule of Dec 1st).

The rule: a reply that is not urgent, to a turn the owner did not start (a message delivered from another session started it), waits. It is not drawn in the
chat's message list. It enters the chat when the owner's next message releases it, or when he taps its answer-ready row on the strip (POST /api/chat/open
supersedes it and the session writes a fresh answer). A reply with the urgent mark, one with the owner's mark that the causal rule does not hold, and any reply to a
turn the owner started are drawn at once. The turn's start is the store's: the last input line before the reply.

Held here, on made-up transcripts and stores under tmp_path (names are invented):
  - a non-urgent reply after a peer-started turn is held, with the transcript's copy and without it (a lagging transcript changes nothing);
  - the same with the owner's mark, and with the urgent mark: drawn; an answer after an owner-started turn: drawn; a reply with no input line before it: drawn;
  - several replies of one peer-started turn are all held, and the owner's next message releases them below it;
  - a held reply that digests an open row is (a) not in the chat view, (b) an answer-ready row on the strip, (c) drawn after the open (the fresh answer the open
    asks for; the held one stays superseded and is never drawn twice);
  - a reply the causal rule releases (gate open) is drawn, a line older than the rule's window and a line the reconcile job wrote are drawn;
  - the hold costs no transcript read: one causal compute serves the view's two questions."""

from __future__ import annotations

import shutil

import pytest

import test_chatturns as TT
from sala_web import chatcausal as CC
from sala_web import chatopen as CO
from sala_web import chatstore as CS
from sala_web import chatsuperseded as CSUP
from sala_web import chatview as CV
from test_chat_causal import ASK, NAME, OTHER, OWNER, SID, World, relay_shape, task, two_works_then_another_question
from test_chat_thread import said
from test_chat_view import CWD, RELAY, home, sess
from test_strip_facts import T0, assistant, say, user

PEER_NAME = "alpha"      # the chat store's session name in the plain cases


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
    for d in (CC._MEMO, CC._FACTS, CSUP._CACHE):
        d.clear()
    world = World(tmp_path)
    world.sess.name = NAME
    yield world
    for d in (CC._MEMO, CC._FACTS, CSUP._CACHE):
        d.clear()


# ── plain cases: the store and a small transcript (test_chat_view's helpers) ───────────────────────────────
def at(minute: int, second: int = 0) -> int:
    from test_chat_view import ms
    return ms(minute, second)


NOW = at(8) / 1000        # a moment after the made-up conversation: its lines are inside the hold's window
PEER_ASKS = RELAY + "which option?"
ANSWER = "Option two is ready: the migration needs two steps."


def plain(tmp_path, store, lines=None):
    """The state dir and the projects dir of a session whose transcript is `lines` (a peer's message and its reply by default); `store(root)` writes the store."""
    root, projects = home(tmp_path, lines if lines is not None else [TT.human("hello", 1), TT.assistant("Hi.", 2), TT.peer(PEER_ASKS, 5), TT.assistant(ANSWER, 6)])
    store(root)
    return root, projects


def view(root, projects, **page):
    kw = dict(name=PEER_NAME, sess=sess(), projects_dir=projects, owner=OWNER, n=100, before=None, after=None, host="", cache={}, state_dir=root, now=NOW)
    return CV.answer(**{**kw, **page})


def texts(root, projects, **page) -> list[tuple[str, str]]:
    return said(view(root, projects, **page)["messages"])


def peer_turn(root, replies, first="hello"):
    """The owner's message and its answer, then a delivered message and `replies` (text, minute, second) written to it."""
    CS.write_input(root, PEER_NAME, first, "hook-prompt", ts_ms=at(1))
    CS.write_reply(root, PEER_NAME, "Hi.", ts_ms=at(2, 3))
    CS.write_input(root, PEER_NAME, PEER_ASKS, "hook-prompt", ts_ms=at(5))
    for text, minute, second in replies:
        CS.write_reply(root, PEER_NAME, text, ts_ms=at(minute, second))


def test_a_non_urgent_reply_to_a_peer_started_turn_is_held(tmp_path):
    root, projects = plain(tmp_path, lambda r: peer_turn(r, [(ANSWER, 6, 3)]))
    page = view(root, projects)
    assert said(page["messages"]) == [("user", "hello"), ("assistant", "Hi.")]
    assert page["offset"] == 4, "the line is still the store's and the page's cursor passes it"
    assert CS.lines(root, PEER_NAME)[-1]["body"] == ANSWER, "never lost: the store keeps it"


def test_a_lagging_transcript_changes_nothing_the_start_is_the_stores(tmp_path):
    root, projects = plain(tmp_path, lambda r: peer_turn(r, [(ANSWER, 6, 3)]), lines=[TT.human("hello", 1), TT.assistant("Hi.", 2)])
    assert texts(root, projects) == [("user", "hello"), ("assistant", "Hi.")]


def test_the_owner_mark_draws_a_reply_to_a_peer_started_turn(tmp_path):
    root, projects = plain(tmp_path, lambda r: peer_turn(r, [(f"[for {OWNER}] [answer] Shipped.", 6, 3)]))
    assert texts(root, projects)[-1] == ("assistant", "Shipped.")


def test_the_urgent_mark_draws_a_reply_to_a_peer_started_turn(tmp_path):
    root, projects = plain(tmp_path, lambda r: peer_turn(r, [(f"[for {OWNER}] urgent: the build is down\nRollback is running.", 6, 3)]))
    got = texts(root, projects)
    assert got[-1][0] == "assistant" and "Rollback is running." in got[-1][1]


def test_a_reply_after_an_owner_started_turn_is_drawn(tmp_path):
    def store(r):
        CS.write_input(r, PEER_NAME, "hello", "hook-prompt", ts_ms=at(1))
        CS.write_reply(r, PEER_NAME, "Hi.", ts_ms=at(2, 3))
    root, projects = plain(tmp_path, store, lines=[TT.human("hello", 1), TT.assistant("Hi.", 2)])
    assert texts(root, projects) == [("user", "hello"), ("assistant", "Hi.")]


def test_a_reply_with_no_input_line_before_it_is_drawn(tmp_path):
    """Its turn's start is not in the store (the live window begins after it): hiding what cannot be classified would lose messages."""
    root, projects = plain(tmp_path, lambda r: CS.write_reply(r, PEER_NAME, ANSWER, ts_ms=at(6, 3)), lines=[TT.assistant(ANSWER, 6)])
    assert texts(root, projects) == [("assistant", ANSWER)]


def test_several_replies_of_one_peer_started_turn_are_all_held(tmp_path):
    def store(r):
        peer_turn(r, [("First note.", 6, 1), ("Second note.", 6, 2), ("Third note.", 6, 3)])
        CS.write_input(r, PEER_NAME, "and now?", "hook-prompt", ts_ms=at(7))
        CS.write_reply(r, PEER_NAME, "Now this.", ts_ms=at(7, 3))
    root, projects = plain(tmp_path, store, lines=[TT.human("hello", 1), TT.assistant("Hi.", 2), TT.human("and now?", 7), TT.assistant("Now this.", 7)])
    assert texts(root, projects) == [("user", "hello"), ("assistant", "Hi."), ("user", "and now?"), ("assistant", "Now this.")]


def test_a_reply_older_than_the_rules_window_is_drawn(tmp_path):
    root, projects = plain(tmp_path, lambda r: peer_turn(r, [(ANSWER, 6, 3)]))
    assert ("assistant", ANSWER) in texts(root, projects, now=NOW + CC.DAY + 60)


def test_a_line_the_reconcile_job_wrote_is_drawn(tmp_path):
    def store(r):
        CS.write_input(r, PEER_NAME, PEER_ASKS, "hook-prompt", ts_ms=at(5))
        CS.append_recovered(r, PEER_NAME, ANSWER, ts_ms=at(6, 3))
    root, projects = plain(tmp_path, store, lines=[TT.peer(PEER_ASKS, 5)])
    page = view(root, projects)
    assert said(page["messages"]) == [("assistant", ANSWER)] and page["messages"][0].get("recovered") is True


# ── the world of the causal rule: a held digest, its strip row, the release and the open ─────────────────────
def at_s(sec: float) -> int:
    return int((T0 + sec) * 1000)


def held_store(w):
    """The store of `two_works_then_another_question`: what its hooks would write. The two task notices are delivered messages, so rA and rB answer a turn the
    owner did not start; rB digests the open row's notice with the gate closed (the last message is the answer "Lima."), so the causal rule holds it."""
    s = w.state
    CS.write_input(s, NAME, ASK, "hook-prompt", ts_ms=at_s(0))
    CS.write_reply(s, NAME, "I handed that to two agents.", ts_ms=at_s(3.5))
    CS.write_input(s, NAME, RELAY + "task A finished", "hook-prompt", ts_ms=at_s(10))
    CS.write_reply(s, NAME, "The first agent is done.", ts_ms=at_s(11.5))
    CS.write_input(s, NAME, OTHER, "hook-prompt", ts_ms=at_s(20))
    CS.write_reply(s, NAME, "Lima.", ts_ms=at_s(21.5))
    CS.write_input(s, NAME, RELAY + "task B finished", "hook-prompt", ts_ms=at_s(30))
    CS.write_reply(s, NAME, "B finished, so that is the whole answer.", ts_ms=at_s(31.5))


def world_view(w, now=T0 + 100, **page):
    kw = dict(name=NAME, sess=w.sess, projects_dir=w.projects, owner=OWNER, n=50, before=None, after=None, host="h", cache={}, state_dir=w.state, now=now)
    return CV.answer(**{**kw, **page})


def world_texts(w, **page):
    return [t for _, t in said(world_view(w, **page)["messages"])]


HELD_B = "B finished, so that is the whole answer."
CLICK = CO.build("rB", [{"id": "i:m1", "text": "the original note", "ts": 1_760_000_000_000, "src": "peer", "frm": "pat"}], 1_760_000_600_000, None)


def test_a_held_digest_is_absent_from_the_chat_a_row_on_the_strip_and_drawn_after_the_open(w):
    w.lines(*two_works_then_another_question())
    held_store(w)
    got = world_texts(w)
    assert HELD_B not in got and "The first agent is done." not in got                          # (a) not in the chat: both wait
    assert got == [ASK, "I handed that to two agents.", OTHER, "Lima."]
    w.draw("a3", 22)      # the page drew "Lima." (the strip's gate reads the page's own log of what it drew)
    rows = [r for r in w.rows(60) if r["state"] == "answer-ready"]
    assert [r["answer"] for r in rows] == ["rB"] and rows[0]["reply_head"].startswith("B finished")      # (b) its answer-ready row
    # the owner taps the row: POST /api/chat/open supersedes the held reply and types the click turn; the session answers fresh
    CSUP.add(w.state, ["rB"], T0 + 61)
    CC._MEMO.clear()
    w.lines(*two_works_then_another_question(), user("c1", 50, CLICK), assistant("c1r", 51, say("Fresh answer.")))
    CS.write_input(w.state, NAME, CLICK, "hook-prompt", ts_ms=at_s(50))
    CS.write_reply(w.state, NAME, "Fresh answer.", ts_ms=at_s(51.5))
    after = world_texts(w)
    assert after.count("Fresh answer.") == 1 and HELD_B not in after                              # (c) the open's fresh answer is in the chat; the held one is not drawn twice


def test_the_owners_next_message_releases_the_held_digest_below_it(w):
    w.lines(*two_works_then_another_question(), user("h3", 40, "and then?"), assistant("a4", 41, say("Then this.")))
    held_store(w)
    CS.write_input(w.state, NAME, "and then?", "hook-prompt", ts_ms=at_s(40))
    CS.write_reply(w.state, NAME, "Then this.", ts_ms=at_s(41.5))
    got = world_texts(w)
    assert got == [ASK, "I handed that to two agents.", OTHER, "Lima.", "and then?", HELD_B, "Then this."]


def test_a_peer_reply_the_causal_rule_releases_with_the_gate_open_is_drawn(w):
    w.lines(*relay_shape())
    s = w.state
    CS.write_input(s, NAME, "please take demo#1 and demo#2 on and report back", "hook-prompt", ts_ms=at_s(0))
    CS.write_reply(s, NAME, "I asked beta-worker.", ts_ms=at_s(3.5))
    CS.write_input(s, NAME, RELAY + "beta-worker finished", "hook-prompt", ts_ms=at_s(543))
    CS.write_reply(s, NAME, "The worker fixed demo#1 and merged demo#2.", ts_ms=at_s(544.5))
    assert world_texts(w, now=T0 + 600)[-1] == "The worker fixed demo#1 and merged demo#2."


def test_the_hold_reads_the_transcript_no_more_than_the_view_did(w, monkeypatch):
    """One causal compute per transcript state serves `draw` and `drawable`: the hold adds a memo lookup, no read."""
    w.lines(*two_works_then_another_question())
    held_store(w)
    CC._MEMO.clear()
    calls = []
    real = CC.compute
    monkeypatch.setattr(CC, "compute", lambda *a, **k: calls.append(1) or real(*a, **k))
    world_view(w)
    world_view(w)
    assert calls == [1]
