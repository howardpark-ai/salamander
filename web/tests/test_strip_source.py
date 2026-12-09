"""The chat strip drawn from sala's own facts (stage G4b-1: `config.strip_source`, `stripsource.py`, `chatpage.assemble`), on made-up transcripts under tmp_path.

Held here:
  - the switch SALA_WEB_STRIP_SOURCE: "stored" by default and for any word but "facts"; "facts" changes where `motion` comes from, and only then;
  - any error in the facts path shows the stored lines, never raises, and logs at most once a minute;
  - the turn shape "his question, work handed to a background Agent, turn ends": the row stays open (Working) while the Agent has not finished, though the turn
    ended, goes on through the notice (Working) and the written answer (Arrived), and closes when that answer is drawn;
  - the stackshot-message guard: a row whose only evidence is a stackshot message with no message id is not drawn (not drawn and closed, not drawn for a day);
    a message with ids is work and closes with its reply; an Agent in the same turn keeps its row;
  - a held answer (written, not drawn) is an "deliver-now" row with no `ready`, no `tapped` and no item: nothing to tap;
  - a stored line is never touched or swept in facts mode, and the same facts give the same rows;
  - the memo (stage G4b-1b): a second call with the same stamps, session state and 5-second bucket of `now` does not project again, a changed stamp, a changed
    session state or a new bucket does, the memo is bounded, and a caller that edits a returned row does not change the next answer.

Helpers come from test_strip_facts.py. All names are invented."""

from __future__ import annotations

import datetime
import json
import logging
from types import SimpleNamespace

import pytest

from sala_web import chatpage as CP
from sala_web import config as CFG
from sala_web import stripfacts as SF
from sala_web import stripsource as SSRC
from sala_web import stripproject as SP
from test_strip_facts import CODE, T0, assistant, notice, peer, say, sent, use, user, write

SID = "dddddddd-0000-4000-8000-000000000004"
NAME = "chat-test-ada"
ASK = "look into why the nightly build is slow"


def write_motion(settings, session, rows):
    settings.motion_dir.mkdir(parents=True, exist_ok=True)
    (settings.motion_dir / f"{session}.json").write_text(json.dumps({"v": 1, "lines": rows}))


class World:
    """A chat session with a transcript, a state folder (chat-rendered.log) and a motion folder, all under one tmp folder."""

    def __init__(self, tmp):
        self.state = tmp / "state"
        self.motion = tmp / "motion"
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
        return CP.assemble(name=NAME, display="A", owner="Rowan", sess=self.sess if sess == "same" else sess, projects_dir=self.projects, zone=None,
                           now_ms=int((T0 + now_s) * 1000), motion_dir=self.motion, board_doc={"sessions": {}}, cache=self.cache, rendered_dir=self.state)

    def motion_at(self, now_s):
        return self.doc(now_s)["motion"]

    def rows(self, now_s):
        return [(r["text"], r["state"], r["why"]) for r in self.motion_at(now_s)]


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.delenv("SALA_WEB_STRIP_SOURCE", raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return World(tmp_path)


def facts_on(monkeypatch):
    monkeypatch.setenv("SALA_WEB_STRIP_SOURCE", "facts")


# ---------- the switch ----------

@pytest.mark.parametrize("value, want", [
    (None, "stored"), ("", "stored"), ("stored", "stored"), ("on", "stored"), ("1", "stored"), ("fact", "stored"), ("facts", "facts"), (" Facts ", "facts"), ("FACTS", "facts"),
])
def test_the_switch_is_stored_unless_it_says_facts(w, monkeypatch, value, want):
    if value is not None:
        monkeypatch.setenv("SALA_WEB_STRIP_SOURCE", value)
    assert CFG.strip_source() == want


def test_the_switch_is_read_on_each_call(w, monkeypatch):
    assert CFG.strip_source() == "stored"
    facts_on(monkeypatch)
    assert CFG.strip_source() == "facts"
    monkeypatch.delenv("SALA_WEB_STRIP_SOURCE")
    assert CFG.strip_source() == "stored"


def background_agent_turn():
    """His question, work handed to a background Agent, the turn ends with a reply."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            assistant("a2", 2, say("I handed that to an agent."))]


def test_default_shows_the_stored_lines_and_facts_shows_the_computed_rows(w, monkeypatch):
    w.lines(*background_agent_turn())
    write_motion(SimpleNamespace(motion_dir=w.motion), NAME, [{"text": "a stored line", "at": int(T0)}])
    assert [m["text"] for m in w.motion_at(30)] == ["a stored line"]          # default: the stored lines, as before
    monkeypatch.setenv("SALA_WEB_STRIP_SOURCE", "stored")
    assert [m["text"] for m in w.motion_at(30)] == ["a stored line"]
    facts_on(monkeypatch)
    assert w.rows(30) == [(ASK, "open", "")]                                   # the same poll, now computed: his own words, not the stored line
    monkeypatch.delenv("SALA_WEB_STRIP_SOURCE")
    assert [m["text"] for m in w.motion_at(30)] == ["a stored line"]          # and back at once


def test_facts_mode_leaves_the_stored_file_alone(w, monkeypatch):
    w.lines(*background_agent_turn())
    write_motion(SimpleNamespace(motion_dir=w.motion), NAME, [{"text": "a stored line", "at": int(T0), "ready": int(T0) + 5}])
    before = (w.motion / f"{NAME}.json").read_bytes()
    facts_on(monkeypatch)
    w.motion_at(30)
    assert (w.motion / f"{NAME}.json").read_bytes() == before


def test_row_text_is_the_first_80_characters_of_his_message(w, monkeypatch):
    facts_on(monkeypatch)
    long = "please look into why the nightly build has become so slow since the last release and tell me what changed in it"
    w.lines(user("h1", 0, long), *background_agent_turn()[1:])
    [row] = w.motion_at(30)
    assert row["text"] == long[:80] and len(row["text"]) == 80


# ---------- a failure in the facts path ----------

def test_a_facts_error_shows_the_stored_lines_and_logs_once_a_minute(w, monkeypatch, caplog):
    w.lines(*background_agent_turn())
    write_motion(SimpleNamespace(motion_dir=w.motion), NAME, [{"text": "a stored line", "at": int(T0)}])
    facts_on(monkeypatch)
    assert w.rows(30) == [(ASK, "open", "")]

    def boom(*a, **k):
        raise RuntimeError("unreadable")

    real = SF.read_facts
    monkeypatch.setattr(SF, "read_facts", boom)
    caplog.set_level(logging.WARNING, logger="sala_web")
    for now_s, logged in ((100, 1), (110, 1), (159, 1), (161, 2), (170, 2)):   # one line a minute at most
        assert [m["text"] for m in w.motion_at(now_s)] == ["a stored line"]       # never raises, the stored lines stand
        assert sum("strip-source" in r.getMessage() for r in caplog.records) == logged, now_s
    monkeypatch.setattr(SF, "read_facts", real)
    assert w.rows(200) == [(ASK, "open", "")]                                  # the next good read is computed again


def test_no_drawn_record_folder_falls_back_to_the_stored_lines(w, monkeypatch):
    facts_on(monkeypatch)
    w.lines(*background_agent_turn())
    write_motion(SimpleNamespace(motion_dir=w.motion), NAME, [{"text": "a stored line", "at": int(T0)}])
    doc = CP.assemble(name=NAME, display="A", owner="Rowan", sess=w.sess, projects_dir=w.projects, zone=None, now_ms=int((T0 + 30) * 1000), motion_dir=w.motion,
                      board_doc={"sessions": {}}, cache={}, rendered_dir=None)
    assert [m["text"] for m in doc["motion"]] == ["a stored line"]


def test_an_absent_session_has_no_computed_rows(w, monkeypatch):
    facts_on(monkeypatch)
    write_motion(SimpleNamespace(motion_dir=w.motion), NAME, [{"text": "a stored line", "at": int(T0)}])
    assert w.doc(30, sess=None)["motion"] == []


# ---------- his question, work handed to a background Agent, the turn ends ----------

def test_work_handed_to_a_background_agent_keeps_the_row_after_the_turn_ends_and_closes_when_the_digest_is_drawn(w, monkeypatch):
    facts_on(monkeypatch)
    turn = background_agent_turn()
    w.lines(*turn)
    assert w.rows(10) == [(ASK, "open", "")]                                  # the turn ended (a2 is its reply) and the Agent has not finished: still open
    assert w.rows(3000) == [(ASK, "open", "")]                                # however long the Agent runs (within a day)
    w.draw("a2", 3)                                                            # his screen drew the "handed it off" reply: that is not the answer
    assert w.rows(60) == [(ASK, "open", "")]
    w.lines(*turn, user("n1", 20, notice("toolu_A"), origin="task-notification"))
    assert w.rows(25) == [(ASK, "working", "")]                               # the Agent finished, the digesting turn has not replied
    w.lines(*turn, user("n1", 20, notice("toolu_A"), origin="task-notification"), assistant("a3", 21, say("The agent found a slow test.")))
    assert w.rows(30) == [(ASK, "deliver-now", "")]                               # written, not drawn
    w.draw("a3", 22)
    assert w.rows(40) == []                                                   # drawn: delivered, the row is gone at once
    assert w.rows(40 + 700) == []                                              # and then it is gone
    w.cache = {}
    assert w.rows(40 + 700) == []                                              # a cold read of the same files gives the same rows (a restart)


def test_a_failed_background_agent_is_stuck(w, monkeypatch):
    facts_on(monkeypatch)
    w.lines(*background_agent_turn(), user("n1", 20, notice("toolu_A", "failed"), origin="task-notification"))
    assert w.rows(25) == [(ASK, "stuck", "failed")]


# ---------- the stackshot-message guard ----------

def message_turn(*middle):
    return [user("h1", 0, "ask the peer about the log"),
            assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            *middle,
            assistant("a2", 4, say("I asked."))]


def test_a_stackshot_message_with_no_id_makes_no_row_at_any_time(w, monkeypatch):
    facts_on(monkeypatch)
    w.lines(*message_turn(sent("toolu_M", 2)))     # the sender's result has no `message id`
    for now_s in (30, 3600, 20 * 3600, 23 * 3600 + 3000):
        assert w.rows(now_s) == [], now_s                                        # not open for a day...
    assert w.rows(24 * 3600 + 100) == []                                         # ...and not closed wrongly either: never drawn


def test_a_stackshot_message_with_an_id_is_a_row_that_closes_with_its_reply(w, monkeypatch):
    facts_on(monkeypatch)
    first = message_turn(sent("toolu_M", 2, "m-0a1b2c3d"))
    w.lines(*first)
    assert w.rows(60) == [("ask the peer about the log", "open", "")]
    reply = [peer("p", 20, " · id m-99887766 · re m-0a1b2c3d"), assistant("a3", 21, say("They looked at it."))]
    w.lines(*first, *reply)
    assert w.rows(30) == [("ask the peer about the log", "deliver-now", "")]
    w.draw("a3", 22)
    assert w.rows(40) == []


def test_an_agent_in_the_same_turn_keeps_the_row_when_the_message_has_no_id(w, monkeypatch):
    facts_on(monkeypatch)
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


# ---------- a held answer ----------

def test_a_written_answer_is_a_deliver_now_row_with_nothing_to_tap(w, monkeypatch):
    facts_on(monkeypatch)
    w.lines(*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"), assistant("a3", 21, say("The agent found a slow test.")))
    write_motion(SimpleNamespace(motion_dir=w.motion), NAME, [{"text": "a stored line", "at": int(T0), "ready": int(T0) + 5}])   # a stored ready line is not drawn
    for now_s in (30, 3600, 6900):          # held for as long as his next message does not open the gate (no limit: the row closes when the answer is drawn)
        [row] = w.motion_at(now_s)
        assert (row["text"], row["state"]) == (ASK, "deliver-now")
        assert set(row) <= {"text", "state", "why", "at", "sent", "reply_head", "due_handoff"}      # no ready, no tapped, no item: no tap on this row
        assert row["reply_head"] == "The agent found a slow test."
    w.draw("a3", 7000)                      # his next message opened the gate and the answer was drawn
    assert w.rows(7030) == []


def test_an_arrived_row_nothing_closed_stays_past_two_hours(w, monkeypatch):
    facts_on(monkeypatch)
    w.lines(*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"), assistant("a3", 21, say("The agent found a slow test.")))
    assert w.rows(7200) != [] and w.rows(7230) != [] and w.rows(20 * 3600) != []        # no ARRIVED_KEEP any more


def test_the_panel_shows_at_most_eight_rows_newest_first(w, monkeypatch):
    facts_on(monkeypatch)
    w.lines(*background_agent_turn())
    projected = [SP.Row(f"m{i}", f"ask {i}", "working", "", float(i)) for i in range(11)]
    monkeypatch.setattr(SP, "project", lambda facts, now: projected)
    assert [r["text"] for r in w.motion_at(30)] == [f"ask {i}" for i in range(10, 2, -1)]


def test_the_page_draws_arrived_and_working_rows_from_the_computed_shape():
    """Frontend contract in one place: a computed row carries `state` and never `ready` or `tapped`; app.js maps it (chatBackState)."""
    row = SSRC.shape(SP.Row("m1", "text", "deliver-now", "", T0 + 5.0, "a3", sent=T0 + 1.0))
    assert row == {"text": "text", "state": "deliver-now", "why": "", "at": int(T0 + 5), "sent": int(T0 + 1)}
    assert SSRC.shape(SP.Row("m1", "text", "open")) == {"text": "text", "state": "open", "why": ""}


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
    assert first == [{"text": ASK, "state": "open", "why": "", "at": int(T0 + 1), "sent": int(T0)}] and len(projections) == 1
    for now_s in (30, 31, 34.9):                                  # the same 5-second bucket as 30
        assert call(w, now_s) == first
    assert len(projections) == 1


def test_a_new_bucket_projects_again_and_a_time_driven_change_shows_at_the_bucket(w, projections):
    w.lines(user("h1", 0, ASK), assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            user("n1", 2, notice("toolu_A"), origin="task-notification"), assistant("a2", 3, say("done")))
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
    first[0]["state"] = "closed"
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


# ---------- the cap keeps live rows first ----------

def _rows(*spec):
    """Rows oldest first, as `project` gives them: (state, text) pairs; `since` follows the order."""
    return [SP.Row(f"m{i}", text, state, "", float(i)) for i, (state, text) in enumerate(spec)]


def test_closed_rows_reach_the_strip_source(w, monkeypatch):
    """A drawn answer leaves no row (delivered at once), and an aged one is a closed row for a minute."""
    facts_on(monkeypatch)
    w.lines(*background_agent_turn(), user("n1", 20, notice("toolu_A"), origin="task-notification"), assistant("a3", 21, say("Found it.")))
    w.draw("a3", 30)
    assert w.rows(60) == []
    assert w.rows(30 - 1) == [(ASK, "deliver-now", "")]


def test_a_live_row_is_kept_before_eight_newer_closed_rows():
    projected = _rows(("working", "old live"), *[("closed", f"done {i}") for i in range(10)])
    assert [r.text for r in SSRC.cap(projected)] == [f"done {i}" for i in range(9, 2, -1)] + ["old live"]


def test_live_rows_fill_first_then_the_newest_closed_ones_in_one_newest_first_order():
    projected = _rows(("closed", "c0"), ("stuck", "s1"), ("closed", "c2"), ("deliver-now", "a3"), ("closed", "c4"), ("open", "o5"),
                      ("closed", "c6"), ("working", "w7"), ("closed", "c8"), ("closed", "c9"))
    assert [r.text for r in SSRC.cap(projected)] == ["c9", "c8", "w7", "c6", "o5", "c4", "a3", "s1"]


def test_more_than_eight_live_rows_keep_the_newest_eight_and_no_closed_one():
    projected = _rows(("closed", "c"), *[("working", f"w{i}") for i in range(10)])
    assert [r.text for r in SSRC.cap(projected)] == [f"w{i}" for i in range(9, 1, -1)]


def test_eight_or_fewer_rows_are_unchanged_newest_first():
    projected = _rows(("closed", "a"), ("working", "b"), ("closed", "c"))
    assert [r.text for r in SSRC.cap(projected)] == ["c", "b", "a"]
    assert SSRC.cap([]) == []
