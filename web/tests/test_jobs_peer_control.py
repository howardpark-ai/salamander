"""Switching and running a job's copy on the other machine, run-now here, and the second question before a safety job is switched off.

No ssh, no real unit: ssh is a function that hands the remote command's own arguments to `jobs.act` in this process (as the other machine would run it),
`sala` there is a script that only records its arguments, and where the real verb runs, systemctl is the stand-in of test_jobs_board's `env`.
All names are invented; every file lives in the test's own locked temporary folder.
"""

from __future__ import annotations

import contextlib
import io
import json
import shlex
import sys

import pytest

from sala_web import jobs as JB
from test_i18n import EN, KO
from test_jobs_board import (HEADER, MINE, OTHER, OWNER, PEER, ROOT, THEIRS, arranged, env, here, locked, only_owner, own_config,  # noqa: F401
                             post, refused, remote_says, row)


@pytest.fixture
def peer(env, tmp_path):
    """The other machine: `.sala()` is what its `sala` was asked, `.sent` the remote commands of the writes; `.answer` overrides its reply to a write."""
    log, stub = tmp_path / "peer-sala.log", tmp_path / "peer-sala"
    stub.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {shlex.quote(str(log))}\necho "done there"\n')
    stub.chmod(0o755)

    class Peer:
        sent: list[str] = []
        answer = None

        def sala(self):
            return log.read_text().splitlines() if log.exists() else []

        def ssh(self, argv, timeout):
            command = argv[-1]
            if " --act " not in command:
                return remote_says([{**THEIRS[0], "state": "on"}])(argv, timeout)
            self.sent.append(command)
            if self.answer is not None:
                return self.answer
            assert command.startswith(JB.remote_cmd() + " ") and argv[-2] == PEER and "BatchMode=yes" in argv
            out = io.StringIO()
            with pytest.MonkeyPatch.context() as mp, contextlib.redirect_stdout(out):
                mp.setenv("SALA_WEB_SALA_CMD", str(stub))
                code = JB.act(shlex.split(command[len(JB.remote_cmd()):])[1:])
            return code, out.getvalue()

    there = Peer()
    there.sent = []
    env["mp"].setattr(JB, "run_ssh", there.ssh)
    only_owner(env)
    return there


def run(env, name, body, who=OWNER):
    return env["client"].post(f"/api/jobs/{name}/run", json=body, headers={HEADER: who} if who else {})


def jobs(env):
    return {(j["machine"], j["name"]): j for j in env["client"].get("/api/jobs?fresh=1", headers={HEADER: OWNER}).json()["jobs"]}


def test_the_other_machines_copy_has_a_switch(env, peer):
    assert jobs(env)[(PEER, "far-job")]["switchable"] is True


def test_the_other_machines_copy_is_switched_and_run_there_with_the_signed_in_owner(env, peer):
    r = post(env, "far-job", {"state": "off", "machine": PEER})
    assert r.status_code == 200 and r.json() == {"ok": True, "job": "far-job", "machine": PEER, "state": "off", "message": "done there"}
    assert post(env, "far-job", {"state": "on", "machine": PEER}).status_code == 200
    assert run(env, "far-job", {"machine": PEER}).status_code == 200
    assert peer.sala() == [f"job {verb} far-job --by {OWNER}" for verb in ("off", "on", "run")]
    assert not env["ctl"].exists() and not (env["state"] / "job-switch.log").exists(), "nothing was done on this machine"


@pytest.mark.parametrize("answer,code", [((255, ""), "unreachable"), ((0, json.dumps({"machine": PEER, "jobs": []})), "older"), ((1, "Traceback"), "older")])
def test_a_write_the_other_machine_does_not_confirm_is_never_a_success(env, peer, answer, code):
    jobs(env)
    peer.answer = answer
    r = post(env, "far-job", {"state": "off", "machine": PEER})
    assert r.status_code == 502 and r.json()["ok"] is False and r.json()["code"] == code


def test_a_machine_never_heard_from_is_sent_nothing(env, peer):
    env["mp"].setattr(JB, "run_ssh", lambda argv, timeout: (peer.sent.append(argv[-1]) if " --act " in argv[-1] else None, (255, ""))[1])
    r = run(env, "far-job", {"machine": PEER})
    assert r.status_code == 502 and r.json()["code"] == "unreachable" and peer.sent == []


def test_a_machine_that_is_not_one_of_the_two_is_sent_nothing(env, peer):
    assert post(env, "far-job", {"state": "off", "machine": "a-windows-box"}).status_code == 404
    assert peer.sent == [] and not env["ctl"].exists()


def test_the_run_route_is_the_owners(env, peer):
    for who in (OTHER, None):
        assert refused(run(env, "far-job", {"machine": PEER}, who=who))
        assert refused(run(env, "swj", {}, who=who))
    assert peer.sent == [] and not env["ctl"].exists()


@pytest.mark.parametrize("argv", [["on", "Bad Name", "--by", "x"], ["restart", "swj", "--by", "x"], ["on", "swj", "--by", "x; reboot"],
                                  ["on", "swj", "--by", "x", "more"], ["on", "swj"], ["on", "a;b", "--by", "x"]])
def test_the_command_on_the_other_side_refuses_anything_else_and_runs_nothing(env, argv, capsys):
    env["mp"].setattr(JB, "switch", lambda *a: pytest.fail("ran " + repr(a)))
    assert JB.act(argv) == 2 and capsys.readouterr().out == ""


def test_an_argument_the_read_command_does_not_know_prints_no_job_list(env, capsys):
    env["mp"].setattr(sys, "argv", ["jobs", "--restart", "swj"])
    assert JB.main() == 2 and capsys.readouterr().out == ""


def test_the_command_on_the_other_side_resolves_the_name_in_its_own_list_and_logs_there(env, capsys):
    env["mp"].setenv("SALA_WEB_SALA_CMD", f"bash {ROOT / 'bin' / 'salamander'}")
    assert JB.act(["run", "far-job", "--by", OWNER]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["rc"] == 1 and "no job" in got["message"] and not (env["state"] / "job-switch.log").exists()
    assert JB.act(["run", "swj", "--by", OWNER]) == 0
    assert json.loads(capsys.readouterr().out)["rc"] == 0
    assert "--user start --no-block swj.service" in env["ctl"].read_text()
    started, said = map(json.loads, (env["state"] / "job-switch.log").read_text().splitlines())
    assert (started["result"], said["result"]) == ("started", "done")
    assert (said["switched_by"], said["name"], said["from"], said["to"], said["enabled"]) == (OWNER, "swj", "-", "run", True) and said["switched_at"] and said["machine"] and said["account"]


def test_run_now_here_is_refused_for_an_off_job(env):
    assert run(env, "swj", {}).status_code == 200
    assert post(env, "swj", {"state": "off"}).status_code == 200
    before = env["ctl"].read_text()
    r = run(env, "swj", {})
    assert r.status_code == 409 and "off" in r.json()["error"] and env["ctl"].read_text() == before


def test_run_now_here_is_refused_for_a_copy_a_start_condition_holds_back(env, tmp_path):
    ctl = tmp_path / "held-ctl"
    ctl.write_text(f'#!/bin/sh\necho "$@" >> {shlex.quote(str(env["ctl"]))}\n'
                   'case "$*" in *show*) printf "ConditionResult=no\\nConditionTimestamp=Mon 2030-01-07 03:00:00 UTC\\nActiveState=inactive\\n";; esac\n')
    ctl.chmod(0o755)
    env["mp"].setenv("SALA_JOB_SYSTEMCTL", str(ctl))
    r = run(env, "swj", {})
    assert r.status_code == 409 and "standby" in r.json()["error"]
    assert "start" not in env["ctl"].read_text()


def declare(tmp_path, text):
    folder = tmp_path / "no-xdg" / "salamander"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "job-safety.tsv").write_text(text)


@pytest.mark.parametrize("text,kind", [("# declared\nsw*\tfencing\nfar-job\tbackup\n", "fencing"), ("swj fencing\n", "unknown")])
def test_a_safety_job_is_switched_off_only_when_confirmed(env, peer, tmp_path, text, kind):
    declare(tmp_path, text)
    assert jobs(env)[(MINE, "swj")]["safety"] == kind
    r = post(env, "swj", {"state": "off"})
    assert r.status_code == 409 and r.json()["confirm"] == kind and not env["ctl"].exists()
    r = post(env, "far-job", {"state": "off", "machine": PEER})
    assert r.status_code == 409 and peer.sent == []
    assert post(env, "swj", {"state": "off", "confirm": True}).status_code == 200
    assert post(env, "swj", {"state": "on"}).status_code == 200, "switching on asks nothing"


def test_with_no_list_a_job_no_built_in_pattern_names_is_no_safety_job(env, peer):
    assert "safety" not in jobs(env)[(MINE, "swj")]


def test_each_copy_of_a_job_on_both_machines_carries_its_own_switch(here):
    [one] = arranged([row(MINE, switchable=True), row(PEER, switchable=True, state="off")])
    assert [(c["machine"], c["state"], c["switchable"]) for c in one["copies"]] == [(MINE, "on", True), (PEER, "off", True)]


@pytest.mark.parametrize("key", ["jobs.run.now", "jobs.run.asked", "jobs.err.unreachable", "jobs.err.older", "jobs.safety.fencing", "jobs.safety.backup",
                                 "jobs.safety.standby", "jobs.safety.unknown", "jobs.safety.yes", "jobs.safety.no"])
def test_the_new_words_are_in_both_languages(key):
    assert EN[key].strip() and KO[key].strip() and EN[key] != KO[key]
