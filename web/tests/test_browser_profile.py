"""A test browser leaves no profile folder behind: close() removes its own, and the next launch removes a killed run's."""
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

import conftest
from conftest import CDP, PROFILE_MARK, PROFILE_PREFIX, chromium_binary, end_group, group_running

# A test process of its own that starts a browser and then waits to be killed; it prints the browser's pid.
RUN = """import sys, time
from conftest import CDP
c = CDP(sys.argv[1], 390, 844)
print(c.p.pid, flush=True)
time.sleep(600)
"""


def running(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.fixture
def box(monkeypatch):
    """The browser's binary, and an empty HOME and TMPDIR for it."""
    binary = chromium_binary()   # before HOME moves: playwright's download is looked for under it
    if not binary:
        pytest.skip("no headless Chromium")
    # short paths under /tmp: Chromium makes a unix socket under TMPDIR, whose path holds some 100 bytes, and pytest's tmp_path can be longer
    with tempfile.TemporaryDirectory(prefix="bx-", dir="/tmp") as box_dir:
        home, tmp = Path(box_dir, "home"), Path(box_dir, "tmp")
        home.mkdir()
        tmp.mkdir()
        for name in [n for n in os.environ if n.startswith("XDG_")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("TMPDIR", str(tmp))
        monkeypatch.setattr(tempfile, "tempdir", str(tmp))
        yield binary, home, tmp


def test_close_removes_the_profile(box):
    binary, home, tmp = box
    c = CDP(binary, 390, 844)
    try:
        [profile] = tmp.glob(PROFILE_PREFIX + "*")
        assert {f.name for f in profile.iterdir()} - {PROFILE_MARK}, "Chromium wrote nothing into the profile it was given"
    finally:
        c.close()
    c.close()
    assert not profile.exists()
    assert not list(home.rglob("scoped_dir*"))


@pytest.mark.parametrize("binary", ["/bin/false", "/nonexistent"])   # the browser dies at once; the launcher cannot exec it
def test_a_failed_launch_removes_its_profile(box, binary):
    _, _, tmp = box
    with pytest.raises((RuntimeError, OSError)):
        CDP(binary, 390, 844)
    assert not list(tmp.glob(PROFILE_PREFIX + "*"))


def test_the_sweep_leaves_a_folder_it_did_not_make(box):
    _, _, tmp = box
    other = tmp / (PROFILE_PREFIX + "someone-elses")
    other.mkdir()
    os.utime(other, (0, 0))
    conftest._sweep_profiles()
    assert other.exists()


# A run whose browser cannot learn of its death from the pipe: it prints the browser's pid and the forked child's, or 0.
UNTOLD = """import os, signal, sys, time
from conftest import CDP
c = CDP(sys.argv[1], 390, 844)
child = 0
if sys.argv[2] == "held":   # a forked worker keeps the run's end of the pipe open
    child = os.fork()
    if not child:
        time.sleep(600)
        os._exit(0)
else:   # the browser no longer reads the pipe
    os.kill(c.p.pid, signal.SIGSTOP)
print(c.p.pid, child, flush=True)
time.sleep(600)
"""


@pytest.mark.parametrize("how", ["held", "stopped"])
def test_a_killed_run_takes_its_browser_with_it(box, how):
    binary, _, _ = box
    run = subprocess.Popen([sys.executable, "-c", UNTOLD, binary, how], cwd=Path(__file__).parent,
                           stdout=subprocess.PIPE, text=True)
    pids = []
    try:
        pids = [int(n) for n in run.stdout.readline().split()]
        assert os.getpgid(pids[0]) == pids[0]   # a group of the browser's own: its child processes are waited for too
        run.kill()
        run.wait()
        end = time.time() + 20
        while group_running(pids[0]) and time.time() < end:
            time.sleep(0.1)
        assert not group_running(pids[0])
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
        run.stdout.close()
        if pids:   # the browser's group and the forked child of this run only
            end_group(pids[0], 5)   # before box removes the folders they write into
            if pids[1] and running(pids[1]):
                os.kill(pids[1], signal.SIGKILL)


def test_the_next_launch_removes_a_killed_runs_profile(box):
    binary, home, tmp = box
    run = subprocess.Popen([sys.executable, "-c", RUN, binary], cwd=Path(__file__).parent, stdout=subprocess.PIPE, text=True)
    browser = 0
    try:
        browser = int(run.stdout.readline())
        [left] = tmp.glob(PROFILE_PREFIX + "*")
        conftest._sweep_profiles()
        assert left.exists()
        os.utime(left, (0, 0))   # old enough to be swept, but its run is alive and holds it
        conftest._sweep_profiles()
        assert left.exists()
        assert os.getpgid(browser) == browser
        run.send_signal(signal.SIGKILL)
        run.wait()
        end = time.time() + 60
        while group_running(browser) and time.time() < end:   # its pipe closed with the run, and it exits
            time.sleep(0.1)
        assert not group_running(browser)
        os.utime(left, (0, 0))
        CDP(binary, 390, 844).close()
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
        run.stdout.close()
        if browser:   # never group 0, which is this process's own
            end_group(browser, 5)
    assert not list(tmp.glob(PROFILE_PREFIX + "*"))
    assert not list(home.rglob("scoped_dir*"))
