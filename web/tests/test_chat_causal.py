"""The causal visibility rule of the chat (`chatcausal.py`, `stripproject.digests`, `chatturns.last_message`, `chatkeep.Keeper`,
`chatthread.Selector`, `chatunread`, `deliveryqueue.decide`), on made-up transcripts under tmp_path, read through the thread's own answer (`chatthread.answer`).

Held here, as a table of transcripts:
  - a turn the owner started draws its reply;
  - a turn a background task's notice started draws its reply once when it digests an open row's notice, and the row closes once the screen has drawn it;
    a reply to a notice that lands before the row's other work has ended, or that names no launched work, stays hidden (no row, a kept line as before);
  - a scheduled turn draws, a peer reply that ends a stackshot message of the owner's draws;
  - the answer gate: a digesting reply that comes while the chat's last message is an answer is HELD (it shows as an "deliver-now" row with no tap), and draws AFTER
    the owner's next message, which opens the gate (never above it, test_delivery_queue.py); one that comes after a pre-answer or the owner's message draws at once;
  - `[for <owner>] urgent: <reason>` is the urgent mark: that reply draws at once with the gate closed (a reply that only opens with `[for <owner>]` is held
    like any other, test_chat_hold_marked.py);
  - any read error leaves the gate open (a class that cannot be read), and a facts error draws nothing by this rule and raises nothing;
  - the counts follow the thread (chatunread, chatturns.kept_today), `last_message` sees a drawn reply, and `stripproject.digests` is stable after the row closes.

All names are invented."""

from __future__ import annotations

import datetime
import json
import logging
import math
import random
import time
from types import SimpleNamespace

import pytest

from sala_web import chatcausal as CC
from sala_web import chatpage as CP
from sala_web import chatthread as CTH
from sala_web import chatturns as CT
from sala_web import chatunread as CU
from sala_web import readyauto as RA
from sala_web import stripfacts as SF
from sala_web import stripproject as SP
from sala_web import stripsource as SSRC
from chat_causal_synth import BASE, Synth
from test_strip_facts import CODE, T0, assistant, notice, peer, say, sent, use, user, write

OWNER = "Rowan"
SID = "eeeeeeee-0000-4000-8000-000000000007"
NAME = "chat-test-ada"
ASK = "look into why the nightly build is slow"
OTHER = "what is the capital of Peru"
SCHED = "Another Claude session sent a message:\n[stackshot message] from chat-timer · Sat 10:00 · to chat-test\n\n[scheduled-turn] Summarize the night."


class World:
    def __init__(self, tmp):
        self.state = tmp / "state"
        self.projects = tmp / "projects"
        self.state.mkdir()
        (self.projects / "-w").mkdir(parents=True)
        self.path = self.projects / "-w" / f"{SID}.jsonl"
        self.sess = SimpleNamespace(cwd="/w", session_id=SID, status="idle", sleeping=None, pid=1)

    def lines(self, *lines):
        write(self.path, lines)

    def thread(self):
        doc = CTH.answer(name=NAME, sess=self.sess, projects_dir=self.projects, owner=OWNER, n=50, before=None, around=None, after=None, host="h", cache={})
        return [(m["role"], " ".join(b.get("text", "") for b in m["blocks"] if b["kind"] == "text").strip()) for m in doc["messages"]
                if m["role"] in ("user", "assistant") and m.get("blocks")]

    def texts(self):
        return [t for _, t in self.thread()]

    def rows(self, now_s):
        return SSRC.rows(self.sess, self.projects, self.state, T0 + now_s, {})

    def draw(self, uuid, sec):
        stamp = datetime.datetime.fromtimestamp(T0 + sec, datetime.timezone.utc).isoformat(timespec="seconds")
        with open(self.state / "chat-rendered.log", "a", encoding="utf-8") as f:
            f.write(f"{stamp}\t{NAME}\t{uuid}\tassistant\t000000000000\ttext\n")


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    CC._MEMO.clear()
    CC._FACTS.clear()
    yield World(tmp_path)
    CC._MEMO.clear()
    CC._FACTS.clear()


def task(uuid, sec, ident="toolu_A", status="completed"):
    return user(uuid, sec, notice(ident, status), origin="task-notification")


def handed_over():
    """His question, a background Agent launched, the turn ends with a reply."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
            assistant("a2", 2, say("I handed that to an agent."))]


def two_works_then_another_question(reply_b="B finished, so that is the whole answer."):
    """One message with two background works. A ends (its notice's reply digests nothing: B still runs), he asks something else and is answered (class: an
    answer, the row is not open), then B ends: the digesting reply arrives with the last message an answer."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A", "Agent", description="one", run_in_background=True), "tool_use"),
            assistant("a1b", 2, use("toolu_B", "Agent", description="two", run_in_background=True), "tool_use"),
            assistant("a2", 3, say("I handed that to two agents.")),
            task("nA", 10, "toolu_A"),
            assistant("rA", 11, say("The first agent is done.")),
            user("h2", 20, OTHER),
            assistant("a3", 21, say("Lima.")),
            task("nB", 30, "toolu_B"),
            assistant("rB", 31, say(reply_b))]


# ---------- what draws ----------

def test_a_turn_the_owner_started_draws(w, monkeypatch):
    w.lines(*handed_over())
    assert w.texts() == [ASK, "I handed that to an agent."]


def test_a_notice_digesting_turn_draws_once_and_the_row_closes(w, monkeypatch):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("The agent found a slow test.")))
    assert w.texts() == [ASK, "I handed that to an agent.", "The agent found a slow test."]
    assert w.texts().count("The agent found a slow test.") == 1
    assert [r["state"] for r in w.rows(30)] == ["deliver-now"]                     # written, not drawn: its line says so (the ledger decides whether it is a row)
    w.draw("r1", 25)
    assert w.rows(30) == []
    assert w.texts().count("The agent found a slow test.") == 1


def test_a_digesting_reply_that_only_says_there_is_nothing_to_tell_is_not_drawn(w, monkeypatch):
    nothing = "[pre-answer]\nNothing to report.\n\nWrite-up: none, nothing to write\nBoard: no change, nothing moved"
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say(nothing)))
    assert w.texts() == [ASK, "I handed that to an agent."]
    assert CC.CK.is_stub(CC.CT.unlabeled(nothing))
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("[pre-answer]\nNothing to report yet. Still measuring.")))
    assert w.texts() == [ASK, "I handed that to an agent.", "Nothing to report yet. Still measuring."]


@pytest.mark.parametrize("text", ["[answer]\n\nWrite-up: Wrote the plan.\nBoard:\n- ops#4: no change, reason", "[pre-answer]\n\nWrite-up: none, nothing new\nBoard: no change, not touched"])
def test_a_digesting_reply_that_is_only_the_label_and_the_footer_is_not_drawn_and_one_with_words_is(w, monkeypatch, text):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say(text)))
    assert w.texts() == [ASK, "I handed that to an agent."]
    assert not CC.CK.is_stub(CC.CT.unlabeled(text))         # not the stub: the empty-body rule is what keeps it back
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("[answer]\nThe agent found a slow test.\n\nWrite-up: Wrote the plan.\nBoard: no change, reason")))
    assert [t.split("\n")[0] for t in w.texts()] == [ASK, "I handed that to an agent.", "The agent found a slow test."]


def test_a_peer_reply_that_ends_the_owners_message_draws(w, monkeypatch):
    w.lines(user("h1", 0, "ask the peer"),
            assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            sent("toolu_M", 2, "m-0a1b2c3d", uuid="res"),
            assistant("a2", 3, say("I asked.")),
            peer("p1", 20, " · id m-99887766 · re m-0a1b2c3d", "It is fixed."),
            assistant("r1", 21, say("The peer says it is fixed.")))
    assert w.texts() == ["ask the peer", "I asked.", "The peer says it is fixed."]


def relay_shape():
    """The owner asks for two items; the front agent (his words quoted in its message, so the message is work) asks beta-worker for them and tells it to answer gamma-relay; gamma-relay (not the addressee) relays the result nine minutes later."""
    code = "async () => codemode.stackshot_message({to: 'beta-worker', text: 'take demo#1 and demo#2 on, then send your result as an [answer] to gamma-relay'})"
    return [user("h1", 0, "please take demo#1 and demo#2 on and report back"),
            assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=code), "tool_use"),
            sent("toolu_M", 2, "m-0a1b2c3d", uuid="res"),
            assistant("a2", 3, say("[pre-answer] I asked beta-worker.")),
            user("c1", 543, '<cross-session-message from-name="gamma-relay">\n[answer] beta-worker finished: demo#1 is fixed and demo#2 is merged.\n</cross-session-message>',
                 origin="peer", isMeta=True),
            assistant("r1", 544, say("[answer] The worker fixed demo#1 and merged demo#2."))]


def test_a_third_peers_relay_of_the_result_makes_its_turn_the_digesting_one_and_the_reply_draws(w, monkeypatch):
    w.lines(*relay_shape())
    assert w.texts()[-1] == "The worker fixed demo#1 and merged demo#2."
    CC._MEMO.clear()
    assert "r1" in CC.draw(w.path, OWNER, T0 + 600)


def test_a_relay_that_names_only_one_item_digests_no_row_and_its_answer_goes_through_the_gate(w, monkeypatch):
    lines = relay_shape()
    lines[4]["message"]["content"] = lines[4]["message"]["content"].replace("and demo#2 is merged", "and the rest is pending")
    w.lines(*lines)
    assert w.texts()[-1] == "The worker fixed demo#1 and merged demo#2."         # labeled [answer], the last message a pre-answer: the gate is open
    lines[5]["message"]["content"][0]["text"] = "The worker fixed demo#1."          # the same reply with no label stays hidden
    w.lines(*lines)
    assert w.texts()[-1] == "I asked beta-worker."


def labeled_relays():
    """No work is ever launched. The owner asks and the front agent says `[pre-answer]`; a peer's message starts a turn whose reply is an `[answer]`; the owner asks
    again, a `[pre-answer]`, a peer's message, an `[answer]`; once more, the last peer message carrying the draft he asked to see."""
    out = []
    for n, (ask, ack, news, answer) in enumerate([("find the cause", "Looking.", "cause found", "The cause is a cold cache."),
                                                  ("and the fix", "On it.", "fix merged", "The fix is merged."),
                                                  ("show me the draft", "Fetching it.", "draft attached", "Here is the draft: one page.")]):
        t = 100 * n
        out += [user(f"h{n}", t, ask), assistant(f"p{n}", t + 1, say(f"[pre-answer] {ack}")),
                peer(f"c{n}", t + 40, "", news), assistant(f"r{n}", t + 41, say(f"[answer] {answer}"))]
    return out


def test_an_answer_of_a_peer_started_turn_with_no_row_goes_through_the_gate(w, monkeypatch):
    w.lines(*labeled_relays())
    assert [t for t in w.texts() if t.startswith(("The ", "Here "))] == ["The cause is a cold cache.", "The fix is merged.", "Here is the draft: one page."]
    CC._MEMO.clear()
    assert {"r0", "r1", "r2"} <= CC.draw(w.path, OWNER, T0 + 400)
    assert not [r for r in w.rows(400) if r["state"] == "answer-ready"]
    assert CC.held(w.path, OWNER, w.state) == []


def test_an_answer_of_a_peer_started_turn_after_an_answer_is_held_not_hidden(w, monkeypatch):
    w.lines(user("h0", 0, "find the cause"), assistant("p0", 1, say("[pre-answer] Looking.")),
            peer("c0", 40, "", "cause found"), assistant("r0", 41, say("[answer] The cause is a cold cache.")),
            peer("c1", 80, "", "fix merged"), assistant("r1", 81, say("[answer] The fix is merged.")),
            peer("c2", 120, "", "chatter"), assistant("r2", 121, say("Noted.")))
    assert w.texts()[-1] == "The cause is a cold cache."                          # the first goes straight out; the second waits; chatter stays hidden
    assert CC.held(w.path, OWNER, w.state) == [frozenset({"r1"})]
    assert "r2" not in CC.drawable(w.path, OWNER, w.state)


def test_a_scheduled_turn_draws(w, monkeypatch):
    w.lines(*handed_over(), user("s1", 30, SCHED, origin="peer", isMeta=True), assistant("r1", 31, say("Quiet night.")))
    assert w.texts() == [ASK, "I handed that to an agent.", "Quiet night."]


@pytest.mark.parametrize("what", ["a notice that names no launched work", "a notice that lands before the row's other work has ended", "a peer line that answers nothing"])
def test_a_reply_to_a_notice_that_lands_elsewhere_stays_hidden(w, monkeypatch, what):
    if what.startswith("a notice that names"):
        w.lines(*handed_over(), task("n1", 20, "toolu_ZZ"), assistant("r1", 21, say("Something finished.")))
    elif what.startswith("a notice that lands"):
        w.lines(user("h1", 0, ASK),
                assistant("a1", 1, use("toolu_A", "Agent", description="one", run_in_background=True), "tool_use"),
                assistant("a1b", 2, use("toolu_B", "Agent", description="two", run_in_background=True), "tool_use"),
                assistant("a2", 3, say("Two agents.")), task("n1", 20, "toolu_A"), assistant("r1", 21, say("One of them is done.")))
    else:
        w.lines(*handed_over(), peer("p1", 20, "", "unrelated news"), assistant("r1", 21, say("Noted the news.")))
    assert len(w.texts()) == 2 and w.texts()[0] == ASK                              # his question and the reply in place, nothing from the notice


def test_a_reply_before_the_notice_in_its_own_turn_is_not_drawn_by_the_rule(w, monkeypatch):
    """The turn the notice joins is the owner's here; and in a hidden turn only the replies at or after the notice are drawn."""
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("First thing.")), user("h2", 22, OTHER), assistant("r2", 23, say("Lima.")))
    assert w.texts() == [ASK, "I handed that to an agent.", "First thing.", OTHER, "Lima."]


# ---------- the gate ----------

def test_a_digesting_reply_after_an_answer_is_held_until_the_owners_next_message(w, monkeypatch):
    w.lines(*two_works_then_another_question())
    assert w.texts() == [ASK, "I handed that to two agents.", OTHER, "Lima."]                  # rB waits: the chat's last message is an answer
    w.draw("a3", 22)                                                                          # the screen drew that answer
    assert [(r["state"], r["why"]) for r in w.rows(60)] == [("answer-ready", "")]                 # and the strip says so, with no tap
    assert "ready" not in w.rows(60)[0] and "tapped" not in w.rows(60)[0]
    w.lines(*two_works_then_another_question(), user("h3", 40, "thanks"), assistant("a4", 41, say("You are welcome.")))
    assert w.texts() == [ASK, "I handed that to two agents.", OTHER, "Lima.", "thanks", "You are welcome."]   # his message does not replay it (SA-15, SA-16): the session writes the news fresh


def test_a_digesting_reply_after_a_pre_answer_or_the_owners_message_draws_at_once(w, monkeypatch):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("The agent found a slow test.")))        # last: a reply written while the row was open
    assert w.texts()[-1] == "The agent found a slow test."
    w.lines(*handed_over(), user("h2", 5, OTHER), assistant("a3", 6, say("Lima.")), task("n1", 20), assistant("r1", 21, say("Found it.")))
    assert w.texts()[-1] == "Found it."                                                             # a3 was a pre-answer (the row was open)


def test_a_marked_reply_still_draws_with_the_gate_closed_and_the_mark_is_never_shown(w, monkeypatch):
    w.lines(*two_works_then_another_question(f"[for {OWNER}] urgent: the build is down"))
    assert w.texts()[-1] == "the build is down"      # a reply of only the urgent marker line shows its reason


def test_the_urgent_mark_of_the_gate_is_as_before(w, monkeypatch):
    assert RA.urgent_mark(f"[for {OWNER}] urgent: the build is down", OWNER)
    assert not RA.urgent_mark(f"[for {OWNER}] urgent:", OWNER)
    assert not RA.urgent_mark("urgent: the build is down", OWNER)


def test_a_class_that_cannot_be_read_leaves_the_gate_open(w, monkeypatch):
    def boom(ts):
        raise RuntimeError("no class")

    w.lines(*two_works_then_another_question())
    assert "B finished, so that is the whole answer." not in w.texts()                              # held with a readable class
    monkeypatch.setattr(CC, "_class_fn", lambda facts: boom)          # the class function (a bisection on the intervals; `class_at` is its reference) cannot read
    CC._MEMO.clear()
    assert "B finished, so that is the whole answer." in w.texts()                                 # the class cannot be read: open


def test_a_facts_error_draws_nothing_by_the_rule_raises_nothing_and_logs_once(w, monkeypatch, caplog):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("The agent found a slow test.")))

    def boom(*a, **k):
        raise OSError("disk gone")

    monkeypatch.setattr(CC.SF, "read_facts", boom)
    with caplog.at_level(logging.WARNING, logger="sala_web"):
        assert w.texts() == [ASK, "I handed that to an agent."]
        CC._MEMO.clear()
        assert w.texts() == [ASK, "I handed that to an agent."]
    assert sum("chat-causal" in r.getMessage() for r in caplog.records) == 1


# ---------- the counts and the pieces ----------

def test_the_unread_count_and_the_kept_count_follow_the_thread(w, monkeypatch):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("Found it.")))
    since = int((T0 + 5) * 1000)
    assert CU.count_since(w.path, OWNER, since, True) == 0
    turns, _ = CT.read_turns(w.path, int((T0 + 30) * 1000), datetime.timezone.utc, True)
    assert CT.kept_today(turns, OWNER, 0) == 0                    # a task's turn leaves no kept line, off or on; a peer's turn does (below)
    draw = CC.draw(w.path, OWNER)
    assert draw == frozenset({"r1"})
    assert CU.count_since(w.path, OWNER, since, True, draw=draw) == 1
    assert CU.latest(w.path, OWNER, draw=draw)["uuid"] == "r1"


def test_a_peer_turn_that_draws_is_no_kept_line(w, monkeypatch):
    w.lines(user("h1", 0, "ask the peer"),
            assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
            sent("toolu_M", 2, "m-0a1b2c3d", uuid="res"),
            assistant("a2", 3, say("I asked.")),
            peer("p1", 20, " · id m-99887766 · re m-0a1b2c3d", "It is fixed."),
            assistant("r1", 21, say("The peer says it is fixed.")))
    turns, _ = CT.read_turns(w.path, int((T0 + 30) * 1000), datetime.timezone.utc, True)
    assert CT.kept_today(turns, OWNER, 0) == 1
    assert CT.kept_today(turns, OWNER, 0, draw=frozenset({"r1"})) == 0
    assert CT.kept_today(turns, OWNER, 0, draw=frozenset({"zz"})) == 1


def test_last_message_sees_a_drawn_reply_of_a_task_turn(w):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("Found it.")))
    turns = CT.build_turns([json.loads(x) for x in w.path.read_text().splitlines()], True)
    assert CT.last_message(turns, OWNER)["by"] == "reply" and CT.last_message(turns, OWNER)["turn"].uuid == "h1"
    got = CT.last_message(turns, OWNER, None, frozenset({"r1"}))
    assert got["by"] == "reply" and got["turn"].uuid == "n1"


def test_digests_are_stable_after_the_row_closes_and_ignore_what_is_not_work():
    facts = {"messages": [{"id": "h1", "ts": 0, "text": ASK, "turn": "h1"}, {"id": "h2", "ts": 1, "text": "x", "turn": "h2", "sala": True}],
             "launched": [{"id": "A", "ts": 1, "turn": "h1", "kind": "agent"}, {"id": "B", "ts": 1, "turn": "h2", "kind": "agent"},
                          {"id": "M", "ts": 1, "turn": "h1", "kind": "message", "item": "demo#1"}],
             "ends": [{"id": "A", "ts": 10, "turn": "t1", "status": "done"}, {"id": "B", "ts": 11, "turn": "t2", "status": "done"},
                      {"id": "Z", "ts": 12, "turn": "t3", "status": "done"}],
             "replies": [], "drawn": []}
    assert SP.digests(facts, 1e12) == {"t1": 10}                  # a sala message, an item message and an unlaunched end give none
    facts["drawn"] = [{"uuid": "r", "ts": 500}]
    assert SP.digests(facts, 1e12) == {"t1": 10}
    assert SP.digests(facts, 5) == {}                              # a fact dated after `now` is not known yet
    facts["ends"][0]["turn"] = None
    assert SP.digests(facts, 1e12) == {}                           # an end with no turn pairs with no reply


# ---------- the cost (stage G4b-2b): the old logic against the new, over made-up transcripts that grow ----------

def ref_gate_open(prefix, out, held, owner, cls):
    """The gate as the chat had it before the one function: the chat's last message is his, a pre-answer or of unknown class (any error: open)."""
    try:
        last = CC.CT.last_message(prefix, owner, None, CC.CT.Drawn(out, frozenset().union(*held)))
        if last is None or last.get("by") == "human" or not isinstance(last.get("ts"), (int, float)):
            return True
        return cls(last["ts"]) != "answer"
    except Exception:
        return True


def ref_urgent(t, got, owner):
    return frozenset(r["uuid"] for r in t.replies if r.get("uuid") in got and RA.urgent_mark(CC.CT.unlabeled(r.get("text") or ""), owner))


def ref_draws_from(turns, facts, owner, digest):
    """`chatcausal.draws_from` as it was before the cost fix: the class of a reply is read from a projection of every fact."""
    said = {r["ts"]: lab for t in turns for r in t.replies if isinstance(r.get("ts"), int) and r.get("text") and (lab := CC.CT.split_label(r["text"])[0])}
    cls = lambda ts_ms: said.get(ts_ms) or CC.class_at(facts, ts_ms)        # a reply's own label first, the projection after
    out: set = set()
    held: list = []
    for i, t in enumerate(turns):
        if t.by == "human":
            held = []              # his message withdraws what waited: it is not drawn as written (SA-15, SA-16)
            continue
        end = digest.get(t.uuid)
        if end is None:
            if t.scheduled:
                continue
            got = frozenset(r["uuid"] for r in t.replies if r.get("uuid") and r.get("text") and not CC.CK.is_stub(CC.CT.unlabeled(r["text"]))
                            and (CC.CT.says(CC.CT._mark_re(owner), CC.CT.unlabeled(r["text"])) or CC.CT.split_label(r["text"])[0] == "answer"))
        else:
            got = CC._candidates(t, end)
        if not got:
            continue
        if ref_gate_open(turns[:i], out, held, owner, cls):
            out |= got
            continue
        rush = ref_urgent(t, got, owner)
        out |= rush
        if got - rush:
            held.append(got - rush)
    return frozenset(out)


def ref_draws(path, owner, now, cache):
    """`chatcausal.compute` as it was: the facts from the walk kept in `cache` (the strip's own incremental read), the turns read again from the window at the end."""
    since = now - CC.DAY
    facts = SSRC.visible(SF.read_facts(path, [], now, since, cache))
    digest = SP.digests(facts, float("inf"))
    return ref_draws_from(CC._turns(path, path.stat().st_size, since), facts, owner, digest)


def write_part(path, s, cut):
    full = s.text().encode()
    path.write_bytes(full[:len(full) - cut])


@pytest.mark.parametrize("skew", [False, True])
@pytest.mark.parametrize("seed", range(10))
def test_the_new_set_is_the_old_set_over_a_transcript_that_grows_in_steps(w, monkeypatch, seed, skew):
    """Each poll: lines appended (1 to 12, sometimes the last one half written, sometimes with a clock that steps back); the draw set must be the old logic's."""
    rnd = random.Random(seed)
    s = Synth(seed)
    s.skew = skew
    s.grow(150 + 40 * seed)
    ref_cache: dict = {}
    seen = set()
    for _ in range(16):
        s.grow(rnd.choice((1, 2, 3, 6, 12)))
        write_part(w.path, s, rnd.choice((0, 0, 0, 5, 17)))
        now = BASE + s.sec + 5
        CC._MEMO.clear()
        got = CC.draw(w.path, OWNER, now)
        assert got == ref_draws(w.path, OWNER, now, ref_cache)
        seen |= got
    assert seen                         # the table is not vacuous: replies were drawn by the rule


def test_a_transcript_the_size_of_the_finding_gives_the_old_set_at_each_step(w, monkeypatch):
    s = Synth(1)
    s.grow(1650)
    ref_cache: dict = {}
    for _ in range(30):
        s.grow(4)
        write_part(w.path, s, 0)
        now = BASE + s.sec + 5
        CC._MEMO.clear()
        assert CC.draw(w.path, OWNER, now) == ref_draws(w.path, OWNER, now, ref_cache)
    assert w.path.stat().st_size > 400_000


@pytest.mark.parametrize("fresh", [True, False])
def test_a_file_past_the_first_window_gives_the_old_set(w, monkeypatch, fresh):
    """With the windows made small: a file whose every turn is newer than a day is read whole (kept turns); one with an older turn is read from its end as before."""
    monkeypatch.setattr(CT, "WINDOW_FIRST", 20_000)
    monkeypatch.setattr(CT, "WINDOW_CAP", 400_000)
    base = time.time() - 3 * 3600 if fresh else time.time() - 3 * 86400
    s = Synth(11, base=base)
    s.grow(900)                         # about 270 KB: past the first window, within the cap
    ref_cache: dict = {}
    windows: list = []
    for k in range(12):
        s.grow(5)
        write_part(w.path, s, 0)
        now = time.time()
        want = ref_draws(w.path, OWNER, now, ref_cache)
        CC._MEMO.clear()
        with monkeypatch.context() as m:
            real = CC._turns
            m.setattr(CC, "_turns", lambda *a: (windows.append(k), real(*a))[1])
            assert CC.draw(w.path, OWNER, now) == want
    assert w.path.stat().st_size > 100_000
    assert (windows == []) if fresh else (len(windows) >= 6)       # kept turns, or the window read as before (whenever the rule had a digesting turn)


def test_a_changed_poll_parses_the_appended_lines_only(w, monkeypatch):
    s = Synth(5, base=time.time() - 3600)
    s.grow(500)
    write_part(w.path, s, 0)
    CC.draw(w.path, OWNER)                               # the first read of the file
    n0 = len(s.lines)
    reads, parsed = [], []
    with monkeypatch.context() as m:
        real_w, real_p = CT._read_window, CT._parse_lines
        m.setattr(CT, "_read_window", lambda *a: (reads.append(a), real_w(*a))[1])
        m.setattr(CT, "_parse_lines", lambda p, parts, pos: (parsed.append(len(parts)), real_p(p, parts, pos))[1])
        for _ in range(8):
            s.grow(3)
            write_part(w.path, s, 0)
            CC.draw(w.path, OWNER)
    assert reads == []                                   # the window is not read again
    assert sum(parsed) == len(s.lines) - n0              # only the appended lines are parsed (once: the walk feeds the turns too)
    now = time.time()
    CC._MEMO.clear()
    assert CC.draw(w.path, OWNER, now) == ref_draws(w.path, OWNER, now, {})


def test_the_kept_state_is_bounded(w, monkeypatch, tmp_path):
    paths = []
    for k in range(5):
        p = tmp_path / f"t{k}.jsonl"
        s = Synth(k, base=time.time() - 3600)
        s.grow(120)
        p.write_text(s.text())
        paths.append((p, s))
    for p, s in paths * 2:
        s.grow(2)
        p.write_text(s.text())
        CC.draw(p, OWNER)
    assert len([k for k in CC._FACTS if isinstance(k, tuple) and k[0] == "t"]) <= CC.TRANSCRIPTS
    assert len(CC._MEMO) <= CC.MEMO_ENTRIES


def sig(t):
    return (t.by, t.uuid, t.start_ts, t.open, t.taken, t.task, t.scheduled, [(r.get("uuid"), r.get("text"), r.get("ts")) for r in t.replies])


@pytest.mark.parametrize("strict", [True, False])
@pytest.mark.parametrize("seed", range(6))
def test_turns_fed_in_parts_are_the_turns_fed_whole(seed, strict):
    rnd = random.Random(seed)
    s = Synth(seed)
    s.grow(400)
    lines = [json.loads(json.dumps(d)) for d in s.lines]
    whole = CT.build_turns(lines, strict)
    b = CT.TurnBuilder(strict)
    i = 0
    while i < len(lines):
        j = i + rnd.choice((1, 2, 5, 40))
        b.feed(lines[i:j])
        i = j
    assert [sig(t) for t in b.turns] == [sig(t) for t in whole]


def random_facts(rnd):
    ids, turns = ["A", "B", "C", "D", "E"], ["t1", "t2", "t3", None]
    times = [0, 1, 5.5, 10, 100.3, 3600, SP.DAY, SP.DAY + 0.1, SP.DAY + 5.5, SP.DAY + 100.3, 2 * SP.DAY]
    facts = {
        "messages": [{"id": rnd.choice(ids), "ts": rnd.choice(times), "turn": rnd.choice(turns), "sala": rnd.random() < 0.1,
                      "text": rnd.choice(("ask", " ", "", "é more", "‍", "x y"))} for _ in range(rnd.randint(0, 6))],
        "launched": [{"id": rnd.choice(ids), "ts": rnd.choice(times), "turn": rnd.choice(turns), "kind": "agent",
                      **({"item": "demo#1"} if rnd.random() < 0.1 else {}), **({"text": "see demo#2"} if rnd.random() < 0.1 else {})} for _ in range(rnd.randint(0, 6))],
        "ends": [{"id": rnd.choice(ids + ["Z"]), "ts": rnd.choice(times), "turn": rnd.choice(turns), "status": "done", **({"waiting": True} if rnd.random() < 0.1 else {})}
                 for _ in range(rnd.randint(0, 6))],
        "replies": [], "drawn": [],
    }
    st = rnd.choice((None, "alive", "alive", "dead", "asleep"))
    if st:
        facts["session"] = {"state": st}
    return facts


@pytest.mark.parametrize("seed", range(300))
def test_the_open_intervals_answer_as_the_projection_does(seed):
    rnd = random.Random(seed)
    facts = random_facts(rnd)
    is_open = SP.open_at(facts)
    ts = {x.get("ts", 0) for k in ("messages", "launched", "ends") for x in facts[k]}
    probes = {t + d for t in ts for d in (0, 1e-9, -1e-9, 0.5)} | {t + SP.DAY + d for t in ts for d in (0, 1e-9, -1e-9, 1e-6, -1e-6)}
    probes |= {math.nextafter(t + SP.DAY, math.inf) for t in ts} | {math.nextafter(t + SP.DAY, -math.inf) for t in ts}
    for now in sorted(probes):
        want = any(r.state == SP.OPEN for r in SP.project(facts, now))
        assert is_open(now) is want, (seed, now)


def test_a_fact_with_no_usable_time_asks_the_projection():
    facts = {"messages": [{"id": "m", "ts": True, "turn": "t", "text": "ask"}], "launched": [{"id": "w", "ts": 1, "turn": "t", "kind": "agent"}], "ends": []}
    with pytest.raises(ValueError):
        SP.open_at(facts)
    for ms in (500, 2000, 5000):
        assert CC._class_fn(facts)(ms) == CC.class_at(facts, ms)


def test_the_facts_read_gives_turns_only_for_a_read_from_the_start(tmp_path, monkeypatch):
    s = Synth(2, base=time.time() - 3600)
    s.grow(600)
    p = tmp_path / "t.jsonl"
    p.write_text(s.text())
    now = time.time()
    got = SF.read_facts(p, [], now, now - 86400, {}, True)
    assert got["turns"] is not None and got["turn_size"] == p.stat().st_size
    assert [sig(t) for t in got["turns"]] == [sig(t) for t in CT.build_turns(CT._read_window(p, p.stat().st_size, p.stat().st_size), True)]
    assert "turns" not in SF.read_facts(p, [], now, now - 86400, {})                 # not asked: the facts as before
    monkeypatch.setattr(CT, "WINDOW_FIRST", 5_000)
    monkeypatch.setattr(CT, "WINDOW_CAP", 5_000)
    assert SF.read_facts(p, [], now, now - 86400, {}, True)["turns"] is None        # a window from the middle: no turns of the whole
