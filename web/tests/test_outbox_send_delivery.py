"""The outbox's routes and its sender, third part: sessions that are asleep or not listed, a restart, bad requests, delivery read from the transcript, and a trailing backslash.

The pane is a made-up screen (see helpers_outbox_send.py); no tmux, no browser.
"""
from __future__ import annotations
import subprocess
import sys
import threading
import time
import pytest
import sala_web.app as AP
from sala_web import outbox as OB
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web.app import create_app
from helpers_outbox_send import (NAME, PANE, SID, VIDEO_REF, append, append_at_once, cancel, cleared, env, filler, iso,
                                  other_line, queued_before, settled, transcript, until, user_line)


def test_the_page_asking_twice_with_one_cid_sends_one_message(env):
    env.pane.mode = "dialog"
    a = env.post("same", cid="c-1").json()["message"]
    b = env.post("same", cid="c-1").json()["message"]
    assert a["id"] == b["id"] and len(env.msgs()) == 1
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["same"])
    time.sleep(0.3)
    assert env.pane.submitted == ["same"]


def test_two_identical_messages_with_different_cids_are_two_messages(env):
    env.post("ok", cid="c-1")
    env.post("ok", cid="c-2")
    assert env.pane.submitted == ["ok", "ok"]                                            # the 20 s duplicate guard is for double clicks, which a cid already covers


def test_a_sleeping_session_holds_it_and_it_goes_in_once_the_session_is_live(env):
    env.row.unlink()
    sleeper = S.Session(pid=0, session_id=SID, name=NAME, cwd="/tmp", status="sleeping", tmux=f"me:@0.{PANE}", sleeping="2026-11-26T01:00:00Z")
    env.monkeypatch.setattr(S, "read_sleeping_sessions", lambda settings, live: [] if live else [sleeper])
    m = env.post("wake and read this").json()["message"]
    assert (m["state"], m["reason"]) == ("held", "asleep") and env.pane.submitted == []
    time.sleep(0.5)
    assert env.pane.submitted == []
    env.register()                                                                       # it woke
    assert until(lambda: env.pane.submitted == ["wake and read this"])
    assert until(lambda: env.states() == [("wake and read this", "queued", None)])


def test_a_session_that_is_not_listed_holds_it_and_after_a_long_while_fails_it_with_its_text(env):
    env.monkeypatch.setattr(AP, "OUTBOX_GIVE_UP", 0.3)
    env.pane.mode = "dialog"
    held = env.post("kept for it").json()["message"]
    assert held["state"] == "held"
    env.row.unlink()                                                                     # relaunching: the name is not listed now
    assert env.client.post(f"/api/outbox/{NAME}", json={"text": "to nobody"}).status_code == 404   # a name nothing lists is not a session to send to
    assert until(lambda: [x["state"] for x in env.msgs() if x["id"] == held["id"]] == ["failed"])
    failed = next(x for x in env.msgs() if x["id"] == held["id"])
    assert failed["text"] == "kept for it" and "did not come back" in failed["error"] and failed["why"] == "lost"
    assert env.pane.submitted == []
    r = env.client.post(f"/api/outbox/{NAME}/{held['id']}/cancel")                       # Edit still takes it back
    assert r.status_code == 200 and r.json()["message"]["text"] == "kept for it"


def test_a_session_that_comes_back_in_time_gets_the_message(env):
    env.pane.mode = "dialog"
    env.post("wait for me")
    env.row.unlink()
    assert until(lambda: env.states() == [("wait for me", "held", "gone")])
    env.register()
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["wait for me"])


def test_a_held_message_is_there_after_a_restart_and_goes_in(env, tmp_path):
    env.pane.mode = "dialog"
    env.post("survive the restart")
    again = OB.Outbox(env.settings.outbox_dir)
    assert [e["text"] for e in again.entries(NAME)] == ["survive the restart"]
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["survive the restart"])


def test_a_message_half_typed_at_a_restart_is_failed_and_never_typed_again(env):
    e, _ = env.app.state.outbox.add(NAME, "was being typed", [])
    env.app.state.outbox.update(NAME, e["id"], state=OB.TYPING)
    fresh = create_app(env.settings)
    (got,) = fresh.state.outbox.entries(NAME)
    assert got["state"] == "failed" and got["text"] == "was being typed"
    time.sleep(0.4)
    assert env.pane.submitted == []


def test_an_upload_that_is_gone_fails_the_message_without_typing_a_path(env):
    up = env.client.post("/api/upload", content=b"\x89PNG fake", headers={"Content-Type": "image/png"}).json()["name"]
    env.pane.mode = "dialog"
    m = env.post("see this", uploads=[up]).json()["message"]
    assert m["state"] == "held" and m["uploads"] == [up]
    (env.settings.uploads_dir / up).unlink()
    env.pane.mode = "idle"
    assert until(lambda: [x["state"] for x in env.msgs()] == ["failed"])
    assert env.msgs()[0]["why"] == "fileMissing" and env.pane.submitted == []


def test_bad_requests_are_refused_before_anything_is_kept(env):
    c = env.client
    assert c.post(f"/api/outbox/{NAME}", json={"text": "  "}).status_code == 400
    assert c.post(f"/api/outbox/{NAME}", json={"text": "x", "uploads": "no"}).status_code == 400
    assert c.post(f"/api/outbox/{NAME}", json={"text": "x", "uploads": ["../../etc/passwd"]}).status_code == 400
    assert c.post(f"/api/outbox/{NAME}", content=b"x", headers={"Content-Type": "text/plain"}).status_code == 415
    assert c.post(f"/api/outbox/{NAME}", json={"text": "x"}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/outbox/no-such-session", json={"text": "x"}).status_code == 404
    assert c.get("/api/outbox/no-such-session").json()["messages"] == []
    assert env.msgs() == [] and env.pane.submitted == []


def dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_a_transcript_line_that_has_the_message_makes_it_delivered(env):
    m = env.post("did you get this").json()["message"]
    assert m["state"] == "queued"
    append(transcript(env), [user_line("did you get this", m["sentAt"] + 400, "00000000-0000-4000-8000-000000000001")])
    assert until(lambda: env.states() == [("did you get this", "delivered", None)])
    assert env.pane.submitted == ["did you get this"]


def test_a_message_of_an_earlier_conversation_does_not_stand_in_the_way_of_a_later_one(env):
    old = queued_before(env, "before the clear", env.pid, S.proc_start(env.pid))
    env.app.state.outbox.update(NAME, old["id"], sessionId="bbbbbbbb-0000-0000-0000-000000000000")
    m = env.post("after the clear").json()["message"]
    append(transcript(env), [user_line("after the clear", m["sentAt"] + 400, "00000000-0000-4000-8000-000000000009")])
    assert until(lambda: env.states()[1] == ("after the clear", "delivered", None))
    assert env.states()[0] == ("before the clear", "queued", None) and env.pane.submitted == ["after the clear"]


def test_a_message_the_process_ended_without_reading_is_sent_again_once(env):
    e = queued_before(env, "Z1", dead_pid(), "1")
    append(transcript(env), [{"type": "queue-operation", "operation": "enqueue", "timestamp": iso(e["sentAt"] + 100), "sessionId": SID, "content": "Z1"}])
    assert until(lambda: env.pane.submitted == ["Z1"])
    time.sleep(0.5)
    assert env.pane.submitted == ["Z1"]                                                  # sent again once, not on every tick
    (m,) = env.msgs()
    assert m["state"] == "queued" and m["resent"] is True and m["id"] == e["id"]


def test_a_message_the_transcript_shows_is_not_sent_again_even_if_its_process_ended(env):
    e = queued_before(env, "Z2", dead_pid(), "1")
    append(transcript(env), [{"type": "queue-operation", "operation": "enqueue", "timestamp": iso(e["sentAt"] + 100), "sessionId": SID, "content": "Z2"},
                             {"type": "queue-operation", "operation": "dequeue", "timestamp": iso(e["sentAt"] + 900), "sessionId": SID},
                             user_line("Z2", e["sentAt"] + 950, "00000000-0000-4000-8000-000000000002")])
    assert until(lambda: env.states() == [("Z2", "delivered", None)])
    time.sleep(0.4)
    assert env.pane.submitted == []


@pytest.mark.parametrize("alive", [True, False], ids=["process-alive", "process-gone"])
def test_a_stored_video_message_whose_row_is_in_the_transcript_clears_by_itself_and_is_never_typed_again(env, alive):
    """The entry as it sits in the outbox file after the bug: queued, one attempt, one mp4, no text. The transcript row is only the stored path."""
    e = queued_before(env, "", env.pid if alive else dead_pid(), S.proc_start(env.pid) if alive else "1", uploads=(VIDEO_REF,))
    env.app.state.outbox.update(NAME, e["id"], attempts=1)
    assert env.msgs()[0]["state"] == "queued" and env.msgs()[0]["attempts"] == 1 and env.msgs()[0]["uploads"] == [VIDEO_REF]
    append(transcript(env), [user_line(f"/srv/u/uploads/{VIDEO_REF}", e["sentAt"] + 400, "00000000-0000-4000-8000-000000000021")])
    assert until(lambda: [m["state"] for m in env.msgs()] == ["delivered"]), env.msgs()
    time.sleep(0.5)
    assert env.pane.submitted == [] and env.pane.draft == "" and [m["state"] for m in env.msgs()] == ["delivered"]


def test_a_queued_video_message_whose_row_is_not_there_stays_queued_and_is_not_typed_again(env):
    queued_before(env, "", env.pid, S.proc_start(env.pid), uploads=(VIDEO_REF,))
    append(transcript(env), [user_line("/srv/u/uploads/ffffffffffffffffffffffffffffffff/other.mp4", int(time.time() * 1000), "00000000-0000-4000-8000-000000000022")])
    time.sleep(0.6)
    assert [m["state"] for m in env.msgs()] == ["queued"] and env.pane.submitted == []


def read_before_spy(env) -> list:
    """The calls TR.read_before gets (the older pages a delivered check reads)."""
    calls: list = []
    real = TR.read_before
    env.monkeypatch.setattr(TR, "read_before", lambda *a, **k: (calls.append(a), real(*a, **k))[1])
    return calls


def test_a_video_message_whose_row_is_far_back_in_a_long_transcript_becomes_delivered(env):
    """The row for the stored path is more than 120 messages back: the tail page alone never shows it."""
    e = queued_before(env, "", env.pid, S.proc_start(env.pid), uploads=(VIDEO_REF,))
    append_at_once(transcript(env), [user_line(f"/srv/u/uploads/{VIDEO_REF}", e["sentAt"] + 400, "00000000-0000-4000-8000-0000000fffff")]
           + filler(300, e["sentAt"] + 1000))
    assert until(lambda: [m["state"] for m in env.msgs()] == ["delivered"], 40.0), env.msgs()
    assert env.pane.submitted == []


def test_a_video_message_never_delivered_stays_queued_and_the_read_back_stops_at_the_bound(env):
    queued_before(env, "", env.pid, S.proc_start(env.pid), uploads=(VIDEO_REF,))
    calls = read_before_spy(env)
    n = OB.PAGE_N * (OB.BACK_PAGES + 5)
    append_at_once(transcript(env), filler(n, int(time.time() * 1000) + 5000))        # every line is newer than the message: no start to find
    assert until(lambda: len(calls) >= OB.BACK_PAGES, 40.0)   # the read-back walks many pages: a loaded runner needs more than 10 s
    time.sleep(0.6)
    assert len(calls) == OB.BACK_PAGES, "the pages read back are bounded"
    assert [m["state"] for m in env.msgs()] == ["queued"]
    append(transcript(env), filler(1, int(time.time() * 1000) + 90_000, "demo-b"))      # the file changed: read again, but not back again
    time.sleep(0.6)
    assert len(calls) == OB.BACK_PAGES and [m["state"] for m in env.msgs()] == ["queued"]


def test_a_message_newer_than_the_page_reads_no_older_page(env):
    queued_before(env, "", env.pid, S.proc_start(env.pid), uploads=(VIDEO_REF,))
    calls = read_before_spy(env)
    append(transcript(env), filler(300, int(time.time() * 1000) - 600_000))
    time.sleep(0.8)
    assert calls == [] and [m["state"] for m in env.msgs()] == ["queued"]


def test_a_message_with_no_evidence_stays_queued_and_is_not_sent_again(env):
    queued_before(env, "Z3", dead_pid(), "1")
    append(transcript(env), [user_line("something else", int(time.time() * 1000), "00000000-0000-4000-8000-000000000003")])
    time.sleep(0.8)
    assert env.states() == [("Z3", "queued", None)] and env.pane.submitted == []


def test_a_message_whose_process_is_alive_is_never_read_as_lost(env):
    queued_before(env, "Z4", env.pid, S.proc_start(env.pid))
    append(transcript(env), [{"type": "queue-operation", "operation": "enqueue", "timestamp": iso(int(time.time() * 1000)), "sessionId": SID, "content": "Z4"}])
    time.sleep(0.8)
    assert env.states() == [("Z4", "queued", None)] and env.pane.submitted == []


@pytest.mark.parametrize("text", ["what is this\\", "what is this\\\\", "what is this\\  \n", "line one\nline two\\"],
                         ids=["one", "two", "then-blanks", "multi-line"])
def test_a_message_ending_in_a_backslash_is_submitted_not_turned_into_a_line_break(env, text):
    env.pane.continuation = True
    m = env.post(text).json()["message"]
    assert m["state"] == "queued"
    assert env.pane.enters == 1 and env.pane.draft == ""
    assert env.pane.submitted == [text.rstrip() + " "]            # a space after the backslash; the CLI drops it with the other trailing ones


def test_a_message_with_a_backslash_inside_is_typed_as_it_is(env):
    env.pane.continuation = True
    env.post("a\\b and c\\ d")
    assert env.pane.submitted == ["a\\b and c\\ d"]


def test_an_enter_that_left_the_text_in_the_box_does_not_leave_the_row_queued(env):
    env.pane.swallow = True
    r = env.post("hello there")
    assert r.status_code == 200
    (m,) = env.msgs()
    assert m["state"] != "queued" and m["sentAt"] is None
    assert env.pane.draft == "" and env.pane.enters == 1          # cleared, and the Enter is never pressed a second time
    time.sleep(0.4)
    assert env.pane.enters == 1 and env.pane.submitted == []


def stuck_row(env, text="what is this", in_box=True):
    """A row recorded as queued whose text never reached the session: no transcript line, and (in_box) the text sits in the input line."""
    env.monkeypatch.setattr(AP, "LINE_PATIENCE", 0.0, raising=False)
    m = env.post(text).json()["message"]          # typed at an idle pane: no enqueue line
    append(transcript(env), [user_line("an unrelated turn", int(time.time() * 1000) - 60_000, "00000000-0000-4000-8000-000000000021")])
    env.pane.draft = text if in_box else ""
    return m


@pytest.mark.parametrize("in_box", [True, False], ids=["text-in-the-box", "text-nowhere"])
def test_cancel_of_a_queued_row_the_session_never_got_withdraws_it(env, in_box):
    m = stuck_row(env, in_box=in_box)
    r = cancel(env, m["id"])
    assert r.status_code == 200, r.text
    assert env.pane.ups == 0 and env.pane.draft == ""
    assert [x["text"] for x in cleared(env)] == (["what is this"] if in_box else [])
    assert env.states()[-1] == ("what is this", "withdrawn", None)


@pytest.mark.parametrize("in_box", [True, False], ids=["text-in-the-box", "text-nowhere"])
def test_edit_of_a_queued_row_the_session_never_got_sends_the_new_text(env, in_box):
    m = stuck_row(env, in_box=in_box)
    r = env.client.post(f"/api/outbox/{NAME}/{m['id']}/edit", json={"text": "what is this, really"})
    assert r.status_code == 200, r.text
    assert until(lambda: "what is this, really" in env.pane.submitted)
    assert env.pane.ups == 0 and env.pane.draft == ""
    assert ("what is this", "withdrawn", None) in env.states()


def test_cancel_of_such_a_row_is_busy_while_a_dialog_is_open_and_the_row_stays(env):
    m = stuck_row(env)
    env.pane.mode = "dialog"
    r = cancel(env, m["id"])
    assert r.status_code == 409 and r.json()["busy"] is True
    assert env.states()[-1] == ("what is this", "queued", None)


def test_cancel_of_a_row_whose_line_the_cli_joined_with_another_is_still_busy(env):
    """The row is in the CLI's queue (a joined enqueue line holds its text): it is not let go, an Up has to take it back."""
    m = stuck_row(env, in_box=False)
    other_line(env, "enqueue", "what is this\nand another")
    r = cancel(env, m["id"])
    assert r.status_code == 409 and r.json()["busy"] is True and env.pane.ups == 0


def test_a_retry_of_a_message_that_sits_in_the_box_ending_in_a_backslash_gets_its_space_first(env):
    env.pane.continuation = True
    env.pane.draft = "what is this\\"                      # an earlier Enter turned nothing in: the text still stands in the line
    r = env.client.post(f"/api/s/{env.pid}/send", json={"text": "what is this\\", "retry": True})
    assert r.status_code == 200 and r.json()["resubmitted"] is True, r.text
    assert env.pane.submitted == ["what is this\\ "] and env.pane.enters == 1


def test_a_direct_send_ending_in_a_backslash_is_submitted(env):
    env.pane.continuation = True
    assert env.client.post(f"/api/s/{env.pid}/send", json={"text": "what is this\\"}).status_code == 200
    assert env.pane.submitted == ["what is this\\ "]


def test_two_posts_with_one_cid_make_one_entry_and_one_store_line(env):
    from sala_web import chatstore as CST
    root = env.settings.sala_state_dir
    root.mkdir(parents=True, exist_ok=True)
    for n in range(8):
        cid = f"race-{n}"
        gate = threading.Barrier(2)
        got = []

        def go():
            gate.wait()
            got.append(env.post(f"same text {n}", cid=cid))

        ts = [threading.Thread(target=go) for _ in range(2)]
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        assert [r.status_code for r in got] == [200, 200]
        assert len({r.json()["message"]["id"] for r in got}) == 1
        assert [m["text"] for m in env.msgs()].count(f"same text {n}") == 1
        stored = [ln for ln in CST.lines(root, NAME) if ln["from"] == "user" and ln["src"] == "web" and ln["body"] == f"same text {n}"]
        assert len(stored) == 1


# ── a line the pane took and the transcript never shows ───────────────────────────────────────────────────
def _typed_while_busy(env, monkeypatch, text="water the demo plants") -> dict:
    """A message typed while the session works, whose line the CLI never writes."""
    monkeypatch.setattr(AP, "OUTBOX_LOST_AFTER", 0.5, raising=False)
    env.register(status="busy")
    transcript(env).touch()      # a working session has one; with none the sender can not say a line is missing
    m = env.post(text).json()["message"]
    assert m["state"] == "queued"
    return m


def _state(env) -> str:
    return env.msgs()[0]["state"]


def test_a_line_missing_from_the_transcript_is_failed_with_its_text_once_the_session_is_idle(env, monkeypatch):
    m = _typed_while_busy(env, monkeypatch)
    time.sleep(1.0)
    assert _state(env) == "queued"                       # still working: the CLI may hold it
    env.register(status="idle")
    assert until(lambda: _state(env) == "failed")
    got = env.msgs()[0]
    assert (got["why"], got["text"]) == ("unsure", m["text"])
    settled(env)
    assert env.pane.submitted == [m["text"]]             # sala never types it again by itself
    assert cancel(env, m["id"]).status_code == 200       # the page's Retry: the old one is withdrawn, then posted anew
    env.post(m["text"])
    assert env.pane.submitted == [m["text"], m["text"]]


def test_a_line_failed_as_missing_is_delivered_when_it_shows_up_after_all(env, monkeypatch):
    m = _typed_while_busy(env, monkeypatch)
    env.register(status="idle")
    assert until(lambda: _state(env) == "failed")
    append(transcript(env), [user_line(m["text"], int(time.time() * 1000), "00000000-0000-4000-8000-00000000aaaa")])
    assert until(lambda: _state(env) == "delivered")


def test_a_line_the_transcript_shows_is_never_failed_as_missing(env, monkeypatch):
    m = _typed_while_busy(env, monkeypatch)
    append(transcript(env), [user_line(m["text"], int(time.time() * 1000), "00000000-0000-4000-8000-00000000bbbb")])
    env.register(status="idle")
    assert until(lambda: _state(env) == "delivered")
    time.sleep(1.0)
    assert _state(env) == "delivered" and env.pane.submitted == [m["text"]]


def test_a_missing_line_is_found_while_a_background_shell_runs(env, monkeypatch):
    _typed_while_busy(env, monkeypatch)
    env.register(status="shell")
    assert until(lambda: _state(env) == "failed")


@pytest.mark.parametrize("text", ["<div>demo</div>", "demo " * 5000], ids=["opens-with-a-tag", "cut-by-the-reader"])
def test_a_line_that_can_not_be_read_back_is_never_failed_as_missing(env, monkeypatch, text):
    _typed_while_busy(env, monkeypatch, text)
    env.register(status="idle")
    time.sleep(1.0)
    settled(env)
    assert _state(env) == "queued"


def _queued_beside_a_line_with_no_text(env) -> dict:
    """A queued message long typed, and an enqueue line after it that carries no text."""
    m = env.post("water the demo plants").json()["message"]
    env.app.state.outbox.update(NAME, m["id"], sentAt=int(time.time() * 1000) - 200_000)
    other_line(env, "enqueue")
    return m


def test_cancel_works_when_a_queue_line_carries_no_text(env):
    m = _queued_beside_a_line_with_no_text(env)
    r = cancel(env, m["id"])
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn"
    assert env.pane.submitted == [m["text"]]


def test_cancel_is_busy_while_a_working_session_may_hold_the_line_with_no_text(env):
    env.register(status="busy")
    m = _queued_beside_a_line_with_no_text(env)
    r = cancel(env, m["id"])
    assert r.status_code == 409 and r.json()["busy"] is True
    assert _state(env) == "queued"


def test_a_queue_line_with_no_text_is_held_until_something_takes_it():
    put = {"op": "enqueue", "ts": 5000, "text": None}
    assert OB.blank_queued([put], 4000)
    assert not OB.blank_queued([put, {"op": "dequeue", "ts": 6000, "text": None}], 4000)
    assert not OB.blank_queued([put], 6000)
