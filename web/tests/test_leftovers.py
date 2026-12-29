"""A test run leaves no temporary folder behind, however it ends: its own folder (the tests' tmp_path), its config home
and its browser's profile. No browser is needed: a stand-in takes a snap Chromium's place, what is left is counted."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import conftest

# The stand-in: the command is a link to `snap`, and what it is told to write under the temp folder lands in a private
# folder instead, as with snap Chromium's private /tmp. It answers the DevTools calls a launch and a close make.
SNAP = "#!" + sys.executable + """
import json, os, sys
profile = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--user-data-dir="))
if profile.startswith(os.environ["TMPDIR"] + "/"):
    profile = os.environ["SNAP_PRIVATE"] + profile
os.makedirs(os.path.join(profile, "Default"), exist_ok=True)
open(os.environ["LAUNCHED"], "w").close()
buf = b""
while chunk := os.read(3, 65536):
    *messages, buf = (buf + chunk).split(b"\\0")
    for m in map(json.loads, messages):
        result = {"targetId": "t", "sessionId": "s", "identifier": "1"}
        os.write(4, json.dumps({"id": m["id"], "result": result}).encode() + b"\\0")
        if m["method"] == "Browser.close":
            sys.exit(0)
"""

# The run under test: a pytest of its own with this folder's conftest, ending the way HOW says.
RUN = """import os, time
import conftest

conftest._real_home = lambda: os.environ["HOME"]   # where a snap's browser gets its folder: never the real home


def test_run(tmp_path):
    (tmp_path / "written").write_text("x")
    c = conftest.CDP(os.environ["STAND_IN"], 390, 844)
    how = os.environ["HOW"]
    if how == "pass":
        c.close()
    elif how == "fail":
        raise AssertionError("on purpose")   # the browser is left open
    else:
        open(os.environ["READY"], "w").close()
        time.sleep(120)
"""


def wait_for(true, seconds: float = 30) -> bool:
    end = time.time() + seconds
    while not true() and time.time() < end:
        time.sleep(0.1)
    return bool(true())


@pytest.mark.parametrize("how", ["pass", "fail", "interrupt", "terminate", "kill"])
def test_a_run_leaves_nothing_behind(tmp_path, how):
    home, tmp, private = tmp_path / "home", tmp_path / "tmp", tmp_path / "private"
    for d in (home, tmp, private):
        d.mkdir()
    (tmp_path / "snap").write_text(SNAP)
    (tmp_path / "snap").chmod(0o755)
    (tmp_path / "chromium").symlink_to("snap")
    (tmp_path / "test_run.py").write_text(RUN)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "XDG_"))}
    env.update(HOME=str(home), TMPDIR=str(tmp), SNAP_PRIVATE=str(private), STAND_IN=str(tmp_path / "chromium"), HOW=how,
               LAUNCHED=str(tmp_path / "launched"), READY=str(tmp_path / "ready"),
               PYTHONPATH=str(Path(conftest.__file__).parent))
    command = [sys.executable, "-m", "pytest", "-q", "-p", "conftest", "-p", "no:cacheprovider",
               "--rootdir", str(tmp_path), "test_run.py"]
    run = subprocess.Popen(command, cwd=tmp_path, env=env, start_new_session=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    try:
        if how in ("interrupt", "terminate", "kill"):
            assert wait_for((tmp_path / "ready").exists, 60), "the run did not get as far as its browser"
            if how == "kill":
                os.killpg(run.pid, signal.SIGKILL)   # as a timeout does: the run's own process group
            else:
                run.send_signal(signal.SIGINT if how == "interrupt" else signal.SIGTERM)
        run.wait(timeout=60)
    finally:
        if run.poll() is None:
            os.killpg(run.pid, signal.SIGKILL)
            run.wait()
    assert (tmp_path / "launched").exists()
    if how in ("pass", "fail"):
        assert run.returncode == (how == "fail")

    def left() -> list:
        found = [*tmp.iterdir(), *private.rglob("*"), *home.glob("snap/chromium/common/*")]
        return sorted(str(p.relative_to(tmp_path)) for p in found)

    wait_for(lambda: not left())
    assert left() == []


def test_the_sweep_removes_a_folder_nothing_holds(tmp_path):
    left = tmp_path / (conftest.PROFILE_PREFIX + "left")
    left.mkdir()
    (left / conftest.PROFILE_MARK).touch()
    os.utime(left, (0, 0))
    conftest._sweep_profiles(str(tmp_path))
    assert not left.exists()
