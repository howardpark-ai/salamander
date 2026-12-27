"""A second user's jobs, switched and run through their own job command (job_door.py), and the built-in safety jobs.

No ssh, no sudo, no real unit: ssh is a function that hands the door's arguments to `job_door.main`, whose exec is a function that runs `jobs.act`
in this process. All names are invented; every file lives in the test's own locked temporary folder.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import resource
import shlex
import subprocess
import time
from types import SimpleNamespace

import pytest

from sala_web import job_door as DOOR
from sala_web import jobs as JB
from sala_web import jobsources as JS
from sala_web import schedules as SCH
from test_i18n import EN, KO
from test_jobs_board import HEADER, OWNER, PEER, ROOT, THEIRS, env, locked, only_owner, own_config, post, remote_says  # noqa: F401

USER = "second"
LABEL = f"{PEER} ({USER})"
SCRIPT = ROOT / "web" / "src" / "sala_web" / "job_door.py"


def status(written):
    one = {"name": "brain-dump-nightly", "state": "on", "switchable": True, "kind": "timer", "schedule": "every day at 03:00", "next": {"epoch": written + 60}}
    return json.dumps({"format": 1, "written": int(written), "machine": PEER, "user": USER,
                       "jobs": [one, {**one, "name": "a-cron-line", "kind": "cron"}, {**one, "name": "no-switch", "switchable": False}]})


@pytest.fixture
def box(env, tmp_path):
    """The other machine with a second user: `.sent` the door's command lines, `.sala()` what that user's `sala` was asked."""
    log, stub = tmp_path / "their-sala.log", tmp_path / "their-sala"
    stub.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {shlex.quote(str(log))}\necho "done there"\n')
    stub.chmod(0o755)
    written = time.time() - 60
    prefix = f"else sudo -n -u {USER} {JB.DOOR} "     # the branch for a machine without the socket; test_jobs_door_socket.py runs both

    class Box:
        sent: list[str] = []
        answer = None

        def sala(self):
            return log.read_text().splitlines() if log.exists() else []

        def ssh(self, argv, timeout):
            command = argv[-1]
            if "head -c" in command:
                return 0, status(written)
            if JB.DOOR not in command:
                assert " --act " not in command, "a second user's job goes through the door only"
                return remote_says(THEIRS)(argv, timeout)
            self.sent.append(command)
            if self.answer is not None:
                return self.answer
            assert prefix in command and command.endswith("; fi") and argv[-2] == PEER
            out, code = io.StringIO(), []
            with pytest.MonkeyPatch.context() as mp, contextlib.redirect_stdout(out):
                mp.setenv("SALA_WEB_SALA_CMD", str(stub))
                mp.setattr(DOOR.os, "chdir", lambda path: None)
                mp.setattr(DOOR.os, "execve", lambda exe, args, e: code.append(JB.act(args[4:])))
                DOOR.main(shlex.split(command.split(prefix)[1].removesuffix("; fi")))
            return code[0], out.getvalue()

    there = Box()
    there.sent = []
    env["mp"].setattr(JB, "run_ssh", there.ssh)
    env["mp"].setenv("SALA_JOBS_STATUS_FILE", "/srv/jobs/status.json")
    env["mp"].setenv("SALA_JOBS_STATUS_USER", USER)
    only_owner(env)
    return there


def theirs(env):
    """The second user's rows by name, once the read behind the page has landed."""
    end = time.monotonic() + 10
    while True:
        got = {j["name"]: j for j in env["client"].get("/api/jobs", headers={HEADER: OWNER}).json()["jobs"] if j["machine"] == LABEL}
        if got or time.monotonic() > end:
            return got
        time.sleep(0.02)


def run(env, name, body):
    return env["client"].post(f"/api/jobs/{name}/run", json=body, headers={HEADER: OWNER})


def test_only_the_timers_that_have_a_switch_get_one(env, box):
    got = theirs(env)
    assert {n: (j["switchable"], j["readonly"]) for n, j in got.items()} == {
        "brain-dump-nightly": (True, False), "a-cron-line": (False, True), "no-switch": (False, True)}
    assert got["brain-dump-nightly"]["copies"][0]["noruns"] is True and got["brain-dump-nightly"]["safety"] == "backup"


@pytest.mark.parametrize("setting", ["", "someone-else", "root"])
def test_without_the_setting_naming_the_writer_every_row_stays_view_only(env, box, setting):
    env["mp"].setenv("SALA_JOBS_STATUS_USER", setting)
    assert all(j["readonly"] and not j["switchable"] for j in theirs(env).values())
    assert post(env, "brain-dump-nightly", {"state": "on", "machine": LABEL}).status_code == 404
    assert box.sent == []


def test_a_switch_and_a_run_go_through_the_door_with_the_signed_in_owner(env, box):
    theirs(env)
    body = {"state": "off", "machine": LABEL}
    assert post(env, "brain-dump-nightly", body).json()["confirm"] == "backup" and box.sent == []
    r = post(env, "brain-dump-nightly", {**body, "confirm": True})
    assert r.status_code == 200 and r.json()["machine"] == LABEL
    after = theirs(env)["brain-dump-nightly"]
    assert (after["state"], after["next"]) == ("off", None), "shown before the file is next written"
    assert post(env, "brain-dump-nightly", {"state": "on", "machine": LABEL}).status_code == 200
    assert theirs(env)["brain-dump-nightly"]["state"] == "on"
    assert run(env, "brain-dump-nightly", {"machine": LABEL}).status_code == 200
    assert box.sala() == [f"job {verb} brain-dump-nightly --by {OWNER}" for verb in ("off", "on", "run")]


@pytest.mark.parametrize("name", ["a-cron-line", "no-switch", "not-listed"])
def test_a_job_with_no_switch_is_sent_nothing(env, box, name):
    theirs(env)
    assert run(env, name, {"machine": LABEL}).status_code == 404
    assert box.sent == []


@pytest.mark.parametrize("answer,code", [((255, ""), "unreachable"), ((1, ""), "door")])
def test_a_door_that_does_not_answer_is_never_a_success(env, box, answer, code):
    theirs(env)
    box.answer = answer
    r = run(env, "brain-dump-nightly", {"machine": LABEL})
    assert r.status_code == 502 and r.json()["code"] == code
    assert EN[f"jobs.err.{code}"] and KO[f"jobs.err.{code}"]


@pytest.mark.parametrize("user", ["root", "a b", "x;id", "-u", "A"])
def test_no_ssh_is_made_for_a_user_name_that_is_not_one(user):
    assert JB.peer_act(PEER, "on", "swj", "x", lambda *a: pytest.fail("sent"), user)[0] == "off"


@pytest.mark.parametrize("argv", [
    [], ["on"], ["on", "swj"], ["bash"], ["-c", "id"], ["--act", "on", "swj", "--by", "x"], ["restart", "swj", "--by", "x"], ["on", "swj", "--by", "x", "more"],
    ["on", "Bad Name", "--by", "x"], ["on", "../x", "--by", "x"], ["on", "-x", "--by", "x"], ["on", "swj\n", "--by", "x"], ["on", "swj", "--as", "x"],
    ["on", "swj", "--by", "x; id"], ["on", "swj", "--by", "x\n"], ["on", "swj", "--by", ""], ["--status", "/tmp/x"], ["--runs", "swj"]])
def test_the_door_refuses_anything_else_and_runs_nothing(argv, monkeypatch):
    monkeypatch.setattr(DOOR.os, "execve", lambda *a: pytest.fail("ran " + repr(a)))
    assert DOOR.main(argv) == 2


def test_the_installed_door_refuses_from_its_own_command_line():
    p = subprocess.run([str(SCRIPT), "-c", "id"], capture_output=True, text=True, timeout=30)
    assert p.returncode == 2 and p.stdout == "" and "usage: sala-job-door" in p.stderr
    assert SCRIPT.read_text().startswith("#!/usr/bin/python3 -I\n")


def test_the_door_does_not_run_as_root(monkeypatch):
    monkeypatch.setattr(DOOR.os, "getuid", lambda: 0)
    monkeypatch.setattr(DOOR.os, "execve", lambda *a: pytest.fail("ran " + repr(a)))
    assert DOOR.main(["on", "swj", "--by", "x"]) == 2


def test_the_door_runs_only_the_job_command_with_its_own_environment(monkeypatch):
    seen = {}
    monkeypatch.setenv("PYTHONPATH", "/somewhere")
    monkeypatch.setenv("SALA_WEB_SALA_CMD", "/bin/sh")
    monkeypatch.setattr(DOOR.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_dir="/srv/demo/second", pw_name=USER, pw_uid=1234))
    monkeypatch.setattr(DOOR.os, "chdir", lambda path: seen.update(cwd=path))
    monkeypatch.setattr(DOOR.os, "execve", lambda exe, args, e: seen.update(exe=exe, args=args, env=e))
    DOOR.main(["off", "swj", "--by", OWNER])
    assert seen["exe"] == "/usr/bin/python3" and seen["args"][1:] == ["-m", "sala_web.jobs", "--act", "off", "swj", "--by", OWNER]
    assert seen["cwd"] == "/srv/demo/second/salamander/web/src"
    assert set(seen["env"]) == {"HOME", "USER", "LOGNAME", "PATH", "LANG", "XDG_RUNTIME_DIR", "PYTHONDONTWRITEBYTECODE"}
    assert seen["env"]["XDG_RUNTIME_DIR"] == "/run/user/1234"


def test_the_door_sets_its_own_umask_whatever_the_caller_had(monkeypatch):
    seen = []

    def ran(*a):
        seen.append(os.umask(0o022))

    monkeypatch.setattr(DOOR.os, "chdir", lambda path: None)
    monkeypatch.setattr(DOOR.os, "execve", ran)
    before = os.umask(0o777)
    try:
        DOOR.main(["off", "swj", "--by", OWNER])
    finally:
        os.umask(before)
    assert seen == [0o022]


@pytest.mark.parametrize("limit", [0, 1 << 30])
def test_the_door_does_not_act_under_a_file_size_limit(limit, monkeypatch, capsys):
    monkeypatch.setattr(resource, "getrlimit", lambda which: (limit, resource.RLIM_INFINITY))
    monkeypatch.setattr(DOOR.os, "chdir", lambda path: None)
    monkeypatch.setattr(DOOR.os, "execve", lambda *a: pytest.fail("ran " + repr(a)))
    assert DOOR.main(["off", "swj", "--by", OWNER]) == 2
    assert "file-size limit" in capsys.readouterr().err


def test_the_log_line_names_the_account_that_called_through_sudo(env, monkeypatch, capsys):
    def ran(exe, args, e):
        monkeypatch.delenv("SUDO_USER")
        if "SUDO_USER" in e:
            monkeypatch.setenv("SUDO_USER", e["SUDO_USER"])
        JB.act(args[4:])

    monkeypatch.setenv("SUDO_USER", "first")
    monkeypatch.setenv("SALA_WEB_SALA_CMD", f"bash {ROOT / 'bin' / 'salamander'}")
    monkeypatch.setattr(DOOR.os, "chdir", lambda path: None)
    monkeypatch.setattr(DOOR.os, "execve", ran)
    DOOR.main(["off", "swj", "--by", OWNER])
    lines = [json.loads(l) for l in (env["state"] / "job-switch.log").read_text().splitlines()]
    assert [(l["result"], l["switched_by"], l["caller"]) for l in lines] == [("started", OWNER, "first"), ("done", OWNER, "first")]


def test_the_readme_installs_the_door_the_page_calls():
    assert f"NOPASSWD: {JB.DOOR}" in (ROOT / "web" / "docs" / "spec" / "jobs-read-only.md").read_text()


@pytest.mark.parametrize("name,kind", [("stackshot-fence-a", "fencing"), ("stackshot-standby-a", "standby"), ("x-standin-watch", "standby"),
                                       ("x-backup-a", "backup"), ("x-dump-nightly", "backup"), ("swj", None)])
def test_the_built_in_safety_jobs_need_no_file(name, kind):
    assert SCH.safety_of(name, SCH.job_safety()) == kind


def test_the_file_adds_to_the_built_in_safety_jobs(tmp_path):
    path = pathlib.Path(SCH.config_file("job-safety.tsv"))
    assert tmp_path in path.parents
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("mine\tfencing\nnotes-workspace-sync\tstandby\n")
    rules = SCH.job_safety()
    assert [SCH.safety_of(n, rules) for n in ("mine", "notes-workspace-sync", "x-backup-a")] == ["fencing", "standby", "backup"]
