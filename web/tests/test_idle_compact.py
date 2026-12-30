"""Compacting a named session while it is idle (idlecompact.py), driven through the app's own wiring with a fake clock,
made-up transcripts and a pane made of three functions: no tmux server, no claude. Names and texts are invented; every
temporary folder is removed as the test ends."""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import chatstore as CS
from sala_web import idlecompact as IC
from sala_web import promises as PM
from sala_web import sendcore as SND
from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web.app import create_app
from sala_web.config import Settings

NAME = "demo-chat"
SID = "00000000-0000-4000-8000-000000000001"
NOW = 1_800_000_000_000
MIN = 60_000


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


class Pane:
    """A pane drawing Claude Code's input box. Enter on a box with text submits it."""

    def __init__(self):
        self.box = ""
        self.submitted: list[str] = []
        self.takes_enter = True
        self.back = 0

    async def capture(self, settings, pane):
        return "\n".join(["old output", "─" * 40, f"❯ {self.box}", "─" * 40])

    async def edit_key(self, settings, pane, key):
        """Ctrl+U, Left, Backspace and End on one line; `back` is how far the cursor is from its end."""
        assert key in T.EDIT_KEYS
        at = len(self.box) - self.back
        if key == "C-u":
            self.box = self.box[at:]
        elif key == "BSpace":
            self.box = self.box[:max(at - 1, 0)] + self.box[at:]
        elif key == "Left":
            self.back += 1
        elif key == "End":
            self.back = 0

    async def paste(self, settings, pane, text):
        self.box += text

    async def send_enter(self, settings, pane):
        if self.box and self.takes_enter:
            self.submitted.append(self.box)
            self.box = ""


def rec(kind: str, ago_ms: int, tokens: int = 0, **more) -> dict:
    at = datetime.fromtimestamp((NOW - ago_ms) / 1000, UTC).isoformat().replace("+00:00", "Z")
    d = {"type": kind, "timestamp": at, "uuid": f"u-{ago_ms}-{tokens}", "isSidechain": False, **more}
    if kind == "assistant":
        d.setdefault("message", {"stop_reason": "end_turn", "usage": {
            "input_tokens": 2, "cache_read_input_tokens": tokens - 1002,
            "cache_creation_input_tokens": 500, "output_tokens": 500}})
    return d


def boundary(ago_ms: int, **meta) -> dict:
    return rec("system", ago_ms, subtype="compact_boundary", compactMetadata=meta)


class World:
    def __init__(self, tmp_path, monkeypatch):
        self.settings = Settings(claude_dir=tmp_path / "claude", state_dir=tmp_path / "web",
                                 sala_state_dir=tmp_path / "sala")
        self.settings.sala_state_dir.mkdir()
        self.transcript = self.settings.projects_dir / "-srv-demo" / f"{SID}.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.status = "idle"
        self.raw_status = None      # the registry's word, when it differs from the shown status
        self.pane = Pane()
        for name in ("capture", "paste", "send_enter"):
            monkeypatch.setattr(T, name, getattr(self.pane, name))
        monkeypatch.setattr(T, "send_edit_key", self.pane.edit_key)

        async def pane_pid(settings, pane):
            return os.getpid()

        monkeypatch.setattr(T, "pane_pid", pane_pid)
        monkeypatch.setattr(S, "read_live_sessions", lambda settings: [S.Session(
            pid=os.getpid(), session_id=SID, name=NAME, cwd="/srv/demo", status=self.status, tmux="demo:@1.%1",
            agent_id="agent-demo", raw_status=self.raw_status or self.status)])
        monkeypatch.setattr(S, "read_sleeping_sessions", lambda settings, live: [])
        monkeypatch.setattr(IC, "PASTE_DRAW_WAIT", 0)
        monkeypatch.setattr(SND, "PASTE_DRAW_WAIT", 0)
        monkeypatch.setenv("SALA_IDLE_COMPACT", NAME)

        async def keep(st, settings, rows, readiness):      # what the app hands the loop; the tests call the ticks
            self.wired = (st, settings, rows, readiness)

        monkeypatch.setattr(IC, "watch_loop", keep)
        self.app = create_app(self.settings)

    def write(self, *records):
        with open(self.transcript, "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in records)

    def idle_at(self, tokens: int, ago_ms: int = 10 * MIN):
        self.write(rec("user", ago_ms + MIN), rec("assistant", ago_ms, tokens))

    def tick(self, now_ms: int = NOW):
        asyncio.run(IC.tick(*self.wired, now_ms))

    @property
    def log(self) -> list[dict]:
        p = self.settings.sala_state_dir / "idle-compact.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    with TestClient(w.app):
        yield w


def test_a_full_idle_session_is_compacted_and_the_trigger_is_logged(world):
    world.idle_at(300_000)
    world.tick()
    assert world.pane.submitted == ["/compact"]      # as typed: not the chat send path's escaped form
    (row,) = world.log
    assert (row["event"], row["session"], row["occupancy"], row["idle_s"]) == ("trigger", NAME, 300_000, 600)


def test_nothing_is_typed_unless_the_setting_names_the_session(world, monkeypatch):
    world.idle_at(300_000)
    monkeypatch.setenv("SALA_IDLE_COMPACT", "")
    world.tick()
    monkeypatch.setenv("SALA_IDLE_COMPACT", "another-session")
    world.tick()
    assert world.pane.submitted == [] and world.log == []


@pytest.mark.parametrize("tokens,ago_ms,compacted", [
    (249_999, 10 * MIN, False), (250_000, 10 * MIN, True), (300_000, 4 * MIN, False), (300_000, 5 * MIN, True),
    (300_000, 54 * MIN, False), (300_000, 70 * MIN, True)])
def test_the_threshold_and_the_idle_time(world, tokens, ago_ms, compacted):
    world.idle_at(tokens, ago_ms)
    world.tick()
    assert world.pane.submitted == (["/compact"] if compacted else [])


def test_both_numbers_are_settings(world, monkeypatch):
    monkeypatch.setenv("SALA_IDLE_COMPACT_TOKENS", "100000")
    monkeypatch.setenv("SALA_IDLE_COMPACT_MINUTES", "1")
    world.idle_at(120_000, 2 * MIN)
    world.tick()
    assert world.pane.submitted == ["/compact"]


def test_a_running_turn_is_left_alone(world):
    world.idle_at(300_000)
    world.status = "busy"
    world.tick()
    world.status = "idle"
    world.write(rec("assistant", 9 * MIN, message={"stop_reason": "tool_use", "usage": {"input_tokens": 300_000}}))
    world.tick()
    assert world.pane.submitted == []


def test_something_being_typed_is_left_alone(world):
    world.idle_at(300_000)
    world.pane.box = "half a sente"
    world.tick()
    assert world.pane.submitted == [] and world.pane.box == "half a sente" and world.log == []
    world.pane.box = ""
    world.tick()
    assert world.pane.submitted == ["/compact"]


def test_an_unread_message_from_a_page_is_waited_for(world):
    world.idle_at(300_000)
    st = world.wired[0]
    entry, _ = st.outbox.add("agent-demo", "a message", [], None)
    world.tick()
    assert world.pane.submitted == []
    st.outbox.update("agent-demo", entry["id"], state="delivered")
    world.tick()
    assert world.pane.submitted == ["/compact"]


def test_an_open_promise_is_waited_for(world):
    world.idle_at(300_000)
    root = world.settings.sala_state_dir
    CS.append(root, NAME, frm=NAME, to="user", body="Looking.", label="pre-answer",
              within=lambda line, stem: PM.open_for(root, NAME, line, stem))
    assert PM.open_of(root, NAME)
    world.tick()
    assert world.pane.submitted == []


def test_one_compaction_per_record_and_its_outcome_is_logged(world):
    world.idle_at(300_000)
    world.tick()
    world.tick(NOW + MIN)
    assert world.pane.submitted == ["/compact"]
    world.write(boundary(-3 * MIN, trigger="manual", preTokens=300_100, postTokens=9_000, durationMs=170_000))
    world.tick(NOW + 4 * MIN)
    row = world.log[-1]
    assert (row["event"], row["before"], row["after"], row["took_ms"]) == ("compacted", 300_100, 9_000, 170_000)


def test_a_compaction_that_never_happens_is_logged_and_not_typed_again(world):
    world.idle_at(300_000)
    world.tick()
    world.tick(NOW + 16 * MIN)
    world.tick(NOW + 17 * MIN)
    assert world.pane.submitted == ["/compact"]
    assert [r["event"] for r in world.log] == ["trigger", "no_compaction"]


def test_a_context_that_stays_large_is_compacted_again_only_after_it_grew(world):
    world.write(rec("assistant", 30 * MIN, 320_000), boundary(29 * MIN), rec("user", 28 * MIN, isCompactSummary=True))
    world.tick()                                                   # nothing answered since: the size is not known
    world.write(rec("assistant", 20 * MIN, 260_000))
    world.tick()                                                   # large, but it has not grown
    world.write(rec("assistant", 10 * MIN, 299_999))
    world.tick()
    assert world.pane.submitted == []
    world.write(rec("assistant", 6 * MIN, 300_000))
    world.tick()
    assert world.pane.submitted == ["/compact"]


def test_a_subagents_records_say_nothing_about_the_session(world):
    world.idle_at(120_000)
    world.write(rec("assistant", 8 * MIN, 400_000, isSidechain=True))
    world.tick()
    assert world.pane.submitted == []


def test_a_command_the_pane_does_not_take_is_removed_from_the_box(world, monkeypatch):
    world.pane.takes_enter = False
    world.idle_at(300_000)
    world.tick()
    assert world.pane.box == "" and [r["event"] for r in world.log] == ["trigger", "not_typed", "cleared"]


def test_nothing_is_typed_while_tui_send_holds_the_pane(world):
    world.idle_at(300_000)
    folder = world.settings.sala_state_dir / "composer-locks"
    folder.mkdir()
    with open(folder / "%1", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        world.tick()
        assert world.pane.submitted == [] and world.pane.box == "" and world.log == []
    world.tick()
    assert world.pane.submitted == ["/compact"]


def test_tui_send_waits_for_the_compaction_to_finish_typing(tmp_path):
    """The shell's side of the same lock: its typing is replaced by a marker file, tmux by the pane id."""
    lib = Path(__file__).resolve().parents[2] / "lib" / "common.sh"
    typed = tmp_path / "typed"
    script = f'. "{lib}"; tmux() {{ echo %1; }}; _tui_send() {{ : > "{typed}"; }}; echo ready; tui_send %1 hello'
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
    with subprocess.Popen(["bash", "-c", "read -r go; " + script], env=env, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as shell:
        with IC._composer(tmp_path / "state" / "salamander", "%1") as mine:
            assert mine
            shell.stdin.write("go\n")
            shell.stdin.flush()
            assert shell.stdout.readline() == "ready\n"
            with pytest.raises(subprocess.TimeoutExpired):
                shell.wait(1)
            assert not typed.exists()
        assert shell.wait(10) == 0
    assert typed.exists()


@pytest.mark.parametrize(
    "before,after,kept", [("hel", "", "hel"), ("", "lo there", "lo there"), ("hel", "lo", "hello")]
)
def test_text_typed_beside_the_command_is_kept_and_the_command_is_taken_out(world, monkeypatch, before, after, kept):
    paste = world.pane.paste

    async def with_company(settings, pane, text):
        world.pane.box = before
        await paste(settings, pane, text)
        world.pane.box += after

    monkeypatch.setattr(T, "paste", with_company)
    world.idle_at(300_000)
    world.tick()
    assert world.pane.submitted == [] and world.pane.box == kept
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "cleared"]


def test_text_typed_after_the_last_enter_stays_without_the_command(world, monkeypatch):
    world.pane.takes_enter = False
    presses = []

    async def enter(settings, pane):
        presses.append(pane)
        if len(presses) == 2:
            world.pane.box += " and more"

    monkeypatch.setattr(T, "send_enter", enter)
    world.idle_at(300_000)
    world.tick()
    assert world.pane.box == " and more"
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "cleared"]


def drawn_after_the_attempt(world, monkeypatch):
    """One attempt whose paste the pane has not drawn when the loop gives up."""
    async def paste(settings, pane, text):
        pass

    monkeypatch.setattr(T, "paste", paste)
    world.idle_at(300_000)
    world.tick()
    assert [r["event"] for r in world.log] == ["trigger", "not_typed"]


@pytest.mark.parametrize("box,kept", [("/compact", ""), ("hel/compact", "hel"), ("/compactlo", "lo")])
def test_a_command_drawn_after_the_attempt_is_taken_out_at_a_later_look(world, monkeypatch, box, kept):
    drawn_after_the_attempt(world, monkeypatch)
    world.pane.box = box
    world.tick(NOW + MIN)
    assert world.pane.submitted == [] and world.pane.box == kept
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "cleared"]


@pytest.mark.parametrize("box,at_ms", [("/compact keep the plan", MIN), ("/compact", 16 * MIN)])
def test_a_command_someone_typed_is_left_after_an_attempt(world, monkeypatch, box, at_ms):
    drawn_after_the_attempt(world, monkeypatch)
    world.pane.box = box
    world.tick(NOW + at_ms)
    assert world.pane.box == box and world.pane.submitted == []


def test_a_cursor_that_is_not_at_the_end_costs_one_character_at_most(world, monkeypatch):
    drawn_after_the_attempt(world, monkeypatch)
    world.pane.box, world.pane.back = "hel/compact", 3
    world.tick(NOW + MIN)
    world.tick(NOW + 2 * MIN)
    assert len(world.pane.box) == len("hel/compact") - 1
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "not_cleared"]


def drawn_like_tmux(world, monkeypatch, cursor: bool):
    """capture-pane -e trims a row's trailing spaces, unless the reverse-video cursor cell follows them."""
    async def capture(settings, pane):
        row = f"❯ {world.pane.box}\x1b[7m \x1b[0m" if cursor else f"❯ {world.pane.box}".rstrip(" ")
        return "\n".join(["old output", "─" * 40, row, "─" * 40])

    monkeypatch.setattr(T, "capture", capture)


@pytest.mark.parametrize("cursor", [None, True])      # None: the fake pane's own drawing
@pytest.mark.parametrize("before,after,kept", [
    ("", " please fix the bug ", " please fix the bug "), ("hel", "lo there   ", "hello there   ")])
def test_words_ending_in_a_space_are_all_kept(world, monkeypatch, cursor, before, after, kept):
    paste = world.pane.paste

    async def with_company(settings, pane, text):
        world.pane.box = before
        await paste(settings, pane, text)
        world.pane.box += after

    monkeypatch.setattr(T, "paste", with_company)
    if cursor:
        drawn_like_tmux(world, monkeypatch, cursor)
    world.idle_at(300_000)
    world.tick()
    world.tick(NOW + MIN)
    assert world.pane.box == kept
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "cleared"]


@pytest.mark.parametrize("box", ["hel/compactlo there ", "/compactplease fix the bug "])
def test_after_one_failed_check_the_box_is_left(world, monkeypatch, box):
    drawn_after_the_attempt(world, monkeypatch)
    drawn_like_tmux(world, monkeypatch, cursor=False)      # the space cannot be seen: the Left count is one short
    world.pane.box = box
    for look in range(1, 5):
        world.tick(NOW + look * MIN)
    assert len(world.pane.box) == len(box) - 1
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "not_cleared"]


def test_a_command_someone_is_adding_to_is_left_after_an_attempt(world, monkeypatch):
    drawn_after_the_attempt(world, monkeypatch)
    drawn_like_tmux(world, monkeypatch, cursor=True)
    world.pane.box = "/compact "
    world.tick(NOW + MIN)
    assert world.pane.box == "/compact "


def test_the_app_runs_the_loop(tmp_path, monkeypatch):
    real = IC.watch_loop
    w = World(tmp_path, monkeypatch)
    monkeypatch.setattr(IC, "watch_loop", real)
    monkeypatch.setattr(IC, "TICK_S", 0.02)
    monkeypatch.setattr(IC.time, "time", lambda: NOW / 1000)
    w.idle_at(300_000)
    with TestClient(create_app(w.settings)):
        deadline = time.monotonic() + 10
        while not w.pane.submitted and time.monotonic() < deadline:
            time.sleep(0.02)
    assert w.pane.submitted == ["/compact"]


def test_a_turn_the_page_shows_as_idle_is_left_alone(world):
    """A typed /compact writes no turn mark, so past the grace the page reads it idle while the registry says busy."""
    world.idle_at(300_000)
    world.raw_status = "busy"
    world.tick()
    assert world.pane.submitted == [] and world.log == []


def test_the_registry_status_is_kept_beside_the_shown_one(tmp_path, monkeypatch):
    settings = Settings(claude_dir=tmp_path / "claude", state_dir=tmp_path / "web", sala_state_dir=tmp_path / "sala")
    settings.sessions_dir.mkdir(parents=True)
    (settings.sessions_dir / "1.json").write_text(json.dumps({"pid": os.getpid(), "status": "busy", "sessionId": SID}))
    monkeypatch.setattr(S, "live_tmux_names", dict)
    monkeypatch.setattr(S.TS, "shown_status", lambda *a: "idle")
    (row,) = S.read_live_sessions(settings)
    assert (row.status, row.raw_status) == ("idle", "busy")


def tick_behind_the_send_lock(world, meanwhile):
    """One tick that finds the pane's send lock taken; `meanwhile` happens before the lock is let go."""
    async def run():
        lock = world.wired[0].send_locks.setdefault("%1", asyncio.Lock())
        await lock.acquire()
        task = asyncio.create_task(IC.tick(*world.wired, NOW))
        for _ in range(1000):
            if lock._waiters:
                break
            await asyncio.sleep(0.01)
        assert lock._waiters
        meanwhile()
        lock.release()
        await task

    asyncio.run(run())


def a_turn_starts(world):
    world.status = "busy"


def a_record_is_written(world):
    world.write(rec("user", MIN))


def the_send_route_types(world):
    world.wired[0].typed_direct["%1"] = [{"text": "a message", "uploads": [], "sentAt": NOW - MIN, "sessionId": SID}]


@pytest.mark.parametrize("meanwhile", [a_turn_starts, a_record_is_written, the_send_route_types])
def test_what_happens_while_the_lock_is_waited_for_counts(world, meanwhile):
    world.idle_at(300_000)
    tick_behind_the_send_lock(world, lambda: meanwhile(world))
    assert world.pane.submitted == [] and world.pane.box == "" and world.log == []


def test_a_message_the_send_route_typed_that_the_transcript_has_passed_is_not_waited_for(world):
    world.idle_at(300_000)
    sent = {"text": "a message", "uploads": [], "sentAt": NOW - 20 * MIN, "sessionId": SID}
    world.wired[0].typed_direct["%1"] = [sent]
    world.tick()
    assert world.pane.submitted == ["/compact"]


def test_a_command_the_pane_draws_late_is_still_submitted(world, monkeypatch):
    late: list[str] = []

    async def paste(settings, pane, text):
        late.extend(["", "", text])      # drawn at the third look

    async def capture(settings, pane):
        if late:
            world.pane.box += late.pop(0)
        return await Pane.capture(world.pane, settings, pane)

    monkeypatch.setattr(T, "paste", paste)
    monkeypatch.setattr(T, "capture", capture)
    world.idle_at(300_000)
    world.tick()
    assert world.pane.submitted == ["/compact"]
    assert [r["event"] for r in world.log] == ["trigger"]


@pytest.mark.parametrize("draft,kept", [("/compact", True), ("/compact keep the plan", True), ("/exit", False)])
def test_tui_send_leaves_an_unsent_compact_in_the_box(tmp_path, draft, kept):
    lib = Path(__file__).resolve().parents[2] / "lib" / "common.sh"
    keys = tmp_path / "keys"
    script = (f'. "{lib}"; tmux() {{ echo "$*" >> "{keys}"; }}; unmode() {{ :; }}; sleep() {{ :; }}; '
              f'pane_draft() {{ echo "{draft}"; }}; box_is_shell() {{ return 1; }}; leave_shell_mode() {{ :; }}; '
              'pane_draft_screen() { :; }; _tui_send %1 hello')
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
    done = subprocess.run(["bash", "-c", script], env=env, capture_output=True, timeout=60)
    assert done.returncode == (1 if kept else 0)
    sent = keys.read_text() if keys.exists() else ""
    assert sent.startswith("send-keys -t %1 C-u") is (not kept)


def test_a_session_named_by_name_and_by_id_is_compacted_once(world, monkeypatch):
    monkeypatch.setenv("SALA_IDLE_COMPACT", f"{NAME} agent-demo")
    world.idle_at(300_000)
    world.tick()
    assert world.pane.submitted == ["/compact"]
    assert [r["event"] for r in world.log] == ["trigger"]


@pytest.mark.parametrize("cursor", [True, False])
def test_words_starting_with_t_right_after_the_command_are_not_touched(world, monkeypatch, cursor):
    """With one space uncounted, deleting the word's "t" reads the same as deleting the command's."""
    drawn_after_the_attempt(world, monkeypatch)
    drawn_like_tmux(world, monkeypatch, cursor)
    world.pane.box = "/compactthe fix "
    world.tick(NOW + MIN)
    world.tick(NOW + 2 * MIN)
    assert world.pane.box == "/compactthe fix " and world.pane.back == 0
    assert [r["event"] for r in world.log] == ["trigger", "not_typed", "not_cleared"]
