"""A test browser leaves no profile folder behind: close() removes its own, and a killed run's is removed too."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

import conftest
from conftest import CDP, PROFILE_MARK, PROFILE_PREFIX, chromium_binary

# A test process of its own that starts a browser and then waits to be killed; it prints the browser's pid.
RUN = """import sys, time
from conftest import CDP
c = CDP(sys.argv[1], 390, 844)
print(c.p.pid, c.profile, flush=True)
time.sleep(600)
"""


def gone(path: Path) -> bool:
    end = time.time() + 30
    while path.exists() and time.time() < end:
        time.sleep(0.1)
    return not path.exists()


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
    box_dir = conftest._run_folder("bx-", "/tmp")
    try:
        home, tmp = Path(box_dir, "home"), Path(box_dir, "tmp")
        home.mkdir()
        tmp.mkdir()
        for name in [n for n in os.environ if n.startswith("XDG_")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("TMPDIR", str(tmp))
        monkeypatch.setattr(tempfile, "tempdir", str(tmp))
        yield binary, home, tmp
    finally:
        shutil.rmtree(box_dir, ignore_errors=True)


def test_close_removes_the_profile(box):
    binary, home, tmp = box
    c = CDP(binary, 390, 844)
    try:
        profile = Path(c.profile)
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
        run.kill()
        run.wait()
        end = time.time() + 20
        while running(pids[0]) and time.time() < end:
            time.sleep(0.1)
        assert not running(pids[0])
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
        run.stdout.close()
        for pid in pids:   # the browser and the forked child of this run only
            if pid and running(pid):
                os.kill(pid, signal.SIGKILL)


def test_a_killed_runs_profile_is_removed(box):
    binary, home, _ = box
    run = subprocess.Popen([sys.executable, "-c", RUN, binary], cwd=Path(__file__).parent, stdout=subprocess.PIPE, text=True)
    try:
        pid, profile = run.stdout.readline().split()
        left = Path(profile)
        os.utime(left, (0, 0))   # old enough to be swept, but its run is alive and holds it
        conftest._sweep_profiles(str(left.parent))
        assert left.exists()
        run.send_signal(signal.SIGKILL)
        run.wait()
        assert gone(left)
        assert not running(int(pid))
    finally:
        if run.poll() is None:
            run.kill()
            run.wait()
        run.stdout.close()
    assert not list(home.rglob("scoped_dir*"))
