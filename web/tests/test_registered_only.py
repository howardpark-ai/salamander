"""Only a session in sala's registry is a session of the owner's: a run that copies a registered session's name or tmux
session gets nothing of it on any path, and the registered session keeps all of it.

The paths (`everything`): the chat store's hook, `sala chat send`, the session list (id, name, project, chat), the
said-vouch, the promise watch and the chat's live capture; with their own tests, the reconcile job, the sleeping
sessions, the read marker and the outbox. The push rides on the list's identity (test_push.py).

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
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from sala_web import chatcapture as CCAP
from sala_web import chatreconcile as CR
from sala_web import chatstore as CS
from sala_web import promisewatch as PWA
from sala_web import sessions as S
from sala_web import vouchloop as VL
from sala_web.app import create_app
from sala_web.config import Settings
from test_chat_thread import write
from test_chatturns import assistant, human

LIB = Path(__file__).resolve().parents[2] / "lib"
NAME = "demo"
PROJECT = "projects/example"
CWD = "/srv/demo/work"
STAY = "echo $$ >>$P; exec sleep 600"
# conversations: the registered session's earlier one and its present one, an unregistered run's, others
BEFORE, NOW, RUN, OTHER, VIEWER, JOB = (f"00000000-0000-4000-8000-{n:012d}" for n in range(1, 7))


def wait_pids(path: Path, n: int) -> list[int]:
    for _ in range(200):
        words = path.read_text().split() if path.exists() else []
        if len(words) >= n:
            return [int(w) for w in words]
        time.sleep(0.05)
    raise AssertionError("the pane's processes did not start")


def row(rid: str = "row-1", name: str = NAME, had: tuple[str, ...] = (BEFORE,), **more) -> dict:
    return {"id": rid, "name": name, "pane": name, "state": "live", "transcripts": [{"id": c} for c in had], **more}


OWN = {"id": "row-1", "name": NAME, "project": PROJECT, "chat": True, "captured": True, "vouched": True,
       "promises": True, "hook": True, "sent": True}


def nobody(pid: int) -> dict:
    return {**{k: False for k in OWN}, "id": None, "name": f"pid-{pid}", "project": None}


class Box:
    def __init__(self, root: Path):
        self.root, self.state, self.reg = root, root / "state", root / "reg"
        self.state.mkdir()
        self.reg.mkdir()
        self.fleet, self.other = root / "fleet.sock", root / "other.sock"
        self.rows(row())
        roles = {"sessions": {NAME: {"role": "front", "project": PROJECT}}}
        self.settings = Settings(socket=root / "web.sock", state_dir=root / "web", claude_dir=root,
                                 sala_state_dir=self.state, sala_models=root / "models.tsv", tmux_socket_name="",
                                 roles_cmd=["echo", json.dumps(roles)], sala_cmd=["false"])
        self.roles = roles["sessions"]
        self.reg.rename(self.settings.sessions_dir)
        self.reg = self.settings.sessions_dir

    def rows(self, *rows: dict) -> None:
        doc = {"schema": 1, "sessions": {r["id"]: r for r in rows}}
        (self.state / "sessions.json").write_text(json.dumps(doc))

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
        record = {"pid": pid, "sessionId": sid, "name": NAME, "procStart": S.proc_start(pid), "tmux": f"{NAME}:@0.%0",
                  "cwd": CWD, "status": "idle"}
        (self.reg / f"{pid}.json").write_text(json.dumps({**record, **more}))

    def wrote(self, sid: str) -> bool:
        before = self.lines()
        payload = json.dumps({"session_id": sid, "last_assistant_message": "a reply", "background_tasks": []})
        r = self.run("chatstore.py", "stop", input=payload)
        assert r.returncode == 0 and not r.stderr, r.stderr
        return self.lines() > before

    def run(self, script: str, *args: str, input: str, **more: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "SALA_STATE_DIR": str(self.state), "SALA_REG_DIR": str(self.reg), **more}
        return subprocess.run([sys.executable, "-I", "-S", str(LIB / script), *args], input=input, env=env, text=True,
                              capture_output=True, timeout=60)

    def sent(self, sid: str) -> bool:
        """Whether `sala chat send` takes an urgent message from the conversation."""
        before = self.lines()
        r = self.run("chatsend.py", "--kind", "urgent", "--reason", "a full disk", input="Words.",
                     CLAUDE_CODE_SESSION_ID=sid)
        assert (r.returncode == 0) == (self.lines() > before), r.stderr
        return r.returncode == 0

    def transcript(self, sid: str, *replies: str) -> None:
        path = self.settings.projects_dir / CWD.replace("/", "-") / f"{sid}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        said = [human("hello"), *(assistant(r) for r in replies)]
        at = datetime.now(UTC) - timedelta(minutes=1)      # of today: the chat store rolls old lines out of its file
        write(path, [{**d, "timestamp": f"{at + timedelta(seconds=i):%FT%T.000Z}"} for i, d in enumerate(said)])

    def listed(self) -> list[dict]:
        body = TestClient(create_app(self.settings)).get("/api/sessions").json()
        return [s for g in body["groups"] for s in g["sessions"]]

    def everything(self, pid: int, sid: str) -> dict:
        """What the session at `pid` gets on every path."""
        self.transcript(sid, "a reply")
        s = next(s for s in self.listed() if s["pid"] == pid)
        found = CCAP.chat_transcript(self.settings)
        vouched = VL._vouch_targets(SimpleNamespace(vouch_paths={}), self.settings, self.roles)
        chat = PWA._chat(self.settings, lambda: S.read_live_sessions(self.settings))
        promises = chat is not None and chat[1] is not None and chat[1].pid == pid
        return {"id": s.get("agentId"), "name": s["name"], "project": s["project"], "chat": s.get("chat", False),
                "captured": found is not None and found.stem == sid, "vouched": sid in [p.stem for _, p in vouched],
                "promises": promises, "hook": self.wrote(sid), "sent": self.sent(sid)}

    def lines(self) -> int:
        return sum(len(f.read_text().splitlines()) for f in (self.state / "chat-record" / "store").glob("*.jsonl"))


@pytest.fixture
def box(monkeypatch):
    if not shutil.which("tmux"):
        pytest.skip("no tmux")
    with tempfile.TemporaryDirectory(prefix="sala-reg-") as d:     # short: a socket path has a length limit
        fd = os.open(d, os.O_RDONLY)
        fcntl.flock(fd, fcntl.LOCK_EX)
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
        monkeypatch.setenv("SALA_CONFIG", "/dev/null")
        monkeypatch.setenv("SALA_TMUX_SOCKET", str(Path(d) / "fleet.sock"))
        monkeypatch.setenv("TMUX_TMPDIR", d)      # no server of the machine's is asked
        for k in ("TMUX", "SALA_CHAT_STORE", "SALA_CHAT_SEND_CHECK"):
            monkeypatch.delenv(k, raising=False)
        b = Box(Path(d))
        try:
            yield b
        finally:
            for sock in (b.fleet, b.other):
                subprocess.run(["tmux", "-S", str(sock), "kill-server"], capture_output=True, timeout=30)
            os.close(fd)


def test_the_rows_own_claude_writes_before_its_conversation_is_recorded(box):
    (pid,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    box.record(pid, NOW)
    assert box.wrote(NOW)


def test_a_run_on_another_tmux_server_with_the_same_name_and_pane_id_writes_nothing(box):
    (own,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    (run,) = box.pane(box.other, "run", "echo $$ >>$P; exec sleep 600", 1)
    box.record(own, BEFORE)
    box.record(run, RUN)
    assert not box.wrote(RUN)


def test_a_run_the_session_started_under_its_own_claude_writes_nothing(box):
    own, run = box.pane(box.fleet, "own", "echo $$ >>$P; sleep 600 & echo $! >>$P; wait", 2)
    box.record(own, BEFORE)
    box.record(run, RUN)
    assert not box.wrote(RUN)


def test_a_run_in_another_window_of_the_session_writes_nothing(box):
    (own,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    (run,) = box.pane(box.fleet, "run", "echo $$ >>$P; exec sleep 600", 1, "new-window", "-t", f"={NAME}:")
    box.record(own, BEFORE)
    box.record(run, RUN)
    assert not box.wrote(RUN)


def test_a_parked_job_of_the_rows_own_claude_writes(box):
    (own,) = box.pane(box.fleet, "own", "echo $$ >>$P; exec sleep 600", 1)
    job = subprocess.Popen(["sleep", "600"])      # a job is no child of the pane
    try:
        box.record(own, VIEWER, parkedJobId="job00001")
        box.record(job.pid, JOB, jobId="job00001", kind="bg", tmux="")
        assert box.wrote(JOB)
    finally:
        job.kill()
        job.wait()


# ── every path, both sides ──

WAYS = {      # how a registered session's claude can be found: its registry row, what its CLI record says
    "new": (row(had=()), {}),
    "cleared, not recorded yet": (row(), {}),
    "cleared": (row(had=(BEFORE, NOW)), {}),
    "resumed": (row(had=(NOW, OTHER)), {}),
    "adopted": (row(pane="work", had=(NOW,)), {"name": "a title", "tmux": "work:@0.%0"}),
    "renamed": (row(had=(NOW,), aliases=["demo-old"]), {"name": "demo-old"}),
    "renamed, cleared": (row(aliases=["demo-old"]), {"name": "demo-old"}),
}


@pytest.mark.parametrize("way", WAYS)
def test_a_registered_session_keeps_every_path_and_a_copy_of_its_name_gets_none(box, way):
    registered, says = WAYS[way]
    box.rows(registered)
    (own,) = box.pane(box.fleet, "own", STAY, 1, "new-session", "-d", "-s", registered["pane"])
    (run,) = box.pane(box.other, "run", STAY, 1)
    box.record(run, RUN)
    box.record(own, NOW, **says)
    assert box.everything(run, RUN) == nobody(run)
    assert box.everything(own, NOW) == OWN


def test_a_parked_session_keeps_every_path_and_a_copy_of_its_name_gets_none(box):
    (own,) = box.pane(box.fleet, "own", STAY, 1)
    (run,) = box.pane(box.other, "run", STAY, 1)
    job = subprocess.Popen(["sleep", "600"])
    try:
        box.record(run, RUN)
        box.record(own, VIEWER, parkedJobId="job00001")
        box.record(job.pid, JOB, jobId="job00001", kind="bg", tmux="")
        assert box.everything(run, RUN) == nobody(run)
        assert box.everything(own, JOB) == OWN
    finally:
        job.kill()
        job.wait()


@pytest.mark.parametrize("kind", [{"side": {"kind": "discuss"}, "no_role": "1"}, {"role": "back"}],
                         ids=["side", "background"])
def test_a_side_or_background_session_is_itself_and_never_the_chat(box, kind):
    box.rows(row(), row("row-2", "demo-other", (), project=PROJECT, **kind))
    (own,) = box.pane(box.fleet, "own", STAY, 1, "new-session", "-d", "-s", "demo-other")
    (run,) = box.pane(box.other, "run", STAY, 1)
    box.record(own, OTHER, name="demo-other", tmux="demo-other:@0.%0")
    box.record(run, RUN, name="demo-other", tmux="demo-other:@0.%0")
    assert box.everything(run, RUN) == nobody(run)
    assert box.everything(own, OTHER) == {**{k: False for k in OWN}, "id": "row-2", "name": "demo-other",
                                                         "project": PROJECT, "hook": True}


@pytest.mark.parametrize("where", ["another server", "another window", "no tmux"])
def test_a_copy_of_the_name_gets_nothing_while_the_registered_session_is_down(box, where):
    loose = subprocess.Popen(["sleep", "600"])
    try:
        if where == "no tmux":
            run = loose.pid
        elif where == "another server":
            (run,) = box.pane(box.other, "run", STAY, 1)
        else:
            box.tmux(box.fleet, "new-session", "-d", "-s", NAME)
            (run,) = box.pane(box.fleet, "run", STAY, 1, "new-window", "-t", f"={NAME}:")
        box.record(run, RUN, **({"tmux": ""} if where == "no tmux" else {}))
        assert box.everything(run, RUN) == nobody(run)
    finally:
        loose.kill()
        loose.wait()


def test_a_run_under_the_registered_claude_gets_nothing_and_the_claude_keeps_its_own(box):
    own, run = box.pane(box.fleet, "own", "echo $$ >>$P; sleep 600 & echo $! >>$P; wait", 2)
    box.record(own, NOW)
    box.record(run, RUN)
    assert box.everything(run, RUN) == nobody(run)
    assert box.everything(own, NOW) == OWN


@pytest.mark.parametrize("name", ["demo-old", "row-1-of-the-chat", BEFORE],
                         ids=["old name", "id", "conversation"])
def test_a_run_named_by_anything_else_of_the_row_gets_nothing(box, monkeypatch, name):
    monkeypatch.setenv("SALA_CHAT_SESSION", "row-1-of-the-chat")
    box.rows(row("row-1-of-the-chat", aliases=["demo-old"]))
    box.roles[name] = box.roles[NAME]
    box.settings.roles_cmd[1] = json.dumps({"sessions": box.roles})
    (run,) = box.pane(box.other, "run", STAY, 1)
    box.record(run, RUN, name=name)
    assert box.everything(run, RUN) == nobody(run)


def test_a_registered_session_that_goes_by_the_chats_name_is_still_itself(box):
    """A name typed into a claude (/rename) that another session has: sala's row keeps its own name."""
    box.rows(row(), row("row-2", "demo-other", (OTHER,)))
    (own,) = box.pane(box.fleet, "own", STAY, 1, "new-session", "-d", "-s", "demo-other")
    box.record(own, OTHER, tmux="demo-other:@0.%0")
    assert box.everything(own, OTHER) == {**{k: False for k in OWN}, "id": "row-2", "name": "demo-other",
                                                         "project": None, "hook": True}
    assert CS.lines(box.state, "demo-other") and not CS.lines(box.state, NAME)


# ── the paths with a question of their own ──

def test_the_last_reply_of_a_dead_run_is_not_recovered_and_the_registered_sessions_is(box):
    CS.write_reply(box.state, NAME, "An earlier reply.", ts_ms=int(time.time() - 3600) * 1000)
    dead = subprocess.Popen(["true"])
    dead.wait()
    for name, sid in (("a", RUN), ("b", BEFORE)):
        box.transcript(sid, f"The last words of {sid}.")
        record = {"pid": dead.pid, "sessionId": sid, "name": NAME, "procStart": "1", "cwd": CWD}
        (box.reg / f"{name}.json").write_text(json.dumps(record))
        if sid == RUN:
            assert CR.reconcile(box.settings, box.state) == []
    os.utime(box.settings.projects_dir / CWD.replace("/", "-") / f"{RUN}.jsonl")    # the run's is the newest
    assert len(CR.reconcile(box.settings, box.state)) == 1
    assert [r["body"] for r in CS.lines(box.state, NAME)] == ["An earlier reply.",
                                                              f"The last words of {BEFORE}."]


def test_a_copy_of_its_name_does_not_hide_a_sleeping_session(box):
    box.settings.sleep_dir.mkdir(parents=True)
    (box.settings.sleep_dir / BEFORE).write_text(f"2026-01-01T00:00:00Z {NAME}\n")
    box.settings.pane_map.write_text(f"{NAME}\t{BEFORE}\t{NAME}\t{CWD}\n")
    box.transcript(BEFORE, "a reply")
    (run,) = box.pane(box.other, "run", STAY, 1)
    box.record(run, RUN)
    asleep = next(s for s in box.listed() if s["pid"] == 0)
    assert (asleep["agentId"], asleep["name"], asleep["project"], asleep["chat"]) == ("row-1", NAME, PROJECT, True)
    assert CCAP.chat_transcript(box.settings).stem == BEFORE
    woken = TestClient(create_app(box.settings)).post("/api/wake", json={"name": NAME})
    assert woken.json().get("code") != "awake"      # it is asked of sala, which is no command here
    assert box.everything(run, RUN) == nobody(run)


def test_opening_a_copy_of_the_name_neither_reads_nor_moves_the_registered_sessions_marker(box):
    client = TestClient(create_app(box.settings))
    (own,) = box.pane(box.fleet, "own", STAY, 1)
    box.record(own, BEFORE)
    box.transcript(BEFORE, "a reply")
    assert client.post("/api/read", json={"name": NAME}).json()["moved"]
    marks = (box.settings.state_dir / "read-state.json").read_text()
    (box.reg / f"{own}.json").unlink()      # the registered session is down
    (run,) = box.pane(box.other, "run", STAY, 1)
    box.record(run, RUN)
    box.transcript(RUN, "one", "two", "three")
    assert client.post("/api/read", json={"name": NAME}).status_code == 404
    s = next(s for s in client.get("/api/sessions").json()["groups"][-1]["sessions"] if s["pid"] == run)
    assert (s["unread_count"], s["unread"]) == (0, False)
    assert (box.settings.state_dir / "read-state.json").read_text() == marks


def test_a_message_for_the_registered_session_is_not_given_to_a_copy_of_its_name(box):
    client = TestClient(create_app(box.settings))
    (run,) = box.pane(box.other, "run", STAY, 1)
    box.record(run, RUN)
    assert client.post(f"/api/outbox/{NAME}", json={"text": "hello"}).status_code == 404
    (own,) = box.pane(box.fleet, "own", STAY, 1)
    box.record(own, NOW)
    assert client.post(f"/api/outbox/{NAME}", json={"text": "hello"}).status_code == 200
    assert client.get(f"/api/outbox/pid-{run}").json()["messages"] == []
