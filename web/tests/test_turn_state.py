"""The wheel means a turn in progress (turnstate.py): a registry row that says "busy" for background work alone reads "idle" on every page.

The CLI writes "busy" while a turn runs and also while only background work runs after the turn ended; the chat store says which: the Stop hook writes a
`turn_end` line (chatstore.write_turn_end) for every Stop. Held here: background work reads idle only after that line, what reached the session after it
(a typed or web message, a task notification, another session's message) reads busy, the session's own reply and the control lines say nothing, every
unsure case stays "busy" as the registry says, the short belief in a row that has only just turned busy, the cached read that follows a growing file, a
parked pane's job, and that the session list, the Overview, the chat session's entry and its thread all give the same answer. Real writers on a temp
state dir, made-up registry rows; no tmux, no browser.
"""

from __future__ import annotations

import json
import os
import time

from datetime import datetime, timezone

import pytest
from starlette.testclient import TestClient

from sala_web import chatstore as CS
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web import turnstate as TS
from sala_web.app import create_app
from sala_web.config import Settings

SID = "bbbbbbbb-0000-4000-8000-000000000001"
JOB_SID = "bbbbbbbb-0000-4000-8000-000000000002"
NAME = "demo-turn"
CWD = "/work/example-repo"


def just(ago: float) -> int:
    """A registry stamp that many seconds before this moment."""
    return int((time.time() - ago) * 1000)


# every writer takes `ago`, how many seconds before the run the line was written
def prompt(settings, ago, text="go", src="hook-prompt"):
    CS.write_input(settings.sala_state_dir, NAME, text, src, ts_ms=just(ago))


def reply(settings, ago, text="Done.", bg=0):
    CS.write_reply(settings.sala_state_dir, NAME, text, bg, ts_ms=just(ago))


def end(settings, ago, bg=0):
    CS.write_turn_end(settings.sala_state_dir, NAME, bg, ts_ms=just(ago))


def stop(settings, ago, text="Done.", bg=0):
    """What the Stop hook writes: the reply, then the end of the turn."""
    reply(settings, ago, text, bg)
    end(settings, ago, bg)


def live(settings):
    return CS.live_path(settings.sala_state_dir, NAME)


def row(tmp_path, pid=None, **extra):
    pid = pid or os.getpid()
    d = {"pid": pid, "sessionId": SID, "name": NAME, "cwd": CWD, "tmux": NAME + ":@1.%1", "status": "busy", "statusUpdatedAt": just(3600), **extra}
    d_dir = tmp_path / "claude" / "sessions"
    d_dir.mkdir(parents=True, exist_ok=True)
    (d_dir / f"{pid}.json").write_text(json.dumps(d))


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(S, "proc_lane", lambda p: "subscription-1")
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})   # never the default tmux server's names
    TS._cache.clear()
    yield Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", sala_state_dir=tmp_path / "sala", claude_dir=tmp_path / "claude",
                   tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"], sala_models=tmp_path / "none.tsv", admin_key=tmp_path / "none-key",
                   brain_dir=tmp_path / "no-brain")
    TS._cache.clear()


def status(settings) -> str:
    [s] = S.read_live_sessions(settings)
    return s.status


def test_background_work_reads_idle_only_after_the_turn_end_line(tmp_path, settings):
    row(tmp_path)
    prompt(settings, 300)
    assert status(settings) == "busy"                        # the turn runs
    reply(settings, 200, bg=2)
    assert status(settings) == "busy"                        # a reply is not the end: the turn's end is the Stop hook's own line
    end(settings, 199, bg=2)
    assert status(settings) == "idle"                        # background work alone


def test_a_message_after_the_turn_end_is_a_turn_running(tmp_path, settings):
    row(tmp_path)
    stop(settings, 300)
    assert status(settings) == "idle"
    prompt(settings, 100, "<task-notification>\n<summary>demo done</summary>\n</task-notification>")      # another's message: from "other"
    assert status(settings) == "busy"
    stop(settings, 50)
    assert status(settings) == "idle"
    prompt(settings, 20, "typed words", src="web")
    assert status(settings) == "busy"


def test_replies_and_control_lines_say_nothing_either_way(tmp_path, settings):
    row(tmp_path)
    prompt(settings, 300)
    end(settings, 200)
    reply(settings, 100, "a late reply")                     # the session's own line after the end
    assert status(settings) == "idle"
    CS.append(settings.sala_state_dir, NAME, frm="user", to="user", kind="void", ref="r:x:1", src="hook-stop", ts_ms=just(90))
    CS.append(settings.sala_state_dir, NAME, frm="user", to=NAME, kind="claim", ref="r:x:2", src="hook-prompt", ts_ms=just(80))
    assert status(settings) == "idle"


def test_a_stop_with_no_reply_still_ends_the_turn(tmp_path, settings):
    row(tmp_path)
    prompt(settings, 100)
    end(settings, 50)
    assert status(settings) == "idle"


@pytest.mark.parametrize("said", ["waiting", "shell", "idle", "unknown"])
def test_every_other_status_stays_as_the_registry_says(tmp_path, settings, said):
    row(tmp_path, status=said)
    for write in (lambda: stop(settings, 100), lambda: prompt(settings, 5)):
        write()
        assert status(settings) == said


def test_unsure_stays_busy(tmp_path, settings, monkeypatch):
    row(tmp_path)
    assert status(settings) == "busy"                       # no store file
    live(settings).parent.mkdir(parents=True)
    live(settings).write_text("")
    assert status(settings) == "busy"                       # an empty one
    reply(settings, 100)
    assert status(settings) == "busy"                       # only the session's own reply
    with live(settings).open("a") as f:
        f.write(json.dumps({"kind": "turn_end", "ts": just(50)})[:20])      # a line still being written
    assert status(settings) == "busy"
    end(settings, 40)
    for i in range(30):
        reply(settings, 30 - i, "x" * 400)
    monkeypatch.setattr(CS, "MARK_SCAN", 4096)             # the end is further back than a look goes
    TS._cache.clear()
    assert status(settings) == "busy"


def test_a_name_the_store_cannot_hold_stays_as_the_registry_says(tmp_path, settings):
    row(tmp_path, name="a/b")
    assert status(settings) == "busy"


def test_a_row_that_has_only_just_turned_busy_is_believed(tmp_path, settings):
    stop(settings, 100)
    row(tmp_path, statusUpdatedAt=just(2))                  # busy since after the end: a new turn whose first line is not written
    assert status(settings) == "busy"
    row(tmp_path, statusUpdatedAt=just(TS.GRACE_MS / 1000 + 60))    # the same, longer ago: background work
    assert status(settings) == "idle"
    row(tmp_path, statusUpdatedAt=just(200))                # busy since before the end: that turn is over
    assert status(settings) == "idle"
    d = json.loads((tmp_path / "claude" / "sessions" / f"{os.getpid()}.json").read_text())
    del d["statusUpdatedAt"]
    (tmp_path / "claude" / "sessions" / f"{os.getpid()}.json").write_text(json.dumps(d))
    assert status(settings) == "idle"


def test_a_growing_store_is_followed_and_a_quiet_one_not_reread(tmp_path, settings, monkeypatch):
    row(tmp_path)
    stop(settings, 300)
    looks: list[int] = []
    real = CS.turn_mark

    def look(path):
        looks.append(1)
        return real(path)

    monkeypatch.setattr(CS, "turn_mark", look)
    assert status(settings) == "idle" and status(settings) == "idle" and len(looks) == 1      # the second look is one stat
    prompt(settings, 200)
    assert status(settings) == "busy" and len(looks) == 2
    stop(settings, 100)
    assert status(settings) == "idle" and len(looks) == 3
    other = live(settings).with_suffix(".new")              # another file in its place is read whole
    other.write_text(json.dumps({"kind": "text", "from": "user", "to": NAME, "ts": just(5), "id": "r:x:9"}, separators=(",", ":")) + "\n")
    os.replace(other, live(settings))
    assert status(settings) == "busy" and len(looks) == 4


def test_a_parked_panes_job_is_judged_by_the_sessions_own_file(tmp_path, settings):
    row(tmp_path, os.getpid(), status="shell", parkedJobId=JOB_SID[:8])
    row(tmp_path, os.getppid(), sessionId=JOB_SID, jobId=JOB_SID[:8], kind="bg", tmux="")
    prompt(settings, 100)
    assert status(settings) == "busy"
    stop(settings, 50)
    assert status(settings) == "idle"


@pytest.mark.parametrize("busy", [False, True], ids=["background work alone", "a turn"])
def test_every_page_gives_the_same_answer(tmp_path, settings, monkeypatch, busy):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    row(tmp_path)
    stop(settings, 300)
    if busy:
        prompt(settings, 5)
        t = tmp_path / "claude" / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"      # the thread's open turn is still read from the transcript
        t.parent.mkdir(parents=True)
        t.write_text(json.dumps({"type": "user", "uuid": "u1", "timestamp": datetime.fromtimestamp(time.time() - 5, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                                 "origin": {"kind": "human"}, "message": {"role": "user", "content": "go"}}) + "\n")
    word = "busy" if busy else "idle"
    client = TestClient(create_app(settings))
    listed = [s for scope in client.get("/api/sessions").json()["scopes"] for g in scope["groups"] for s in g["sessions"]]
    assert [(s["name"], s["status"]) for s in listed] == [(NAME, word)]                       # the sidebar, the header, the spinner
    assert [r["status"] for r in S.overview_rows(S.read_live_sessions(settings), {})] == ["working" if busy else "idle"]   # the Overview
    assert S.find_session(settings, os.getpid()).status == word                              # the open stream's status events
    assert client.get("/api/chat").json()["busy"] is busy                                    # the chat session's entry
    assert client.get("/api/chat/thread").json()["busy"] is busy                             # its thread's working mark
