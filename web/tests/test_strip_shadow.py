"""The shadow run of the new strip (stripshadow.py, stage G4a-3b-ii): a tick that computes the rows the new strip would show for the chat session and writes
one JSON line to strip-shadow.log beside the rows the live strip shows. A wrong version costs: a run that is on by default, a file made while the switch is
off, a line every tick whether or not anything changed, a difference reported when the window only did not reach back far enough, a log that grows without
end, one failed tick that stops the loop, or a write to the chat, the outbox or a session. Held here, on made-up transcripts under tmp_path:

- the switch is OFF by default; off, a tick reads nothing and creates no file;
- on, a line for the chat session with the rows of both sides, `compare`, the cap flag and the time; none while nothing changed, one more when something did;
- a capped window is `inconclusive`, never `differs`;
- the file is capped: it moves to strip-shadow.log.1 at LOG_CAP and never grows past it;
- a failure inside the tick (the session list, the read) is one error line, no raise, and the loop goes on and writes the next good line;
- nothing in the state folder, the motion folder, the transcript or the outbox changes but the log;
- wired in the app: the lifespan runs it, and GET /api/chat answers the same with it on.

All names are invented."""

from __future__ import annotations

import asyncio
import json
import os
import time
from types import SimpleNamespace

import pytest

from sala_web import chatturns as CT
from sala_web import config as CFG
from sala_web import stripfacts as SF
from sala_web import stripshadow as SS
from sala_web import transcript as TR
from test_outbox_send import NAME, SID, env, iso, until  # noqa: F401  (env: a fixture)

AGO = 60


def stamp(sec_ago: float) -> str:
    return iso(int((time.time() - sec_ago) * 1000))


def uline(uuid, sec_ago, text):
    return {"type": "user", "uuid": uuid, "timestamp": stamp(sec_ago), "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}


def aline(uuid, sec_ago, content, stop="end_turn"):
    return {"type": "assistant", "uuid": uuid, "timestamp": stamp(sec_ago), "message": {"role": "assistant", "model": "m", "stop_reason": stop, "content": content}}


def launch(uuid, sec_ago, ident):
    return aline(uuid, sec_ago, [{"type": "tool_use", "id": ident, "name": "Bash", "input": {"command": "sleep 99", "run_in_background": True}}], "tool_use")


ASK = [uline("h1", 50, "please run the long job"), launch("a1", 49, "toolu_1")]   # one open row for the new computation


class World:
    """A session of the chat, its transcript and the folders the shadow reads, under one tmp folder."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.state = tmp / "sala"
        self.motion = self.state / "motion"
        self.projects = tmp / "projects"
        self.motion.mkdir(parents=True)
        self.settings = SimpleNamespace(sala_state_dir=self.state, projects_dir=self.projects, motion_dir=self.motion)
        self.session = SimpleNamespace(name=NAME, cwd="/tmp", session_id=SID, pid=os.getpid(), sleeping=None)
        d = self.projects / TR.project_slug("/tmp")
        d.mkdir(parents=True)
        self.transcript = d / f"{SID}.jsonl"
        self.listed = 0
        self.st = SimpleNamespace(shutting_down=SimpleNamespace(is_set=lambda: False), ready_stop=asyncio.Event())

    def write(self, lines):
        self.transcript.write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")

    def stored(self, *texts):
        self.motion.joinpath(f"{NAME}.json").write_text(json.dumps({"lines": [{"text": t, "at": 1700000000 + i} for i, t in enumerate(texts)]}))

    def live(self):
        self.listed += 1
        return [self.session]

    def make(self):
        return SS.strip_shadow_loop(self.st, self.settings, self.live)

    @property
    def log(self):
        return self.state / SS.LOG_NAME

    def lines(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []

    def tree(self):
        out = {}
        for root, _dirs, files in os.walk(self.tmp):
            for f in files:
                p = os.path.join(root, f)
                if p != str(self.log) and not p.endswith(".1"):
                    out[p] = (os.stat(p).st_size, os.stat(p).st_mtime_ns)
        return out


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_WEB_STRIP_SHADOW", raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    return World(tmp_path)


def on(monkeypatch):
    monkeypatch.setenv("SALA_WEB_STRIP_SHADOW", "on")


def test_the_switch_is_off_by_default_and_reads_its_words(monkeypatch, w):
    assert CFG.strip_shadow() is False
    for v, want in (("on", True), ("1", True), ("YES", True), ("true", True), ("off", False), ("0", False), ("", False), ("maybe", False)):
        monkeypatch.setenv("SALA_WEB_STRIP_SHADOW", v)
        assert CFG.strip_shadow() is want, v


def test_with_the_switch_off_a_tick_runs_nothing_and_makes_no_file(w):
    w.write(ASK)
    before = w.tree()
    tick, _ = w.make()
    asyncio.run(tick())
    asyncio.run(tick())
    assert w.listed == 0                                   # not even the session list was read
    assert not w.log.exists() and not (w.state / (SS.LOG_NAME + ".1")).exists()
    assert w.tree() == before


def test_with_the_switch_on_a_line_for_the_session_and_none_while_nothing_changes(w, monkeypatch):
    on(monkeypatch)
    w.write(ASK)
    w.stored("a line the model wrote")
    tick, _ = w.make()
    asyncio.run(tick())
    (line,) = w.lines()
    assert line["session"] == NAME and line["compare"] == "same" and line["differs"] is False
    assert line["new"] == [{"state": "open", "why": "", "text": "please run the long job"}] and line["new_n"] == 1
    assert line["stored"] == [{"text": "a line the model wrote"}] and line["stored_n"] == 1
    assert line["window_capped"] is False and line["oldest_covered"] is None and line["ms"] >= 0 and line["at"] > 0 and "T" in line["time"]
    asyncio.run(tick())
    asyncio.run(tick())
    assert len(w.lines()) == 1                             # nothing changed: nothing written
    w.stored("a line the model wrote", "and one more")     # the live strip changed
    asyncio.run(tick())
    last = w.lines()[-1]
    assert len(w.lines()) == 2 and last["compare"] == "differs" and last["differs"] is True and last["stored_n"] == 2
    note = "<task-notification>\n<task-id>t</task-id>\n<tool-use-id>toolu_1</tool-use-id>\n<status>completed</status>\n<summary>Task finished</summary>\n</task-notification>"
    notice = {"type": "user", "uuid": "n1", "timestamp": stamp(20), "origin": {"kind": "task-notification"}, "message": {"role": "user", "content": note}}
    w.write(ASK + [aline("a2", 30, [{"type": "text", "text": "started"}]), notice, aline("a3", 10, [{"type": "text", "text": "it finished"}])])   # the new side changed
    asyncio.run(tick())
    assert len(w.lines()) == 3 and [r["state"] for r in w.lines()[-1]["new"]] == ["deliver-now"]


def test_a_session_that_is_not_listed_or_has_no_transcript_writes_nothing(w, monkeypatch):
    on(monkeypatch)
    tick, _ = w.make()
    asyncio.run(tick())                                    # listed, no transcript file yet
    assert w.lines() == []
    w.session.name = "someone-else"
    w.write(ASK)
    asyncio.run(tick())
    assert w.lines() == []
    monkeypatch.delenv("SALA_CHAT_SESSION")
    w.session.name = NAME
    asyncio.run(tick())                                    # no chat session configured: nothing
    assert w.lines() == []


def test_a_sleeping_session_shows_its_stuck_row(w, monkeypatch):
    on(monkeypatch)
    w.write(ASK)
    w.session.sleeping = "2026-12-08T00:00:00Z"
    tick, _ = w.make()
    asyncio.run(tick())
    assert [(r["state"], r["why"]) for r in w.lines()[0]["new"]] == [("stuck", "asleep")]


def test_a_window_that_hit_the_cap_is_inconclusive_never_a_difference(w, monkeypatch):
    on(monkeypatch)
    monkeypatch.setattr(CT, "WINDOW_FIRST", 2048)
    monkeypatch.setattr(CT, "WINDOW_CAP", 4096)
    filler = [aline(f"f{i}", 40 - i * 0.01, [{"type": "text", "text": "x" * 200}]) for i in range(60)]
    w.write(ASK + filler)                                  # well over the cap, and the window cannot reach back a day
    w.stored()                                             # the live strip shows nothing, the new side shows a row or none
    tick, _ = w.make()
    asyncio.run(tick())
    (line,) = w.lines()
    assert line["window_capped"] is True and line["oldest_covered"] is not None
    assert line["compare"] == "inconclusive" and line["differs"] is False
    w.stored("one", "two", "three")                        # however far the two sides are apart
    asyncio.run(tick())
    assert w.lines()[-1]["compare"] == "inconclusive" and w.lines()[-1]["differs"] is False


def test_the_file_is_capped(w, monkeypatch):
    monkeypatch.setattr(SS, "LOG_CAP", 2000)
    p = w.log
    for i in range(100):
        SS.append(p, {"n": i, "pad": "x" * 100})
    old = p.with_name(p.name + ".1")
    assert p.stat().st_size <= 2000 and old.stat().st_size <= 2000
    assert oct(p.stat().st_mode & 0o777) == "0o600"
    kept = [json.loads(x)["n"] for x in old.read_text().splitlines() + p.read_text().splitlines()]
    assert kept[-1] == 99 and kept == sorted(kept) and len(kept) < 100      # the newest are kept, the oldest went; the two files together are bounded
    assert len(list(w.state.glob("strip-shadow*"))) == 2


def test_a_failing_tick_is_one_error_line_and_the_loop_goes_on(w, monkeypatch):
    on(monkeypatch)
    w.write(ASK)
    calls = {"n": 0}
    real = SF.read_facts

    def flaky(*a, **kw):
        calls["n"] += 1
        if calls["n"] <= 3:
            raise ValueError("the same trouble")
        return real(*a, **kw)

    monkeypatch.setattr(SF, "read_facts", flaky)
    monkeypatch.setattr(SS, "TICK_S", 0.05)
    _, loop = w.make()

    async def run():
        t = asyncio.create_task(loop())
        for _ in range(200):
            await asyncio.sleep(0.05)
            if any("new" in x for x in w.lines()):
                break
        w.st.shutting_down.is_set = lambda: True
        w.st.ready_stop.set()
        await asyncio.wait_for(t, 5)

    asyncio.run(run())
    got = w.lines()
    errors = [x for x in got if "error" in x]
    assert calls["n"] >= 4
    assert len(errors) == 1 and errors[0]["error"] == "ValueError" and errors[0]["msg"] == "the same trouble"   # three equal failures, one line
    assert any("new" in x for x in got) and got.index(errors[0]) < next(i for i, x in enumerate(got) if "new" in x)   # the loop kept going and wrote the good line


def test_the_session_list_failing_is_caught_too(w, monkeypatch):
    on(monkeypatch)
    w.write(ASK)

    def broken():
        raise OSError("the registry is gone")

    tick, _ = SS.strip_shadow_loop(w.st, w.settings, broken)
    asyncio.run(tick())                                    # does not raise
    (line,) = w.lines()
    assert line["error"] == "OSError" and "registry" in line["msg"]


def test_a_log_that_cannot_be_written_is_no_error_of_the_tick(w, monkeypatch):
    on(monkeypatch)
    w.write(ASK)
    w.log.mkdir()                                          # a folder where the file should be
    tick, _ = w.make()
    asyncio.run(tick())                                    # neither the line nor the error line can be written: nothing raises


def test_it_writes_nothing_but_its_log(w, monkeypatch):
    on(monkeypatch)
    w.write(ASK)
    w.stored("kept line")
    before = w.tree()
    tick, _ = w.make()
    asyncio.run(tick())
    assert w.lines() and w.tree() == before                # transcript, motion file and every other file: untouched; no outbox or chat file made
    assert sorted(p.name for p in w.state.iterdir()) == ["motion", SS.LOG_NAME]


@pytest.fixture
def quick(tmp_path, monkeypatch):
    """Ahead of `env` (it is the first argument): the app is built with its own sala state folder and a fast tick."""
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "sala"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_WEB_STRIP_SHADOW", raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setattr(SS, "TICK_S", 0.1)


def test_in_the_app_the_loop_runs_when_on_and_changes_nothing_he_sees(quick, env, monkeypatch):
    state = env.settings.sala_state_dir
    log = state / SS.LOG_NAME
    tr = env.claude / "projects" / TR.project_slug("/tmp") / f"{SID}.jsonl"
    tr.parent.mkdir(parents=True, exist_ok=True)
    tr.write_text("".join(json.dumps(d) + "\n" for d in ASK), encoding="utf-8")
    off = env.client.get("/api/chat").json()
    time.sleep(0.5)
    assert not log.exists()                                # off: nothing, whatever the loop is doing
    monkeypatch.setenv("SALA_WEB_STRIP_SHADOW", "on")
    got = until(lambda: log.exists() and [json.loads(x) for x in log.read_text().splitlines()], 8)
    assert got and got[0]["session"] == NAME and got[0]["new"][0]["state"] == "open"
    assert env.client.get("/api/chat").json() == off       # the strip the page gets is the same
    assert env.pane.submitted == [] and env.msgs() == []   # nothing typed into the pane, nothing in the outbox
