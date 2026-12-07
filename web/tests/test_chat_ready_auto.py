"""A "Reply ready" row of the chat session is sent to the session by sala itself, and a row the chat answered leaves the list by itself
(readyauto.py, readyloop.py `_ready_auto_tick`, chatpage.answered), against the made-up pane of test_outbox_send: no tmux, no browser.

The owner used to tap each ready row, and the tap sent the session a turn (`[ready-tap] ...`, outbox.ready_tap_text) that it answers from live reads. Now
sala sends that very turn when the row turns ready. What a wrong version costs: a turn typed into a busy session, a row sent twice (after a second look,
a restart or the owner's own tap), the newest row first, a loop of sends at a session that is gone, a row removed that nobody answered, or a switch that
does not switch. Held here:

- an idle session gets the tap's own turn for a ready row; a busy one gets nothing until its turn ends, then the row goes in;
- one send for a row however many looks follow, and none after a restart (the marker file on disk); a row the owner tapped counts as sent;
- the oldest ready row first, and one at a time: the next only after the session has read the turn before it;
- no session, no pane, no chat session: nothing sent, no error, nothing logged as a failure;
- a row that was ready before the marker file was made is left for the owner's tap;
- a row leaves when a turn that started after it was ready names it (its item reference as a whole token, or its text) and ended with a reply, whoever
  started that turn; a mention of a longer id, a turn before the row, a turn with no reply, a reference two rows share, or a reply that only mentions the
  item leave the row;
- the answer gate (test_answer_gate.py has the table of the rule): while the chat's last message is an answer the row waits, and it goes when he writes, when it is
  urgent, when the last message is a pre-answer and when the class of the last message is not known;
- `SALA_WEB_READY_AUTO=off` turns both off.

All names are invented."""

from __future__ import annotations

import json
import logging
import subprocess
import time

import pytest

from sala_web import app as AP
from sala_web import chatpage as CP
from sala_web import motion as MO
from sala_web import outbox as OB
from sala_web import readyauto as RA
from sala_web import tz as TZ
from test_addresses import NODE, needs_node
from test_chat_motion_done import write_motion
from test_outbox_send import NAME, SID, append, env, iso, transcript, until, user_line  # noqa: F401  (env: a fixture)

NOW = int(time.time())
A, B, C = "research on the cache", "second topic to look at", "still working"
REF = "demo#2386"


def row(text, ago, at=None, **more):
    return {"text": text, "at": at if at is not None else NOW - ago - 5, "ready": NOW - ago, **more}


@pytest.fixture(autouse=True)
def rows_on_disk(tmp_path, monkeypatch):
    """The rows the chat session's motion file holds (a test sets them with `put` before `env` starts the app), the switch on, the marker file made long ago."""
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "sala"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_WEB_READY_AUTO", "on")
    monkeypatch.setenv("SALA_WEB_STACKSHOT_WEB", "https://home.example.test/harbor")   # a line that names an item carries it (chatpage.with_item)
    monkeypatch.setattr(AP, "READY_AUTO_TICK", 0.1)
    state = tmp_path / "state"
    state.mkdir(parents=True, exist_ok=True)
    (state / "ready-auto.json").write_text(json.dumps({"since": 0, "sent": {}}))
    folder = tmp_path / "sala" / "motion"

    class Disk:
        def put(self, rows):
            write_motion(folder, NAME, rows)

        def read(self):
            return json.loads((folder / f"{NAME}.json").read_text())["lines"]

        marker = state / "ready-auto.json"

    d = Disk()
    d.put([])   # a test puts its rows once the session is as it wants it
    return d


def turn(text, ref=None):
    return OB.ready_tap_text(text, "x", ref)


def sent(env):
    return [OB.ready_tap_line(t) for t in env.pane.submitted]


def settle(env, n=0.8):
    time.sleep(n)   # several looks of the loop (0.1 s each)


def read_by_session(env, text):
    """The transcript shows the session read `text`."""
    m = next(m for m in env.msgs() if m["text"] == text)
    append(transcript(env), [user_line(text, m["sentAt"] + 400, f"00000000-0000-4000-8000-{abs(hash(text)) % 10**12:012d}")])


def chat_rows(env):
    return {r["text"]: r for r in env.client.get("/api/chat").json()["motion"]}


# ---------- the delivery ----------

def test_an_idle_session_gets_the_taps_own_turn_for_a_ready_row(env, rows_on_disk):
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: len(env.pane.submitted) == 1), env.pane.submitted
    text = env.pane.submitted[0]
    assert text.startswith("[ready-tap] ") and text.endswith(OB.READY_HINT_AUTO) and OB.ready_tap_line(text) == A and OB.ready_tap_ref(text) is None
    assert OB.ready_tap_names(text, A), "it names the line as a tap's turn does (the server's own check of a tap)"
    m = env.msgs()[0]
    assert m["reply"]["ready"] and m["reply"]["text"] == A, "kept as a tap's turn: the row says Waiting until the session reads it"
    assert chat_rows(env)[A]["tapped"] is True


def test_the_turn_names_the_items_board_reference_as_a_tap_does(env, rows_on_disk):
    rows_on_disk.put([row(A, 200, item=REF)])
    assert until(lambda: len(env.pane.submitted) == 1), env.pane.submitted
    assert OB.ready_tap_ref(env.pane.submitted[0]) == REF and OB.ready_tap_line(env.pane.submitted[0]) == A


def test_a_busy_session_gets_nothing_until_its_turn_ends_then_the_row_goes_in(env, rows_on_disk):
    env.pane.busy = True
    env.register("busy")
    rows_on_disk.put([row(A, 200)])
    settle(env)
    assert env.pane.submitted == [] and env.msgs() == [], "never typed into a busy turn, not even to be queued by the CLI"
    env.pane.busy = False
    env.register("idle")
    assert until(lambda: sent(env) == [A]), env.pane.submitted


def test_a_row_is_sent_once_however_many_looks_follow(env, rows_on_disk):
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: len(env.pane.submitted) == 1)
    read_by_session(env, env.pane.submitted[0])
    assert until(lambda: rows_on_disk.read() == []), "read: the line leaves, as after a tap"
    settle(env)
    assert len(env.pane.submitted) == 1 and len(env.msgs()) == 1


def test_a_restart_sends_nothing_for_a_row_already_sent(env, rows_on_disk):
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: len(env.pane.submitted) == 1)
    r = row_of(rows_on_disk, A)
    assert RA.Marker(rows_on_disk.marker).has(RA.row_key(r)), "on disk: a new process reads it"
    read_by_session(env, env.pane.submitted[0])
    assert until(lambda: rows_on_disk.read() == [])
    env.app.state.ready_marker._mem.clear()   # a new process knows only the file
    rows_on_disk.put([r])                     # the line is back (a removal that failed, a restore)
    settle(env)
    assert len(env.pane.submitted) == 1


def row_of(disk, text):
    return next(r for r in disk.read() if r["text"] == text)


def test_a_turn_the_owner_cancelled_is_not_sent_again_by_itself(env, rows_on_disk):
    env.pane.mode = "dialog"   # held: not typed yet, so a cancel takes it back
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: [m["state"] for m in env.msgs()] == ["held"]), env.msgs()
    out = env.client.post(f"/api/outbox/{NAME}/{env.msgs()[0]['id']}/cancel", json={})
    assert out.status_code == 200 and out.json()["message"]["state"] == "withdrawn", out.text
    env.pane.mode = "idle"
    settle(env)
    assert env.pane.submitted == [] and len(env.msgs()) == 1 and "tapped" not in chat_rows(env)[A], "a plain ready row again, for his own tap"


def test_a_row_the_owner_tapped_counts_as_sent(env, rows_on_disk):
    env.pane.busy = True
    env.register("busy")
    rows_on_disk.put([row(A, 200)])
    r = row_of(rows_on_disk, A)
    tap = OB.ready_tap_text(A, "09:05 KST", None)
    m = env.post(tap, reply={"text": A, "at": r["at"], "ready": r["ready"]}).json()["message"]
    assert m["state"] == "queued"
    env.pane.busy = False
    env.register("idle")
    settle(env)
    assert env.pane.submitted == [tap] and len(env.msgs()) == 1, "his tap is the one send"
    assert RA.Marker(rows_on_disk.marker).has(RA.row_key(r)), "and it is marked, so it stays sent after the entry is gone"


def test_the_oldest_ready_row_goes_first_and_the_next_only_after_the_session_read_it(env, rows_on_disk):
    env.pane.busy = True
    env.register("busy")
    rows_on_disk.put([row(B, 100), row(A, 300), row(C, 50)])   # the newest listed first, the oldest in the middle
    settle(env, 0.4)
    env.pane.busy = False
    env.register("idle")
    assert until(lambda: sent(env) == [A]), env.pane.submitted
    settle(env)
    assert sent(env) == [A], "one at a time: the turn before it is not read yet"
    read_by_session(env, env.pane.submitted[0])
    assert until(lambda: sent(env) == [A, B]), sent(env)
    read_by_session(env, env.pane.submitted[1])
    assert until(lambda: sent(env) == [A, B, C]), sent(env)


def test_no_session_no_pane_or_no_chat_session_sends_nothing_and_is_no_error(env, rows_on_disk, caplog, monkeypatch):
    caplog.set_level(logging.WARNING)
    rows_on_disk.put([row(A, 200)])
    env.row.unlink()   # the session is not listed: no pane
    settle(env, 0.5)
    assert env.pane.submitted == [] and env.msgs() == []
    env.register("idle")
    monkeypatch.delenv("SALA_CHAT_SESSION")
    env.pane.submitted.clear()
    settle(env, 0.5)
    assert env.pane.submitted == [] and env.msgs() == [], "no front agent configured"
    assert not [r for r in caplog.records if "ready-auto" in r.getMessage()], "skipped without a word"
    assert not RA.Marker(rows_on_disk.marker).has(RA.row_key(row_of(rows_on_disk, A))), "a row that was skipped is not marked: the session may come back"


def test_a_sleeping_session_is_not_sent_to(env, rows_on_disk):
    rows_on_disk.put([row(A, 200)])
    env.row.write_text(json.dumps({"pid": 0, "sessionId": SID, "cwd": "/tmp", "name": NAME, "status": "sleeping"}))
    settle(env, 0.5)
    assert env.pane.submitted == [] and env.msgs() == []


def test_a_row_ready_before_the_marker_file_was_made_is_left_for_the_owners_tap(env, rows_on_disk, tmp_path):
    rows_on_disk.marker.write_text(json.dumps({"since": NOW - 10, "sent": {}}))
    rows_on_disk.put([row(A, 500), row(B, 5)])
    assert until(lambda: sent(env) == [B]), env.pane.submitted
    settle(env)
    assert sent(env) == [B] and chat_rows(env)[A].get("tapped") is None, "the old row stays a plain ready row"


def test_the_first_look_makes_the_marker_file_and_keeps_old_rows_for_the_tap(tmp_path):
    clock = [1000]
    m = RA.Marker(tmp_path / "m.json", clock=lambda: clock[0])
    assert m.since() == 1000
    clock[0] = 2000
    assert RA.Marker(tmp_path / "m.json", clock=lambda: clock[0]).since() == 1000, "kept on disk"
    r_old, r_new = {"text": "old", "at": 1, "ready": 900}, {"text": "new", "at": 2, "ready": 1500}
    assert RA.pick([r_old, r_new], m, set(), False)[0] == r_new


def test_a_marker_forgets_a_key_after_two_weeks_and_keeps_a_bounded_file(tmp_path):
    clock = [0]
    m = RA.Marker(tmp_path / "m.json", clock=lambda: clock[0])
    m.mark("old")
    clock[0] = RA.KEEP_S + 5
    m.mark("new")
    assert json.loads((tmp_path / "m.json").read_text())["sent"] == {"new": RA.KEEP_S + 5}
    for k in range(RA.MAX_KEYS + 20):
        m.mark(f"k{k}")
    assert len(json.loads((tmp_path / "m.json").read_text())["sent"]) == RA.MAX_KEYS


def test_a_marker_that_cannot_be_written_still_stops_a_second_send_in_this_run(tmp_path):
    bad = tmp_path / "file"
    bad.write_text("x")
    m = RA.Marker(bad / "m.json")   # its folder is a file
    m.mark("k")
    assert m.has("k")


# ---------- the answered row ----------

def ask_and_answer(env, said, ago=100, answer="here is the state", n=1, human=True):
    """A turn that started `ago` seconds before now with `said` (typed by a person, or `human=False`: delivered by something else), and ended with a
    reply of text (`answer`, none when empty)."""
    ms = (NOW - ago) * 1000
    lines = [{**user_line(said, ms, f"00000000-0000-4000-8000-0000000000{n:02d}"), **({"origin": {"kind": "human"}} if human else {})}]
    if answer:
        lines.append({"type": "assistant", "uuid": f"00000000-0000-4000-9000-0000000000{n:02d}", "timestamp": iso(ms + 3000), "sessionId": SID,
                      "message": {"role": "assistant", "model": "claude-x", "stop_reason": "end_turn", "content": [{"type": "text", "text": answer}]}})
    append(transcript(env), lines)


def busy_session(env):
    """Delivery is not what these look at: a busy session is sent nothing."""
    env.pane.busy = True
    env.register("busy")


def test_a_row_leaves_when_an_answered_message_names_its_item(env, rows_on_disk):
    busy_session(env)
    rows_on_disk.put([row(A, 200, item=REF), row(B, 150)])
    ask_and_answer(env, f"what is the state of {REF} now?", ago=100)
    assert until(lambda: A not in chat_rows(env) and B in chat_rows(env)), chat_rows(env).keys()
    assert until(lambda: [r["text"] for r in rows_on_disk.read()] == [B]), "removed for good, as after a tap (motion.confirm)"


def test_a_row_leaves_when_an_answered_message_holds_its_text(env, rows_on_disk):
    busy_session(env)
    rows_on_disk.put([row(A, 200), row(B, 150)])
    ask_and_answer(env, f"Please tell me about: {A}, I wondered", ago=100)
    assert until(lambda: [r["text"] for r in rows_on_disk.read()] == [B]), rows_on_disk.read()
    assert A not in chat_rows(env)


def test_the_sender_is_never_looked_at_only_the_words_and_the_reply():
    ready = [{"text": A, "at": 1, "ready": 100, "item": {"id": REF}}]
    ask = (200_000, f"{REF} how is it", True)
    assert CP.answered(ready, (ask,)) == {(A, 1)}

    class T:   # the turns the chat reads: the same first message from a person and from another session
        def __init__(self, by):
            self.by, self.user, self.start_ts = by, {"text": f"{REF} how is it", "ts": 200_000}, 200_000
            self.replies = [{"text": "ok", "ts": 201_000, "uuid": "u"}]

    assert CP.answered(ready, CP.asks_of([T("human")])) == CP.answered(ready, CP.asks_of([T("other")])) == {(A, 1)}


@pytest.mark.parametrize("said, ago, answer, why", [
    ("what about demo#23860 and demo#2386x?", 100, "ok", "a longer id is not this item"),
    ("how is demo#238?", 100, "ok", "a shorter id is not this item"),
    ("unrelated question", 100, f"it is about {REF} and {A}", "only the reply names it: the answer is never searched"),
    (f"what about {REF}?", 100, "", "the turn has no reply yet"),
    (f"what about {REF}?", 400, "ok", "asked before the row was ready"),
    ("how is the cache going", 100, "ok", "its words are not in the message"),
], ids=["longer-id", "shorter-id", "only-reply-names", "no-reply", "before-ready", "other-words"])
def test_a_message_that_cannot_be_tied_to_the_row_leaves_it(env, rows_on_disk, said, ago, answer, why):
    busy_session(env)
    rows_on_disk.put([row(A, 200, item=REF)])
    ask_and_answer(env, said, ago=ago, answer=answer)
    settle(env)
    assert A in chat_rows(env) and [r["text"] for r in rows_on_disk.read()] == [A], why


def test_a_reference_two_rows_share_removes_neither_by_it(env, rows_on_disk):
    busy_session(env)
    rows_on_disk.put([row(A, 200, item=REF), row(B, 150, item=REF)])
    ask_and_answer(env, f"how is {REF}?", ago=100)
    settle(env)
    assert set(chat_rows(env)) == {A, B} and len(rows_on_disk.read()) == 2


def test_a_row_still_working_is_never_removed_by_an_answer(env, rows_on_disk):
    busy_session(env)
    rows_on_disk.put([{"text": C, "at": NOW - 300, "item": REF}])
    ask_and_answer(env, f"how is {REF}?", ago=100)
    settle(env)
    assert C in chat_rows(env) and len(rows_on_disk.read()) == 1


# ---------- the switch ----------

def test_the_off_switch_sends_nothing_and_removes_nothing(env, rows_on_disk, monkeypatch):
    monkeypatch.setenv("SALA_WEB_READY_AUTO", "off")
    rows_on_disk.put([row(A, 200, item=REF), row(B, 150)])
    ask_and_answer(env, f"how is {REF}?", ago=100)
    settle(env)
    assert env.pane.submitted == [] and env.msgs() == [] and len(rows_on_disk.read()) == 2
    assert set(chat_rows(env)) == {A, B}, "the page leaves nothing out either"
    monkeypatch.setenv("SALA_WEB_READY_AUTO", "on")
    assert until(lambda: len(rows_on_disk.read()) == 1 and len(env.pane.submitted) == 1), "read on each look: no restart needed"


@pytest.mark.parametrize("value, on", [("", True), ("on", True), ("1", True), ("0", False), ("off", False), ("No", False), ("false", False)])
def test_the_switch_reads_the_environment(monkeypatch, value, on):
    from sala_web.config import ready_auto

    monkeypatch.setenv("SALA_WEB_READY_AUTO", value)
    monkeypatch.setenv("SALA_CONFIG", "/nonexistent")
    assert ready_auto() is on


# ---------- the words ----------

def test_the_when_is_worded_as_the_page_words_it():
    zone = TZ.zone()
    now = time.time()
    assert OB.ready_when(int(now) - 60, now, zone).split(" ")[0].count(":") == 1
    day_before = OB.ready_when(int(now) - 86400, now, zone)
    assert OB.ready_tap_line(f"[ready-tap] {day_before} ready · x\n{OB.READY_HINT}") == "x", "a time with its date still reads as a tap's turn"


@needs_node
def test_the_server_words_the_turn_as_the_page_does():
    prog = f"""global.window = {{}}; global.document = {{ addEventListener() {{}} }};
      require({json.dumps(str(AP.STATIC / 'waiting.js'))});
      const W = window.SalaWaiting;
      console.log(JSON.stringify([W.readyTapText("research on the cache", "09:05 KST", ""), W.readyTapText("research on the cache", "Thu, Dec 3, 09:05 KST", "demo#2386")]));"""
    out = json.loads(subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert out == [OB.ready_tap_text("research on the cache", "09:05 KST", None), OB.ready_tap_text("research on the cache", "Thu, Dec 3, 09:05 KST", "demo#2386")]


# ---------- who sent the turn: sala, or the owner's tap ----------

def test_the_automatic_turn_says_sala_sent_it_and_a_tap_still_says_the_owner_did():
    auto = OB.ready_tap_text(A, "09:05 KST", REF, auto=True)
    tap = OB.ready_tap_text(A, "09:05 KST", REF)
    assert "The owner tapped" not in auto and "did not tap it" in auto and "Sala sent this ready row itself" in auto
    assert "The owner tapped this ready row." in tap and tap == OB.ready_tap_text(A, "09:05 KST", REF, auto=False)
    assert auto.split("\n")[0] == tap.split("\n")[0], "the first line is the same, so every parser reads both"
    assert auto.split("\n")[1].split(". ", 1)[1] == tap.split("\n")[1].split(". ", 1)[1], "the rest of the hint is kept"


def test_the_automatic_turn_round_trips_through_the_parsers():
    for ref in (None, REF):
        auto = OB.ready_tap_text(A, "09:05 KST", ref, auto=True)
        assert OB.ready_tap_line(auto) == A and OB.ready_tap_ref(auto) == ref and OB.ready_tap_names(auto, A)
        assert OB.ready_tap_short(auto) == OB.ready_tap_short(OB.ready_tap_text(A, "09:05 KST", ref)) == OB.TAP_MARK + " " + (ref + " " if ref else "") + A
        assert OB.normalize_tap(auto) == auto


def test_the_outbox_keeps_the_origin_of_each_ready_send_and_logs_it(env, rows_on_disk, caplog):
    caplog.set_level(logging.INFO, logger="sala_web")
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: len(env.pane.submitted) == 1), env.pane.submitted
    assert "The owner tapped" not in env.pane.submitted[0]
    auto = env.msgs()[0]
    assert auto["origin"] == "auto" and auto["cid"].startswith("ra-")
    r = row_of(rows_on_disk, A)
    lines = [m.getMessage() for m in caplog.records if m.getMessage().startswith("ready row sent:")]
    assert lines == [f"ready row sent: origin=auto session={NAME} ready={r['ready']} cid={auto['cid']}"], lines
    read_by_session(env, env.pane.submitted[0])
    env.pane.busy = True   # a busy session: sala sends nothing by itself, the owner's tap is kept
    env.register("busy")
    rows_on_disk.put([row(A, 200), row(B, 100)])
    other = row_of(rows_on_disk, B)
    tap = OB.ready_tap_text(B, "09:05 KST", None)
    assert "The owner tapped" in tap
    env.post(tap, reply={"text": B, "at": other["at"], "ready": other["ready"]}, cid="tap-1")
    m = next(x for x in env.msgs() if x["cid"] == "tap-1")
    assert m["origin"] == "tap" and m["text"] == tap
    assert f"ready row sent: origin=tap session={NAME} ready={other['ready']} cid=tap-1" in [x.getMessage() for x in caplog.records]


def test_a_message_without_origin_reads_as_before(env):
    env.post("hello")
    assert "origin" not in env.msgs()[0]


# ---------- the answer gate (readyauto.py: gate_open) ----------

def typed(text, ms, uuid):
    return {**user_line(text, ms, uuid), "origin": {"kind": "human"}, "promptSource": "typed"}


def answer_line(text, ms, uuid):
    return {"type": "assistant", "uuid": uuid, "timestamp": iso(ms), "sessionId": SID,
            "message": {"role": "assistant", "model": "claude-x", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}


def answered_chat(env, tmp_path, monkeypatch, cls="answer"):
    """The chat's last message is an answer (or a pre-answer) with the Stop hook's record of its turn."""
    from sala_web import replyclass as RC
    folder = tmp_path / "replyclass"
    folder.mkdir()
    monkeypatch.setattr(RC, "_folder", lambda: folder)
    ms = int(time.time() * 1000) - 300_000
    append(transcript(env), [typed("a question", ms, "00000000-0000-4000-8000-000000000a01"), answer_line("the answer", ms + 5000, "00000000-0000-4000-8000-000000000a02")])
    if cls:
        (folder / f"{SID}.jsonl").write_text(json.dumps({"v": 1, "session": SID, "at": (ms + 6000) // 1000, "open_lines": 0, "background": 0, "class": cls}) + "\n")
    return ms


def test_a_row_waits_while_the_last_message_is_an_answer_and_goes_when_he_writes(env, rows_on_disk, tmp_path, monkeypatch):
    ms = answered_chat(env, tmp_path, monkeypatch)
    rows_on_disk.put([row(A, 200)])
    settle(env)
    assert env.pane.submitted == [] and env.msgs() == [], "closed: the row stays a ready row for his own tap"
    assert A in chat_rows(env) and not chat_rows(env)[A].get("tapped")
    append(transcript(env), [typed("and one more thing", ms + 200_000, "00000000-0000-4000-8000-000000000a03")])
    assert until(lambda: sent(env) == [A]), "his message is last: the gate opens and the waiting row goes"


def test_an_urgent_row_goes_though_the_last_message_is_an_answer(env, rows_on_disk, tmp_path, monkeypatch):
    answered_chat(env, tmp_path, monkeypatch)
    urgent = "[for Rowan] urgent: the payment is due within the hour"
    rows_on_disk.put([row(A, 200), row(urgent, 100)])
    assert until(lambda: sent(env) == [urgent]), env.pane.submitted
    settle(env)
    assert sent(env) == [urgent], "the other row still waits"


def test_a_pre_answer_or_an_unknown_class_leaves_the_gate_open(env, rows_on_disk, tmp_path, monkeypatch):
    answered_chat(env, tmp_path, monkeypatch, cls="pre-answer")
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: sent(env) == [A]), env.pane.submitted


def test_no_record_is_unknown_and_the_row_goes(env, rows_on_disk, tmp_path, monkeypatch):
    answered_chat(env, tmp_path, monkeypatch, cls=None)
    rows_on_disk.put([row(A, 200)])
    assert until(lambda: sent(env) == [A]), env.pane.submitted


def count_reads(monkeypatch):
    """A spy on the transcript read of the gate: how many times `chatturns.last_message_of` ran."""
    from sala_web import chatturns as CT
    real, calls = CT.last_message_of, []

    def spy(*a, **k):
        calls.append(a[0])
        return real(*a, **k)
    monkeypatch.setattr(CT, "last_message_of", spy)
    return calls


def test_a_stale_unmarked_row_reads_no_transcript_per_look(env, rows_on_disk, tmp_path, monkeypatch):
    answered_chat(env, tmp_path, monkeypatch)
    rows_on_disk.marker.write_text(json.dumps({"since": NOW + 3600, "sent": {}}))   # the row became ready before the marker file: left for his tap
    reads = count_reads(monkeypatch)
    rows_on_disk.put([row(A, 200)])
    settle(env, 1.2)   # a dozen looks
    assert reads == [] and env.pane.submitted == [], "no row can be sent: the gate's reads cost nothing"
    assert A in chat_rows(env) and not chat_rows(env)[A].get("tapped")


def test_an_unchanged_transcript_is_read_once_across_looks(env, rows_on_disk, tmp_path, monkeypatch):
    ms = answered_chat(env, tmp_path, monkeypatch)
    reads = count_reads(monkeypatch)
    rows_on_disk.put([row(A, 200)])
    settle(env, 1.2)   # a dozen looks, a closed gate all the time
    assert env.pane.submitted == []
    assert len(reads) == 1, f"the same transcript and record file: one read, got {len(reads)}"
    append(transcript(env), [typed("and one more thing", ms + 200_000, "00000000-0000-4000-8000-000000000a03")])
    assert until(lambda: sent(env) == [A]), "the transcript changed: read again, his message opens the gate"
    assert len(reads) == 2


def test_a_gate_that_cannot_be_read_is_open_and_logged_once(env, rows_on_disk, tmp_path, monkeypatch, caplog):
    from sala_web import chatturns as CT
    answered_chat(env, tmp_path, monkeypatch)
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise ValueError("a bad line")
    monkeypatch.setattr(CT, "last_message_of", boom)
    caplog.set_level(logging.WARNING, logger="sala_web")
    rows_on_disk.put([row(A, 200), row(B, 100)])
    assert until(lambda: sent(env) == [A]), "the gate failed open: the row goes"
    read_by_session(env, env.pane.submitted[0])
    assert until(lambda: sent(env) == [A, B])
    assert len(calls) >= 2
    assert len([m for m in caplog.records if "answer gate could not be read" in m.getMessage()]) == 1
