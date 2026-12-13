"""Hold and press (`chatcausal.held`, `chatcausal.press`, POST /api/chat/press, the answer-ready line of the strip), on made-up transcripts.

Held here:
  - the panel is always computed and the causal rule always on: an answer that is free to draw is drawn with no setting to turn on, and has no row;
  - a held reply stays out of the chat, the panel says answer-ready with the reply's first words and its uuid, and a press asks the chat session to write the reply again (POST /api/chat/open)
    without a byte added to the session's transcript (no turn is sent) and without a line in the session's outbox;
  - a press is not a delivery: the line stays until the chat-rendered log names the reply, then it is gone at once;
  - held one at a time, oldest first: the queue is in file order, only the first can be pressed (the route refuses another with 409 and names the oldest), and the
    next becomes the first once the first is pressed; a press twice, a press of a reply that is not held (404) and the route's refusals (origin, content type, body,
    no chat session, rate) are told;
  - a session that is dead or asleep still has its held reply pressable (the press reads the transcript and the logs, never the process): the line does not wait for
    one (gap a);
  - the presses are kept in a log that survives a new process, is mode 600, never passes its cap, and one damaged line spoils nothing;
  - the page sets the reply's first words as text and never as markup (gap b); only the oldest answer-ready line is a button (the server marks it `pressable`, the page only reads the mark);
  - the strip's gate and the chat's gate are one rule: both build their facts into a `deliveryqueue.Ctx` and ask `deliveryqueue.decide` (gap c).

All names are invented. Each test writes under its own tmp_path, which pytest removes."""

from __future__ import annotations

import datetime
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import CWD, NAME, SID as SERVED_SID
from sala_web import chatcausal as CC
from sala_web import chatthread as CTH
from sala_web import deliveryqueue as DQ
from sala_web import stripproject as SP
from sala_web import stripsource as SSRC
from sala_web import transcript as TR
from test_chat_causal import ASK, OTHER, OWNER, World, handed_over, task, two_works_then_another_question
from test_strip_facts import T0, assistant, say, use, user, write

STATIC = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "static"
HELD = "B finished, so that is the whole answer."


class W(World):
    """The chat's world with the press log: the thread is read as the route reads it (with the state directory)."""

    def thread(self):
        doc = CTH.answer(name=NAME, sess=self.sess, projects_dir=self.projects, owner=OWNER, n=50, before=None, around=None, after=None, host="h", cache={},
                         state_dir=self.state)
        return [(m["role"], " ".join(b.get("text", "") for b in m["blocks"] if b["kind"] == "text").strip()) for m in doc["messages"]
                if m["role"] in ("user", "assistant") and m.get("blocks")]

    def queue(self):
        return CC.held(self.path, OWNER, self.state)

    def press_first(self):
        CC.press(self.state, self.queue()[0])


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    CC._MEMO.clear()
    CC._FACTS.clear()
    CC._PRESSED.clear()
    yield W(tmp_path)
    CC._MEMO.clear()
    CC._FACTS.clear()
    CC._PRESSED.clear()


def held_world(w):
    """One row held: its reply (rB) written while the chat's last message is a drawn answer (a3, "Lima.")."""
    w.lines(*two_works_then_another_question())
    w.draw("a3", 22)
    return w


def two_rows_held():
    """Two asks, two works each. Each row's last end digests in a later turn, after another question was answered: two held replies, rA2 first."""
    return [user("h1", 0, ASK),
            assistant("a1", 1, use("toolu_A1", "Agent", description="one", run_in_background=True), "tool_use"),
            assistant("a1b", 1.5, use("toolu_A2", "Agent", description="two", run_in_background=True), "tool_use"),
            assistant("a2", 3, say("Handed over.")),
            user("h2", 4, "and also check the weekly report"),
            assistant("b1", 5, use("toolu_B1", "Agent", description="three", run_in_background=True), "tool_use"),
            assistant("b1b", 5.5, use("toolu_B2", "Agent", description="four", run_in_background=True), "tool_use"),
            assistant("b2", 6, say("Handed over too.")),
            task("nA1", 10, "toolu_A1"), assistant("rA1", 11, say("One done.")),
            task("nB1", 12, "toolu_B1"), assistant("rB1", 13, say("Three done.")),
            user("h3", 20, OTHER), assistant("a3", 21, say("Lima.")),
            task("nA2", 30, "toolu_A2"), assistant("rA2", 31, say("The first ask is finished.")),
            task("nB2", 40, "toolu_B2"), assistant("rB2", 41, say("The second ask is finished."))]


# ---------- the panel turns the rule on (gap d) ----------

def test_the_chat_draws_a_free_reply_with_no_setting(w):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("The agent found a slow test.")))
    assert w.texts()[-1] == "The agent found a slow test."          # the deliver-now reply is drawn, with no setting to turn on
    assert w.rows(60) == []


# ---------- hold and press ----------

def test_a_held_reply_is_kept_out_and_named_by_the_panel(w):
    held_world(w)
    assert HELD not in w.texts()
    [row] = [r for r in w.rows(60)]
    assert (row["state"], row["answer"], row["reply_head"]) == ("answer-ready", "rB", HELD)
    assert w.queue() == [frozenset({"rB"})]


def test_a_press_draws_the_held_reply_at_the_bottom_and_adds_nothing_to_the_transcript(w):
    held_world(w)
    before = w.path.read_bytes()
    w.press_first()
    assert w.texts()[-2:] == ["Lima.", HELD]                                                       # at the bottom, after the last drawn message
    assert w.path.read_bytes() == before                                                           # the session got no turn


def test_a_press_is_not_a_delivery_only_the_rendered_log_ends_the_line(w):
    held_world(w)
    w.press_first()
    assert [r["state"] for r in w.rows(60)] == ["answer-ready"]         # pressed, not yet drawn by the page: the line stays
    w.draw("rB", 70)
    assert w.rows(80) == []                                              # the page reported it: gone at once


def test_a_reply_never_pressed_stays_held_for_ever_until_his_next_message(w):
    held_world(w)
    assert HELD not in w.texts() and [r["state"] for r in w.rows(3 * 3600)] == ["answer-ready"]     # three hours later: still there
    assert [r["due_handoff"] for r in w.rows(25 * 3600)] == [True]                                  # a day: marked for the hand-off, the line still says what it is
    w.lines(*two_works_then_another_question(), user("h3", 40, "thanks"), assistant("a4", 41, say("You are welcome.")))
    assert HELD in w.texts()                                                                         # his next message frees it, drawn after that message


def test_held_one_at_a_time_oldest_first(w):
    w.lines(*two_rows_held())
    w.draw("a3", 22)
    assert w.queue() == [frozenset({"rA2"}), frozenset({"rB2"})]
    assert {r["answer"] for r in w.rows(60)} == {"rA2", "rB2"}
    assert "The first ask is finished." not in w.texts() and "The second ask is finished." not in w.texts()
    w.press_first()
    assert w.texts()[-1] == "The first ask is finished." and "The second ask is finished." not in w.texts()
    assert w.queue() == [frozenset({"rB2"})]                             # the next is the first now


def test_the_page_marks_only_the_head_of_the_queue_pressable(w):
    from sala_web import chatpage as CP
    w.lines(*two_rows_held())
    w.draw("a3", 22)
    doc = CP.assemble(name=NAME, display="Sala", owner=OWNER, sess=w.sess, projects_dir=w.projects, zone=datetime.timezone.utc, now_ms=(T0 + 60) * 1000, board_doc={}, cache={},
                      rendered_dir=w.state)
    marked = {r["answer"]: r.get("pressable") for r in doc["motion"] if r.get("state") == "answer-ready"}
    assert marked == {"rA2": True, "rB2": None}, marked          # the oldest only: the page reads the mark, it works out no order


def test_a_dead_or_asleep_session_still_has_its_held_reply_pressable(w):
    held_world(w)
    for state in ({"pid": 0, "sleeping": None}, {"pid": None, "sleeping": object()}):
        for k, v in state.items():
            setattr(w.sess, k, v)
        CC._MEMO.clear()
        rows = w.rows(60)
        assert [(r["state"], r["answer"]) for r in rows] == [("answer-ready", "rB")]     # the line is not hidden or turned into "stuck" while a reply is held
        assert w.queue() == [frozenset({"rB"})]
    w.press_first()
    assert w.texts()[-1] == HELD


# ---------- the press log ----------

def test_the_press_log_survives_a_new_process_is_private_and_bounded(w):
    CC.press(w.state, ["u1", "u2"], now=1.0)
    assert CC.pressed(w.state) == {"u1", "u2"}
    CC._PRESSED.clear()                                                    # a new process
    assert CC.pressed(w.state) == {"u1", "u2"}
    assert oct((w.state / CC.PRESS_FILE).stat().st_mode & 0o777) == "0o600"
    with open(w.state / CC.PRESS_FILE, "a") as f:
        f.write("not json\n[1]\n{\"uuids\": 5}\n")
    CC.press(w.state, ["u3"], now=2.0)
    assert CC.pressed(w.state) == {"u1", "u2", "u3"}                       # a damaged line spoils nothing
    for i in range(3000):
        CC.press(w.state, [f"u-{i:05d}-" + "x" * 30], now=3.0 + i)
    assert (w.state / CC.PRESS_FILE).stat().st_size <= CC.PRESS_CAP
    assert "u-02999-" + "x" * 30 in CC.pressed(w.state) and "u1" not in CC.pressed(w.state)      # the newest half is kept


def test_a_press_for_another_uuid_changes_nothing(w):
    held_world(w)
    CC.press(w.state, ["not-this-one"])
    assert HELD not in w.texts() and w.queue() == [frozenset({"rB"})]


# ---------- gaps b and c ----------

def test_the_reply_head_is_set_as_text_never_as_markup():
    app = (STATIC / "app.js").read_text()
    row = app[app.index("function chatBackRow("):app.index("// A row of the computed strip carries its own")]
    assert 'el("div", { class: "back-head", text: m.reply_head })' in row
    assert "m.pressable === true" in row and "oldestHeld" not in row     # the page does not choose which row is pressable: the server marks it
    assert "innerHTML" not in row and "insertAdjacentHTML" not in row
    press = app[app.index("function pressHeld("):app.index("// a row's since text, painted again")]
    assert "innerHTML" not in press and "outbox" not in press            # the page posts nothing to the outbox: the server types the one prompt
    assert 'fetch("api/chat/open"' in press and "api/chat/press" not in press, "a press asks the open route (the press route stays on the server)"
    assert "doc.session === false || (doc.no_addresses === true" in press and "r.status === 404" in press and "chat.onit.openGone" in press
    assert "u.openOrig.replaceChildren()" in press, "a taken open clears an earlier originals block"
    assert "chatView.confirming.has(key)" in press and "chatView.opening.set(" in press and "drawOriginals(doc)" in press


def test_the_originals_are_drawn_as_text_and_the_click_turn_is_a_short_tap():
    app = (STATIC / "app.js").read_text()
    orig = app[app.index("function drawOriginals("):app.index("const OPENING_MS")]
    assert "innerHTML" not in orig and "insertAdjacentHTML" not in orig and "text: it.text" in orig
    waiting = (STATIC / "waiting.js").read_text()
    line = next(l for l in waiting.splitlines() if l.lstrip().startswith("const isReadyTapText"))
    assert r"\[ready-tap\]" in line and r"\[open-reply [A-Za-z0-9._:-]{1,16}\]" in line, "the click turn is a tap's bubble too (chatturns.is_click)"


def test_the_new_words_are_in_both_languages_and_korean_stays_escapes():
    en, ko = (STATIC / "i18n-en.js").read_text(), (STATIC / "i18n-ko.js").read_text()
    keys = ["chat.onit.writing", "chat.onit.openOlder", "chat.onit.openMany", "chat.onit.openGone", "chat.onit.pressFail", "chat.open.noRecord", "chat.open.noSession", "chat.open.noAddresses", "chat.open.received", "chat.open.close"]
    for k in keys:
        assert f'"{k}": "' in en and f'"{k}": "' in ko, k
    assert ko.isascii(), "no Hangul in the file"
    assert "Writing..." in en and "{time}" in en and "{time}" in ko
    assert "sends the session no turn" not in en and "Cancel on the row" not in en


def test_the_strips_gate_is_the_one_functions_gate_over_the_same_cases():
    """The strip builds its facts into a `deliveryqueue.Ctx` and asks the one function; the chat does the same with its turns (test_delivery_queue.py)."""
    cases = [("human newest, no reply drawn", [("h", 10)], [], True), ("answer drawn after his message", [("h", 10)], [("a", 20)], False),
             ("none", [], [], True)]
    for name, humans, replies, want in cases:
        msgs = {m: {"id": m, "ts": float(t), "text": "x"} for m, t in humans}
        reps = {"t": [{"uuid": u, "ts": float(t), "turn": "t"} for u, t in replies]}
        drawn = {u: float(t) for u, t in replies}
        assert DQ.gate_open(SP._ctx(msgs, {}, {}, reps, drawn, "alive")()) is want, name


# ---------- the route ----------

def iso(sec):
    return datetime.datetime.fromtimestamp(sec, datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def shifted(lines, base):
    """`lines` (made against T0) moved so that second 0 is `base`: the route reads the clock."""
    out = []
    for d in lines:
        d = json.loads(json.dumps(d))
        old = datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
        d["timestamp"] = iso(base + (old - T0))
        out.append(d)
    return out


def call(url, body=None, method="POST", headers=None):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    def parsed(raw):
        try:
            return json.loads(raw or b"null")
        except ValueError:
            return None
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, parsed(r.read())
    except urllib.error.HTTPError as e:
        return e.code, parsed(e.read())


@pytest.fixture
def live(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    CC._MEMO.clear()
    CC._FACTS.clear()
    CC._PRESSED.clear()
    path = served["settings"].claude_dir / "projects" / TR.project_slug(CWD) / f"{SERVED_SID}.jsonl"

    def put(lines, drawn=()):
        write(path, shifted(lines, time.time() - 600))
        if drawn:
            call(served["url"] + "/api/chat/rendered", {"items": [{"id": u, "kind": "assistant", "text": "x"} for u in drawn]})
    served["put"], served["path"] = put, path
    yield served
    CC._MEMO.clear()
    CC._FACTS.clear()
    CC._PRESSED.clear()


def texts(live):
    d = call(live["url"] + "/api/chat/thread?replies=1", method="GET")[1]
    return [" ".join(b.get("text", "") for b in m["blocks"] if b["kind"] == "text").strip() for m in d["messages"] if m.get("blocks") and m["role"] in ("user", "assistant")]


def motion(live):
    return call(live["url"] + "/api/chat", method="GET")[1]["motion"]


def test_the_route_presses_the_oldest_held_reply_only_and_sends_the_session_nothing(live):
    live["put"](two_rows_held(), drawn=["a3"])
    rows = {r["answer"]: r for r in motion(live) if r["state"] == "answer-ready"}
    assert set(rows) == {"rA2", "rB2"}
    before = live["path"].read_bytes()
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "rB2"})
    assert code == 409 and doc["oldest"] == "rA2" and doc["ok"] is False
    assert "The second ask is finished." not in texts(live)
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "rA2"})
    assert (code, doc["ok"]) == (200, True)
    assert texts(live)[-1] == "The first ask is finished."
    assert live["path"].read_bytes() == before                                       # no turn was sent
    assert call(live["url"] + f"/api/outbox/{NAME}", method="GET")[1].get("messages") in ([], None)
    assert {r["answer"] for r in motion(live) if r["state"] == "answer-ready"} == {"rA2", "rB2"}      # not delivered: both lines are still there
    call(live["url"] + "/api/chat/rendered", {"items": [{"id": "rA2", "kind": "assistant", "text": "x"}]})
    assert {r["answer"] for r in motion(live) if r["state"] == "answer-ready"} == {"rB2"}              # the page reported it: that line is gone
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "rB2"})
    assert code == 200 and texts(live)[-1] == "The second ask is finished."


def test_a_second_press_is_the_same_press_and_a_reply_not_held_is_a_404(live):
    live["put"](two_rows_held(), drawn=["a3"])
    assert call(live["url"] + "/api/chat/press", {"uuid": "rA2"})[0] == 200
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "rA2"})
    assert code == 200 and doc.get("again") is True
    code, doc = call(live["url"] + "/api/chat/press", {"uuid": "a3"})
    assert code == 404 and doc["ok"] is False
    assert (live["settings"].sala_state_dir / CC.PRESS_FILE).read_text().count("\n") == 1


def test_the_route_refuses_what_is_not_a_press(live):
    live["put"](two_rows_held(), drawn=["a3"])
    url = live["url"] + "/api/chat/press"
    assert call(url, {"uuid": "rA2"}, headers={"Origin": "https://elsewhere.example"})[0] == 403
    assert call(url, b"{}", headers={"Content-Type": "text/plain"})[0] == 415
    assert call(url, b"not json")[0] == 400
    assert call(url, [1])[0] == 400 and call(url, {})[0] == 400 and call(url, {"uuid": 5})[0] == 400 and call(url, {"uuid": "a b"})[0] == 400
    assert call(url, b"{\"uuid\": \"" + b"x" * 5000 + b"\"}")[0] == 413
    assert call(url, None, method="GET")[0] in (404, 405)
    assert not (live["settings"].sala_state_dir / CC.PRESS_FILE).exists()                # nothing was written by any of them


def test_the_route_answers_404_with_no_chat_session_and_429_over_the_cap(live, monkeypatch):
    live["put"](two_rows_held(), drawn=["a3"])
    url = live["url"] + "/api/chat/press"
    for _ in range(60):
        assert call(url, {"uuid": "a3"})[0] == 404
    assert call(url, {"uuid": "a3"})[0] == 429
    monkeypatch.delenv("SALA_CHAT_SESSION")
    assert call(url, {"uuid": "rA2"})[0] == 404


# ---------- the shared facts dict: one lock, own drawn keys, same strip facts ----------

class Guarded(dict):
    """A dict that records any use while `CC._LOCK` is not held (the panel and the rule share it: read_facts feeds a kept walk in place)."""

    bad: list = []

    def _check(self):
        if not CC._LOCK.locked():
            Guarded.bad.append(1)

    def get(self, *a):
        self._check()
        return super().get(*a)

    def __getitem__(self, k):
        self._check()
        return super().__getitem__(k)

    def __setitem__(self, k, v):
        self._check()
        super().__setitem__(k, v)

    def __delitem__(self, k):
        self._check()
        super().__delitem__(k)

    def __contains__(self, k):
        self._check()
        return super().__contains__(k)

    def __iter__(self):
        self._check()
        return super().__iter__()

    def setdefault(self, *a):
        self._check()
        return super().setdefault(*a)

    def clear(self):
        self._check()
        super().clear()


def test_every_use_of_the_shared_facts_dict_holds_the_lock_and_threads_on_a_growing_transcript_agree(w, monkeypatch):
    import threading
    from sala_web import chatpage as CP
    guarded = Guarded()
    monkeypatch.setattr(CC, "_FACTS", guarded)
    w.lines(*two_works_then_another_question())
    now = T0 + 600
    errors, stop = [], threading.Event()
    sess = SimpleNamespace(cwd="/w", session_id=w.sess.session_id, status="idle", sleeping=None, pid=1, name=NAME)

    def panel():
        local = {}
        while not stop.is_set():
            try:
                CP.assemble(name=NAME, display=NAME, owner=OWNER, sess=sess, projects_dir=w.projects, zone=datetime.timezone.utc, now_ms=int(now * 1000),
                            board_doc={}, cache=local, rendered_dir=w.state)      # the page's own path: chatpage passes the shared dict and the lock
            except Exception as ex:
                errors.append(ex)

    def thread():
        while not stop.is_set():
            try:
                CC.draw(w.path, OWNER, now=now, state_dir=w.state)
                CC.held(w.path, OWNER, w.state, now=now)
            except Exception as ex:
                errors.append(ex)
    Guarded.bad.clear()
    ts = [threading.Thread(target=f) for f in (panel, panel, thread, thread)]
    for t in ts:
        t.start()
    for i in range(40):                                                    # the transcript grows while they read
        with open(w.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(user(f"g{i}", 100 + i * 2, f"more {i}")) + "\n" + json.dumps(assistant(f"ga{i}", 101 + i * 2, say(f"ok {i}"))) + "\n")
        time.sleep(0.005)
    stop.set()
    for t in ts:
        t.join(10)
    assert errors == [] and Guarded.bad == [], (errors[:2], len(Guarded.bad))
    assert CC.draw(w.path, OWNER, now=now, state_dir=w.state) == CC.draw(w.path, OWNER, now=now, state_dir=w.state)


def test_the_panels_drawn_entry_is_its_own_and_the_strip_facts_are_as_before(w):
    from sala_web import stripsource as SS
    held_world(w)
    now = T0 + 60
    sess = SimpleNamespace(pid=1, sleeping=None)
    alone = SS.gather(w.path, w.state, sess, now, {})
    shared = {}
    CC.draw(w.path, OWNER, now=now, state_dir=w.state)                       # the rule reads first (it passes no log paths)
    SS.rows(w.sess, w.projects, w.state, now, {}, CC._FACTS, CC._LOCK)
    kept = CC._FACTS["drawn-strip"]
    CC.draw(w.path, OWNER, now=now + 7, state_dir=w.state)
    assert CC._FACTS["drawn-strip"] is kept and CC._FACTS.get("drawn") is not kept           # neither overwrites the other's
    via = SS.gather(w.path, w.state, sess, now, shared, True, "drawn-strip")
    for k in ("oldest_covered", "window_capped", "messages", "launched", "ends", "replies", "created", "drawn"):
        assert via[k] == alone[k], k                                         # what the strip reads is what it read with its own cache
    assert (via["oldest_covered"], via["window_capped"]) == (alone["oldest_covered"], alone["window_capped"])


# ---------- one parse of the transcript for the panel and the rule ----------

def test_the_panel_and_the_rule_share_one_transcript_parse_and_the_facts_are_the_same(w, monkeypatch):
    from sala_web import stripfacts as SF
    from sala_web import stripsource as SS
    held_world(w)
    reads = []
    real = SF._read_transcript
    monkeypatch.setattr(SF, "_read_transcript", lambda *a, **k: (reads.append(1), real(*a, **k))[1])
    now = T0 + 60
    sess = SimpleNamespace(pid=1, sleeping=None)
    plain = SS.gather(w.path, w.state, sess, now, {})
    assert len(reads) == 1
    reads.clear()
    shared = SS.gather(w.path, w.state, sess, now, CC._FACTS, True)
    assert shared == plain and "turns" not in shared                         # the facts the strip reads are the same with the turns kept
    reads.clear()
    CC._FACTS.clear()
    second = []
    real_turns = CC._turns
    monkeypatch.setattr(CC, "_turns", lambda *a, **k: (second.append(1), real_turns(*a, **k))[1])      # the rule's own second parse of the file
    rows =SS.rows(w.sess, w.projects, w.state, now, {}, CC._FACTS)
    drawn = CC.draw(w.path, OWNER, now=now, state_dir=w.state)
    assert len(reads) == 1 and second == [], (reads, second)                 # panel and rule: one parse between them
    assert [r["state"] for r in rows] == ["answer-ready"] and drawn == CC.draw(w.path, OWNER, now=now, state_dir=w.state)
