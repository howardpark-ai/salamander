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
  - the hold costs no transcript read: one causal compute serves the view's two questions;
  - every held reply of a peer-started turn is an answer-ready row on the strip, whether or not the transcript has a copy and whether or not the reply digests an
    open row's notice (the digest case keeps its one row); a tap on it (POST /api/chat/open) releases the turn's replies into the chat and the row is gone; the
    owner's mark and the urgent mark make no row; a row clears once its reply is drawn."""

from __future__ import annotations

import datetime
import shutil
import time

import pytest

import test_chatturns as TT
from sala_web import chatcausal as CC
from sala_web import chatopen as CO
from sala_web import chatpage as CP
from sala_web import chatrendered as CR
from sala_web import promises as PM
from sala_web import promisewatch as PWA
from sala_web import stripsource as SSRC
from sala_web import stripproject as SP
from sala_web import chatstore as CS
from sala_web import chatsuperseded as CSUP
from sala_web import chatturns as CT
from sala_web import chatview as CV
from test_chat_causal import ASK, NAME, OTHER, OWNER, SID, World, relay_shape, task, two_works_then_another_question
from test_chat_thread import said
from test_chat_view import CWD, RELAY, home, sess
from test_chat_open import live, no_capture, open_      # noqa: F401 - the route's server fixture
from helpers_chat_held import shifted, two_rows_held
from test_strip_facts import T0, assistant, say, user

PEER_NAME = "alpha"      # the chat store's session name in the plain cases


@pytest.fixture(autouse=True)
def _writer_sends_every_reply(monkeypatch, before_the_switch):
    """These tests are about what the view, the count and the push do with a stored reply addressed to the owner, including one of a turn he did not start. The Stop hook now
    stores no such reply for him (chatstore.delivers_to_chat), so the writer is set to send every reply, and the view's own rules are held as before."""
    monkeypatch.setattr(CS, "delivers_to_chat", lambda origin, text: True)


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


def test_a_held_reply_stays_held_past_a_day(tmp_path):
    root, projects = plain(tmp_path, lambda r: peer_turn(r, [(ANSWER, 6, 3)]))
    assert ("assistant", ANSWER) not in texts(root, projects, now=NOW + CC.DAY + 60)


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


def test_the_owners_next_message_does_not_replay_the_held_digest(w):
    w.lines(*two_works_then_another_question(), user("h3", 40, "and then?"), assistant("a4", 41, say("Then this.")))
    held_store(w)
    CS.write_input(w.state, NAME, "and then?", "hook-prompt", ts_ms=at_s(40))
    CS.write_reply(w.state, NAME, "Then this.", ts_ms=at_s(41.5))
    got = world_texts(w)
    assert got == [ASK, "I handed that to two agents.", OTHER, "Lima.", "and then?", "Then this."]      # the answer to his prompt, and no replay of the held text (SA-15, SA-16)
    stamps = [m["ts"] for m in world_view(w)["messages"]]
    assert stamps == sorted(stamps)


def test_a_reply_held_when_his_prompt_arrives_is_not_in_the_list_at_all(w):
    """The held reply is neither above his prompt (time order) nor below the answer to it: the list is the owner's prompt and its answer, in time order."""
    w.lines(*two_works_then_another_question(), user("h3", 40, "and then?"), assistant("a4", 41, say("Then this.")))
    held_store(w)
    CS.write_input(w.state, NAME, "and then?", "hook-prompt", ts_ms=at_s(40))
    CS.write_reply(w.state, NAME, "Then this.", ts_ms=at_s(41.5))
    msgs = world_view(w)["messages"]
    texts = [t for _, t in said(msgs)]
    assert HELD_B not in texts and texts[-2:] == ["and then?", "Then this."]
    stamps = [CV._stamp_ms(m) for m in msgs]
    assert stamps == sorted(stamps)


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


# ── the strip's row for every held reply of a peer-started turn, and the tap that releases it ───────────────────────────
PEER_MSG = '<cross-session-message from-name="gamma-relay">\nwhich option?\n</cross-session-message>'
HELD_ANSWER = "Option two is ready: the migration needs two steps."


def peer_lines(reply=HELD_ANSWER):
    """The owner's message and its answer, then a message another session sent and the reply to it: a turn the owner did not start, that digests no row."""
    return [user("h1", 0, "hello"), assistant("a1", 1, say("Noted.")), user("c1", 10, PEER_MSG, origin="peer", isMeta=True), assistant("r1", 11, say(reply))]


def peer_store(w, reply=HELD_ANSWER, copy=True):
    """The store of `peer_lines`; with `copy` False the transcript stops before the reply (the reply is the store's alone)."""
    s = w.state
    CS.write_input(s, NAME, "hello", "hook-prompt", ts_ms=at_s(0))
    CS.write_reply(s, NAME, "Noted.", ts_ms=at_s(1.5))
    CS.write_input(s, NAME, RELAY + "which option?", "hook-prompt", ts_ms=at_s(10))
    CS.write_reply(s, NAME, reply, ts_ms=at_s(11.5))
    w.lines(*(peer_lines(reply) if copy else peer_lines()[:3]))


@pytest.fixture
def pw(w, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest): the strip reads the store here
    return w


def held(w, now_s=60):
    """The replies the chat holds back, as stripsource.held gives them."""
    return SSRC.held(w.sess, w.projects, w.state, T0 + now_s, {}, CC._FACTS, CC._LOCK, OWNER)


def panel(w, now_s=60):
    """The rows of the panel, as /api/chat gives them."""
    return CP.panel(w.state, NAME, w.sess, w.projects, OWNER, int((T0 + now_s) * 1000), {})


def strip(w, now_s=60):
    """The held replies a tap on a row of the panel releases, one per group: each is a row of its own when no promise stands for it."""
    got = [{"answer": h["answer"], "reply_head": h["head"]} for h in held(w, now_s) if not h["past"]]
    assert [(r["answer"], r["text"]) for r in panel(w, now_s) if r["state"] == "answer-ready" and r.get("pressable")] == [(g["answer"], g["reply_head"]) for g in got]
    return got


def test_a_reply_to_an_ordinary_peer_turn_is_held_for_a_tap(pw):
    peer_store(pw)
    assert HELD_ANSWER not in world_texts(pw)
    [row] = strip(pw)
    assert row["reply_head"].startswith("Option two is ready") and row["answer"] == next(x["id"] for x in CS.lines(pw.state, NAME) if x["body"] == HELD_ANSWER)


def test_a_reply_the_transcript_has_no_copy_of_is_held_for_a_tap(pw):
    peer_store(pw, copy=False)
    assert HELD_ANSWER not in world_texts(pw)
    assert [r["reply_head"][:10] for r in strip(pw)] == ["Option two"]


def test_a_held_reply_the_owner_wrote_after_is_no_row(pw):
    """He has written since, so the reply is covered: the chat still hides it, the strip lists no row for it."""
    peer_store(pw)
    CS.write_input(pw.state, NAME, "and what about the other one?", "hook-prompt", ts_ms=at_s(30))
    assert strip(pw) == [] and panel(pw) == [] and [h["past"] for h in held(pw)] == [True]
    assert HELD_ANSWER not in world_texts(pw)


def test_a_held_reply_with_no_copy_and_over_a_day_old_the_owner_wrote_after_is_no_row(pw):
    peer_store(pw, copy=False)
    CS.write_input(pw.state, NAME, "and what about the other one?", "hook-prompt", ts_ms=at_s(30))
    assert strip(pw, now_s=CC.DAY + 60) == []


def test_several_replies_of_one_peer_turn_are_one_row_and_one_tap_releases_them_all(pw):
    peer_store(pw, copy=False)
    CS.write_reply(pw.state, NAME, "A second note on the same question.", ts_ms=at_s(12.5))
    [row] = strip(pw)
    ids = [x["id"] for x in CS.lines(pw.state, NAME) if x["body"] in (HELD_ANSWER, "A second note on the same question.")]
    assert row["answer"] == ids[0]
    CSUP.add(pw.state, ids, key="released")
    got = world_texts(pw)
    assert HELD_ANSWER in got and "A second note on the same question." in got and strip(pw) == []


@pytest.mark.parametrize("tail", ["<!-- kept: q:none -->", "<!-- kept: q:r:demo:3,q:r:demo:5 -->", "<!-- kept: q:none -->\n<!-- addressed: i:a1 -->", "<!-- kept: q:r:demo:3 -->\n<!-- addressed: i:a1 -->"])
def test_the_markers_at_a_reply_s_end_are_in_no_text_he_sees(pw, tail):
    peer_store(pw, reply="Option two\n" + tail, copy=False)
    [row] = strip(pw)
    assert row["reply_head"] == "Option two"
    CSUP.add(pw.state, [row["answer"]], key="released")
    assert world_texts(pw)[-1] == "Option two"


def test_the_owners_mark_and_the_urgent_mark_make_no_row(pw):
    peer_store(pw, reply="[for Rowan] urgent: the build is broken, look now", copy=False)
    assert "the build is broken, look now" in " ".join(world_texts(pw)) and strip(pw) == []


def test_the_owners_plain_mark_makes_no_row(pw):
    peer_store(pw, reply="[for Rowan] the migration needs two steps", copy=False)
    assert "the migration needs two steps" in " ".join(world_texts(pw)) and strip(pw) == []


def test_the_row_clears_once_the_reply_is_released(pw):
    peer_store(pw)
    [row] = strip(pw)
    CSUP.add(pw.state, [row["answer"]], key="released")
    assert strip(pw) == [] and HELD_ANSWER in world_texts(pw)
    assert CSUP.released(pw.state) == frozenset({row["answer"]}) and CSUP.uuids(pw.state) == frozenset()


def test_a_promise_whose_kept_answer_is_held_is_opened_from_its_row_even_after_he_wrote_again(pw):
    """The answer to a promise is never out of reach: its row opens it, also when he has written past it, and the promise stays open until the chat drew it."""
    rid = CS.write_reply(pw.state, NAME, "[pre-answer] Looking at the options. Back soon.", ts_ms=at_s(0.5))
    peer_store(pw, reply=HELD_ANSWER + f" <!-- kept: q:{rid} -->", copy=False)
    CS.write_input(pw.state, NAME, "and what about the other one?", "hook-prompt", ts_ms=at_s(30))
    [h] = held(pw)
    [row] = [r for r in panel(pw) if r["state"] == "answer-ready"]
    assert (row["id"], row["answer"], row["pressable"]) == (rid, h["answer"], True)
    assert PM.settle(pw.state, rid, h["answer"], at_s(60)) and PWA.reconcile(pw.state, NAME, pw.sess, pw.projects, OWNER, {}, at_s(60)) == 0
    assert [r["state"] for r in PM.all_records(pw.state)] == [PM.OPEN]


def test_a_held_digest_of_his_own_message_is_a_row_and_only_the_oldest_can_be_pressed(pw):
    pw.lines(*two_rows_held())
    pw.draw("a3", 22)
    got = [r for r in panel(pw, 100) if r["state"] == "answer-ready"]
    assert [(r["answer"], bool(r.get("pressable"))) for r in got] == [("rB2", False), ("rA2", True)]
    assert [r["text"] for r in got] == ["and also check the weekly report", SP.head_of(ASK)], "each is named by the message it answers"


def test_a_digest_reply_keeps_its_one_row_and_gets_no_second_from_the_store(pw):
    pw.lines(*two_works_then_another_question())
    held_store(pw)
    pw.draw("a3", 22)
    rows = [r for r in pw.rows(100) if r["state"] == "answer-ready"]
    assert [r["answer"] for r in rows] == ["rB"]                                       # the digest case: the transcript's row, as before
    got = [(h["answer"] == "rB", h["head"]) for h in held(pw, 100)]
    assert sorted(got) == [(False, "The first agent is done."), (True, SP.head_of("B finished, so that is the whole answer."))]     # the store adds the reply to the first notice (it digests nothing), never "B finished" again


def test_held_rows_beyond_eight_are_all_listed_and_counted(pw, monkeypatch):
    many = [{"answer": f"a{i}", "ids": [f"a{i}"], "mid": "", "text": "", "head": f"Held reply number {i}.", "sent": int(T0) + i, "pressable": True, "past": False, "release": [f"a{i}"]} for i in range(21)]
    monkeypatch.setattr(CP.SS, "held", lambda *a, **k: many)
    doc = CP.assemble(name=NAME, display="Sala", owner=OWNER, sess=pw.sess, projects_dir=pw.projects, zone=datetime.timezone.utc, now_ms=int((T0 + 200) * 1000), board_doc={}, cache={},
                      rendered_dir=pw.state)
    assert [r["answer"] for r in doc["motion"]] == [f"a{i}" for i in range(20, -1, -1)] and doc["count"] == 21


def test_the_strip_reads_the_transcript_no_more_than_the_view_did(pw, monkeypatch):
    peer_store(pw)
    CC._MEMO.clear()
    calls = []
    real = CC.compute
    monkeypatch.setattr(CC, "compute", lambda *a, **k: calls.append(1) or real(*a, **k))
    world_view(pw)
    strip(pw)
    strip(pw)
    assert calls == [1]


def test_a_tap_on_the_row_releases_the_reply_into_the_chat_and_the_row_is_gone(live, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest)
    base = time.time() - 600
    live["put"](shifted(peer_lines(), base), notes=False)
    state = live["state"]
    CS.write_input(state, live["name"], "hello", "hook-prompt", ts_ms=int((base + 0) * 1000))
    CS.write_reply(state, live["name"], "Noted.", ts_ms=int((base + 1.5) * 1000))
    CS.write_input(state, live["name"], RELAY + "which option?", "hook-prompt", ts_ms=int((base + 10) * 1000))
    CS.write_reply(state, live["name"], HELD_ANSWER, ts_ms=int((base + 11.5) * 1000))
    uuid = next(x["id"] for x in CS.lines(state, live["name"]) if x["body"] == HELD_ANSWER)
    from helpers_chat_held import call

    def motion():
        return [r for r in call(live["url"] + "/api/chat", method="GET")[1]["motion"] if r.get("state") == "answer-ready"]

    def thread():
        return [m for m in call(live["url"] + "/api/chat/thread", method="GET")[1]["messages"] if m["role"] == "assistant"]

    assert [r["answer"] for r in motion()] == [uuid] and motion()[0]["pressable"] is True
    assert HELD_ANSWER not in repr(thread())
    code, doc = open_(live, uuid)
    assert code == 200 and doc["ok"] is True and doc["again"] is False and doc["released"] == [uuid]
    assert motion() == [] and HELD_ANSWER in repr(thread())
    code, doc = open_(live, uuid)
    assert code == 200 and doc["again"] is True
    assert open_(live, "not-a-held-reply")[0] == 404




def old_held_store(root, newer=60):
    """A peer-started turn whose non-urgent reply is three hours old, then `newer` owner messages with their answers; (the reply's id, its time in ms)."""
    base = int(NOW * 1000) - 3 * 3600 * 1000
    CS.write_input(root, PEER_NAME, PEER_ASKS, "hook-prompt", ts_ms=base)
    CS.write_reply(root, PEER_NAME, ANSWER, ts_ms=base + 1000)
    for i in range(newer):
        CS.write_input(root, PEER_NAME, f"question {i}", "hook-prompt", ts_ms=base + 60_000 + i * 1000)
        CS.write_reply(root, PEER_NAME, f"answer {i}", ts_ms=base + 60_500 + i * 1000)
    return next(x["id"] for x in CS.lines(root, PEER_NAME) if x["body"] == ANSWER), base + 1000


def test_a_released_old_reply_is_the_last_message_at_the_time_of_the_tap(tmp_path):
    root, projects = plain(tmp_path, lambda r: None, lines=[TT.human("hello", 1), TT.assistant("Hi.", 2)])
    ident, was = old_held_store(root)
    held = view(root, projects, n=40)
    assert ANSWER not in repr(held["messages"])
    tap = int(NOW) - 5
    CSUP.add(root, [ident], now=tap, key="released")
    page = view(root, projects, n=40)
    last = page["messages"][-1]
    assert last["uuid"] == ident and last["blocks"][0]["text"] == ANSWER
    assert CV._stamp_ms(last) == tap * 1000 and tap * 1000 > was
    assert [m["uuid"] for m in page["messages"]].count(ident) == 1
    older = view(root, projects, n=40, before=page["before"])
    assert ident not in [m["uuid"] for m in older["messages"]], "drawn once: not again where the store has it"


def test_a_page_that_stops_short_of_the_end_keeps_a_released_reply_where_the_store_has_it(tmp_path):
    root, projects = plain(tmp_path, lambda r: None, lines=[TT.human("hello", 1), TT.assistant("Hi.", 2)])
    ident, was = old_held_store(root)
    CSUP.add(root, [ident], now=int(NOW) - 5, key="released")
    page = view(root, projects, n=10, after=0)
    assert page["end"] is False, "the page is a middle one"
    assert ident in [m["uuid"] for m in page["messages"]], "a page that is not the end does not lose the released reply"
    tail = view(root, projects, n=10)
    assert tail["messages"][-1]["uuid"] == ident, "the page that reaches the end still draws it at the bottom"


def test_a_reply_released_before_the_log_kept_times_keeps_its_own_time(tmp_path):
    root, projects = plain(tmp_path, lambda r: None, lines=[TT.human("hello", 1), TT.assistant("Hi.", 2)])
    ident, was = old_held_store(root, newer=3)
    (root / CSUP.FILE).write_text('{"released": ["%s"]}\n' % ident)
    page = view(root, projects, n=40)
    got = next(m for m in page["messages"] if m["uuid"] == ident)
    assert CV._stamp_ms(got) == was
    assert CSUP.released_at(root) == {}


# ── a reply the page has drawn, older than the window the hold reads ─────────────────────────────────────────
def grown(w, lines, monkeypatch):
    """The transcript of `lines` followed by enough later turns of the owner's that they are older than the window the hold reads (made small here)."""
    monkeypatch.setattr(CT, "WINDOW_FIRST", 2_000)
    monkeypatch.setattr(CT, "WINDOW_CAP", 8_000)
    later = []
    for i in range(40):
        later += [user(f"f{i}", 100 + 2 * i, "and then? " + "x" * 300), assistant(f"g{i}", 101 + 2 * i, say("Then this."))]
    w.lines(*lines, *later)


PRE = "[pre-answer] I am looking into it."
SHOWN = [f"[for {OWNER}] [answer] {HELD_ANSWER}", f"[answer] {HELD_ANSWER}"]


@pytest.mark.parametrize("reply", SHOWN, ids=["marked", "labeled"])
def test_a_reply_the_page_has_drawn_stays_when_it_is_older_than_the_window(pw, monkeypatch, reply):
    lines = [user("h1", 0, "hello"), assistant("a1", 1, say(PRE)), user("c1", 10, PEER_MSG, origin="peer", isMeta=True), assistant("r1", 11, say(reply))]
    peer_store(pw, reply)
    pw.lines(*lines)
    assert HELD_ANSWER in world_texts(pw), "the gate is open: the reply is in the thread"
    pw.draw("r1", 12)
    grown(pw, lines, monkeypatch)
    assert HELD_ANSWER in world_texts(pw, now=T0 + 200)
    assert strip(pw, 200) == [], "no ready row for a reply that is in the thread"


def test_a_reply_held_on_purpose_stays_held_when_it_is_older_than_the_window(pw, monkeypatch):
    peer_store(pw, SHOWN[0])
    grown(pw, peer_lines(SHOWN[0]), monkeypatch)
    assert HELD_ANSWER not in world_texts(pw, now=T0 + 200)


def store_id(w) -> str:
    """The store line's id of the reply of `peer_store`: its last line."""
    return CS.lines(w.state, NAME)[-1]["id"]


def test_a_reply_drawn_from_its_store_line_stays_when_it_is_older_than_the_window(pw, monkeypatch):
    """Inside the window the transcript leaves the withdrawn copy out, so the marked line is drawn, and reported, under the store line's id."""
    reply = SHOWN[0]
    peer_store(pw, reply)
    pw.lines(*peer_lines(reply))
    assert HELD_ANSWER in world_texts(pw), "the thread shows the line under the store's id"
    pw.draw(store_id(pw), 12)
    grown(pw, peer_lines(reply), monkeypatch)
    assert HELD_ANSWER in world_texts(pw, now=T0 + 200)
    assert strip(pw, 200) == [], "no ready row for a reply that is in the thread"


@pytest.mark.parametrize("drawn", ["transcript", "store"])
def test_a_superseded_reply_stays_out_whatever_the_page_drew(pw, monkeypatch, drawn):
    reply = SHOWN[0]
    peer_store(pw, reply)
    pw.draw("r1" if drawn == "transcript" else store_id(pw), 12)
    CSUP.add(pw.state, ["r1"], T0 + 20)
    grown(pw, peer_lines(reply), monkeypatch)
    assert HELD_ANSWER not in world_texts(pw, now=T0 + 200)


@pytest.mark.parametrize("drawn", ["transcript", "store"])
def test_a_drawn_reply_stays_after_its_report_leaves_the_delivered_logs(pw, monkeypatch, drawn):
    reply = SHOWN[0]
    peer_store(pw, reply)
    monkeypatch.setattr(CR, "LOG_CAP", 200)
    ident = "r1" if drawn == "transcript" else store_id(pw)
    CR.record(pw.state, NAME, [{"id": ident, "kind": "assistant", "text": reply}], now=T0 + 12)
    for i in range(12):
        CR.record(pw.state, NAME, [{"id": f"later{i}", "kind": "assistant", "text": "x" * 80}], now=T0 + 20 + i)
    logs = [pw.state / CR.LOG_NAME, pw.state / (CR.LOG_NAME + ".1")]
    assert not any(f"\t{ident}\t" in p.read_text() for p in logs), "the report has rotated out of both logs"
    grown(pw, peer_lines(reply), monkeypatch)
    assert HELD_ANSWER in world_texts(pw, now=T0 + 200)
