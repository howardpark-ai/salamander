"""Hold and open (`chatcausal.held`, the answer-ready line of the strip), on made-up transcripts. The click on that line is POST /api/chat/open
(test_chat_open.py); the old POST /api/chat/press route and its log are gone.

Held here:
  - the panel is always computed and the causal rule always on: an answer that is free to draw is drawn with no setting to turn on, and has no row;
  - a held reply stays out of the chat, the panel says answer-ready with the reply's first words and its uuid, and a click on it asks the chat session to write the reply again (POST /api/chat/open);
  - held one at a time, oldest first: the queue is in file order and only the first can be opened;
  - POST /api/chat/press answers 404 or 405 now (the route was removed) and writes nothing;
  - a session that is dead or asleep still has its held reply listed (the queue reads the transcript and the logs, never the process): the line does not wait for
    one (gap a);
  - the page sets the reply's first words as text and never as markup (gap b); only the oldest answer-ready line is a button (the server marks it `pressable`, the page only reads the mark);
  - the strip's gate and the chat's gate are one rule: both build their facts into a `deliveryqueue.Ctx` and ask `deliveryqueue.decide` (gap c).

All names are invented. Each test writes under its own tmp_path, which pytest removes."""

from __future__ import annotations

import datetime
import shutil
import subprocess
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import CWD, NAME, SID as SERVED_SID
from sala_web import chatcausal as CC
from sala_web import deliveryqueue as DQ
from sala_web import stripproject as SP
from sala_web import transcript as TR
from sala_web import tz as TZ
from test_chat_causal import OWNER, handed_over, task, two_works_then_another_question
from helpers_chat_held import HELD, call, feed_ledger, held_world, no_later_ask, shifted, two_rows_held, w  # noqa: F401  (w is the fixture)
from test_strip_facts import T0, assistant, say, user, write

STATIC = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "static"


# ---------- the panel turns the rule on (gap d) ----------

def test_the_chat_draws_a_free_reply_with_no_setting(w):
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("The agent found a slow test.")))
    assert w.texts()[-1] == "The agent found a slow test."          # the deliver-now reply is drawn, with no setting to turn on
    assert [r["state"] for r in w.rows(60)] == ["deliver-now"]      # and its line says so until the screen reports it drawn


# ---------- hold and open ----------

def test_a_held_reply_is_kept_out_and_named_by_the_panel(w):
    held_world(w)
    assert HELD not in w.texts()
    [row] = [r for r in w.rows(60)]
    assert (row["state"], row["answer"], row["reply_head"]) == ("answer-ready", "rB", HELD)
    assert w.queue() == [frozenset({"rB"})]


def test_a_reply_never_opened_stays_held_until_his_next_message_and_is_then_not_replayed(w):
    held_world(w)
    assert HELD not in w.texts() and [r["state"] for r in w.rows(3 * 3600)] == ["answer-ready"]     # three hours later: still there
    assert [r["due_handoff"] for r in w.rows(25 * 3600)] == [True]                                  # a day: marked for the hand-off, the line still says what it is
    w.lines(*two_works_then_another_question(), user("h3", 40, "thanks"), assistant("a4", 41, say("You are welcome.")))
    assert HELD not in w.texts() and w.texts()[-2:] == ["thanks", "You are welcome."]                # his next message does not replay it: the answer to the prompt is fresh (SA-15, SA-16)


def test_held_one_at_a_time_oldest_first(w):
    w.lines(*two_rows_held())
    w.draw("a3", 22)
    assert w.queue() == [frozenset({"rA2"}), frozenset({"rB2"})]
    assert {r["answer"] for r in w.rows(60)} == {"rA2", "rB2"}
    assert "The first ask is finished." not in w.texts() and "The second ask is finished." not in w.texts()


def test_the_page_marks_only_the_head_of_the_queue_pressable(w):
    from sala_web import chatpage as CP
    w.lines(*no_later_ask(two_rows_held()))
    w.draw("a3", 22)
    feed_ledger(w.state, w.path, T0 + 50)
    doc = CP.assemble(name=NAME, display="Sala", owner=OWNER, sess=w.sess, projects_dir=w.projects, zone=datetime.timezone.utc, now_ms=(T0 + 60) * 1000, board_doc={}, cache={},
                      rendered_dir=w.state)
    marked = {r["answer"]: r.get("pressable") for r in doc["motion"] if r.get("state") == "answer-ready"}
    assert marked == {"rB2": True}, marked          # the first ask was superseded by the second (its reply never drawn): one row, and it is the head; the page reads the mark, it works out no order


def test_a_ledger_read_that_fails_leaves_the_panel_on_the_lines_alone(w, monkeypatch):
    from sala_web import chatledger as LG
    from sala_web import chatpage as CP
    w.lines(*handed_over(), task("n1", 20), assistant("r1", 21, say("The agent found a slow test.")))
    kw = dict(name=NAME, display="Sala", owner=OWNER, sess=w.sess, projects_dir=w.projects, zone=datetime.timezone.utc, now_ms=(T0 + 60) * 1000, board_doc={}, cache={},
              rendered_dir=w.state)
    monkeypatch.setattr(LG, "open_rows", lambda *a, **k: (_ for _ in ()).throw(ValueError("bad ledger line")))
    got = CP.assemble(**{**kw, "cache": {}})
    assert [r["state"] for r in got["motion"]] == ["deliver-now"] and got["count"] == 1      # the line's row is still there, and the header counts it


def test_a_dead_or_asleep_session_still_has_its_held_reply_listed(w):
    held_world(w)
    for state in ({"pid": 0, "sleeping": None}, {"pid": None, "sleeping": object()}):
        for k, v in state.items():
            setattr(w.sess, k, v)
        CC._MEMO.clear()
        rows = w.rows(60)
        assert [(r["state"], r["answer"]) for r in rows] == [("answer-ready", "rB")]     # the line is not hidden or turned into "stuck" while a reply is held
        assert w.queue() == [frozenset({"rB"})]


# ---------- gaps b and c ----------

def test_the_reply_head_is_set_as_text_never_as_markup():
    app = (STATIC / "app.js").read_text()
    row = app[app.index("function chatBackRow("):app.index("// A row of the computed strip carries its own")]
    assert 'el("div", { class: "back-head", text: m.reply_head })' in row
    assert "m.pressable === true" in row and "oldestHeld" not in row     # the page does not choose which row is pressable: the server marks it
    assert "innerHTML" not in row and "insertAdjacentHTML" not in row
    press = app[app.index("function pressHeld("):app.index("// a row's since text, painted again")]
    assert "innerHTML" not in press and "outbox" not in press            # the page posts nothing to the outbox: the server types the one prompt
    assert 'fetch("api/chat/open"' in press and "api/chat/press" not in press, "a press asks the open route (the press route is gone)"
    assert "doc.session === false || (doc.no_addresses === true" in press and "r.status === 404" in press and "chat.onit.openGone" in press
    assert "u.openOrig.replaceChildren()" in press, "a taken open clears an earlier originals block"
    assert "chatView.confirming.has(key)" in press and "chatView.opening.set(" in press and "drawOriginals(doc)" in press


def test_an_item_row_shows_only_the_progress_note_never_the_session_name():
    app = (STATIC / "app.js").read_text()
    row = app[app.index("function chatBackRow("):app.index("// A row of the computed strip carries its own")]
    assert 'if (note) row.append(el("div", { class: "back-head", text: note }));' in row
    assert "mover" not in row and "m.mover" not in row and " · " not in row, "the row's text never joins a holder's name to the note"
    assert "typeof m.progress" in row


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

@pytest.fixture
def live(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    CC._MEMO.clear()
    CC._FACTS.clear()
    path = served["settings"].claude_dir / "projects" / TR.project_slug(CWD) / f"{SERVED_SID}.jsonl"

    def put(lines, drawn=()):
        write(path, shifted(lines, time.time() - 600))
        if drawn:
            call(served["url"] + "/api/chat/rendered", {"items": [{"id": u, "kind": "assistant", "text": "x"} for u in drawn]})
        feed_ledger(served["settings"].sala_state_dir, path, zone=TZ.zone())
    served["put"], served["path"] = put, path
    yield served
    CC._MEMO.clear()
    CC._FACTS.clear()


def motion(live):
    return call(live["url"] + "/api/chat", method="GET")[1]["motion"]


def test_the_old_press_route_is_gone(live):
    live["put"](no_later_ask(two_rows_held()), drawn=["a3"])
    for uuid in ("rA2", "rB2", "a3"):
        assert call(live["url"] + "/api/chat/press", {"uuid": uuid})[0] in (404, 405)      # the head of the queue, a later one and one not held: all the same
    assert not (live["settings"].sala_state_dir / "chat-pressed.log").exists()
    assert {r["answer"] for r in motion(live) if r["state"] == "answer-ready"} == {"rB2"}      # nothing was pressed: the one open row is still held (the first ask was superseded by the second)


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


# ---------- app.js: every function the press path calls is one the page has at top level ----------

NODE = shutil.which("node")


def _app_scope() -> set:
    """Runs the whole static/app.js in node on a stub page (any name it meets is a harmless stand-in) and returns what it declared at top level: a function
    declared inside another function (a misplaced block) is not among them, which is how the press path once threw a ReferenceError."""
    prog = r"""
const vm = require("vm"), fs = require("fs");
const src = fs.readFileSync(0, "utf8");
const stub = () => new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined : k === "length" ? 0 : stub()),
  apply: () => stub(), construct: () => stub(), has: () => true, set: () => true });
const store = {};
const sandbox = new Proxy(store, { has: () => true, get: (t, k) => (k in t ? t[k] : k === Symbol.unscopables ? undefined : stub()), set: (t, k, v) => ((t[k] = v), true) });
try { vm.runInContext(src, vm.createContext(sandbox)); } catch (e) { /* the page's own start-up meets the stub; the declarations are hoisted before it runs */ }
console.log(JSON.stringify(Object.keys(store).filter((k) => typeof store[k] === "function")));
"""
    out = subprocess.run([NODE, "-e", prog], input=(STATIC / "app.js").read_text(), capture_output=True, text=True, check=True, timeout=60).stdout
    return set(json.loads(out))


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_every_function_the_press_path_calls_is_declared_at_the_top_level_of_the_page():
    import re
    app = (STATIC / "app.js").read_text()
    declared = set(re.findall(r"^\s*(?:async\s+)?function\s+(\w+)\s*\(", app, re.M))
    press = app[app.index("function pressHeld("):app.index("function drawOriginals(")]
    called = {n for n in re.findall(r"(?<![.\w])(\w+)\(", press) if n in declared and n not in ("pressHeld",)}
    assert {"showReleased", "drawOriginals", "chatGoChat"} <= called
    missing = called - _app_scope()
    assert not missing, f"called by pressHeld but not declared at the top level of app.js: {sorted(missing)}"
