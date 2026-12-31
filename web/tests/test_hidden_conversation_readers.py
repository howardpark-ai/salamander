"""The programs outside the page that take words out of a conversation file leave a conversation that is never read
alone. Every id is made up; its hash is put into the set for the test, and everything is in pytest's temporary folder.

A shell part is run as the lib file writes it (the function, or the Python it pipes in), against a stand-in lib folder
whose movebundle.py is the real one with the made-up id added."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[2] / "lib"
sys.path.insert(0, str(LIB))
import agentstate as AS  # noqa: E402
import holders as HO  # noqa: E402
import movebundle as MB  # noqa: E402
import pauseinfo as PI  # noqa: E402

GONE = "abcdef00-0000-4000-8000-0000000000aa"       # made up: the conversation left out
NEAR = "abcdef00-0000-4000-8000-0000000000bb"
GONE_HASH = hashlib.sha256(GONE.encode()).hexdigest()


@pytest.fixture(autouse=True)
def made_up(monkeypatch):
    monkeypatch.setattr(MB, "HIDDEN", MB.HIDDEN | {GONE_HASH})


@pytest.fixture
def stand_in(tmp_path):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "movebundle.py").write_text(
        "import importlib.util\n"
        f"spec = importlib.util.spec_from_file_location('movebundle_real', {str(LIB / 'movebundle.py')!r})\n"
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
        f"m.HIDDEN.add({GONE_HASH!r})\n"
        "hidden = m.hidden\n"
        "if __name__ == '__main__': m.main()\n")
    return tmp_path


def function(file: str, name: str) -> str:
    """The bash function `name` of lib/`file`, "" when it has none."""
    text = (LIB / file).read_text()
    one_line, block = rf"^{name}\(\) *\{{[^\n]*\}}[^\n]*$", rf"^{name}\(\) *\{{.*?^\}}$"
    m = re.search(one_line, text, re.M) or re.search(block, text, re.M | re.S)
    return m.group(0) if m else ""


def bash(script: str, root: Path, **env) -> str:
    env = {**os.environ, "SALA_ROOT": str(root), **env}
    run = subprocess.run(["bash", "-c", script], cwd=root, env=env, capture_output=True, text=True, timeout=60)
    return run.stdout


def said(projects: Path, sid: str, words: str) -> Path:
    (projects / "-w").mkdir(parents=True, exist_ok=True)
    p = projects / "-w" / f"{sid}.jsonl"
    p.write_text(json.dumps({"type": "user", "message": {"content": words}}) + "\n")
    return p


def titled(projects: Path, sid: str, when: int, *titles: str) -> None:
    p = said(projects, sid, "x")
    p.write_text("".join(json.dumps({"type": "custom-title", "customTitle": t}) + "\n" for t in titles))
    os.utime(p, (when, when))


def look(root: Path, title: str) -> str:
    script = f"slug_for_cwd() {{ echo -w; }}\n{function('revive.sh', 'uuid_for_title')}\nuuid_for_title '{title}' /w"
    return bash(script, root, SALA_PROJECTS=str(root / "projects")).strip()


@pytest.mark.parametrize("left_out", [GONE, GONE.upper()])
def test_the_title_lookup_does_not_look_into_it(stand_in, left_out):
    titled(stand_in / "projects", left_out, 1, "a title", "only here")
    titled(stand_in / "projects", NEAR, 2, "a title")        # newer than the left-out one: resumed as before
    assert look(stand_in, "a title") == NEAR
    assert look(stand_in, "only here") == ""


@pytest.mark.parametrize("left_out", [GONE, GONE.upper()])
def test_nothing_older_is_resumed_in_its_place(stand_in, left_out):
    titled(stand_in / "projects", NEAR, 1, "a title")
    titled(stand_in / "projects", left_out, 2, "a title")
    assert look(stand_in, "a title") == ""


def test_the_note_of_a_paused_turn_says_nothing_of_it(tmp_path, capsys):
    for sid, words in ((GONE, "words that stay"), (NEAR, "words that show")):
        PI.main(str(said(tmp_path, sid, words)))
    assert capsys.readouterr().out == "trigger\twords that show\n"


@pytest.mark.parametrize("sid,words", [(GONE, ""), (GONE.upper(), ""), (NEAR, "do the thing")])
def test_the_agent_state_sends_no_words_of_its_subagents(sid, words):
    class Tie:
        RUNNING_S = 5400

        @staticmethod
        def running(session, roots, now):
            said_so = "do the thing"
            return [{"id": "a1", "description": said_so, "brief": said_so, "text": said_so, "at": now}]

    rows = [{"state": "live", "name": "demo", "transcripts": [{"id": sid}]}]
    panes = [{"sessionId": sid, "ids": [sid], "name": "demo", "status": "busy", "at": 1000, "kind": "interactive"}]
    entry = AS.build(rows, panes, 2000, None, Tie, [])["agents"]["demo"]
    assert entry["state"] == "busy"
    assert [(s["id"], s["description"], s["brief"]) for s in entry["subagents"]] == [("a1", words, words)]


def hook_input(tmp_path: Path, sid: str) -> io.StringIO:
    path = tmp_path / sid / "subagents" / "agent-abcd1234.jsonl"
    tasks = [{"id": "t1", "type": "shell"}]
    return io.StringIO(json.dumps({"agent_id": "abcd1234", "session_id": sid, "background_tasks": tasks,
                                   "agent_transcript_path": str(path)}))


@pytest.mark.parametrize("sid,quoted", [(GONE, False), (NEAR, True)])
def test_the_subagent_hook_logs_no_command_of_it(tmp_path, monkeypatch, sid, quoted):
    lines = []
    monkeypatch.setattr(HO, "read_transcript", lambda path: (True, {"t1": "echo made-up-words"}))
    monkeypatch.setattr(HO, "table", lambda: {})             # no process is listed, so none can be signalled
    monkeypatch.setattr(HO, "own_claude", lambda t: 999999999)
    monkeypatch.setattr(HO, "log", lines.append)
    monkeypatch.setattr(sys, "stdin", hook_input(tmp_path, sid))
    HO.subagent_stop()
    assert len(lines) == 1 and "t1" in lines[0]
    assert ("made-up-words" in lines[0]) is quoted


@pytest.mark.parametrize("sid,quoted", [(GONE, False), (NEAR, True)])
def test_the_line_of_a_stopped_shell_has_no_command_of_it(tmp_path, monkeypatch, sid, quoted):
    lines, signalled = [], []
    fake = 999999999        # above the kernel's highest pid, and every call that could reach a process is stood in
    stand_ins = {
        "read_transcript": lambda path: (True, {"t1": "made-up-words"}),
        "table": lambda: {fake: (fake - 1, 5, "made-up-words")},
        "own_claude": lambda t: fake - 1,
        "task_of": lambda pid: "t1",
        "descendants": lambda *a: [],
        "task_file": lambda pid: ("", ""),
        "proc_mark": lambda pid: "mark",
        "signal_same": lambda *a: signalled.append(a),
        "running_same": lambda *a: False,
        "command_of": lambda args: "a process",
        "log": lines.append,
    }
    for name, stand in stand_ins.items():
        monkeypatch.setattr(HO, name, stand)
    monkeypatch.setattr(HO.os, "getpgid", lambda pid: fake if pid == fake else 1)
    monkeypatch.setattr(HO.os, "killpg", lambda *a: signalled.append(a))
    monkeypatch.setattr(HO.os, "kill", lambda *a: signalled.append(a))
    monkeypatch.setattr(HO.time, "sleep", lambda s: None)
    monkeypatch.setattr(sys, "stdin", hook_input(tmp_path, sid))
    HO.subagent_stop()
    assert len(lines) == 1 and "stopped task t1" in lines[0] and signalled
    assert ("made-up-words" in lines[0]) is quoted


CHECKOUT = os.environ.get("SALA_STACKSHOT_CHECKOUT")


@pytest.mark.skipif(not CHECKOUT, reason="no stackshot checkout named: its real running() cannot be asked")
@pytest.mark.parametrize("sid,words", [(GONE, ""), (NEAR, "do the thing")])
def test_the_agent_state_with_stackshot_own_running(tmp_path, monkeypatch, sid, words):
    monkeypatch.syspath_prepend(CHECKOUT)
    from stackshot.audit import subagent_tie
    from stackshot.model import said as their

    monkeypatch.setattr(their, "HIDDEN", getattr(their, "HIDDEN", set()) | {GONE_HASH}, raising=False)
    projects = tmp_path / "projects"
    subs = projects / "-w" / sid / "subagents"
    subs.mkdir(parents=True)
    said(projects, sid, "x")
    (subs / "agent-a1.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "do the thing"}}) + "\n")
    (subs / "agent-a1.meta.json").write_text('{"description":"do the thing"}')
    rows = [{"state": "live", "name": "demo", "transcripts": [{"id": sid}]}]
    panes = [{"sessionId": sid, "ids": [sid], "name": "demo", "status": "busy", "at": 1000, "kind": "interactive"}]
    entry = AS.build(rows, panes, time.time(), None, subagent_tie, [str(projects)])["agents"]["demo"]
    assert (entry["state"], entry["read"]) == ("busy", True), entry
    assert [(s["id"], s["description"], s["brief"]) for s in entry["subagents"]] == [("a1", words, words)]


@pytest.mark.parametrize("sid,words", [(GONE, ""), (NEAR, ": do the thing")])
def test_the_live_subagent_line_has_no_description_of_it(stand_in, sid, words):
    projects = stand_in / "projects"
    subs = projects / "-w" / sid / "subagents"
    subs.mkdir(parents=True)
    said(projects, sid, "x")
    (subs / "agent-a1.jsonl").write_text("{}\n")
    (subs / "agent-a1.meta.json").write_text('{"agentType":"helper","description":"do the thing"}')
    stubs = [
        "slug_for_cwd() { echo -w; }",
        "proc_cwd() { echo /w; }",
        "registry_field_r() { printf -v \"$1\" '%s' ''; }",
        "proc_etime() { echo 100; }",
        "_now_r() { printf -v \"$1\" '%(%s)T' -1; }",
        "subagents_ended() { :; }",
    ]
    real = ["conv_shown", "transcript_for_uuid", "transcript_dir", "subagent_last_final", "subagent_holders"]
    script = "\n".join([*stubs, *(function("common.sh", name) for name in real), f"subagent_holders 1 {sid}"])
    out = bash(script, stand_in, SALA_PROJECTS=str(projects), SALA_SUBAGENT_STALE="3600", SALA_SUBAGENT_QUIET="1800")
    assert out == f"subagent helper{words} (last wrote under 1 min ago)\n"


@pytest.mark.parametrize("sid,first", [(GONE, ""), (NEAR, "hello there")])
def test_the_served_rows_have_no_first_message_of_it(stand_in, sid, first):
    projects, registry = stand_in / "projects", stand_in / "registry"
    said(projects, sid, "hello there")
    registry.mkdir()
    row = registry / f"{os.getpid()}.json"      # this test's own process: alive, and only asked about with signal 0
    row.write_text(json.dumps({"tmux": "rc:0", "sessionId": sid, "status": "idle"}))
    env = {"SALA_PROJECTS": str(projects), "SALA_REG_DIR": str(registry), "SALA_RC_SESSION": "rc"}
    served = bash(function("common.sh", "rc_served") + "\nrc_served", stand_in, **env)
    assert served == f"{sid}\tidle\t\t?\t{first}\n"
    listing = re.search(r"<<'PY' && found=1\n(.*?)\nPY\n", (LIB / "rc.sh").read_text(), re.S).group(1)
    env = {**os.environ, "PROJ": str(projects), "LIB": str(stand_in / "lib")}
    argv = [sys.executable, "-", str(row), "rc"]
    out = subprocess.run(argv, input=listing, cwd=stand_in, env=env, capture_output=True, text=True, timeout=60).stdout
    assert sid in out and f"first-msg={first!r}" in out
