"""A second machine for the remote-session tests: its Claude state in a temp folder and a stand-in `ssh` that runs the
real forced command against it, the request in SSH_ORIGINAL_COMMAND as sshd puts it there. Nothing leaves this
machine."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from conftest import NAME, transcript_line
from sala_web import sessions as S
from sala_web import transcript as TR

FORCED = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "remoteread.py"
LIVE_ID = "b" * 8 + "-0000-4000-8000-000000000002"
SLEEP_ID = "c" * 8 + "-0000-4000-8000-000000000003"
UNLISTED_ID = "d" * 8 + "-0000-4000-8000-000000000004"
FAR_CWD = "/srv/work"
FAR_NAME = "demo-far"
LABEL = "far"

FAKE_SSH = """#!@@PY@@
import json, os, subprocess, sys, time
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "argv.jsonl"), "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
try:
    mode = open(os.path.join(here, "mode")).read().strip()
except OSError:
    mode = ""
if mode == "down":
    sys.exit(255)
if mode == "slow":
    time.sleep(30)
env = {"PATH": "/nonexistent", "HOME": here, "SALA_CONFIG": "/nonexistent/config", "SSH_ORIGINAL_COMMAND": sys.argv[-1],
       "SALA_WEB_CLAUDE_DIR": os.path.join(here, "claude"), "SALA_WEB_SALA_STATE": os.path.join(here, "state")}
sys.exit(subprocess.run([sys.executable, "-I", @@FORCED@@], env=env).returncode)
"""


class Far:
    def __init__(self, tmp_path: Path):
        self.dir = tmp_path / "far"
        self.claude = self.dir / "claude"
        self.state = self.dir / "state"
        (self.claude / "sessions").mkdir(parents=True)
        (self.state / "sleeping").mkdir(parents=True)
        self.ssh = self.dir / "ssh"
        self.ssh.write_text(FAKE_SSH.replace("@@PY@@", sys.executable).replace("@@FORCED@@", repr(str(FORCED))))
        self.ssh.chmod(0o700)
        self.projects = self.claude / "projects" / TR.project_slug(FAR_CWD)
        self.projects.mkdir(parents=True)

    def transcript(self, sid: str, lines: list[str]) -> None:
        (self.projects / f"{sid}.jsonl").write_text("".join(lines))

    def live(self, sid: str = LIVE_ID, name: str = FAR_NAME) -> None:
        pid = os.getpid()
        (self.claude / "sessions" / f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": sid, "name": name, "cwd": FAR_CWD, "status": "busy", "tmux": "x:@0.%0",
             "procStart": S.proc_start(pid)}))

    def sleeper(self, sid: str = SLEEP_ID, name: str = NAME) -> None:
        """A sleeping session, by default under the same name as the served app's own live one."""
        (self.state / "sleeping" / sid).write_text(f"2026-11-22T06:10:00Z {name}\n")
        with (self.state / "pane-map.tsv").open("a") as f:
            f.write(f"{name}\t{sid}\t{name}\t{FAR_CWD}\n")

    def mode(self, m: str) -> None:
        (self.dir / "mode").write_text(m)

    def asked(self) -> list[list[str]]:
        p = self.dir / "argv.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def conversation(n: int) -> list[str]:
    who = ("user", "assistant")
    return [transcript_line(who[i % 2], [{"type": "text", "text": f"far line {i}"}], f"far-{i}") for i in range(n)]


def configure(served: dict, far: Far, monkeypatch) -> None:
    """Point the served app at `far`, as the config lines would."""
    for k, v in {"HOST": "far.example.test", "USER": "demo", "KEY": str(far.dir / "key"), "LABEL": LABEL}.items():
        monkeypatch.setenv(f"SALA_REMOTE_{k}", v)
    served["settings"].ssh_cmd = [str(far.ssh)]
