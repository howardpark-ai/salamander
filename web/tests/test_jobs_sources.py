"""The Jobs page's read-only sources (jobsources.py): Windows scheduled tasks and a second user's status file.

Held, no real ssh and no thread: the parsers, the rows they make, the merge key of `arrange` and what an unreachable machine shows.
All names are invented.
"""

from __future__ import annotations

import base64
import fcntl
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from starlette.responses import JSONResponse

from sala_web import jobs as JB
from sala_web import jobsources as JS
from sala_web import vmhosts as VM
from helpers_schedules import FAKE
from test_i18n import EN, KO

MINE, PEER, WIN = "this-box", "peer-box", "win-box"
NOW = datetime(2030, 1, 7, 3, 0, tzinfo=timezone.utc).timestamp()   # Monday 12:00 in Seoul
NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"


@pytest.fixture(autouse=True)
def locked(tmp_path):
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("SALA_CONFIG", "/dev/null")
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    for k in ("SALA_JOBS_PEER", "SALA_FLEET_HOSTS", "SALA_JOBS_WINDOWS_HOSTS", "SALA_JOBS_STATUS_FILE"):
        monkeypatch.delenv(k, raising=False)


def xml(triggers: str, description: str = "") -> str:
    return (f'<?xml version="1.0" encoding="UTF-16"?><Task version="1.2" xmlns="{NS}"><RegistrationInfo><Description>{description}</Description></RegistrationInfo>'
            f"<Triggers>{triggers}</Triggers></Task>")


DAILY = "<CalendarTrigger><StartBoundary>2030-01-01T08:30:00</StartBoundary><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger>"


def task(name, **kw):
    t = {"name": name, "path": "\\", "state": "Ready", "next": NOW + 3600, "last": NOW - 3600, "result": 0, "offset": 540, "xml": xml(DAILY, "Copies the notes")}
    t.update(kw)
    return t


def rows(tasks, table=None):
    table = table if table is not None else {t["name"]: "board-a" for t in tasks}
    return {r["name"]: r for r in JS.windows_rows(JS.parse_windows(json.dumps(tasks)), WIN, table, NOW)}


# ---- Windows tasks ----------------------------------------------------------------------------------------------------

def test_a_task_is_a_read_only_row_and_only_the_tasks_the_board_table_names_show():
    got = rows([task("Note Copy"), task("SomeUpdater")], {"Note Copy": "board-a"})
    assert list(got) == ["Note Copy"]
    r = got["Note Copy"]
    assert (r["machine"], r["state"], r["switchable"], r["readonly"], r["use"]) == (WIN, "on", False, True, "Copies the notes")
    assert r["last"] == {"result": "ok", "summary": "", "when": "today 11:00"}
    assert r["next"]["when"] == "today 13:00"
    assert r["schedule"] == "every day at 08:30" and r["plain_parts"] == [{"kind": "days", "days": [0, 1, 2, 3, 4, 5, 6], "times": ["08:30"]}]


def test_a_disabled_task_is_off_with_no_next_run():
    r = rows([task("a", state="Disabled")])["a"]
    assert (r["state"], r["next"]) == ("off", None)


@pytest.mark.parametrize("kw,result", [
    ({"result": 1}, "failed"), ({"result": 2147946720}, "failed"), ({"result": 267014}, "stopped"), ({"result": 267015}, None), ({"result": 267016}, None),
    ({"state": "Running", "result": 2147946720}, "running"), ({"state": "Running", "result": 267009}, "running"), ({"state": "Running", "result": None, "last": None}, "running"),
    ({"result": 267011, "last": 943920000}, None), ({"result": None, "last": None}, None),
])
def test_the_latest_result_of_a_task(kw, result):
    last = rows([task("a", **kw)])["a"]["last"]
    assert (last and last["result"]) == result


def test_a_running_task_says_when_its_run_began_and_a_stopped_one_is_no_failure():
    assert rows([task("a", state="Running")])["a"]["last"] == {"result": "running", "summary": "", "when": "today 11:00"}
    assert rows([task("a", state="Disabled", result=267014)])["a"]["last"] == {"result": "stopped", "summary": "", "when": "today 11:00"}


@pytest.mark.parametrize("previous,expected", [
    ({"result": "failed", "summary": "exit 1", "start": {"when": "yesterday 12:00", "epoch": NOW - 86400}}, ("failed", "yesterday 12:00", NOW - 86400)),
    (None, ("running", "today 11:59", NOW - 60)),
])
def test_a_running_unit_shows_its_last_finished_run_else_says_it_runs(tmp_path, previous, expected):
    timer = {"name": "a.timer", "scope": "user", "record": None, "previous": previous, "result": {"state": "running", "text": "running now"},
             "last": {"when": "today 11:59", "epoch": NOW - 60}}
    [r] = JB.job_rows({"timers": [timer]}, tmp_path, MINE, epochs=True)
    assert (r["last"]["result"], r["last"]["when"], r["last"]["epoch"]) == expected
    [r] = JS.status_rows(JS.parse_status(json.dumps(JB.status_doc({"timers": [timer]}, tmp_path, NOW))), NOW)
    assert (r["last"]["result"], r["last"]["epoch"]) == (expected[0], expected[2])


@pytest.mark.parametrize("triggers,words", [
    ("", "on demand"),
    ("<LogonTrigger/>", "at sign-in"),
    ("<BootTrigger/>", "at startup"),
    ("<EventTrigger/>", "on an event"),
    ("<TimeTrigger><StartBoundary>2030-01-01T00:00:00</StartBoundary><Repetition><Interval>PT5M</Interval></Repetition></TimeTrigger>", "every 5 min"),
    ("<CalendarTrigger><StartBoundary>2030-01-01T06:00:00+00:00</StartBoundary><ScheduleByWeek><WeeksInterval>1</WeeksInterval><DaysOfWeek><Sunday/></DaysOfWeek></ScheduleByWeek></CalendarTrigger>", "every Sunday at 15:00"),
    ("<CalendarTrigger><StartBoundary>2030-01-01T20:00:00+00:00</StartBoundary><ScheduleByWeek><DaysOfWeek><Sunday/></DaysOfWeek></ScheduleByWeek></CalendarTrigger>", "every Monday at 05:00"),
    ("<CalendarTrigger><StartBoundary>2030-01-01T09:00:00</StartBoundary><ScheduleByDay><DaysInterval>3</DaysInterval></ScheduleByDay></CalendarTrigger>", "every 3 days at 09:00"),
    ("<CalendarTrigger><StartBoundary>2030-01-01T09:00:00</StartBoundary><ScheduleByMonth><DaysOfMonth><Day>2</Day></DaysOfMonth></ScheduleByMonth></CalendarTrigger>", "on the 2nd of every month at 09:00"),
    ("<CalendarTrigger><Enabled>false</Enabled><StartBoundary>2030-01-01T09:00:00</StartBoundary><ScheduleByDay/></CalendarTrigger><LogonTrigger/>", "at sign-in"),
])
def test_a_task_s_schedule_in_plain_words(triggers, words):
    assert rows([task("a", xml=xml(triggers))])["a"]["schedule"] == words


def test_one_task_name_in_two_folders_of_a_machine_stays_two_named_copies():
    got = JS.windows_rows(JS.parse_windows(json.dumps([task("a"), task("a", path="\\more\\", result=1)])), WIN, {"a": "board-a"}, NOW)
    assert sorted(r["machine"] for r in got) == [f"{WIN} (\\)", f"{WIN} (\\more\\)"]


@pytest.mark.parametrize("text", ["", "not json", '{"name": "a"}', "[3]"])
def test_output_that_is_no_task_list_is_refused(text):
    with pytest.raises(ValueError):
        JS.parse_windows(text)


def test_the_windows_command_only_reads():
    argv = JS.windows_argv(WIN)
    assert argv[0] == "ssh" and "BatchMode=yes" in argv and WIN in argv
    script = base64.b64decode(argv[-1].split()[-1]).decode("utf-16-le")
    assert "Get-ScheduledTask" in script
    for word in ("Set-", "Register-", "Unregister-", "Start-", "Stop-", "Enable-", "Disable-", "New-", "Remove-", "Out-File"):
        assert word not in script


# ---- the second user's status file ------------------------------------------------------------------------------------

def doc(written=NOW - 60, **job):
    j = {"name": "sala-watch", "use": "Run the watchdog", "machine": PEER, "state": "on", "switchable": True, "schedule": "every 2 min",
         "next": {"epoch": NOW + 120, "when": "stale words", "iso": "x"}, "last": {"result": "failed", "summary": "exit 1", "when": "stale words", "epoch": NOW - 86400}}
    j.update(job)
    return {"format": 1, "written": written, "machine": PEER, "user": "second", "jobs": [j]}


def test_a_status_file_row_is_read_only_named_by_machine_and_user_and_worded_now():
    [r] = JS.status_rows(JS.parse_status(json.dumps(doc())), NOW)
    assert (r["machine"], r["user"], r["switchable"], r["readonly"], r["stale"]) == (f"{PEER} (second)", "second", False, True, False)
    assert (r["next"]["when"], r["last"]["when"]) == ("today 12:02", "yesterday 12:00")


def test_a_status_file_older_than_the_limit_is_marked_not_reached():
    [r] = JS.status_rows(JS.parse_status(json.dumps(doc(written=NOW - JS.STATUS_MAX_AGE - 1))), NOW)
    assert r["stale"] is True


@pytest.mark.parametrize("text", ["", "nope", "[]", '{"format": 2, "written": 1, "machine": "a", "user": "b", "jobs": []}',
                                  '{"format": 1, "written": "x", "machine": "a", "user": "b", "jobs": []}',
                                  '{"format": 1, "written": 1, "machine": "a", "user": "b", "jobs": [{"state": "on"}]}'])
def test_a_file_of_another_shape_is_refused(text):
    with pytest.raises(ValueError):
        JS.parse_status(text)


def test_the_collector_writes_the_file_it_reads_user_jobs_only_and_readable_by_its_group(tmp_path, monkeypatch):
    system = {**FAKE["timers"][0], "scope": "system", "name": "root-thing.timer"}
    monkeypatch.setattr(JB.SCH, "collect", lambda **kw: {**FAKE, "timers": [*FAKE["timers"], system]})
    monkeypatch.setenv("SALA_STATE_DIR", str(tmp_path / "state"))
    out = tmp_path / "jobs.json"
    monkeypatch.setattr(sys, "argv", ["jobs", "--status", str(out)])
    assert JB.main() == 0
    assert out.stat().st_mode & 0o777 == 0o640
    got = JS.parse_status(out.read_text())
    names = [j["name"] for j in got["jobs"]]
    assert "sala-watch" in names and "root-thing" not in names
    assert all(isinstance(j["last"]["epoch"], (int, float)) for j in got["jobs"] if j["last"] and j["last"]["when"])   # a run with no time on record has none to word
    assert [p.name for p in tmp_path.iterdir() if p.name != "state" and p.name != "xdg"] == ["jobs.json"]
    # what the collector writes is what the page shows: checking the file's values drops none of the collector's own
    for before, after in zip(got["jobs"], JS.status_rows(got, got["written"]), strict=True):
        for k in ("name", "use", "use_ko", "schedule", "plain_parts", "flags", "flow", "lane", "owner", "kind", "held", "lane_note"):
            assert after[k] == before[k], (before["name"], k)


# ---- the file is another user's: a bad value costs that value, never the page -----------------------------------------

LONE = chr(0xD800)   # half a surrogate pair: JSON can spell it, UTF-8 cannot


def answered(monkeypatch, tmp_path, status: dict) -> dict:
    """The body of GET /api/jobs for a status file holding `status`, built and encoded as the route does it."""
    src = sources(Machine((0, json.dumps(status))), monkeypatch, SALA_JOBS_PEER=PEER, SALA_JOBS_STATUS_FILE="/srv/example/jobs.json")
    peers = SimpleNamespace(get=lambda fresh: {"machine": PEER, "state": "ok", "jobs": []})
    out = JB.board({"pending": True}, tmp_path, peers, sources=src)
    return json.loads(JSONResponse(JB.arrange(out, {}, None)).body)


BAD = {
    "next-epoch": {"next": {"epoch": 1e30}},
    "last-epoch": {"last": {"result": "ok", "summary": "", "epoch": 1e20}},
    "next-epoch-negative": {"next": {"epoch": -1e11}},
    "lane-nan": {"lane": float("nan")},
    "flag-infinity": {"flags": [float("inf")]},
    "use-surrogate": {"use": LONE},
    "name-surrogate": {"name": LONE},
    "flow-nan": {"flow": {"alert": True, "retry": False, "why": float("nan")}},
    "part-nan": {"plain_parts": [{"kind": "days", "days": [float("nan")], "times": []}]},
    "cron-use-list": {"kind": "cron", "use": ["x"]},
    "cron-schedule-object": {"kind": "cron", "schedule": {"x": 1}},
}


@pytest.mark.parametrize("name", BAD)
def test_one_bad_value_in_the_file_never_breaks_the_answer(monkeypatch, tmp_path, name):
    status = doc(**BAD[name])
    status["jobs"].append({"name": "good-job", "state": "on"})
    got = {r["name"] for r in answered(monkeypatch, tmp_path, status)["jobs"]}
    assert got == ({"good-job"} if name == "name-surrogate" else {"good-job", "sala-watch"})


@pytest.mark.parametrize("header", [{"written": 10 ** 400}, {"written": float("nan")}, {"machine": LONE}, {"user": LONE}],
                         ids=["written-400-digits", "written-nan", "machine-surrogate", "user-surrogate"])
def test_a_bad_header_value_makes_the_file_unreadable(monkeypatch, tmp_path, header):
    got = answered(monkeypatch, tmp_path, {**doc(), **header})
    assert got["jobs"] == [] and got["machines"][-1]["state"] == "unreadable"


def test_every_shape_the_page_words_is_kept():
    span = {"n": 5, "unit": "min"}
    parts = [{"kind": "days", "days": [0, 6], "times": ["08:30"]}, {"kind": "month", "day": 2, "times": ["09:00"]},
             {"kind": "monthstep", "day": 1, "n": 3, "times": ["09:00"]}, {"kind": "date", "date": "2030-01-09", "time": "09:00"},
             {"kind": "once", "span": span, "from": "start"}, {"kind": "afterRun", "span": span, "first": span, "from": "start"},
             {"kind": "every", "n": 2, "unit": "hour", "at": ["00:05"], "first": span}, {"kind": "boot"}, {"kind": "logon"}, {"kind": "event"}, {"kind": "demand"}]
    flags = [{"code": "cron", "text": "a crontab line"}]
    flow = {"alert": True, "retry": False, "why": "it posts a message", "why_ko": None, "cause": "type"}
    [r] = JS.status_rows(JS.parse_status(json.dumps(doc(plain_parts=parts, flags=flags, flow=flow))), NOW)
    assert (r["plain_parts"], r["flags"], r["flow"]) == (parts, flags, flow)


SECRETS = ["--token zz-flag-1", "--password 'zz flag 2'", "--key=zz-flag-3", '--client-secret "zz flag 4"', "-H 'Authorization: Bearer zz-head-5'",
           "-H 'Authorization: zz-head-6'", '-H "X-Api-Key: zz-head-7"', "sent Bearer zz-bare-890", "https://user:zz-url-9@example.test/hook",
           "https://zz-url-10@example.test/repo", "PASSWORD='zz quoted 11'"]


@pytest.mark.parametrize("text", SECRETS)
def test_a_secret_in_a_header_flag_or_address_is_starred(text):
    out = JB.SCH.redact(text)
    assert "zz" not in out and "***" in out, out


@pytest.mark.parametrize("text", ["sync --key-file /etc/example/key --user me", "see https://example.test/a?to=b@c", "--monkey banana"])
def test_words_that_are_no_secret_are_left_as_they_are(text):
    assert JB.SCH.redact(text) == text


def test_the_status_file_holds_no_secret_from_a_unit_a_run_record_or_the_crontab(tmp_path):
    record = {"result": "failed", "summary": "curl -H 'Authorization: Bearer zz-record-1' was refused", "start": {"when": "today 09:00", "epoch": NOW}}
    reading = {"timers": [{"name": "a.timer", "scope": "user", "summary": "Posts to https://user:zz-unit-2@example.test/x", "record": record}],
               "cron": [{"command": "post.sh --token zz-cron-3", "schedule": "0 * * * *"}]}
    out = json.dumps(JB.status_doc(reading, tmp_path, NOW))
    assert "zz-" not in out and out.count("***") == 3, out


def test_a_secret_across_the_cut_of_a_listed_text_is_starred_before_the_cut(tmp_path):
    def across(cap):   # the cut falls inside the password, before the "@" that marks it as one
        return "a" * (cap - 20) + " https://user:" + "zz" * 20 + "@example.test/x"

    record = {"result": "failed", "summary": across(300), "start": {"when": "today 09:00", "epoch": NOW}}
    timer = {"name": "a.timer", "scope": "user", "summary": across(JB.LIST_TEXT["use"]), "record": record}
    out = json.dumps(JB.peer_listing({"timers": [timer]}, tmp_path))
    assert "zz" not in out and out.count("***") == 2, out


def test_a_vm_s_row_with_korean_text_at_every_cap_is_kept():
    peer = VM.Peer("vm-a", "127.0.0.1", 1, "k", "c", "team-vm")
    job = {"name": "job-a", "state": "on", **{k: "\uac00" * n for k, n in JB.LIST_TEXT.items()},
           "last": {"result": "ok", "summary": "\uac00" * 300, "when": "w"}}
    [row] = JS.vm_listing([(peer, "ok", [job])], set())[1]
    assert row["use_ko"] == job["use_ko"] and row["last"]["summary"] == job["last"]["summary"]


# ---- a read is bounded, here and on the peer --------------------------------------------------------------------------

def test_output_over_the_limit_stops_the_command_at_once_and_is_not_kept():
    # the command would sit on for 30 s after the flood: the call ends at the limit, not at its timeout
    started = time.monotonic()
    assert JB.run_ssh(["sh", "-c", "head -c 12000000 /dev/zero; exec sleep 30"], 20) == (1, "")
    assert time.monotonic() - started < 10


def test_output_under_the_limit_comes_whole_with_its_exit_status():
    assert JB.run_ssh(["sh", "-c", "head -c 3000000 /dev/zero | tr '\\0' a; exit 3"], 20) == (3, "a" * 3_000_000)


def peer_command(monkeypatch, path) -> str:
    run = Machine((0, json.dumps(doc())))
    sources(run, monkeypatch, SALA_JOBS_PEER=PEER, SALA_JOBS_STATUS_FILE=str(path)).get()
    return run.asked[0][-1]


def on_the_peer(command: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", "exec " + command], capture_output=True, timeout=10, check=False)


def test_the_command_on_the_peer_reads_a_plain_file_and_no_more_than_the_limit(tmp_path, monkeypatch):
    plain = tmp_path / "jobs 'of' $second.json"
    plain.write_text("{}")
    command = peer_command(monkeypatch, plain)
    assert on_the_peer(command).stdout == b"{}"
    plain.write_bytes(b" " * 6_000_000)
    assert len(on_the_peer(command).stdout) == 4_000_001


def test_a_pipe_at_the_path_is_not_read(tmp_path, monkeypatch):
    os.mkfifo(tmp_path / "jobs.json")
    done = on_the_peer(peer_command(monkeypatch, tmp_path / "jobs.json"))
    assert done.returncode != 0 and done.stdout == b""


# ---- the background reading: the page never waits, an unreachable machine keeps its rows ------------------------------

class Machine:
    """A stand-in for ssh: answers what `say` holds, and counts the asks."""

    def __init__(self, say):
        self.say, self.asked = say, []

    def __call__(self, argv, timeout):
        self.asked.append(argv)
        return self.say


def sources(run, monkeypatch, table=None, **settings):
    for k, v in settings.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(JS.SCH, "job_boards", lambda: table or {"a": "board-a"})
    return JS.Sources(run=run, spawn=lambda f: f(), clock=lambda: 0.0, now=lambda: NOW)


def test_no_setting_is_no_source_and_nothing_is_asked(monkeypatch):
    run = Machine((0, "[]"))
    assert sources(run, monkeypatch).get() == ([], [], False)
    assert run.asked == []


def test_an_unreachable_machine_keeps_its_last_rows_marked_not_reached(monkeypatch):
    run = Machine((0, json.dumps([task("a")])))
    src = sources(run, monkeypatch, SALA_JOBS_WINDOWS_HOSTS=WIN)
    machines, got, _ = src.get()
    assert machines == [{"machine": WIN, "state": "ok"}] and got[0]["stale"] is False
    run.say = (255, "")
    machines, got, _ = src.get(fresh=True)
    assert machines == [{"machine": WIN, "state": "unreachable", "kept": True}]
    assert [(r["name"], r["stale"]) for r in got] == [("a", True)]


def test_a_machine_never_reached_is_said_and_never_success(monkeypatch):
    machines, got, _ = sources(Machine((255, "")), monkeypatch, SALA_JOBS_WINDOWS_HOSTS=WIN).get()
    assert machines == [{"machine": WIN, "state": "unreachable"}] and got == []


def test_the_first_answer_does_not_wait(monkeypatch):
    src = sources(Machine((0, json.dumps([task("a")]))), monkeypatch, SALA_JOBS_WINDOWS_HOSTS=WIN)
    later = []
    src._spawn = later.append
    assert src.get() == ([{"machine": WIN, "state": "pending"}], [], True)
    later[0]()
    assert [r["name"] for r in src.get()[1]] == ["a"]


def test_the_status_file_is_read_over_the_peer_s_ssh_with_one_bounded_command(monkeypatch):
    run = Machine((0, json.dumps(doc())))
    src = sources(run, monkeypatch, SALA_JOBS_PEER=PEER, SALA_JOBS_STATUS_FILE="/srv/example/jobs status.json")
    machines, got, _ = src.get()
    words, path = shlex.split(run.asked[0][-1]), "/srv/example/jobs status.json"
    assert run.asked[0][-2] == PEER and words[:4] == ["timeout", "20", "sh", "-c"] and len(words) == 5
    assert shlex.split(words[4]) == ["test", "-f", path, "&&", "head", "-c", "4000001", "--", path]
    assert machines == [{"machine": f"{PEER} (second)", "state": "ok"}] and len(got) == 1
    run.say = (1, "")
    machines, got, _ = src.get(fresh=True)
    assert machines == [{"machine": f"{PEER} (second)", "state": "unreadable", "kept": True}] and got[0]["stale"] is True


def test_the_peer_s_own_rows_are_kept_when_it_stops_answering():
    say = [(0, json.dumps({"machine": PEER, "jobs": [{"name": "a", "state": "on", "next": None, "last": {"result": "ok", "summary": "", "when": "x", "epoch": NOW}}]}))]
    cache = JB.PeerCache(run=lambda argv, t: say[0], host=lambda: PEER)
    cache.get()
    say[0] = (255, "")
    down = cache.get(fresh=True)
    assert (down["state"], down["kept"], [(j["name"], j["stale"]) for j in down["jobs"]]) == ("unreachable", True, [("a", True)])


# ---- the machines a viewer gets ---------------------------------------------------------------------------------------

def test_a_viewer_of_some_boards_gets_only_the_machines_of_the_rows_they_see():
    here, peer, win, other = ({"machine": MINE, "state": "ok", "system_read": True}, {"machine": PEER, "state": "ok"},
                              {"machine": WIN, "state": "unreachable"}, {"machine": "other-win", "state": "ok"})
    jobs = [row(PEER), row(f"{WIN} (\\more\\)", readonly=True), row(MINE, "job-b"), row("other-win", "job-b")]
    out = {"machines": [here, peer, win, other], "jobs": jobs, "groups": []}
    table = {"job-a": "board-a", "job-b": "board-b"}
    # this machine's entry holds the first place (the page reads it by place): with no row of theirs on it, it keeps no name
    assert JB.arrange(out, table, {"board-a"})["machines"] == [{"machine": "", "state": "ok"}, peer, win]
    assert JB.arrange(out, table, {"board-b"})["machines"] == [here, other]
    assert JB.arrange(out, table, JB.boards_of("owner@example.test", table))["machines"] == [here, peer, win, other]


# ---- the merge key ----------------------------------------------------------------------------------------------------

def row(machine, name="job-a", last="ok", **kw):
    r = {"name": name, "use": "", "machine": machine, "state": "on", "switchable": machine == MINE, "held": False, "schedule": "s",
         "next": None, "last": {"result": last, "summary": "", "when": "w"} if last else None}
    r.update(kw)
    return r


def arranged(*got):
    return JB.arrange({"machines": [], "jobs": list(got), "groups": []}, {})["jobs"]


def test_a_second_user_s_job_of_the_same_name_is_a_row_of_its_own():
    mine, theirs = arranged(row(PEER), row(f"{PEER} (second)", last="failed", user="second", readonly=True, switchable=False))
    assert (mine["machine"], mine["last"]["result"], mine["readonly"]) == (PEER, "ok", False)
    assert (theirs["machines"], theirs["last"]["result"], theirs["readonly"]) == ([f"{PEER} (second)"], "failed", True)


def test_copies_on_two_machines_stay_one_row_that_names_the_failed_one():
    [r] = arranged(row(MINE), row(WIN, last="failed", readonly=True, switchable=False))
    assert [(c["machine"], c["last"]["result"], c["readonly"]) for c in r["copies"]] == [(MINE, "ok", False),
        (WIN, "failed", True)]
    assert r["stale"] is False and r["readonly"] is False and r["switchable"] is True


def test_an_old_row_of_a_machine_that_was_not_reached_goes_once_the_job_runs_elsewhere():
    [r] = arranged(row(PEER, stale=True, switchable=False), row(WIN, last=None, switchable=False, readonly=True))
    assert (r["machines"], r["last"], r["stale"]) == ([WIN], None, False)
    [kept] = arranged(row(PEER, stale=True, switchable=False), row(WIN, state="off", switchable=False, readonly=True))
    assert (kept["machines"], kept["stale"]) == ([PEER], True), "a switched-off copy is no sign that it runs elsewhere"


def test_the_other_machine_and_the_linked_vms_are_never_asked_as_windows(tmp_path, monkeypatch):
    (tmp_path / "peers.json").write_text(json.dumps({"peers": [{"name": "vm-a",
                                                                "url": "https://127.0.0.1:1",
                                                                "key_file": "k", "cert_file": "c"}]}))
    monkeypatch.setenv("SALA_PEERS_FILE", str(tmp_path / "peers.json"))
    monkeypatch.setenv("SALA_JOBS_PEER", PEER)
    monkeypatch.setenv("SALA_JOBS_STATUS_FILE", "")
    monkeypatch.setenv("SALA_JOBS_WINDOWS_HOSTS", f"{PEER} someone@vm-a {WIN}")
    assert [key for key, _fetch in JS.Sources()._configured()] == [("windows", WIN)]


def test_a_vm_s_list_is_rebuilt_field_by_field_under_the_name_the_peers_file_gives_it():
    peer = VM.Peer("vm-a", "127.0.0.1", 1, "k", "c", "team-vm")
    job = {"name": "job-a", "state": "on", "use": "u", "machine": MINE, "switchable": True,
           "user": "x", "stale": False, "vm": False,
           "last": {"result": "nonsense", "summary": "", "when": "w"}}
    bad = [{"name": "Job A", "state": "on"}, {"name": "job-b\n", "state": "on"},
           {"name": "job-c", "state": "maybe"}, "job-d",
           {"name": "job-e", "state": "on", "use": "x" * JS.VM_ROW_MAX}]
    machines, got, unread, awaited = JS.vm_listing([(peer, "ok", [job, *bad])], {MINE})
    assert machines == [{"machine": "team-vm", "state": "ok"}] and unread == [] and awaited is False
    [r] = got
    assert (r["machine"], r["switchable"], r["readonly"], r["user"], r["vm"], r["last"]) == ("team-vm", False, True,
        "", True, None)
    assert JS.vm_listing([(peer, "unreachable", [job])], set())[0] == [{"machine": "team-vm",
        "state": "unreachable", "kept": True}]
    assert JS.vm_listing([(peer, "unreadable", None)], set())[2] == [{"machine": "team-vm",
                                                                      "aliases": ["team-vm", "vm-a"]}]
    assert JS.vm_listing([(peer, "ok", [job])],
                         {"vm-a"}) == ([], [], [], False), "a machine read another way is not read twice"
    masked = VM.Peer("vm-a", "127.0.0.1", 1, "k", "c", MINE)
    assert JS.vm_listing([(masked, "ok", [job])], {MINE})[0] == [], "a tag cannot pass a VM off as this machine"


@pytest.mark.parametrize("key", ["jobs.res.running", "jobs.res.stopped", "jobs.res.stale", "jobs.sw.viewOnly", "jobs.runs.viewOnly", "jobs.mach.kept", "jobs.mach.stale", "sch.p.atBoot", "sch.p.atLogon",
                                 "sch.p.event", "sch.p.demand"])
def test_the_new_words_are_in_both_languages(key):
    assert EN[key].strip() and KO[key].strip() and EN[key] != KO[key]
