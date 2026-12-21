"""A scheduled job's run record and the Schedules tab's history of it.

lib/jobrun.py is the wrapper a unit's ExecStart= goes through: it must hand the job's exit status, its output and its signals on exactly, leave one JSON
line a run in the job's file, and never be a reason for a job to fail. jobruns.py reads those files (or, for a job that has none, its journal) for
GET /api/schedules/<job>/runs and for the "record" of each row of /api/schedules; schedules.js draws them. A wrong answer here costs a job that fails
because of its own bookkeeping, a failed run shown as fine, or a page that scrolls sideways on a phone.

The browser tests need a headless Chromium, else they are skipped; api/schedules is answered by a stub installed before the page loads. The jobs and
their output here are invented.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import jobruns as JR
from sala_web import schedules as SCH
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_schedules import FAKE, _at, _job
from test_schedules import wait_for

JOBRUN = Path(__file__).resolve().parents[2] / "lib" / "jobrun.py"
spec = importlib.util.spec_from_file_location("jobrun_under_test", JOBRUN)
JRUN = importlib.util.module_from_spec(spec)
spec.loader.exec_module(JRUN)


def wrapped(tmp_path, code: str, *, unit: str = "demo.service", stdin: str | None = None, state: Path | None = None, keep_env: dict | None = None):
    """Run `python -c CODE` through the wrapper the way a unit does (`python3 -I -S jobrun.py run UNIT -- COMMAND`), with the state folder in tmp_path."""
    env = {"PATH": os.environ.get("PATH", ""), "SALA_STATE_DIR": str(state or tmp_path / "state"), **(keep_env or {})}
    return subprocess.run([sys.executable, "-I", "-S", str(JOBRUN), "run", unit, "--", sys.executable, "-c", code],
                          input=stdin, capture_output=True, text=True, timeout=60, env=env)


def records(tmp_path, job: str = "demo") -> list[dict]:
    path = tmp_path / "state" / "job-runs" / f"{job}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


# ---- the wrapper: the job's status and output are the job's own ----------------------------------------------------------------

@pytest.mark.parametrize("code", [0, 1, 3, 64, 255])
def test_the_job_ends_with_its_own_exit_status_and_its_two_streams_arrive_as_written(tmp_path, code):
    p = wrapped(tmp_path, f"import sys; print('to out'); print('to err', file=sys.stderr); sys.exit({code})")
    assert (p.returncode, p.stdout, p.stderr) == (code, "to out\n", "to err\n")
    [rec] = records(tmp_path)
    assert rec["exit"] == code and rec["result"] == ("ok" if code == 0 else "failed") and rec["job"] == "demo"
    assert rec["end"] >= rec["start"] > 0 and rec["v"] == 1
    if code:
        assert rec["reason"] == "to err"


def test_stdin_reaches_the_job(tmp_path):
    p = wrapped(tmp_path, "import sys; print(sys.stdin.read().upper(), end='')", stdin="quiet words\n")
    assert (p.returncode, p.stdout) == (0, "QUIET WORDS\n")


def test_a_signal_that_ends_the_job_ends_the_wrapper_the_same_way(tmp_path):
    p = wrapped(tmp_path, "import os, signal; os.kill(os.getpid(), signal.SIGTERM)")
    assert p.returncode == -signal.SIGTERM
    [rec] = records(tmp_path)
    assert rec["result"] == "failed" and rec["exit"] == 128 + signal.SIGTERM and rec["signal"] == signal.SIGTERM and "signal" in rec["reason"]


def test_a_command_that_cannot_start_ends_127_and_leaves_a_failed_record(tmp_path):
    p = subprocess.run([sys.executable, "-I", "-S", str(JOBRUN), "run", "demo.service", "--", str(tmp_path / "no-such-command")],
                       capture_output=True, text=True, timeout=60, env={"SALA_STATE_DIR": str(tmp_path / "state")})
    assert p.returncode == 127 and "cannot start" in p.stderr
    [rec] = records(tmp_path)
    assert rec["result"] == "failed" and rec["exit"] == 127


def test_a_lot_of_output_with_no_newline_goes_through_whole_and_the_wrapper_does_not_hang(tmp_path):
    p = wrapped(tmp_path, "import sys; sys.stdout.write('x' * 5_000_000)")
    assert p.returncode == 0 and len(p.stdout) == 5_000_000
    [rec] = records(tmp_path)
    assert rec["result"] == "ok" and len(rec["summary"]) <= JRUN.TEXT_MAX


# ---- the summary ------------------------------------------------------------------------------------------------------------

def test_the_last_sala_run_summary_line_is_the_summary(tmp_path):
    p = wrapped(tmp_path, "print('working'); print('sala-run-summary: moved 4 files'); print('sala-run-summary: moved 5 files'); print('bye')")
    assert p.stdout.count("sala-run-summary:") == 2   # the line is output like any other: it is passed on
    [rec] = records(tmp_path)
    assert rec["summary"] == "moved 5 files" and rec["result"] == "ok"


def test_without_a_summary_line_the_last_line_of_output_is_the_summary(tmp_path):
    wrapped(tmp_path, "print('one'); print('two'); print()")
    assert records(tmp_path)[0]["summary"] == "two"


def test_a_job_with_no_output_at_all_has_the_exit_status_for_summary(tmp_path):
    wrapped(tmp_path, "pass")
    assert records(tmp_path)[0]["summary"] == "exit status 0"


def test_a_run_that_says_it_did_nothing_is_skipped_not_ok(tmp_path):
    p = wrapped(tmp_path, "print('sala-run-skipped: nothing is due')")
    assert p.returncode == 0
    [rec] = records(tmp_path)
    assert rec["result"] == "skipped" and rec["summary"] == "nothing is due"


def test_a_long_line_is_cut_in_the_record_and_not_in_the_output(tmp_path):
    p = wrapped(tmp_path, "print('sala-run-summary: ' + 'w ' * 1000)")
    assert len(p.stdout) > 2000
    assert len(records(tmp_path)[0]["summary"]) <= JRUN.TEXT_MAX


# ---- the record is a courtesy ------------------------------------------------------------------------------------------------

def test_a_record_that_cannot_be_written_changes_nothing_about_the_job(tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("a file where the state folder should be")
    p = wrapped(tmp_path, "import sys; print('still here'); sys.exit(5)", state=blocker)
    assert (p.returncode, p.stdout) == (5, "still here\n")
    assert "no record written" in p.stderr


def test_a_read_only_record_file_changes_nothing_about_the_job(tmp_path):
    runs = tmp_path / "state" / "job-runs"
    runs.mkdir(parents=True)
    (runs / "demo.jsonl").mkdir()   # a directory where the file should be
    p = wrapped(tmp_path, "print('fine')")
    assert (p.returncode, p.stdout) == (0, "fine\n") and "no record written" in p.stderr


@pytest.mark.parametrize("unit", ["../escape.service", "a/b.service", ".hidden.service"])
def test_a_unit_name_that_is_not_a_plain_name_writes_no_file_anywhere(tmp_path, unit):
    p = wrapped(tmp_path, "print('ok')", unit=unit)
    assert (p.returncode, p.stdout) == (0, "ok\n")
    assert not [f for f in tmp_path.rglob("*.jsonl")]


def test_the_state_folder_is_where_the_page_looks(tmp_path, monkeypatch):
    monkeypatch.delenv("SALA_STATE_DIR", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    assert JRUN.runs_dir() == str(tmp_path / "xdg" / "salamander" / "job-runs")
    assert Settings(sala_state_dir=tmp_path / "xdg" / "salamander").sala_state_dir / "job-runs" == Path(JRUN.runs_dir())


def test_the_file_keeps_the_last_runs_only(tmp_path, monkeypatch):
    monkeypatch.setattr(JRUN, "RUN_KEEP", 5)
    monkeypatch.setattr(JRUN, "TRIM_AT", 7)
    monkeypatch.setenv("SALA_STATE_DIR", str(tmp_path / "state"))
    for n in range(40):
        JRUN.append_record("demo", {"v": 1, "job": "demo", "start": 1000 + n, "end": 1001 + n, "result": "ok", "exit": 0, "summary": "run number %d, padded to be a real line" % n})
        assert len(records(tmp_path)) <= 7
    got = records(tmp_path)
    assert got[-1]["start"] == 1039 and [r["start"] for r in got] == sorted(r["start"] for r in got)   # the newest are the ones kept, in order
    assert len(got) >= 5
    assert not list((tmp_path / "state" / "job-runs").glob("*.tmp.*"))


def mode_of(path: Path) -> int:
    return path.stat().st_mode & 0o777


def test_the_record_folder_is_0700_and_the_files_0600_whatever_the_umask(tmp_path, monkeypatch):
    runs = tmp_path / "state" / "job-runs"
    runs.mkdir(parents=True)
    runs.chmod(0o755)
    (runs / "demo.jsonl").write_text("")   # a file an earlier version left world-readable
    (runs / "demo.jsonl").chmod(0o644)
    old = os.umask(0)
    try:
        p = wrapped(tmp_path, "print('x')")
        assert p.returncode == 0 and not p.stderr
        assert (mode_of(runs), mode_of(runs / "demo.jsonl"), mode_of(runs / "demo.lock")) == (0o700, 0o600, 0o600)
        monkeypatch.setattr(JRUN, "RUN_KEEP", 3)
        monkeypatch.setattr(JRUN, "TRIM_AT", 5)
        monkeypatch.setenv("SALA_STATE_DIR", str(tmp_path / "state"))
        for n in range(20):   # past a trim, the rewritten file (made as a temp file, then renamed) is 0600 too
            JRUN.append_record("demo", {"v": 1, "job": "demo", "start": 2000 + n, "end": 2001 + n, "result": "ok", "exit": 0, "summary": "run %d, padded to be a real line" % n})
        assert mode_of(runs / "demo.jsonl") == 0o600 and len(records(tmp_path)) <= 5 and not list(runs.glob("*.tmp.*"))
    finally:
        os.umask(old)


def test_a_run_waits_on_the_sidecar_lock_not_on_the_file_a_trim_replaces(tmp_path):
    import fcntl
    runs = tmp_path / "state" / "job-runs"
    runs.mkdir(parents=True)
    fd = os.open(runs / "demo.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    env = {"PATH": os.environ.get("PATH", ""), "SALA_STATE_DIR": str(tmp_path / "state")}
    proc = subprocess.Popen([sys.executable, "-I", "-S", str(JOBRUN), "run", "demo", "--", sys.executable, "-c", "pass"], env=env, stderr=subprocess.PIPE, text=True)
    try:
        time.sleep(1.0)
        assert proc.poll() is None, "the run did not wait for the lock: its append could land in a file a trim has replaced"
        assert not (runs / "demo.jsonl").exists() or (runs / "demo.jsonl").read_text() == ""
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    assert proc.wait(timeout=30) == 0 and len(records(tmp_path)) == 1
    proc.stderr.close()


def test_many_runs_at_once_lose_no_line_and_a_trim_among_them_keeps_the_file_whole(tmp_path, monkeypatch):
    import threading
    env = {"PATH": os.environ.get("PATH", ""), "SALA_STATE_DIR": str(tmp_path / "state")}
    procs = [subprocess.Popen([sys.executable, "-I", "-S", str(JOBRUN), "run", "demo", "--", sys.executable, "-c", "pass"], env=env, stderr=subprocess.PIPE, text=True) for _ in range(40)]
    assert [p.wait(timeout=120) for p in procs] == [0] * 40
    for p in procs:
        p.stderr.close()
    assert len(records(tmp_path)) == 40   # all forty, once each, while they all started together
    monkeypatch.setattr(JRUN, "RUN_KEEP", 10)
    monkeypatch.setattr(JRUN, "TRIM_AT", 14)
    monkeypatch.setenv("SALA_STATE_DIR", str(tmp_path / "trim"))
    errors = []

    def go(t):
        try:
            for n in range(40):
                JRUN.append_record("busy", {"v": 1, "job": "busy", "start": 5000 + t * 100 + n, "end": 5001 + t * 100 + n, "result": "ok", "exit": 0, "summary": "thread %d run %d, padded to be a real line" % (t, n)})
        except Exception as e:   # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=go, args=(t,)) for t in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    lines = (tmp_path / "trim" / "job-runs" / "busy.jsonl").read_text().splitlines()
    assert not errors and 10 <= len(lines) <= 14 and all(json.loads(x)["job"] == "busy" for x in lines)
    assert not list((tmp_path / "trim" / "job-runs").glob("*.tmp.*"))


# ---- the unit's ExecStart= ---------------------------------------------------------------------------------------------------

UNIT = "[Unit]\nDescription=d\n\n[Service]\nType=oneshot\nExecStart=%h/.local/bin/salamander lane exec bedrock -- /srv/u/job.sh --flag\n"


def test_with_record_changes_the_exec_start_line_only_and_without_record_gives_the_file_back():
    on = JRUN.with_record(UNIT)
    assert on == UNIT.replace("ExecStart=", "ExecStart=" + JRUN.RECORD_PREFIX)
    assert JRUN.with_record(on) == on                    # already wrapped: the same text
    assert JRUN.without_record(on) == UNIT               # and back, byte for byte
    assert JRUN.without_record(UNIT) == UNIT


@pytest.mark.parametrize("text, why", [
    ("[Unit]\nDescription=d\n", "no [Service]"),
    ("[Service]\nExecStart=/srv/u/a\n", "oneshot"),
    ("[Service]\nType=simple\nExecStart=/srv/u/a\n", "oneshot"),
    ("[Service]\nType=oneshot\n", "ExecStart"),
    ("[Service]\nType=oneshot\nExecStart=/srv/u/a\nExecStart=/srv/u/b\n", "ExecStart"),
    ("[Service]\nType=oneshot\nExecStart=-/srv/u/a\n", "prefix"),
    ("[Service]\nType=oneshot\nExecStart=+/srv/u/a\n", "prefix"),
])
def test_a_unit_the_wrapper_does_not_fit_is_refused_with_the_reason(text, why):
    with pytest.raises(ValueError, match=re.escape(why)):
        JRUN.with_record(text)


def test_the_wrapper_in_front_of_a_command_is_not_the_jobs_command_to_the_page():
    argv = ["/usr/bin/python3", "-I", "-S", "/srv/u/salamander/lib/jobrun.py", "run", "x.service", "--", "/srv/u/bin/job.sh", "--", "arg"]
    assert SCH.unwrap_record(argv) == ["/srv/u/bin/job.sh", "--", "arg"]
    plain = ["/srv/u/bin/job.sh", "--", "arg"]
    assert SCH.unwrap_record(plain) == plain
    assert JRUN.unwrap(argv) == SCH.unwrap_record(argv)


# ---- reading the files -------------------------------------------------------------------------------------------------------

def put(runs: Path, job: str, *lines) -> None:
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{job}.jsonl").write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines), encoding="utf-8")


def rec(start, result="ok", **kw) -> dict:
    return {"v": 1, "job": "demo", "start": start, "end": start + 2, "result": result, "exit": 0 if result != "failed" else 1, "summary": f"run at {start}", **kw}


def test_the_runs_come_newest_first_and_a_line_that_is_not_a_run_is_skipped(tmp_path):
    put(tmp_path, "demo", rec(1000), "{not json", rec(2000, "failed", reason="disk is full"), {"start": "x", "result": "ok"}, {"start": 3000, "result": "weird"}, "[]", rec(4000))
    got = JR.read_records(tmp_path, "demo")
    assert [r["start"] for r in got] == [4000, 2000, 1000]
    assert [r["start"] for r in JR.read_records(tmp_path, "demo", 2)] == [4000, 2000]


@pytest.mark.parametrize("job", ["../demo", "a/b", "", ".x", "x" * 300])
def test_a_name_that_is_not_a_unit_name_reads_no_file(tmp_path, job):
    put(tmp_path, "demo", rec(1000))
    assert JR.read_records(tmp_path, job) == []


def test_a_row_keeps_the_text_clipped_and_secrets_starred(tmp_path):
    put(tmp_path, "demo", rec(1000, "failed", summary="sent with api_key=hunter2 " + "z" * 900, reason="token=abc123 refused"))
    [row] = JR.history(tmp_path, "demo", "user", "demo.service", run=lambda argv: (1, ""))["runs"]
    assert "hunter2" not in row["summary"] and "abc123" not in row["reason"] and len(row["summary"]) <= JR.TEXT_MAX
    assert row["result"] == "failed" and row["exit"] == 1 and row["seconds"] == 2.0 and row["source"] == "record"
    assert row["start"]["epoch"] == 1000


def test_a_job_with_a_record_does_not_ask_the_journal(tmp_path):
    put(tmp_path, "demo", rec(1000))
    asked = []
    got = JR.history(tmp_path, "demo", "user", "demo.service", run=lambda argv: asked.append(argv) or (0, ""))
    assert got["source"] == "record" and not asked


def journal(*events) -> str:
    return "\n".join(json.dumps(e) for e in events)


def line(inv, sec, msg, ident="demo.sh") -> dict:
    return {"__REALTIME_TIMESTAMP": str(sec * 1_000_000), "_SYSTEMD_INVOCATION_ID": inv, "MESSAGE": msg, "SYSLOG_IDENTIFIER": ident}


def test_a_job_with_no_record_has_its_runs_read_from_the_journal_and_marked_so(tmp_path):
    out = journal(
        line("aaa", 1000, "starting"), line("aaa", 1003, "sala-run-summary: swept 2 folders"), line("aaa", 1004, "Finished demo.service.", "systemd"),
        line("bbb", 2000, "starting"), line("bbb", 2001, "boom: no space left"), line("bbb", 2002, "demo.service: Failed with result 'exit-code'.", "systemd"),
        line("ccc", 3000, "starting"))
    seen = []
    got = JR.history(tmp_path, "demo", "user", "demo.service", run=lambda argv: seen.append(argv) or (0, out))
    assert seen[0][:4] == ["journalctl", "--user", "-u", "demo.service"]
    assert got["source"] == "logs"
    by_start = {r["start"]["epoch"]: r for r in got["runs"]}
    assert [r["start"]["epoch"] for r in got["runs"]] == [3000, 2000, 1000]   # newest first
    assert by_start[1000]["result"] == "ok" and by_start[1000]["summary"] == "swept 2 folders" and by_start[1000]["seconds"] == 4.0
    assert by_start[2000]["result"] == "failed" and by_start[2000]["reason"] == "boom: no space left"
    assert by_start[3000]["result"] == "unknown"   # the journal does not say how it ended
    assert all(r["source"] == "logs" and r["exit"] is None for r in got["runs"])


def test_a_system_job_reads_the_system_journal(tmp_path):
    seen = []
    JR.history(tmp_path, "demo", "system", "demo.service", run=lambda argv: seen.append(argv) or (0, ""))
    assert "--user" not in seen[0] and seen[0][:3] == ["journalctl", "-u", "demo.service"]


@pytest.mark.parametrize("answer", [(1, ""), (0, ""), (0, "not json\n{}\n[]")], ids=["no journal", "empty", "junk"])
def test_with_no_record_and_nothing_in_the_journal_the_answer_is_none(tmp_path, answer):
    assert JR.history(tmp_path, "demo", "user", "demo.service", run=lambda argv: answer) == {"job": "demo", "source": "none", "runs": []}


def test_the_last_record_of_a_row_is_the_newest_one_or_none(tmp_path):
    assert JR.last_record(tmp_path, "demo") is None and JR.last_record(None, "demo") is None
    put(tmp_path, "demo", rec(1000), rec(2000, "failed", reason="why not"))
    got = JR.last_record(tmp_path, "demo")
    assert got["result"] == "failed" and got["reason"] == "why not" and got["start"]["epoch"] == 2000


# ---- the route ---------------------------------------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    answer = {**FAKE, "timers": [_job("mover", "projects/demo", desc="Moves things")], "cron": []}
    monkeypatch.setattr(SCH, "collect", lambda *a, **k: answer)
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    with TestClient(app) as c:
        for _ in range(250):   # until the first reading is in
            if c.get("/api/schedules").json().get("generated"):
                break
            time.sleep(0.02)
        yield {"client": c, "runs": tmp_path / "sala" / "job-runs"}


def test_the_route_answers_a_jobs_runs_from_its_file_and_is_never_cached(env):
    put(env["runs"], "mover", rec(1000), rec(2000, "failed", reason="no route to host"))
    r = env["client"].get("/api/schedules/mover/runs")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["job"] == "mover" and body["source"] == "record"
    assert [(x["result"], x["reason"]) for x in body["runs"]] == [("failed", "no route to host"), ("ok", "")]


def test_the_schedules_cache_reads_the_records_from_the_state_folder_the_page_names(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(SCH, "collect", lambda **k: seen.update(k) or {"timers": []})
    cache = SCH.SchedulesCache(runs_dir=tmp_path / "job-runs")
    asyncio.run(cache._refresh())
    assert seen == {"runs_dir": tmp_path / "job-runs"}


@pytest.mark.parametrize("job", ["no-such-job", "a%20b"])
def test_a_name_that_is_no_job_here_is_a_404_and_reaches_no_file_or_journal(env, job):
    r = env["client"].get(f"/api/schedules/{job}/runs")
    assert r.status_code == 404 and r.json() == {"error": "no such job"}


def test_a_job_with_no_record_and_a_quiet_journal_says_so(env):
    got = env["client"].get("/api/schedules/mover/runs").json()
    assert got["job"] == "mover" and got["source"] in ("none", "logs") and isinstance(got["runs"], list)


@pytest.fixture
def no_reading(tmp_path, monkeypatch):
    """The app a moment after a restart: the first schedules reading has not come in (collect waits until the test ends); the journal read is a spy."""
    import threading
    gate = threading.Event()
    monkeypatch.setattr(SCH, "collect", lambda *a, **k: gate.wait(30) and {**FAKE, "timers": [], "cron": []})
    journal = []
    monkeypatch.setattr(JR, "logs_rows", lambda scope, service, *a, **k: journal.append(service) or [{"result": "failed", "summary": "journal line"}])
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    try:
        with TestClient(app) as c:
            assert not c.get("/api/schedules").json().get("generated")
            yield {"client": c, "runs": tmp_path / "sala" / "job-runs", "journal": journal}
    finally:
        gate.set()


def test_with_no_reading_yet_a_name_is_never_read_from_the_journal(no_reading):
    got = no_reading["client"].get("/api/schedules/sshd/runs")
    assert got.status_code == 200 and got.json() == {"job": "sshd", "source": "none", "runs": []}
    assert no_reading["journal"] == []


def test_with_no_reading_yet_a_job_with_a_record_file_is_served_from_it(no_reading):
    put(no_reading["runs"], "mover", rec(1000), rec(2000, "failed", reason="no route to host"))
    body = no_reading["client"].get("/api/schedules/mover/runs").json()
    assert body["source"] == "record" and [x["result"] for x in body["runs"]] == ["failed", "ok"]
    assert no_reading["journal"] == []


def test_a_job_of_the_reading_with_no_record_still_reads_its_journal(env, monkeypatch):
    seen = []
    monkeypatch.setattr(JR, "logs_rows", lambda scope, service, *a, **k: seen.append(service) or [{"result": "failed", "summary": "journal line"}])
    got = env["client"].get("/api/schedules/mover/runs").json()
    assert got["source"] == "logs" and seen == ["mover.service"]


def test_a_name_with_only_an_empty_record_file_never_reaches_the_journal(env, monkeypatch):
    seen = []
    monkeypatch.setattr(JR, "logs_rows", lambda *a, **k: seen.append(a) or [])
    env["runs"].mkdir(parents=True)
    (env["runs"] / "sshd.jsonl").write_text("", encoding="utf-8")
    assert env["client"].get("/api/schedules/sshd/runs").json()["source"] == "none" and seen == []


@pytest.mark.parametrize("method", ["post", "put", "delete"])
def test_the_route_reads_only(env, method):
    assert getattr(env["client"], method)("/api/schedules/mover/runs").status_code == 405
    assert not env["runs"].exists()


# ---- the page, on a phone ----------------------------------------------------------------------------------------------------

LONG = "x" * 220   # one unbreakable word: the page must wrap it, not scroll


def ui_reading() -> dict:
    a = _job("a-failing", "projects/demo", desc="Runs and fails", last=_at(-1, 8, 15))
    a["record"] = {"result": "failed", "summary": "copied 0 of 4", "reason": "disk is full", "start": _at(-1, 8, 15)}
    b = _job("b-fine", "projects/demo", desc="Runs and works", last=_at(-1, 9, 15))
    b["record"] = {"result": "ok", "summary": "moved 4 files", "reason": "", "start": _at(-1, 9, 15)}
    c = _job("c-oldstyle", "projects/demo", desc="No wrapper yet", last=_at(-1, 10, 15))
    c["record"] = None
    d = _job("d-quiet", "projects/demo", desc="Never recorded, nothing in the journal")
    d["record"] = None
    timers = [a, b, c, d]
    return {**FAKE, "timers": timers, "fetchedAt": 1_000, "counts": {**FAKE["counts"], "timers": 4, "flagged": 0, "byReason": {}}}


def ui_runs() -> dict:
    def row(h, result, summary, reason="", exit_=0, source="record"):
        t = _at(-1, h, 15)
        return {"start": t, "end": t, "seconds": 2.0, "result": result, "exit": exit_, "summary": summary, "reason": reason, "source": source}
    return {
        "a-failing": {"job": "a-failing", "source": "record", "runs": [row(8, "failed", "copied 0 of 4", LONG, 1), row(7, "ok", "copied 4 of 4"), row(6, "skipped", "nothing due")]},
        "c-oldstyle": {"job": "c-oldstyle", "source": "logs", "runs": [row(10, "ok", "swept 2 folders", source="logs", exit_=None), row(9, "unknown", "", source="logs", exit_=None)]},
        "d-quiet": {"job": "d-quiet", "source": "none", "runs": []},
    }


STUB = """(() => { const d = %s, runs = %s, real = window.fetch.bind(window); window.__runUrls = [];
  const reply = (b, s) => Promise.resolve(new Response(JSON.stringify(b), { status: s || 200, headers: { "Content-Type": "application/json" } }));
  window.fetch = (url, opts) => { const u = String(url);
    if (/^api\\/schedules\\/[^/]+\\/runs$/.test(u)) { window.__runUrls.push(u); const j = decodeURIComponent(u.split("/")[2]); return runs[j] ? reply(runs[j]) : reply({ error: "no such job" }, 404); }
    return u.startsWith("api/schedules") ? reply(d) : real(url, opts); }; })();"""

ROWS = "document.querySelectorAll('#sc-body .sc-row').length === 4"


def open_ui(served, browser, dark: bool) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % (json.dumps(ui_reading()), json.dumps(ui_runs()))})
    browser.open(f"{served['url']}/#schedules", dark=dark)
    assert wait_for(browser, ROWS)


def press(browser, job: str) -> None:
    browser.evaluate(f"document.querySelector('#sc-body .sc-row[data-job=\"{job}.timer\"] .sc-hist-btn').click(); ''")


HIST = "document.querySelectorAll('#sc-body .sc-hist-row[data-job=\"%s.timer\"] %s')"


@pytest.fixture
def advanced_on(advanced):
    return None


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_on_a_phone_the_history_opens_on_a_press_and_the_page_never_scrolls_sideways(served, browser, advanced_on, dark):
    open_ui(served, browser, dark)
    assert browser.evaluate("document.documentElement.clientWidth") == 390
    scroll = "document.documentElement.scrollWidth"
    assert browser.evaluate(scroll) <= 390

    # the last result is on the row: a failed run is marked, a good one is a quiet line, a job with no record has neither
    m = browser.evaluate("""Object.fromEntries([...document.querySelectorAll("#sc-body .sc-row")].map((r) => [r.dataset.job, {
      rec: r.querySelector(".sc-when-rec")?.innerText || null, chip: [...r.querySelectorAll(".sc-chip.sc-failed")].map((c) => c.innerText) }]))""")
    assert m["a-failing.timer"]["rec"] == "failed copied 0 of 4" and m["a-failing.timer"]["chip"] == ["last run failed"], m
    assert m["b-fine.timer"]["rec"] == "ok moved 4 files" and m["b-fine.timer"]["chip"] == [], m
    assert m["c-oldstyle.timer"]["rec"] is None and m["d-quiet.timer"]["rec"] is None, m

    # nothing is read until a button is pressed; a press reads one job and opens its list under its row
    assert browser.evaluate("window.__runUrls.length") == 0
    press(browser, "a-failing")
    assert wait_for(browser, HIST % ("a-failing", ".sc-run") + ".length === 3")
    assert browser.evaluate("window.__runUrls") == ["api/schedules/a-failing/runs"]
    got = browser.evaluate("""(() => { const l = [...document.querySelectorAll('.sc-hist-row[data-job="a-failing.timer"] .sc-run')];
      return { words: l.map((x) => x.querySelector(".sc-run-res").innerText), why: l[0].querySelector(".sc-run-why")?.innerText || null,
               pressed: document.querySelector('.sc-row[data-job="a-failing.timer"] .sc-hist-btn').getAttribute("aria-expanded") }; })()""")
    assert got["words"] == ["failed", "ok", "skipped"] and got["why"] == "why: " + LONG and got["pressed"] == "true", got
    assert browser.evaluate(scroll) <= 390, "the list made the page scroll sideways"
    wide = browser.evaluate("""[...document.querySelectorAll("#ov-schedules .sc-hist *")].filter((e) => e.getBoundingClientRect().right > 390.5).map((e) => e.className)""")
    assert wide == [], wide

    # light and dark each state their colors: a failure is not the color of a success, and neither is the color of the card it sits on
    colors = browser.evaluate("""(() => { const c = (s) => getComputedStyle(document.querySelector(s)).color;
      return { fail: c(".sc-run-failed .sc-run-res"), ok: c(".sc-run-ok .sc-run-res"), text: c(".sc-run-ok .sc-run-sum"),
               bg: getComputedStyle(document.querySelector(".sc-hist-cell")).backgroundColor, scheme: matchMedia("(prefers-color-scheme: dark)").matches }; })()""")
    assert colors["scheme"] is dark
    assert colors["fail"] != colors["ok"] and colors["fail"] != colors["bg"] and colors["text"] != colors["bg"], colors

    # a second press closes it
    press(browser, "a-failing")
    assert wait_for(browser, HIST % ("a-failing", ".sc-run") + ".length === 0")


def test_a_job_read_from_logs_is_marked_and_its_why_opens_on_a_press_only(served, browser, advanced_on):
    open_ui(served, browser, True)
    press(browser, "c-oldstyle")
    assert wait_for(browser, HIST % ("c-oldstyle", ".sc-run") + ".length === 2")
    got = browser.evaluate("""(() => { const r = document.querySelector('.sc-hist-row[data-job="c-oldstyle.timer"]'), b = r.querySelector(".exp-help"), p = r.querySelector(".exp-pop");
      return { chip: r.querySelector(".sc-fromlogs").innerText, words: [...r.querySelectorAll(".sc-run-res")].map((x) => x.innerText), shut: [b.getAttribute("aria-expanded"), p.hidden] }; })()""")
    assert got == {"chip": "from logs", "words": ["ok", "unknown"], "shut": ["false", True]}, got   # a tooltip is not open until pressed
    browser.evaluate("document.querySelector('.sc-hist-row[data-job=\"c-oldstyle.timer\"] .exp-help').click(); ''")
    assert wait_for(browser, "document.querySelector('.sc-hist-row[data-job=\"c-oldstyle.timer\"] .exp-pop').hidden === false")
    assert browser.evaluate("document.documentElement.scrollWidth") <= 390


def test_a_job_with_no_record_and_nothing_in_the_journal_says_there_is_no_record_yet(served, browser, advanced_on):
    open_ui(served, browser, True)
    press(browser, "d-quiet")
    assert wait_for(browser, HIST % ("d-quiet", ".sc-hist-note") + ".length === 1")
    assert browser.evaluate("document.querySelector('.sc-hist-row[data-job=\"d-quiet.timer\"] .sc-hist-note').innerText") == "No record yet."
    assert browser.evaluate("document.querySelectorAll('.sc-hist-row .sc-run').length") == 0


def test_a_history_that_cannot_be_read_says_so_and_the_page_goes_on(served, browser, advanced_on):
    open_ui(served, browser, True)
    press(browser, "b-fine")   # the stub knows no runs for this job and answers 404
    assert wait_for(browser, HIST % ("b-fine", ".sc-hist-err") + ".length === 1")
    assert "404" in browser.evaluate("document.querySelector('.sc-hist-err').innerText")
    assert browser.evaluate("document.querySelectorAll('#sc-body .sc-row').length") == 4


# ---- the optional board item a run names --------------------------------------------------------------------------------------

def test_the_last_sala_run_item_line_is_the_records_item(tmp_path):
    p = wrapped(tmp_path, "print('sala-run-item: demo/41'); print('sala-run-item: demo/42'); print('sala-run-summary: 3 left'); import sys; sys.exit(1)")
    assert p.returncode == 1
    [rec] = records(tmp_path)
    assert rec["item"] == "demo/42" and rec["result"] == "failed" and rec["summary"] == "3 left"


@pytest.mark.parametrize("ref", ["", "not an item", "demo/", "demo/12x", "../x/1", "demo/1234567890", "demo#5"])
def test_a_text_that_is_no_board_reference_leaves_no_item(tmp_path, ref):
    wrapped(tmp_path, f"print('sala-run-item: {ref}')")
    [rec] = records(tmp_path)
    assert "item" not in rec and rec["result"] == "ok"


def test_a_record_without_an_item_is_as_valid_and_reads_as_none(tmp_path):
    put(tmp_path, "demo", rec(1000), rec(2000, "failed", reason="boom", item="demo/7"))
    old, new = JR.history(tmp_path, "demo", "user", "demo.service", run=lambda argv: (1, ""))["runs"][::-1]
    assert old["item"] == "" and new["item"] == "demo/7"
    assert JR.last_record(tmp_path, "demo")["item"] == "demo/7"
    put(tmp_path, "old", rec(1000))
    assert "item" not in JR.last_record(tmp_path, "old")


def test_an_item_that_is_not_a_board_reference_is_not_passed_on(tmp_path):
    put(tmp_path, "demo", rec(1000, "failed", item="<script>x</script>"))
    assert JR.last_record(tmp_path, "demo").get("item") is None
