"""The chat store hook writes only for the registered session: a run that copies a registered session's name or tmux
session is not that session.

Real processes and private tmux sockets: one server stands in for sala's (SALA_TMUX_SOCKET), a second one for a
throwaway run's.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from sala_web import sessions as S

LIB = Path(__file__).resolve().parents[2] / "lib" / "chatstore.py"
NAME = "demo"


def wait_pids(path: Path, n: int) -> list[int]:
    for _ in range(200):
        words = path.read_text().split() if path.exists() else []
        if len(words) >= n:
            return [int(w) for w in words]
        time.sleep(0.05)
    raise AssertionError("the pane's processes did not start")


class Box:
    def __init__(self, root: Path):
        self.root, self.state, self.reg = root, root / "state", root / "reg"
        self.state.mkdir()
        self.reg.mkdir()
        self.fleet, self.other = root / "fleet.sock", root / "other.sock"
        row = {"id": "row-1", "name": NAME, "pane": NAME, "state": "live",
               "transcripts": [{"id": "conversation-before"}]}
        (self.state / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {"row-1": row}}))

    def tmux(self, sock: Path, *args: str) -> str:
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        cmd = ["tmux", "-S", str(sock), "-f", "/dev/null", *args]
        return subprocess.run(cmd, env=env, capture_output=True, text=True, check=True, timeout=30).stdout

    def pane(self, sock: Path, tag: str, script: str, n: int, *how: str) -> list[int]:
        """A pane running `script`, which appends n pids to $P; the pids."""
        out = self.root / f"{tag}.pids"
        self.tmux(sock, *(how or ("new-session", "-d", "-s", NAME)), f"P={out}; {script}")
        return wait_pids(out, n)

    def record(self, pid: int, sid: str, **more) -> None:
        record = {"pid": pid, "sessionId": sid, "name": NAME, "procStart": S.proc_start(pid), "tmux": f"{NAME}:@0.%0"}
        (self.reg / f"{pid}.json").write_text(json.dumps({**record, **more}))

    def wrote(self, sid: str) -> bool:
        before = self.lines()
        env = {**os.environ, "SALA_STATE_DIR": str(self.state), "SALA_REG_DIR": str(self.reg),
               "SALA_TMUX_SOCKET": str(self.fleet), "SALA_CONFIG": "/dev/null"}
        env.pop("SALA_CHAT_STORE", None)
        payload = json.dumps({"session_id": sid, "last_assistant_message": "a reply", "background_tasks": []})
        r = subprocess.run([sys.executable, "-I", "-S", str(LIB), "stop"], input=payload, env=env, text=True,
                           capture_output=True, timeout=60)
        assert r.returncode == 0 and not r.stderr, r.stderr
        return self.lines() > before

    def lines(self) -> int:
        return sum(len(f.read_text().splitlines()) for f in (self.state / "chat-record" / "store").glob("*.jsonl"))


@pytest.fixture
def box():
    if not shutil.which("tmux"):
        pytest.skip("no tmux")
    with tempfile.TemporaryDirectory(prefix="sala-reg-") as d:     # short: a socket path has a length limit
        fd = os.open(d, os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        b = Box(Path(d))
        try:
            yield b
        finally:
            for sock in (b.fleet, b.other):
                subprocess.run(["tmux", "-S", str(sock), "kill-server"], capture_output=True, timeout=30)
            os.close(fd)


def test_the_rows_own_claude_writes_before_its_conversation_is_recorded(box):
    (pid,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    box.record(pid, "conversation-new")
    assert box.wrote("conversation-new")


def test_a_run_on_another_tmux_server_with_the_same_name_and_pane_id_writes_nothing(box):
    (own,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    (run,) = box.pane(box.other, "run", "echo $$ >>$P; exec sleep 600", 1)
    box.record(own, "conversation-before")
    box.record(run, "conversation-run")
    assert not box.wrote("conversation-run")


def test_a_run_the_session_started_under_its_own_claude_writes_nothing(box):
    own, run = box.pane(box.fleet, "own", "echo $$ >>$P; sleep 600 & echo $! >>$P; wait", 2)
    box.record(own, "conversation-before")
    box.record(run, "conversation-run")
    assert not box.wrote("conversation-run")


def test_a_run_in_another_window_of_the_session_writes_nothing(box):
    (own,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    (run,) = box.pane(box.fleet, "run", "echo $$ >>$P; exec sleep 600", 1, "new-window", "-t", f"={NAME}:")
    box.record(own, "conversation-before")
    box.record(run, "conversation-run")
    assert not box.wrote("conversation-run")


def test_a_parked_job_of_the_rows_own_claude_writes(box):
    (own,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    job = subprocess.Popen(["sleep", "600"])      # a job is no child of the pane
    try:
        box.record(own, "conversation-viewer", parkedJobId="job00001")
        box.record(job.pid, "conversation-job", jobId="job00001", kind="bg", tmux="")
        assert box.wrote("conversation-job")
    finally:
        job.kill()
        job.wait()
