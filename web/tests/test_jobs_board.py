"""The recurring jobs of both machines and their on/off switch (jobs.py, routes_jobs.py, and lib/unitjob.py's `on` / `off` verb behind the switch).

Held, no browser, no real unit and no real ssh:
  - the rows: one a job with name, use, machine, state, lane, owner, schedule words, next run and last result; the state is the marker `sala job off`
    leaves in the state folder, read at each answer; an off job has no next run; the last result is the run record's, else systemd's word for it;
  - the other machine: read over ssh with a command that only reads (BatchMode, a short connect timeout, a fixed command with no write in it); the
    answer is kept a short while; "unreachable" (ssh did not connect), "unreadable" (it answered something else), "off" (no machine set); a bad host
    name is never handed to ssh; whatever the other machine does, this machine's rows are still there;
  - (the write to the second machine, run-now and safety jobs: test_jobs_peer_control.py);
  - GET /api/jobs and POST /api/jobs/<job>/switch are the owner's: a request that is not the owner's gets 403 and nothing runs;
  - the switch runs the real verb (bin/salamander job on|off, with a stand-in for systemctl and a unit folder in a temporary tree): the state and the
    log line say who changed it, the signed-in owner; the same state twice is the same answer; a job that is not on this machine is a 404 and ssh is not called;
  - the page's scope is the user's boards, not a machine: `arrange` turns the rows of both machines into one row a job name (the copy that runs gives the
    result; a standby copy never does), each with its board from job-boards.tsv, set by name for this machine's and the second machine's rows alike;
  - a job's runs on the second machine are read over ssh with a read-only command (`python3 -m sala_web.jobs --runs NAME`), kept a short while;
  - GET /api/schedules is not changed by any of it;
  - the job records (jobrecords.py): each row's view and tab, the view-only rows of finished and condition jobs, the read behind the answer and its sign-in.
All names and addresses are invented (example.test); every file lives in the test's own temporary folder, which is locked while the test runs.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import jobs as JB
from sala_web import jobrecords as JR
from sala_web import schedules as SCH
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_schedules import FAKE, _at
from test_i18n import EN, KO

ROOT = Path(__file__).resolve().parents[2]
OWNER = "owner@example.test"
OTHER = "trial@example.test"
HEADER = "X-Test-Identity"
MINE = "this-box"
PEER = "peer-box"


@pytest.fixture(autouse=True)
def locked(tmp_path):
    """The test's temporary folder is held with flock while it runs (systemd-tmpfiles' ageing skips it); pytest removes it after."""
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    """The groups table is read from the config folder: an empty one of its own, never the real one."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "no-xdg"))


def mark_off(state: Path, *names: str) -> None:
    (state / "job-off").mkdir(parents=True, exist_ok=True)
    for n in names:
        (state / "job-off" / n).write_text("2026-01-01T00:00:00Z\tsomeone\n")


# ---- the rows ---------------------------------------------------------------------------------------------------------------------

def test_a_row_has_the_nine_things_the_page_shows(tmp_path):
    rows = {r["name"]: r for r in JB.job_rows(FAKE, tmp_path, MINE)}
    r = rows["sala-watch"]
    assert r["use"] == "Run the watchdog: the queue, the heals and the post-boot report"
    assert (r["machine"], r["state"], r["lane"], r["owner"], r["schedule"]) == (MINE, "on", "subscription-1", "projects/demo", "every 2 min")
    assert r["next"] == FAKE["timers"][0]["next"]
    assert set(r) == {"name", "use", "use_ko", "machine", "state", "switchable", "lane", "owner", "group", "schedule", "plain_parts", "next", "last", "held", "kind", "flags", "flow", "lane_note", "walled"}
    assert r["held"] is False


def test_the_last_result_is_the_run_record_else_systemd_s_word_else_none(tmp_path):
    recorded = {**FAKE["timers"][0], "record": {"result": "failed", "summary": "disk full", "reason": "", "start": _at(0, 1, 0)}}
    rows = {r["name"]: r for r in JB.job_rows({"timers": [recorded, *FAKE["timers"][1:]]}, tmp_path, MINE)}
    assert rows["sala-watch"]["last"] == {"result": "failed", "summary": "disk full", "when": _at(0, 1, 0)["when"]}
    assert rows["wind-probe"]["last"]["result"] == "failed"      # no record: systemd's own word
    assert rows["mint-filters"]["last"] is None                  # never ran


def test_an_off_job_is_off_and_has_no_next_run_and_the_state_is_read_at_each_answer(tmp_path):
    assert {r["state"] for r in JB.job_rows(FAKE, tmp_path, MINE)} == {"on"}
    mark_off(tmp_path, "dusk-run", "not-a-job-of-the-reading")
    rows = {r["name"]: r for r in JB.job_rows(FAKE, tmp_path, MINE)}
    assert (rows["dusk-run"]["state"], rows["dusk-run"]["next"]) == ("off", None)
    assert rows["sala-watch"]["state"] == "on" and rows["sala-watch"]["next"] is not None
    assert "not-a-job-of-the-reading" not in rows


def test_a_timer_held_back_by_a_start_condition_is_a_row_that_says_so_and_stays_on(tmp_path):
    held = {**FAKE["timers"][0], "held": True}
    rows = {r["name"]: r for r in JB.job_rows({"timers": [held, FAKE["timers"][1]]}, tmp_path, MINE)}
    first, second = FAKE["timers"][0]["name"].removesuffix(".timer"), FAKE["timers"][1]["name"].removesuffix(".timer")
    assert rows[first]["held"] is True and rows[second]["held"] is False
    assert rows[first]["state"] == "on", "the switch keeps its meaning: held is not off"


def test_the_same_job_name_on_both_machines_is_two_rows_each_with_its_own_switch(tmp_path, monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    twin = FAKE["timers"][0]["name"].removesuffix(".timer")
    theirs = [{**THEIRS[0], "name": twin, "state": "on", "switchable": True}]
    out = JB.board(FAKE, tmp_path, JB.PeerCache(run=remote_says(theirs), host=lambda: PEER))
    both = [r for r in out["jobs"] if r["name"] == twin]
    assert sorted(r["machine"] for r in both) == sorted([MINE, PEER])
    assert {r["machine"]: r["switchable"] for r in both} == {MINE: True, PEER: True}


@pytest.mark.parametrize("key", ["jobs.tab", "jobs.mach.off", "jobs.res.held", "jobs.lane.none", "jobs.sw.runsOn", "jobs.chip.none", "jobs.f.board", "jobs.col.machine",
                                 "jobs.help.machine", "jobs.reads.machine"])
def test_the_words_of_the_design_gaps_are_in_both_languages(key):
    assert EN[key].strip() and KO[key].strip() and EN[key] != KO[key]


def test_the_column_and_filter_labels_are_status_and_latest_result_in_both_languages():
    assert (EN["jobs.col.onoff"], EN["jobs.col.result"]) == ("Status", "Latest result")
    assert (KO["jobs.col.onoff"], KO["jobs.col.result"]) == (chr(0xC0C1) + chr(0xD0DC), chr(0xCD5C) + chr(0xADFC) + " " + chr(0xACB0) + chr(0xACFC))
    for lang in (EN, KO):   # no text of the page says what the old labels said, or calls a machine another one
        words = " ".join(v for k, v in lang.items() if k.startswith("jobs."))
        assert "On/off" not in words and "Last result" not in words and "other machine" not in words.lower() and "another machine" not in words.lower()
    other = chr(0xB2E4) + chr(0xB978) + " " + chr(0xCEF4) + chr(0xD4E8) + chr(0xD130)
    assert not any(other in v for k, v in KO.items() if k.startswith("jobs."))
    for gone in ("jobs.runs.other", "jobs.f.elsewhere", "jobs.sw.readonly"):
        assert gone not in EN and gone not in KO


def test_a_system_scope_timer_is_listed_but_cannot_be_switched(tmp_path):
    system = {**FAKE["timers"][0], "scope": "system", "name": "root-thing.timer"}
    mark_off(tmp_path, "root-thing")
    rows = {r["name"]: r for r in JB.job_rows({"timers": [system, FAKE["timers"][1]]}, tmp_path, MINE)}
    assert (rows["root-thing"]["switchable"], rows["root-thing"]["state"]) == (False, "on")
    assert rows["relay-cache"]["switchable"] is True


CRON_TEXT = "# nightly copy\nMAILTO=nobody@example.test\n*/10 * * * * bash /srv/demo/backup.sh --token=abc\n@daily /srv/demo/tidy.sh\n30 4 * * 1 bash /srv/demo/backup.sh\n"


def test_every_crontab_line_is_a_row_with_no_switch_and_no_history(tmp_path):
    reading = {**FAKE, "cron": SCH.parse_crontab(CRON_TEXT)}
    rows = JB.job_rows(reading, tmp_path, MINE)
    cron = [r for r in rows if r.get("kind") == "cron"]
    assert len(cron) == 3 and len({r["name"] for r in cron}) == 3, "one row a line, each with a name of its own"
    first = cron[0]
    assert (first["schedule"], first["machine"], first["switchable"], first["state"]) == ("*/10 * * * *", MINE, False, "on")
    assert "--token=abc" not in first["use"] and "backup.sh" in first["use"], "the command is the row's description, its secret starred"
    assert first["last"] is None and first["next"] is None and first["lane"] is None
    assert [f["code"] for f in first["flags"]] == ["cron"]
    assert cron[1]["schedule"] == "@daily"
    assert {r["name"] for r in rows if r.get("kind") != "cron"} == {t["name"].removesuffix(".timer") for t in FAKE["timers"]}


def test_a_timer_row_carries_its_flags_flow_and_lane_note_only_as_data(tmp_path):
    flow = {"alert": True, "retry": False, "cause": "type", "why": "", "why_ko": ""}
    t = {**FAKE["timers"][2], "flow": flow, "lane_note": "kept for the nightly cycle"}
    rows = {r["name"]: r for r in JB.job_rows({"timers": [t]}, tmp_path, MINE)}
    r = rows["dusk-run"]
    assert r["flags"] == t["flags"] and r["flow"] == flow and r["lane_note"] == "kept for the nightly cycle" and r["kind"] == "timer"


def test_a_machine_that_cannot_read_system_timers_says_so_in_its_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    out = JB.board({**FAKE, "scopes": {"user": True, "system": False}}, tmp_path, JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER))
    assert out["machines"][0]["system_read"] is False


def test_the_old_schedules_address_is_sent_on_to_the_jobs_page(env):
    r = env["client"].get("/schedules?debug=timing")
    assert r.status_code == 302 and r.headers["location"] == "jobs?debug=timing"


@pytest.mark.parametrize("key", ["jobs.sw.cron", "jobs.runs.cron", "jobs.f.flow", "jobs.f.laneNote", "jobs.details", "jobs.mach.noSystem"])
def test_the_words_of_the_carried_over_facts_are_in_both_languages(key):
    assert EN[key].strip() and KO[key].strip() and EN[key] != KO[key]


# ---- the other machine -------------------------------------------------------------------------------------------------------------

def remote_says(jobs, machine=PEER):
    return lambda argv, timeout: (0, json.dumps({"machine": machine, "state": "ok", "jobs": jobs}))


THEIRS = [{"name": "far-job", "use": "A job over there", "machine": PEER, "state": "off", "lane": "api", "owner": "team/demo",
           "schedule": "every day at 03:00", "next": None, "last": {"result": "ok", "summary": "", "when": "today 03:00"}, "switchable": True}]


def test_the_other_machine_is_read_over_ssh_with_a_command_that_only_reads():
    seen = []

    def run(argv, timeout):
        seen.append((argv, timeout))
        return remote_says(THEIRS)(argv, timeout)

    got = JB.peer_answer(PEER, run)
    [(argv, timeout)] = seen
    assert argv[0] == "ssh" and "BatchMode=yes" in argv and f"ConnectTimeout={JB.CONNECT_TIMEOUT}" in argv and argv[-2] == PEER
    assert argv[-1] == JB.remote_cmd() and timeout == JB.PEER_TIMEOUT <= 30
    assert not any(w in argv[-1] for w in ("job on", "job off", "systemctl", "rm ", ">", "sudo"))
    assert got["state"] == "ok" and got["machine"] == PEER
    [row] = got["jobs"]
    assert (row["name"], row["state"], row["machine"]) == ("far-job", "off", PEER)
    assert row["switchable"] is True   # as that machine says; the write is its own command (test_jobs_peer_control.py)


@pytest.mark.parametrize("rc,out,state", [(255, "", "unreachable"), (0, "not json", "unreadable"), (1, "", "unreadable"), (0, '{"jobs": "x"}', "unreadable"),
                                          (0, '{"machine": "m", "jobs": [3]}', "unreadable")])
def test_an_answer_that_does_not_come_is_a_state_and_never_an_error(rc, out, state):
    got = JB.peer_answer(PEER, lambda argv, timeout: (rc, out))
    assert got["state"] == state and got["jobs"] == [] and got["reason"]


def test_no_other_machine_set_is_off_and_asks_nobody():
    def never(argv, timeout):
        raise AssertionError("ssh must not run")

    assert JB.peer_answer("", never)["state"] == "off"


@pytest.mark.parametrize("host", ["-oProxyCommand=x", "a b", "a;b", "$(x)", "x" * 200])
def test_a_host_name_that_could_be_an_ssh_option_never_reaches_ssh(host):
    def never(argv, timeout):
        raise AssertionError("ssh must not run")

    assert JB.peer_answer(host, never)["state"] == "unreadable"


def test_ssh_that_is_missing_or_slow_is_unreachable(tmp_path):
    assert JB.run_ssh([str(tmp_path / "no-ssh")], 1) == (255, "")
    assert JB.run_ssh(["sh", "-c", "exec sleep 30"], 0.2) == (255, "")


def test_the_peer_is_SALA_JOBS_PEER_else_the_first_plain_fleet_host(monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv("SALA_JOBS_PEER", raising=False)
    monkeypatch.delenv("SALA_FLEET_HOSTS", raising=False)
    assert JB.peer_host() == ""
    monkeypatch.setenv("SALA_FLEET_HOSTS", "@fleet-names host-b host-c")
    assert JB.peer_host() == "host-b"
    monkeypatch.setenv("SALA_JOBS_PEER", "host-z")
    assert JB.peer_host() == "host-z"


def test_the_other_machine_s_answer_is_kept_a_short_while_and_fresh_asks_again():
    calls, now = [], [100.0]
    cache = JB.PeerCache(run=lambda argv, t: (calls.append(1), remote_says(THEIRS)(argv, t))[1], host=lambda: PEER, clock=lambda: now[0])
    cache.get(), cache.get()
    assert len(calls) == 1
    cache.get(fresh=True)
    assert len(calls) == 2
    now[0] += JB.PEER_TTL + 1
    cache.get()
    assert len(calls) == 3


def test_both_machines_are_in_one_answer_and_an_unreachable_one_leaves_the_other(tmp_path, monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    mark_off(tmp_path, "mystery")
    both = JB.board(FAKE, tmp_path, JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER))
    assert [m["state"] for m in both["machines"]] == ["ok", "ok"]
    assert {r["machine"] for r in both["jobs"]} == {MINE, PEER}
    assert len(both["jobs"]) == len(FAKE["timers"]) + 1
    down = JB.board(FAKE, tmp_path, JB.PeerCache(run=lambda a, t: (255, ""), host=lambda: PEER))
    assert [(m["machine"], m["state"]) for m in down["machines"]] == [(MINE, "ok"), (PEER, "unreachable")]
    assert {r["machine"] for r in down["jobs"]} == {MINE} and len(down["jobs"]) == len(FAKE["timers"])
    assert "jobs" not in down["machines"][0]


def test_each_row_names_its_group_and_the_answer_lists_the_headings_of_both_machines(tmp_path, monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    timers = [{**FAKE["timers"][0], "group": "Alpha"}, {**FAKE["timers"][1], "group": None}]
    reading = {**FAKE, "timers": timers, "groups": [{"title": "Alpha", "title_ko": "A-ko"}, {"title": "Beta", "title_ko": None}, {"nope": 1}]}
    theirs = {"machine": PEER, "state": "ok", "jobs": [{**THEIRS[0], "group": "Gamma"}], "groups": [{"title": "Beta", "title_ko": None}, {"title": "Gamma", "title_ko": None}]}
    out = JB.board(reading, tmp_path, JB.PeerCache(run=lambda a, t: (0, json.dumps(theirs)), host=lambda: PEER))
    assert out["groups"] == [{"title": "Alpha", "title_ko": "A-ko"}, {"title": "Beta", "title_ko": None}, {"title": "Gamma", "title_ko": None}]
    assert [r["group"] for r in out["jobs"] if r["machine"] == MINE] == ["Alpha", None]
    assert [r["group"] for r in out["jobs"] if r["machine"] == PEER] == ["Gamma"]
    assert all("groups" not in m for m in out["machines"])
    old = JB.board(reading, tmp_path, JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER))   # a machine on an older version sends no groups
    assert [g["title"] for g in old["groups"]] == ["Alpha", "Beta"] and [r.get("group") for r in old["jobs"] if r["machine"] == PEER] == [None]


def test_a_reading_not_yet_made_is_pending_and_lists_nothing_of_this_machine(tmp_path):
    out = JB.board({"pending": True, "timers": []}, tmp_path, JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER))
    assert out["pending"] is True and {r["machine"] for r in out["jobs"]} == {PEER}


def test_a_reading_that_is_being_read_again_says_so_and_one_that_is_not_does_not(tmp_path, monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    reading = FAKE
    peers = JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER)
    assert "refreshing" not in JB.board(reading, tmp_path, peers)
    out = JB.board({**reading, "refreshing": True}, tmp_path, peers)
    assert out["refreshing"] is True and "pending" not in out and out["jobs"], "the old reading is listed, the page asks again for the new one"
    both = JB.board({"pending": True, "refreshing": True, "timers": []}, tmp_path, peers)
    assert both["pending"] is True and both["refreshing"] is True


def test_a_failed_reading_with_earlier_rows_says_so_with_the_time_of_the_reading_shown(tmp_path, monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    peers = JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER)
    out = JB.board({**FAKE, "error": "could not be read (OSError)", "errorKind": "failed", "nextTry": 1}, tmp_path, peers)
    assert out["error"] == "could not be read (OSError)" and out["generated"] == FAKE["generated"], "the failure and the kept reading's time"
    assert "pending" not in out and any(r["machine"] == MINE for r in out["jobs"]), "the earlier rows are still listed"
    assert "errorKind" not in out and "nextTry" not in out
    good = JB.board(FAKE, tmp_path, peers)
    assert "error" not in good and "generated" not in good, "a good reading carries neither"


def test_a_failed_reading_with_no_earlier_rows_is_pending_with_the_error_and_no_time(tmp_path):
    peers = JB.PeerCache(run=remote_says(THEIRS), host=lambda: PEER)
    out = JB.board({"pending": True, "timers": [], "generated": None, "error": "could not be read (OSError)"}, tmp_path, peers)
    assert out["pending"] is True and out["error"] == "could not be read (OSError)" and "generated" not in out
    assert {r["machine"] for r in out["jobs"]} == {PEER}, "nothing of this machine is listed as if it were the whole list"


def test_get_jobs_carries_the_error_of_a_failed_reading(env):
    cache = env["client"].app.state.schedules
    got = cache._swr.state
    env["mp"].setattr(cache, "get", lambda fresh=False: {**got, "error": "could not be read (OSError)"})
    out = env["client"].get("/api/jobs").json()
    assert out["error"] == "could not be read (OSError)" and out["generated"] == got["generated"] and [j["name"] for j in out["jobs"]] == ["swj", "far-job"]


def test_the_command_the_other_machine_runs_prints_its_rows_and_writes_nothing(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    mark_off(state, "anything")
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    env = {"PATH": str(tmp_path / "no-bin"), "HOME": str(tmp_path / "home"), "SALA_WEB_SALA_STATE": str(state), "SALA_CONFIG": str(tmp_path / "no-config"),
           "PYTHONPATH": str(ROOT / "web" / "src")}
    p = subprocess.run([sys.executable, "-m", "sala_web.jobs"], capture_output=True, text=True, timeout=60, env=env, cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    got = json.loads(p.stdout)
    assert got["state"] == "ok" and got["jobs"] == [] and isinstance(got["machine"], str)   # no systemctl on this PATH: nothing to list
    assert sorted(x.relative_to(tmp_path).as_posix() for x in tmp_path.rglob("*")) == before


# ---- the routes --------------------------------------------------------------------------------------------------------------------

FAKE_CTL = '#!/bin/sh\necho "$*" >> "$SALA_TEST_CTL_LOG"\nexit 0\n'


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_SESSION_ID"):
        monkeypatch.delenv(k, raising=False)
    home, units, sysd, bin_ = tmp_path / "home", tmp_path / "units", tmp_path / "sysd", tmp_path / "bin"
    for d in (home, units, sysd, bin_):
        d.mkdir()
    ctl = bin_ / "systemctl"
    ctl.write_text(FAKE_CTL)
    ctl.chmod(0o755)
    (tmp_path / "repos.tsv").write_text("# no repo\n")
    (units / "swj.service").write_text("[Unit]\nDescription=a test job\nX-Model-Lane=none\nX-Project=team/demo\n[Service]\nType=oneshot\nExecStart=/bin/true\n")
    (units / "swj.timer").write_text("[Timer]\nOnCalendar=daily\n[Install]\nWantedBy=timers.target\n")
    for k, v in {"HOME": home, "SALA_CONFIG": "/dev/null", "XDG_STATE_HOME": tmp_path / "xdg", "SALA_JOB_USER_DIR": units, "SALA_JOB_SYSTEM_DIR": sysd,
                 "SALA_JOB_SYSTEMCTL": ctl, "SALA_JOB_REPOS": tmp_path / "repos.tsv", "SALA_TEST_CTL_LOG": tmp_path / "ctl.log",
                 "SALA_STATE_DIR": tmp_path / "xdg" / "salamander", "SALA_JOBS_PEER": PEER}.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    asked = []

    def ssh(argv, timeout):
        asked.append(argv)
        return remote_says(THEIRS)(argv, timeout)

    monkeypatch.setattr(JB, "run_ssh", ssh)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"],
                        sala_state_dir=tmp_path / "xdg" / "salamander", sala_cmd=["bash", str(ROOT / "bin" / "salamander")])
    settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(settings)
    cache = app.state.schedules
    cache._swr.state = {**FAKE, "timers": [{**FAKE["timers"][0], "name": "swj.timer", "service": "swj.service", "summary": "a test job", "project": "team/demo"}], "fetchedAt": 1}
    cache._swr._next = float("inf")   # the reading is the test's own: never read again
    reading = cache._swr.state
    cache._collector = lambda: reading   # the read after a switch gives it again, never this machine's systemd
    return {"client": TestClient(app, follow_redirects=False), "mp": monkeypatch, "state": settings.sala_state_dir, "ssh": asked, "ctl": tmp_path / "ctl.log"}


def only_owner(env):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER.upper())
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)


def switch_lines(env, result):
    lines = [json.loads(l) for l in (env["state"] / "job-switch.log").read_text().splitlines()]
    return [l for l in lines if l["result"] == result]


def refused(r) -> bool:
    return r.status_code == 403 and r.text == "owner only"


def post(env, name, body, who=OWNER):
    return env["client"].post(f"/api/jobs/{name}/switch", json=body, headers={HEADER: who} if who else {})


def test_both_routes_are_the_owner_s_and_a_request_that_is_not_runs_nothing(env):
    only_owner(env)
    for who in (OTHER, None):
        h = {HEADER: who} if who else {}
        assert refused(env["client"].get("/api/jobs", headers=h))
        assert refused(env["client"].post("/api/jobs/swj/switch", json={"state": "off"}, headers=h))
    assert not (env["state"] / "job-off").exists() and not env["ctl"].exists() and env["ssh"] == []
    assert env["client"].get("/api/jobs", headers={HEADER: OWNER}).status_code == 200
    assert post(env, "swj", {"state": "off"}).status_code == 200


def test_with_no_owner_list_every_request_is_the_owner_s(env):
    assert env["client"].get("/api/jobs").status_code == 200


def test_get_jobs_lists_both_machines(env):
    r = env["client"].get("/api/jobs")
    out = r.json()
    assert r.headers["cache-control"] == "no-store"
    assert [(m["machine"], m["state"]) for m in out["machines"]] == [(MINE, "ok"), (PEER, "ok")]
    assert [(j["machine"], j["name"], j["state"]) for j in out["jobs"]] == [(MINE, "swj", "on"), (PEER, "far-job", "off")]


def test_get_jobs_carries_refreshing_while_the_server_reads_again(env):
    cache = env["client"].app.state.schedules
    got = cache._swr.state
    env["mp"].setattr(cache, "get", lambda fresh=False: {**got, "refreshing": True})
    out = env["client"].get("/api/jobs?fresh=1").json()
    assert out["refreshing"] is True and [j["name"] for j in out["jobs"]] == ["swj", "far-job"]


def test_the_other_machine_down_is_said_and_this_one_still_answers(env):
    env["mp"].setattr(JB, "run_ssh", lambda argv, timeout: (255, ""))
    out = env["client"].get("/api/jobs?fresh=1").json()
    assert [(m["machine"], m["state"]) for m in out["machines"]] == [(MINE, "ok"), (PEER, "unreachable")]
    assert [j["name"] for j in out["jobs"]] == ["swj"]


def test_get_schedules_is_what_it_was(env):
    out = env["client"].get("/api/schedules").json()
    assert [t["name"] for t in out["timers"]] == ["swj.timer"] and "machines" not in out and "state" not in out["timers"][0]


def test_switch_off_then_on_runs_the_verb_and_records_the_signed_in_owner(env):
    only_owner(env)
    r = post(env, "swj", {"state": "off"})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["state"] == "off"
    assert (env["state"] / "job-off" / "swj").is_file()
    assert "--user stop swj.timer" in env["ctl"].read_text() and "disable" not in env["ctl"].read_text()
    [row] = [j for j in env["client"].get("/api/jobs", headers={HEADER: OWNER}).json()["jobs"] if j["machine"] == MINE]
    assert (row["state"], row["next"]) == ("off", None)
    assert post(env, "swj", {"state": "on"}, who=OWNER.upper()).status_code == 200
    assert not (env["state"] / "job-off" / "swj").exists() and "--user start swj.timer" in env["ctl"].read_text()
    started, lines = switch_lines(env, "started"), switch_lines(env, "done")
    assert [(l["from"], l["to"], l["enabled"]) for l in started] == [("on", "off", True), ("off", "on", False)]
    assert [(l["switched_by"], l["name"], l["from"], l["to"], l["enabled"]) for l in lines] == [(OWNER, "swj", "on", "off", False), (OWNER, "swj", "off", "on", True)]
    assert all(l["switched_at"] and l["machine"] and l["account"] for l in lines)


def test_switching_on_does_not_answer_from_the_reading_that_found_the_timer_stopped(env):
    cache = env["client"].app.state.schedules
    running = cache._swr.state

    def mine():
        [row] = [j for j in env["client"].get("/api/jobs").json()["jobs"] if j["machine"] == MINE]
        return row["state"], row["switchable"]

    assert post(env, "swj", {"state": "off"}).status_code == 200
    cache._collector = lambda: {**running, "timers": [{**running["timers"][0], "stopped": True}]}
    assert mine() == ("off", True)
    cache._collector = lambda: running
    assert post(env, "swj", {"state": "on"}).status_code == 200
    assert mine() == ("on", True)


@pytest.mark.parametrize("sig", ["HUP", "TERM"])
@pytest.mark.parametrize("verb,call,was,to", [("off", "stop", "on", "off"), ("on", "start", "off", "on"), ("run", "start", "-", "run")])
def test_a_signal_to_the_process_group_in_the_middle_still_leaves_a_line(env, tmp_path, sig, verb, call, was, to):
    sala = ["bash", str(ROOT / "bin" / "salamander"), "job"]
    if verb == "on":
        subprocess.run([*sala, "off", "swj"], check=True, capture_output=True, timeout=60)
    stub = tmp_path / "ctl-cut"
    stub.write_text(f'#!/bin/sh\ncase "$*" in *"--user {call}"*) kill -s {sig} 0;; esac\nexit 0\n')
    stub.chmod(0o755)
    number = getattr(signal, f"SIG{sig}")
    # its own process group: the stand-in's `kill 0` reaches the command and itself, never the test run
    p = subprocess.run([*sala, verb, "swj", "--by", OWNER], env={**os.environ, "SALA_JOB_SYSTEMCTL": str(stub)}, start_new_session=True,
                       preexec_fn=lambda: signal.signal(number, signal.SIG_DFL), capture_output=True, timeout=60)
    assert p.returncode == -number
    log = env["state"] / "job-switch.log"
    last = json.loads(log.read_text().splitlines()[-1]) if log.exists() else {}
    assert [last.get(k) for k in ("switched_by", "name", "from", "to", "result")] == [OWNER, "swj", was, to, "started"]


@pytest.mark.parametrize("verb,call,said", [("off", "stop", "could not stop"), ("on", "start", "could not start"), ("run", "start", "could not start")])
def test_a_log_that_stops_taking_lines_does_not_hide_why_the_switch_failed(env, tmp_path, verb, call, said):
    sala = ["bash", str(ROOT / "bin" / "salamander"), "job"]
    if verb == "on":
        subprocess.run([*sala, "off", "swj"], check=True, capture_output=True, timeout=60)
    log, stub = env["state"] / "job-switch.log", tmp_path / "ctl-break"
    # the stand-in puts a folder where the log was, then refuses
    stub.write_text(f'#!/bin/sh\ncase "$*" in *"--user {call}"*) rm "{log}" && mkdir "{log}"; echo refused >&2; exit 1;; esac\nexit 0\n')
    stub.chmod(0o755)
    p = subprocess.run([*sala, verb, "swj"], env={**os.environ, "SALA_JOB_SYSTEMCTL": str(stub)}, capture_output=True, text=True, timeout=60)
    assert log.is_dir(), "the stand-in ran: the started line was written, the next one cannot be"
    assert p.returncode == 1 and said in p.stderr and "Traceback" not in p.stderr, p.stderr


def test_the_same_state_twice_is_the_same_answer_and_one_log_line(env):
    assert post(env, "swj", {"state": "off"}, who=None).status_code == 200
    again = post(env, "swj", {"state": "off"}, who=None)
    assert again.status_code == 200 and "already off" in again.json()["message"]
    [line] = switch_lines(env, "done")
    assert len((env["state"] / "job-switch.log").read_text().splitlines()) == 2
    assert line["switched_by"] == "owner"   # no identity at all: the owner of a single-user install


def test_a_job_that_is_not_on_this_machine_is_a_404_and_nothing_is_written_or_asked(env):
    for name in ("far-job", "nope", "..%2Fetc", "Bad Name"):
        r = post(env, name, {"state": "off"})
        assert r.status_code == 404, name
    assert not (env["state"] / "job-off").exists() and not (env["state"] / "job-switch.log").exists() and env["ssh"] == []


@pytest.mark.parametrize("body", [{"state": "pause"}, {"state": "off", "extra": 1}, {}, {"to": "off"}, ["off"], "off"])
def test_a_body_that_is_not_on_or_off_is_a_400(env, body):
    assert post(env, "swj", body).status_code == 400
    assert not (env["state"] / "job-off").exists()


def test_the_post_keeps_the_guards_of_every_post(env):
    r = env["client"].post("/api/jobs/swj/switch", content='{"state": "off"}', headers={"content-type": "text/plain"})
    assert r.status_code == 415
    r = env["client"].post("/api/jobs/swj/switch", json={"state": "off"}, headers={"origin": "https://elsewhere.example.test"})
    assert r.status_code == 403
    assert not (env["state"] / "job-off").exists()
    assert env["client"].get("/api/jobs/swj/switch").status_code == 405


def test_the_other_machines_times_are_worded_in_this_pages_zone_not_in_the_zone_it_runs_in(monkeypatch):
    """The other machine runs in UTC and this page shows Asia/Seoul: a run whose date differs between the two (the last at 05:00 on the 2nd in Seoul, 20:00 on the 1st
    in UTC) must read the Seoul way, and so must the next run and the schedule's own hour. The stand-in for ssh runs the command's own environment words."""
    import re
    from datetime import datetime, timezone
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    last_at = datetime(2030, 1, 1, 20, 0, tzinfo=timezone.utc).timestamp()
    next_at = datetime(2030, 1, 2, 11, 0, tzinfo=timezone.utc).timestamp()

    def remote(argv, timeout):
        m = re.search(r"\bSALA_TZ=(\S+)", argv[-1])
        monkeypatch.setenv("SALA_TZ", m.group(1) if m else "UTC")   # what that shell would run in: its own UTC unless the command carries the zone
        try:
            plain, parts = SCH.read_schedule(["OnCalendar=*-*-* 11:00:00 UTC"])
            reading = {"timers": [{"name": "far-job.timer", "scope": "user", "plain": plain, "plain_parts": parts, "next": SCH.zone_time(next_at),
                                   "record": {"result": "ok", "summary": "", "start": SCH.zone_time(last_at)}}]}
            return 0, json.dumps({"machine": PEER, "state": "ok", "jobs": JB.job_rows(reading, Path("/nonexistent"), PEER)})
        finally:
            monkeypatch.setenv("SALA_TZ", "Asia/Seoul")

    [row] = JB.peer_answer(PEER, remote)["jobs"]
    assert row["last"]["when"] == SCH.when_text(last_at) and "Jan 2nd 20:00" not in row["last"]["when"] and "05:00" in row["last"]["when"], row["last"]
    assert row["next"]["iso"].endswith("+09:00") and row["next"]["when"] == SCH.when_text(next_at) and "20:00" in row["next"]["when"], row["next"]
    assert "20:00" in row["schedule"], row["schedule"]


# ---- one row a job name, the board of each row ---------------------------------------------------------------------------------------

def row(machine, name="job-a", **kw):
    r = {"name": name, "use": "", "use_ko": "", "machine": machine, "state": "on", "switchable": machine == MINE, "held": False, "lane": "api", "owner": "team/demo",
         "group": None, "schedule": "every day at 03:00", "plain_parts": None, "next": {"when": "x", "iso": "2030-01-02T03:00:00+09:00"}, "last": None}
    r.update(kw)
    return r


def arranged(rows, table=None, allowed=None, monkeypatch=None):
    return JB.arrange({"machines": [], "jobs": rows, "groups": []}, table or {}, allowed)["jobs"]


@pytest.fixture
def here(monkeypatch):
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)


def test_crontab_lines_that_only_share_a_program_name_stay_two_rows_and_the_same_line_is_one(here):
    def line(machine, command):
        return row(machine, "cron-tidy.sh", kind="cron", use=command, schedule="0 4 * * *", switchable=False)
    two = arranged([line(MINE, "/opt/a/tidy.sh"), line(PEER, "/opt/b/tidy.sh --deep")])
    assert [(r["machine"], r["use"], r["machines"]) for r in two] == [(MINE, "/opt/a/tidy.sh", [MINE]), (PEER, "/opt/b/tidy.sh --deep", [PEER])]
    [one] = arranged([line(MINE, "/opt/a/tidy.sh"), line(PEER, "/opt/a/tidy.sh")])
    assert one["machines"] == [MINE, PEER]


def test_a_standby_copy_beside_an_enabled_one_is_a_leftover_and_the_row_is_the_running_copy_s(here):
    standby = row(MINE, held=True, next=None, last={"result": "ok", "summary": "", "when": "old"})
    running = row(PEER, last={"result": "failed", "summary": "disk", "when": "new"})
    for rows in ([standby, running], [running, standby]):
        [one] = arranged(rows)
        assert (one["machine"], one["machines"], one["state"], one["held"]) == (PEER, [PEER], "on", False)
        assert one["last"]["result"] == "failed" and one["next"] == running["next"]
        assert one["switchable"] is False and [c["machine"] for c in one["copies"]] == [PEER]


def test_two_copies_that_both_run_are_one_row_listing_both_machines_with_this_machines_first(here):
    [one] = arranged([row(PEER), row(MINE)])
    assert (one["machine"], one["machines"], one["switchable"]) == (MINE, [PEER, MINE], True)


def test_a_switched_off_copy_never_names_a_row_that_runs_elsewhere_and_an_off_job_is_off_on_both(here):
    there = row(PEER)
    for rows in ([row(MINE, state="off", next=None), there], [there, row(MINE, state="off", next=None)]):
        [one] = arranged(rows)
        assert (one["machine"], one["state"], one["machines"], one["next"]) == (PEER, "on", [PEER], there["next"])
        assert [(c["machine"], c["state"]) for c in one["copies"]] == [(PEER, "on")]
    [off] = arranged([row(MINE, state="off", next=None), row(PEER, state="off", next=None)])
    assert (off["machine"], off["state"], off["machines"], off["next"]) == (MINE, "off", [MINE, PEER], None)


def test_a_job_that_every_copy_holds_back_stays_a_held_row_and_a_job_held_beside_a_running_copy_never_is(here):
    [one] = arranged([row(MINE, held=True), row(PEER, held=True)])
    assert (one["held"], one["state"], one["machines"]) == (True, "on", [MINE, PEER])
    [two] = arranged([row(MINE, held=True), row(PEER)])
    assert two["held"] is False


def test_a_job_with_no_copy_here_shows_the_other_machines_switch_state_and_its_switch(here):
    [one] = arranged([row(PEER, state="off", next=None)])
    assert (one["machine"], one["state"], one["switchable"]) == (PEER, "off", False)
    assert arranged([row(PEER, switchable=True)])[0]["switchable"] is True


def test_a_failed_run_on_either_machine_reaches_the_row_with_the_machine_it_failed_on(here):
    ok, bad = {"result": "ok", "summary": "", "when": "a"}, {"result": "failed", "summary": "disk", "when": "b"}
    [one] = arranged([row(MINE, last=ok), row(PEER, last=bad)])
    assert [(c["machine"], c["last"]) for c in one["copies"]] == [(MINE, ok), (PEER, bad)]


def test_each_row_has_the_board_of_its_name_whatever_machine_it_came_from(here):
    rows = arranged([row(MINE, "job-a"), row(PEER, "job-b"), row(PEER, "job-c"), row(MINE, "job-d")], {"job-a": "board-a", "job-b": "board-b", "job-c": "board-c"})
    assert {r["name"]: r["board"] for r in rows} == {"job-a": "board-a", "job-b": "board-b", "job-c": "board-c", "job-d": ""}


def test_boards_of_gives_the_owner_every_board_of_the_table_and_the_rows_with_none(here):
    table = {"job-a": "board-a", "job-b": "board-b"}
    assert JB.boards_of("owner@example.test", table) == {"board-a", "board-b", ""}
    rows = [row(MINE, "job-a"), row(MINE, "job-b"), row(PEER, "job-z")]
    assert [r["name"] for r in arranged(rows, table, JB.boards_of("owner@example.test", table))] == ["job-a", "job-b", "job-z"]
    assert [r["name"] for r in arranged(rows, table, {"board-b"})] == ["job-b"], "a user of one board sees that board's jobs only"


def test_the_board_table_is_read_by_name_beside_the_group_table(tmp_path, monkeypatch):
    conf = tmp_path / "xdg" / "salamander"
    conf.mkdir(parents=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert SCH.job_boards() == {}, "no file: no board"
    (conf / "job-boards.tsv").write_text("# a comment\njob-a\tboard-a\njob-b.timer\tboard-b\n\njob-c\njob-a\tboard-z\n  job-d \t board-c \n", encoding="utf-8")
    assert SCH.job_boards() == {"job-a": "board-a", "job-b": "board-b", "job-d": "board-c"}, "exact names, the first line of a name wins, a line with no board is dropped"
    (conf / "job-boards.tsv").write_bytes(b"\xff\xfe not utf-8")
    assert SCH.job_boards() == {}


# ---- a job's runs on the second machine --------------------------------------------------------------------------------------------

RUNS = [{"start": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+09:00"}, "seconds": 36, "result": "ok", "summary": "", "reason": "", "source": "record"}]


def test_the_runs_of_a_job_on_the_second_machine_are_read_over_ssh_with_a_command_that_only_reads():
    seen = []

    def run(argv, timeout):
        seen.append((argv, timeout))
        return 0, json.dumps({"job": "job-a", "runs": RUNS})

    got = JB.peer_runs(PEER, "job-a", run)
    [(argv, timeout)] = seen
    assert got == {"state": "ok", "runs": RUNS}
    assert argv[0] == "ssh" and "BatchMode=yes" in argv and argv[-2] == PEER and argv[-1].endswith(" --runs job-a") and timeout == JB.PEER_TIMEOUT == 15.0
    assert not any(w in argv[-1] for w in ("job on", "job off", "systemctl", "rm ", ">", "sudo"))


@pytest.mark.parametrize("rc,out,state", [(255, "", "unreachable"), (0, "not json", "unreadable"), (1, "", "unreadable"), (0, '{"runs": "x"}', "unreadable"), (0, '{"runs": [3]}', "unreadable")])
def test_runs_that_do_not_come_are_a_state_never_an_error(rc, out, state):
    got = JB.peer_runs(PEER, "job-a", lambda argv, timeout: (rc, out))
    assert got["state"] == state and got["runs"] == [] and got["reason"]


def test_runs_ask_nobody_for_no_host_a_bad_host_or_a_name_that_could_be_a_command():
    def never(argv, timeout):
        raise AssertionError("ssh must not run")

    assert JB.peer_runs("", "job-a", never)["state"] == "off"
    assert JB.peer_runs("-oProxyCommand=x", "job-a", never)["state"] == "unreadable"
    for name in ("a; rm -rf x", "$(x)", "A B", "../x", "-x", ""):
        assert JB.peer_runs(PEER, name, never)["state"] == "unreadable", name


def test_the_runs_are_kept_a_short_while_a_job_and_fresh_asks_again():
    calls, now = [], [100.0]

    def run(argv, timeout):
        calls.append(argv[-1])
        return 0, json.dumps({"runs": RUNS})

    cache = JB.PeerRuns(run=run, host=lambda: PEER, clock=lambda: now[0])
    cache.get("job-a"), cache.get("job-a"), cache.get("job-b")
    assert len(calls) == 2
    cache.get("job-a", fresh=True)
    assert len(calls) == 3
    now[0] += JB.PEER_TTL + 1
    cache.get("job-a")
    assert len(calls) == 4


def test_the_command_the_second_machine_runs_for_runs_prints_them_and_writes_nothing(tmp_path):
    state = tmp_path / "state"
    (state / "job-runs").mkdir(parents=True)
    (state / "job-runs" / "job-a.jsonl").write_text(json.dumps({"job": "job-a", "start": 1893553200, "end": 1893553236, "result": "ok", "exit": 0, "summary": "did it"}) + "\n")
    before = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*"))
    env = {"PATH": str(tmp_path / "no-bin"), "HOME": str(tmp_path / "home"), "SALA_WEB_SALA_STATE": str(state), "SALA_CONFIG": str(tmp_path / "no-config"),
           "PYTHONPATH": str(ROOT / "web" / "src")}
    ok = subprocess.run([sys.executable, "-m", "sala_web.jobs", "--runs", "job-a"], capture_output=True, text=True, timeout=60, env=env, cwd=tmp_path)
    assert ok.returncode == 0, ok.stderr
    got = json.loads(ok.stdout)
    assert got["job"] == "job-a" and isinstance(got["runs"], list) and got["runs"][0]["result"] == "ok"
    bad = subprocess.run([sys.executable, "-m", "sala_web.jobs", "--runs", "no-such-job"], capture_output=True, text=True, timeout=60, env=env, cwd=tmp_path)
    assert bad.returncode == 1 and json.loads(bad.stdout)["runs"] == []
    assert sorted(x.relative_to(tmp_path).as_posix() for x in tmp_path.rglob("*")) == before


# ---- the routes, with the board table ----------------------------------------------------------------------------------------------

def test_get_jobs_names_each_job_s_board_and_a_job_on_both_machines_is_one_row(env, tmp_path):
    conf = tmp_path / "home" / ".config" / "salamander"
    conf.mkdir(parents=True)
    env["mp"].setenv("XDG_CONFIG_HOME", str(tmp_path / "home" / ".config"))
    (conf / "job-boards.tsv").write_text("swj\tboard-a\nfar-job\tboard-b\n", encoding="utf-8")
    env["mp"].setattr(JB.socket, "gethostname", lambda: MINE)
    theirs = [{**THEIRS[0], "name": "swj", "state": "on", "held": False}, THEIRS[0]]
    env["mp"].setattr(JB, "run_ssh", lambda argv, timeout: (0, json.dumps({"machine": PEER, "state": "ok", "jobs": theirs})))
    out = env["client"].get("/api/jobs?fresh=1").json()
    assert sorted((j["name"], j["board"]) for j in out["jobs"]) == [("far-job", "board-b"), ("swj", "board-a")]
    [swj] = [j for j in out["jobs"] if j["name"] == "swj"]
    assert swj["machines"] == [MINE, PEER] and swj["machine"] == MINE


def test_the_runs_of_a_job_of_a_board_the_viewer_does_not_have_are_refused(env, tmp_path):
    conf = tmp_path / "home" / ".config" / "salamander"
    conf.mkdir(parents=True)
    env["mp"].setenv("XDG_CONFIG_HOME", str(tmp_path / "home" / ".config"))
    (conf / "job-boards.tsv").write_text("swj\tboard-a\nfar-job\tboard-b\n", encoding="utf-8")
    env["mp"].setattr(JB, "boards_of", lambda email, table: {"board-a"})
    env["mp"].setattr(JB, "run_ssh", lambda argv, timeout: env["ssh"].append(argv) or (0, json.dumps({"runs": RUNS})))
    assert env["client"].get("/api/jobs/far-job/runs").status_code == 404
    assert env["ssh"] == [], "the other machine is not asked"
    assert env["client"].get("/api/jobs/swj/runs").status_code == 200


def test_get_jobs_runs_is_the_owners_and_reads_the_second_machine_only(env):
    only_owner(env)
    for who in (OTHER, None):
        assert refused(env["client"].get("/api/jobs/far-job/runs", headers={HEADER: who} if who else {}))
    assert env["ssh"] == []
    env["mp"].setattr(JB, "run_ssh", lambda argv, timeout: env["ssh"].append(argv) or (0, json.dumps({"runs": RUNS})))
    r = env["client"].get("/api/jobs/far-job/runs", headers={HEADER: OWNER})
    assert r.status_code == 200 and r.json() == {"state": "ok", "runs": RUNS} and r.headers["cache-control"] == "no-store"
    assert env["ssh"][0][-1].endswith(" --runs far-job")
    assert env["client"].get("/api/jobs/Bad%20Name/runs", headers={HEADER: OWNER}).status_code == 404
    assert len(env["ssh"]) == 1


# ---- the views and tabs: the job records (jobrecords.py) -----------------------------------------------------------------------------

def record(name, cls="user", trigger="repeating", state="enabled", machine=MINE, account="demo"):
    return {"machine": machine, "account": account, "name": name, "class": cls, "trigger": trigger, "board": "board-a", "member": "", "runs_as": "",
            "schedule": "", "state": state, "description": "an invented job"}


def placed(tmp_path, monkeypatch, rows, records, state="ok"):
    monkeypatch.setenv("SALA_WEB_MACHINE", MINE)
    monkeypatch.setattr(JB, "machine_name", lambda: MINE)
    out = JB.arrange({"machines": [], "jobs": rows, "groups": []}, {}, None)
    got = JR.place(out, (state, records, False), {}, None, {"timers": []}, tmp_path)
    return got, {j["name"]: (j["view"], j["tab"]) for j in got["jobs"]}


def unit(name, **more):
    return {"name": name, "use": "", "machine": MINE, "state": "on", "switchable": True, "schedule": "daily", **more}


@pytest.mark.parametrize("cls,trigger,state,view,tab", [
    ("user", "repeating", "enabled", "mine", "recurring"),
    ("operations", "repeating", "enabled", "mine", "recurring"),
    ("user", "on-demand", "enabled", "mine", "condition"),
    ("user", "one-off", "enabled", "mine", "oneoff"),
    ("user", "one-off", "archived", "mine", "history"),
    ("server", "repeating", "enabled", "server", "recurring"),
    ("server", "on-demand", "enabled", "server", "condition"),
    ("server", "one-off", "enabled", "server", "oneoff"),
    ("server", "one-off", "archived", "server", "history"),
])
def test_a_job_with_a_timer_is_under_the_view_and_tab_its_record_says(tmp_path, monkeypatch, cls, trigger, state, view, tab):
    got, where = placed(tmp_path, monkeypatch, [unit("j")], [record("j", cls, trigger, state)])
    assert where == {"j": (view, tab)} and len(got["jobs"]) == 1


def test_a_job_with_no_record_is_a_recurring_job_of_mine_and_a_crontab_line_takes_no_record(tmp_path, monkeypatch):
    rows = [unit("plain"), unit("cron-one", kind="cron", switchable=False)]
    got, where = placed(tmp_path, monkeypatch, rows, [record("cron-one", "server")])
    assert where["plain"] == where["cron-one"] == ("mine", "recurring")


def test_a_finished_and_a_condition_job_with_no_timer_are_view_only_rows(tmp_path, monkeypatch):
    records = [record("done", trigger="one-off", state="archived", machine=PEER), record("watcher", trigger="on-demand", state="disabled"),
               record("gone-timer")]   # a repeating record with no timer is not listed
    got, where = placed(tmp_path, monkeypatch, [], records)
    assert where == {"done": ("mine", "history"), "watcher": ("mine", "condition")}
    rows = {j["name"]: j for j in got["jobs"]}
    assert all(j["readonly"] and not j["switchable"] for j in got["jobs"])
    assert rows["done"]["machine"] == PEER and rows["done"]["copies"][0]["readonly"]
    assert rows["watcher"]["state"] == "off" and not rows["watcher"]["copies"][0]["readonly"], "this machine's runs can be read"


def test_a_finished_job_of_this_machine_shows_its_last_run(tmp_path, monkeypatch):
    monkeypatch.setattr(JB, "runs_answer", lambda name, reading, state_dir: {"runs": [{"result": "ok", "summary": "done", "start": {"when": "today 03:00"}}]})
    got, _ = placed(tmp_path, monkeypatch, [], [record("done", trigger="one-off", state="archived")])
    assert got["jobs"][0]["last"] == {"result": "ok", "summary": "done", "when": "today 03:00"}


def vm_copy(name="job-a", **kw):
    return row("team-vm", name, **{"vm": True, "aliases": ["team-vm", "vm-a"], "readonly": True,
                                   "switchable": False, **kw})


def test_a_vm_s_copy_takes_over_a_row_only_where_the_records_place_the_job_on_that_vm(here):
    leftover = row(MINE, state="off", next=None)
    rows = JB.arrange({"machines": [], "jobs": [leftover, vm_copy()], "groups": []}, {}, None,
                      [record("job-a", machine="vm-a")])["jobs"]
    assert [(r["name"], r["machines"], r["state"]) for r in rows] == [("job-a", ["team-vm"], "on")]
    # with no record the VM's word hides, renames and takes over nothing: two rows, this machine's as it was
    for records in ([], [record("job-a", machine=PEER)], [record("other", machine="vm-a")]):
        rows = JB.arrange({"machines": [], "jobs": [leftover, vm_copy()], "groups": []}, {}, None, records)["jobs"]
        assert [(r["machine"], r["state"], r["switchable"]) for r in rows] == [(MINE, "off", True),
            ("team-vm", "on", False)], records


def test_with_nothing_running_the_vm_s_copy_names_the_row(here):
    [one] = JB.arrange({"machines": [], "jobs": [row(MINE, state="off"), vm_copy(state="off")], "groups": []}, {}, None,
                       [record("job-a", machine="vm-a", state="disabled")])["jobs"]
    assert (one["machine"], one["machines"]) == ("team-vm", ["team-vm"])


def test_a_recurring_job_recorded_on_a_vm_whose_list_was_not_read_is_a_view_only_row(here):
    unread = [{"machine": "team-vm", "aliases": ["team-vm", "vm-a"]}]
    out = {"machines": [], "groups": [], "unread": unread,
           "jobs": [row(MINE, "job-a", state="off"), row(MINE, "job-b")]}
    records = [record("job-a", machine="vm-a"), record("job-b", machine="vm-a"), record("job-c", machine="vm-a"),
               record("job-d", machine="vm-a", state="disabled"), record("job-e", machine="another-box")]
    got = JR.stand_ins(out, records)
    assert "unread" not in got
    rows = {r["name"]: r for r in JB.arrange(got, {}, None, records)["jobs"]}
    assert sorted(rows) == ["job-a", "job-b", "job-c"]
    assert (rows["job-a"]["machine"], rows["job-a"]["state"], rows["job-a"]["readonly"]) == ("team-vm", "on", True)
    assert rows["job-b"]["machines"] == [MINE], "a list that runs it is the word"
    assert rows["job-c"]["machines"] == ["team-vm"]
    placed_rows = JR.place(JB.arrange(got, {}, None, records), ("ok", records, False),
                           {}, None, {"timers": []}, Path("/nonexistent"))["jobs"]
    assert not any("aliases" in r or any("aliases" in c for c in r["copies"]) for r in placed_rows)


@pytest.mark.parametrize("held,stopped,state", [(False, True, "off"), (False, False, "on"), (True, False, "on")])
def test_a_timer_stopped_by_hand_reads_as_off_without_the_marker_and_has_no_switch(tmp_path, held, stopped, state):
    timer = {**FAKE["timers"][0], "scope": "user", "held": held, "stopped": stopped}
    [r] = JB.job_rows({"timers": [timer]}, tmp_path, MINE)
    assert (r["state"], r["switchable"]) == (state, not stopped)


def test_the_records_lines_are_read_and_anything_else_is_refused():
    line = "\t".join([MINE, "demo", "j", "server", "one-off", "-", "-", "-", "daily", "archived", "-"])
    [r] = JR.parse(line + "\n")
    assert (r["class"], r["trigger"], r["state"], r["board"], r["description"]) == ("server", "one-off", "archived", "", "")
    assert JR.parse("no job is recorded\n") == []
    with pytest.raises(ValueError):
        JR.parse("usage: client.py get jobs\n")


def test_the_records_are_answered_at_once_and_a_failed_read_keeps_the_ones_before(monkeypatch):
    monkeypatch.setenv("SALA_WEB_JOB_RECORDS_CMD", "read-records")
    line = "\t".join([MINE, "demo", "j", "user", "repeating", "-", "-", "-", "daily", "enabled", "-"])
    answers, work, now = [(0, line), (1, "")], [], [0.0]
    records = JR.Records(run=lambda argv: answers.pop(0), spawn=work.append, clock=lambda: now[0])
    assert records.get() == ("pending", [], True)
    work.pop()()
    assert records.get()[0] == "ok" and records.get()[1][0]["name"] == "j" and not work
    now[0] = JR.TTL
    assert records.get()[2] is True
    work.pop()()
    state, kept, running = records.get()
    assert (state, [r["name"] for r in kept], running) == ("unreadable", ["j"], False)
    monkeypatch.setenv("SALA_WEB_JOB_RECORDS_CMD", "")
    assert records.get() == ("off", [], False)


def test_the_read_uses_the_jobs_sign_in_and_no_session_pass(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("STACKSHOT_CLIENT_PASS", "invented")
    monkeypatch.delenv("STACKSHOT_CONFIG", raising=False)
    env = JR.sign_in_env()
    assert "STACKSHOT_CLIENT_PASS" not in env and "STACKSHOT_CONFIG" not in env
    config = tmp_path / ".config" / "stackshot" / "jobs" / "stackshot.toml"
    config.parent.mkdir(parents=True)
    config.write_text("")
    assert JR.sign_in_env()["STACKSHOT_CONFIG"] == str(config)


def test_get_jobs_places_each_row_and_says_when_the_records_could_not_be_read(env, tmp_path):
    line = "\t".join([MINE, "demo", "swj", "server", "repeating", "-", "-", "-", "daily", "enabled", "-"])
    fake = tmp_path / "records.py"
    fake.write_text(f"print({line!r})")
    env["mp"].setenv("SALA_WEB_JOB_RECORDS_CMD", f"{sys.executable} {fake}")

    def read():
        for _ in range(200):
            out = env["client"].get("/api/jobs").json()
            if out.get("records") != "pending":
                return out
            time.sleep(0.02)
        raise AssertionError("the records never arrived")

    out = read()
    [swj] = [j for j in out["jobs"] if j["name"] == "swj"]
    assert (swj["view"], swj["tab"]) == ("server", "recurring") and "records" not in out
    fake.write_text("raise SystemExit(1)")
    env["client"].get("/api/jobs?fresh=1")
    for _ in range(200):
        out = env["client"].get("/api/jobs").json()
        if out.get("records") == "unreadable":
            break
        time.sleep(0.02)
    assert out["records"] == "unreadable"


def test_a_viewer_of_one_board_gets_no_record_row_of_another(env, tmp_path):
    conf = tmp_path / "home" / ".config" / "salamander"
    conf.mkdir(parents=True)
    env["mp"].setenv("XDG_CONFIG_HOME", str(tmp_path / "home" / ".config"))
    (conf / "job-boards.tsv").write_text("swj\tboard-b\nnear-done\tboard-a\nfar-done\tboard-b\n", encoding="utf-8")
    env["mp"].setattr(JB, "boards_of", lambda email, table: {"board-a"})
    # swj has a timer on a board the viewer lacks; unlisted-done has no line in the table, so no board, whatever its record says
    records = [("near-done", MINE), ("far-done", "farbox"), ("unlisted-done", "otherbox"), ("swj", MINE)]
    lines = ["\t".join([machine, "demo", name, "user", "one-off", "board-a" if name != "far-done" else "board-b", "-", "-", "daily", "archived", "-"])
             for name, machine in records]
    fake = tmp_path / "records.py"
    fake.write_text(f"print({chr(10).join(lines)!r})")
    env["mp"].setenv("SALA_WEB_JOB_RECORDS_CMD", f"{sys.executable} {fake}")
    for _ in range(200):
        out = env["client"].get("/api/jobs").json()
        if out.get("records") != "pending":
            break
        time.sleep(0.02)
    assert [(j["name"], j["board"]) for j in out["jobs"]] == [("near-done", "board-a")]
    assert "farbox" not in json.dumps(out) and "otherbox" not in json.dumps(out)


def test_a_walled_job_is_switchable_and_its_state_is_the_appliers_off_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_WALL_STATE_DIR", str(tmp_path / "walls"))
    walled = {**FAKE["timers"][0], "scope": "system", "walled": True, "name": "walled-thing.timer", "held": True}
    mark_off(tmp_path, "walled-thing")   # the user switch's marker says nothing about a walled job
    row = JB.job_rows({"timers": [walled]}, tmp_path, MINE)[0]
    assert (row["walled"], row["switchable"], row["state"], row["held"]) == (True, True, "on", True)
    (tmp_path / "walls" / "off").mkdir(parents=True)
    (tmp_path / "walls" / "off" / "walled-thing").write_text("")
    row = JB.job_rows({"timers": [walled]}, tmp_path, MINE)[0]
    assert (row["state"], row["next"], row["held"]) == ("off", None, False)
