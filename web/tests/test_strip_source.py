"""The chat strip drawn from sala's own facts (`stripsource.py`, `chatpage.assemble`), on made-up transcripts under tmp_path.

Held here:
  - the rows are always computed from the transcript and the drawn record, never read from a stored file;
  - any error in the facts path shows no rows, never raises, and logs at most once a minute;
  - the turn shape "his question, work handed to a background Agent, turn ends": the row stays open (Working) while the Agent has not finished, though the turn
    ended, goes on through the notice (Working), and closes when the answer is written, drawn or not;
  - the stackshot-message guard: a row whose only evidence is a stackshot message with no message id is not drawn (not drawn for a day);
    a message with ids is work and closes with its reply; an Agent in the same turn keeps its row;
  - an answered message has no row; a reply that hands the work on is a "deliver-now" row with no `ready`, no `tapped` and no item: nothing to tap;
  - the same facts give the same rows;
  - the memo (stage G4b-1b): a second call with the same stamps, session state and 5-second bucket of `now` does not project again, a changed stamp, a changed
    session state or a new bucket does, the memo is bounded, and a caller that edits a returned row does not change the next answer.

Helpers come from test_strip_facts.py. All names are invented."""

from __future__ import annotations

import datetime
import logging
import threading
from types import SimpleNamespace

import pytest

from sala_web import chatcapture as CAP
from sala_web import chatledger as LG
from sala_web import chatpage as CP
from sala_web import stripfacts as SF
from sala_web import stripsource as SSRC
from sala_web import stripproject as SP
from test_strip_facts import CODE, T0, assistant, notice, peer, say, sent, use, user, write

SID = "dddddddd-0000-4000-8000-000000000004"
NAME = "chat-test-ada"
ASK = "look into why the nightly build is slow"


class World:
    """A chat session with a transcript and a state folder (chat-rendered.log), all under one tmp folder."""

    def __init__(self, tmp):
        self.state = tmp / "state"
        self.projects = tmp / "projects"
        self.state.mkdir()
        (self.projects / "-w").mkdir(parents=True)
        self.transcript = self.projects / "-w" / f"{SID}.jsonl"
        self.sess = SimpleNamespace(cwd="/w", session_id=SID, status="idle", sleeping=None, pid=1)
        self.cache: dict = {}

    def lines(self, *lines):
        write(self.transcript, lines)

    def draw(self, uuid, sec, kind="assistant"):
        stamp = datetime.datetime.fromtimestamp(T0 + sec, datetime.timezone.utc).isoformat(timespec="seconds")
        with open(self.state / "chat-rendered.log", "a", encoding="utf-8") as f:
            f.write(f"{stamp}\t{NAME}\t{uuid}\t{kind}\t000000000000\ttext\n")

    def doc(self, now_s, sess="same"):
        at = int((T0 + now_s) * 1000)
        CAP.Watcher(self.state, now=lambda: at / 1000).tick(self.transcript, None)      # the ledger is fed as the app feeds it: capture meets the transcript, then the delivered log settles
        LG.settle(self.state, at)
        return CP.assemble(name=NAME, display="A", owner="Rowan", sess=self.sess if sess == "same" else sess, projects_dir=self.projects, zone=None,
                           now_ms=int((T0 + now_s) * 1000), board_doc={"sessions": {}}, cache=self.cache, rendered_dir=self.state)

    def motion_at(self, now_s):
        return self.doc(now_s)["motion"]

    def rows(self, now_s):
        return [(r["text"], r["state"], r["why"]) for r in self.motion_at(now_s)]


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return World(tmp_path)


def background_agent_turn():
    """His question, work handed to a background Agent, the turn ends with a reply."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            assistant("a2", 2, say("I handed that to an agent."))]


def test_the_rows_are_computed_from_the_transcript(w):
    w.lines(*background_agent_turn())
    assert w.rows(30) == [(ASK, "open", "")]                                   # his own words, computed on every poll


def test_row_text_is_the_first_80_characters_of_his_message(w, monkeypatch):
    long = "please look into why the nightly build has become so slow since the last release and tell me what changed in it"
    w.lines(user("h1", 0, long), *background_agent_turn()[1:])
    [row] = w.motion_at(30)
    assert row["text"] == long[:80] and len(row["text"]) == 80


# ---------- a failure in the facts path ----------

def test_a_facts_error_shows_no_rows_and_logs_once_a_minute(w, monkeypatch, caplog):
    w.lines(*background_agent_turn())
    assert w.rows(30) == [(ASK, "open", "")]

    def boom(*a, **k):
        raise RuntimeError("unreadable")

    real = SF.read_facts
    monkeypatch.setattr(SF, "read_facts", boom)
    caplog.set_level(logging.WARNING, logger="sala_web")
    for now_s, logged in ((100, 1), (110, 1), (159, 1), (161, 2), (170, 2)):   # one line a minute at most
        assert [r["state"] for r in w.motion_at(now_s)] == ["working"]             # never raises; the ledger still holds the request, drawn with no facts of its work
        assert sum("strip-source" in r.getMessage() for r in caplog.records) == logged, now_s
    monkeypatch.setattr(SF, "read_facts", real)
    assert w.rows(200) == [(ASK, "open", "")]                                  # the next good read is computed again


def test_no_drawn_record_folder_shows_no_rows(w):
    w.lines(*background_agent_turn())
    doc = CP.assemble(name=NAME, display="A", owner="Rowan", sess=w.sess, projects_dir=w.projects, zone=None, now_ms=int((T0 + 30) * 1000),
                      board_doc={"sessions": {}}, cache={}, rendered_dir=None)
    assert doc["motion"] == []


def test_an_absent_session_has_no_computed_rows(w):
    assert w.doc(30, sess=None)["motion"] == []


# ---------- his question, work handed to a background Agent, the turn ends ----------

def test_work_handed_to_a_background_agent_keeps_the_row_until_the_digest_is_drawn(w, monkeypatch):
    turn = background_agent_turn()
    w.lines(*turn)
    assert w.rows(10) == [(ASK, "open", "")]                                  # the turn ended (a2 is its reply) and the Agent has not finished: still open
    assert w.rows(3000) == [(ASK, "open", "")]                                # however long the Agent runs
    w.lines(*turn, user("n1", 20, notice("toolu_A"), origin="task-notification"))
    assert w.rows(25) == [(ASK, "working", "")]                               # the Agent finished, the digesting turn has not replied
    w.lines(*turn, user("n1", 20, notice("toolu_A"), origin="task-notification"), assistant("a3", 21, say("The agent found a slow test.")))
    assert w.rows(30) == [(ASK, "deliver-now", "")]                           # the answer is written and the screen has not drawn it: the ledger holds the row open
    w.draw("a3", 22)
    assert w.rows(40) == [(ASK, "working", "")]                               # the digest answers the task notice (a peer's), not him: drawing it closes nothing of his
    w.draw("a2", 41)
    assert w.rows(50) == []                                                   # the reply to him is drawn: closed
    assert w.rows(40 + 700) == []
    w.cache = {}
    assert w.rows(40 + 700) == []                                              # a cold read of the same files gives the same rows (a restart)


def test_a_failed_background_agent_is_stuck(w, monkeypatch):
    w.lines(*background_agent_turn(), user("n1", 20, notice("toolu_A", "failed"), origin="task-notification"))
    assert w.rows(25) == [(ASK, "stuck", "failed")]


# ---------- the stackshot-message guard ----------

def message_turn(*middle):
    return [user("h1", 0, "ask the peer about the log"),
            assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            *middle,
            assistant("a2", 4, say("I asked."))]


def test_a_stackshot_message_with_no_id_is_still_the_open_request_until_its_reply_is_drawn(w, monkeypatch):
    w.lines(*message_turn(sent("toolu_M", 2)))     # the sender's result has no `message id`: no work for a line, but the request is the ledger's row
    for now_s in (30, 3600, 20 * 3600):
        assert w.rows(now_s) == [("ask the peer about the log", "working", "")], now_s
    w.draw("a2", 40)
    assert w.rows(60) == []                                                      # the reply was drawn: closed


def test_a_stackshot_message_with_an_id_is_a_row_that_closes_with_its_reply(w, monkeypatch):
    first = message_turn(sent("toolu_M", 2, "m-0a1b2c3d"))
    w.lines(*first)
    assert w.rows(60) == [("ask the peer about the log", "open", "")]
    reply = [peer("p", 20, " · id m-99887766 · re m-0a1b2c3d"), assistant("a3", 21, say("They looked at it."))]
    w.lines(*first, *reply)
    assert [r[0] for r in w.rows(30)] == ["ask the peer about the log"]         # their reply is written and not drawn: still the ledger's row
    w.draw("a3", 31)
    assert [r[0] for r in w.rows(40)] == ["ask the peer about the log"]      # the line after the peer's message answers the peer, not him
    w.draw("a2", 41)
    assert w.rows(50) == []                                                   # the reply to him is drawn: closed


def test_an_agent_in_the_same_turn_keeps_the_row_when_the_message_has_no_id(w, monkeypatch):
    turn = [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            sent("toolu_M", 2),
            assistant("a1b", 3, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            assistant("a2", 4, say("On it."))]
    w.lines(*turn)
    assert w.rows(60) == [(ASK, "open", "")]                                   # the Agent is the evidence; the idless message is not
    w.lines(*turn, user("n1", 20, notice("toolu_A"), origin="task-notification"))
    assert w.rows(70) == [(ASK, "working", "")]


def test_the_facts_carry_the_ids_of_a_message_launch(w):
    w.lines(*message_turn(sent("toolu_M", 2, "m-0a1b2c3d", "m-1a2b3c4d")))
    [launch] = SF.read_facts(w.transcript, [], T0 + 60, None, {})["launched"]
    assert launch["kind"] == "message" and launch["ids"] == ["m-0a1b2c3d", "m-1a2b3c4d"]
    w.lines(*message_turn(sent("toolu_M", 2)))
    [launch] = SF.read_facts(w.transcript, [], T0 + 60, None, {})["launched"]
    assert "ids" not in launch
    assert SSRC.visible({"launched": [launch, {"id": "x", "kind": "agent"}]})["launched"] == [{"id": "x", "kind": "agent"}]


# ---------- a reply that hands the work on ----------

def handed_on_turn():
    """The Agent ended, and the reply to it started a second Agent that still runs."""
    return [*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"),
            assistant("b1", 20.5, use("toolu_B", "Agent", description="fix", run_in_background=True), "tool_use"),
            assistant("a3", 21, say("The agent found a slow test."))]


def test_a_reply_that_hands_the_work_on_is_a_deliver_now_row_with_nothing_to_tap(w, monkeypatch):
    w.lines(*handed_on_turn())
    for now_s in (30, 3600, 6900):
        [row] = w.motion_at(now_s)
        assert (row["text"], row["state"]) == (ASK, "deliver-now")
        assert set(row) <= {"mid", "text", "state", "why", "at", "sent", "reply_head", "due_handoff"}      # no ready, no tapped, no item: no tap on this row
        assert row["reply_head"] == "The agent found a slow test."
    w.draw("a3", 7000)                      # the reply was drawn: it answered a task notice (not him), so the ledger keeps his request open
    assert w.rows(7030) == [(ASK, "working", "")]


def test_an_arrived_row_nothing_closed_stays_past_two_hours(w, monkeypatch):
    w.lines(*handed_on_turn())
    assert w.rows(7200) != [] and w.rows(7230) != [] and w.rows(20 * 3600) != []        # no ARRIVED_KEEP any more


def test_the_panel_shows_every_row_newest_first(w, monkeypatch):
    w.lines(*background_agent_turn())
    projected = [SP.Row(f"m{i}", f"ask {i}", "answer-ready", "", float(i), sent=float(i)) for i in range(11)]
    monkeypatch.setattr(SP, "project", lambda facts, now: projected)
    assert [r["text"] for r in SSRC.rows(w.sess, w.projects, w.state, T0 + 30, w.cache)] == [f"ask {i}" for i in range(10, -1, -1)]


def test_the_page_draws_arrived_and_working_rows_from_the_computed_shape():
    """Frontend contract in one place: a computed row carries `state` and never `ready` or `tapped`; app.js maps it (chatBackState)."""
    row = SSRC.shape(SP.Row("m1", "text", "deliver-now", "", T0 + 5.0, "a3", sent=T0 + 1.0))
    assert row == {"mid": "m1", "text": "text", "state": "deliver-now", "why": "", "at": int(T0 + 5), "sent": int(T0 + 1)}
    assert SSRC.shape(SP.Row("m1", "text", "open")) == {"mid": "m1", "text": "text", "state": "open", "why": ""}


# ---------- the memo (stage G4b-1b) ----------

@pytest.fixture
def projections(monkeypatch):
    """The number of times stripproject.project runs."""
    calls = []
    real = SP.project
    monkeypatch.setattr(SP, "project", lambda *a, **k: calls.append(a[1]) or real(*a, **k))
    return calls


def call(w, now_s):
    return SSRC.rows(w.sess, w.projects, w.state, T0 + now_s, w.cache)


def test_the_same_stamps_and_bucket_do_not_project_again(w, projections):
    w.lines(*background_agent_turn())
    first = call(w, 30)
    assert first == [{"mid": "h1", "text": ASK, "state": "open", "why": "", "at": int(T0 + 1), "sent": int(T0)}] and len(projections) == 1
    for now_s in (30, 31, 34.9):                                  # the same 5-second bucket as 30
        assert call(w, now_s) == first
    assert len(projections) == 1


def test_a_new_bucket_projects_again_and_a_time_driven_change_shows_at_the_bucket(w, projections):
    w.lines(user("h1", 0, ASK), assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            assistant("a1c", 1.5, say("Handed over.")), user("n1", 2, notice("toolu_A"), origin="task-notification"),
            assistant("b1", 2.5, use("toolu_B", "Agent", description="fix", run_in_background=True), "tool_use"), assistant("a2", 3, say("done")))
    w.draw("a2", 10)
    assert [r["state"] for r in call(w, 5)] == ["deliver-now"]     # written at +3 s, drawn at +10 s
    assert [r["state"] for r in call(w, 6)] == ["deliver-now"]
    assert len(projections) == 1
    assert call(w, 20) == [] and len(projections) == 2             # a new bucket: the row is gone with the draw
    assert call(w, 22) == [] and len(projections) == 2


def test_a_changed_stamp_or_session_state_projects_again(w, projections):
    w.lines(*background_agent_turn())
    call(w, 30)
    assert len(projections) == 1
    w.lines(*background_agent_turn(), assistant("a3", 4, say("more")))      # the transcript changed
    call(w, 30)
    assert len(projections) == 2
    w.draw("a2", 20)                                                         # the drawn log changed
    call(w, 31)
    assert len(projections) == 3
    w.sess.sleeping = True                                                   # the session state changed
    assert [r["state"] for r in call(w, 31)] == ["stuck"] and len(projections) == 4
    w.sess.sleeping = None                                                   # back to the state of the earlier key: still in the memo
    assert [r["state"] for r in call(w, 31)] == ["open"] and len(projections) == 4


def test_a_session_asleep_shows_its_stuck_row_at_once_inside_a_bucket(w, projections):
    w.lines(*background_agent_turn())
    assert [r["state"] for r in call(w, 30)] == ["open"]
    w.sess.sleeping = True
    assert [(r["state"], r["why"]) for r in call(w, 31)] == [("stuck", "asleep")]


def test_the_memo_is_bounded(w, projections):
    w.lines(*background_agent_turn())
    for b in range(40):
        call(w, 30 + 5 * b)
    assert len(projections) == 40 and len(w.cache["memo"]) == SSRC.MEMO_ENTRIES
    call(w, 30 + 5 * 39)                                          # the newest is still there
    assert len(projections) == 40
    call(w, 30)                                                   # the oldest was dropped
    assert len(projections) == 41 and len(w.cache["memo"]) == SSRC.MEMO_ENTRIES


def test_a_caller_that_edits_a_row_does_not_change_the_next_answer(w):
    w.lines(*background_agent_turn())
    first = call(w, 30)
    first[0]["state"] = "stuck"
    first.clear()
    assert [r["state"] for r in call(w, 31)] == ["open"]


def test_a_failure_is_not_remembered(w, monkeypatch, projections):
    w.lines(*background_agent_turn())
    real = SP.project

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(SP, "project", boom)
    assert call(w, 30) is None
    monkeypatch.setattr(SP, "project", real)
    assert [r["state"] for r in call(w, 31)] == ["open"]


def test_two_requests_that_fill_a_full_memo_at_once_both_get_their_rows(w, monkeypatch):
    """The threadpool runs two polls on ONE cache, each in its own bucket, with the memo full: the first has picked the oldest entry to drop when the second
    drops it too. Each must still get what it gets alone (unguarded, the first's drop raised KeyError and its poll had no rows)."""
    w.lines(*background_agent_turn())
    facts, facts_lock = {}, threading.Lock()      # the transcript walk shared and locked as chatpage shares it
    want = {s: SSRC.rows(w.sess, w.projects, w.state, T0 + s, {}, facts, facts_lock) for s in (30, 35)}
    assert want[30] and want[35]
    first_in, there = threading.Event(), threading.Event()

    class Memo(dict):
        def __delitem__(self, k):
            me = threading.current_thread().name
            if me == "first" and not first_in.is_set():
                first_in.set()
                there.wait(5)      # the second comes here, or to the lock
            super().__delitem__(k)
            if me == "second":
                there.set()

    class Door:
        def __init__(self):
            self.lock = threading.Lock()

        def __enter__(self):
            if threading.current_thread().name == "second":
                there.set()
            self.lock.acquire()

        def __exit__(self, *exc):
            self.lock.release()

    monkeypatch.setattr(SSRC, "_MEMO_LOCK", Door())
    w.cache["memo"] = Memo({("old", i): None for i in range(SSRC.MEMO_ENTRIES)})
    got = {}

    def poll(s):
        got[s] = SSRC.rows(w.sess, w.projects, w.state, T0 + s, w.cache, facts, facts_lock)

    one = threading.Thread(target=poll, args=(30,), name="first")
    one.start()
    assert first_in.wait(5)
    two = threading.Thread(target=poll, args=(35,), name="second")
    two.start()
    one.join(10)
    two.join(10)
    assert got == want
    assert list(w.cache["memo"])[:2] == [("old", 2), ("old", 3)] and len(w.cache["memo"]) == SSRC.MEMO_ENTRIES      # each dropped one old entry, oldest first


# ---------- an answered message leaves the panel ----------

def answered_turn():
    return [*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"), assistant("a3", 21, say("The agent found a slow test."))]


def test_a_written_answer_stays_a_row_until_it_is_drawn_or_a_later_request_supersedes_it(w):
    """A screen that never reports the reply as drawn (a hidden tab) must not keep the row all day: his next request closes it (chatledger.supersede)."""
    w.lines(*answered_turn())
    for now_s in (30, 3600, 20 * 3600):
        assert w.rows(now_s) == [(ASK, "deliver-now", "")], now_s
    assert SSRC.owed(w.sess, w.projects, w.state, T0 + 30, {}) == frozenset({"a3"})     # the thread still learns of the reply it owes
    w.lines(*answered_turn(), user("h2", 30, "a later request"))
    assert w.rows(40) == [("a later request", "working", "")]                # the old row is closed by the later request, which is the one open row now


def test_a_drawn_acknowledgement_closes_the_row(w):
    """The ledger closes a request when a reply to the person is drawn, whatever the reply says (no guess from its words)."""
    w.lines(*background_agent_turn())                                           # "I handed that to an agent.", and the agent still runs
    assert w.rows(20 * 3600) == [(ASK, "open", "")]
    w.draw("a2", 3)
    assert w.rows(20 * 3600 + 10) == []


def test_a_reply_that_hands_the_work_on_keeps_the_row_until_that_work_ends_too(w):
    handed_on = [*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"),
                 assistant("b1", 21, use("toolu_B", "Agent", description="fix", run_in_background=True), "tool_use"),
                 assistant("a3", 22, say("It found the cause. A second agent is fixing it."))]
    w.lines(*handed_on)
    assert w.rows(30) == [(ASK, "deliver-now", "")]
    w.lines(*handed_on, user("n2", 40, notice("toolu_B"), origin="task-notification"), assistant("a4", 41, say("Fixed.")))
    assert w.rows(50) == [(ASK, "deliver-now", "")]                            # written, not drawn: the ledger keeps the row


def test_a_request_whose_reply_was_never_drawn_is_closed_by_his_next_one_and_its_passed_reply_is_not_owed(w):
    w.lines(*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"),
            assistant("b1", 21, use("toolu_B", "Agent", description="fix", run_in_background=True), "tool_use"),
            assistant("a3", 22, say("It found the cause. A second agent is fixing it.")),
            user("h2", 30, "unrelated question"), assistant("a4", 31, say("Unrelated answer.")))
    w.draw("a4", 40)
    assert w.rows(50) == []                       # a2 (his first turn's reply) was recorded and never drawn; h2 came after it: superseded_by_later_turn
    assert SSRC.owed(w.sess, w.projects, w.state, T0 + 50, {}) == frozenset()


def test_work_handed_on_after_the_first_of_two_ends_keeps_the_row_when_the_second_end_is_answered(w):
    w.lines(user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="one", run_in_background=True), "tool_use"),
            assistant("a1b", 2, use("toolu_B", "Agent", description="two", run_in_background=True), "tool_use"),
            assistant("a2", 3, say("Two agents are on it.")),
            user("n1", 10, notice("toolu_A"), origin="task-notification"),
            assistant("b1", 11, use("toolu_C", "Agent", description="fix", run_in_background=True), "tool_use"),
            assistant("a3", 12, say("The first one found a bug, now being fixed.")),
            user("n2", 20, notice("toolu_B"), origin="task-notification"),
            assistant("a4", 21, say("The second one is done.")))
    assert w.rows(30) == [(ASK, "deliver-now", "")]


# ---------- a drawn reply leaves at once ----------

def test_a_drawn_reply_to_a_task_notice_closes_nothing_of_his(w, monkeypatch):
    """The reply to a notice is addressed to the session, not to him: drawing it does not answer his request (the ledger's rule)."""
    w.lines(*handed_on_turn())
    assert w.rows(30 - 1) == [(ASK, "deliver-now", "")]
    w.draw("a3", 30)
    assert w.rows(60) == [(ASK, "working", "")]


# ── the words of an answer-ready row of a held peer reply (stripsource.peer_label) ──────────────────────────
TRIGGER = ("from: demo-relay\n[stackshot message] from demo-relay at 10:05 id m-1\n"
           "[demo-a#12](https://example.test/demo-a/items/12) needs a decision on the cache\nmore words")


def test_the_label_is_the_item_ref_and_the_subject_of_the_message_that_started_the_turn():
    got = SSRC.peer_label(TRIGGER, "Option two is ready")
    assert got.startswith("demo-a#12") and "needs a decision on the cache" in got


def test_the_label_is_the_sender_when_the_message_names_no_item():
    assert SSRC.peer_label("from: demo-relay\n[stackshot message] from demo-relay id m-2\nwhich option?", "x") == "demo-relay which option?"
    tag = '<cross-session-message from-name="demo-relay">\nwhich option?\n</cross-session-message>'
    assert SSRC.peer_label(tag, "x") == "demo-relay which option?"


def test_the_label_is_the_reply_head_with_no_message_and_never_markup_or_an_address():
    got = SSRC.peer_label("", "[demo-a#12](https://example.test/demo-a/items/12) is done, see https://example.test/x")
    assert got.startswith("demo-a#12 is done")
    for text in (got, SSRC.peer_label(TRIGGER, "r"), SSRC.peer_label("", "**bold** `code` text")):
        assert "](" not in text and "http" not in text and "*" not in text and "`" not in text
    assert len(SSRC.peer_label(TRIGGER + "x" * 300, "r")) <= SSRC.LABEL_MAX


def test_a_peer_row_has_the_reply_head_in_plain_words():
    row = SSRC.peer_row([{"id": "m-9", "ts": 5000, "text": "[demo-a#12](https://example.test/demo-a/items/12)'s fix is in", "copy": None, "trigger": TRIGGER}])
    assert row["answer"] == "m-9" and row["reply_head"] == "demo-a#12's fix is in" and row["text"].startswith("demo-a#12 ")
