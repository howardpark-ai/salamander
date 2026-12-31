"""lib/machinereadings.py, the collector of the machine readings file (docs/machine-readings.md), against a fake `ssh`
found first on PATH. No host is reached: the fake runs what it is given with this box's `sh`, under a made-up home
folder per target.

What a wrong answer costs: a machine that is down drawn as online, a refused login drawn as offline, an ssh message with
an address in the file or the output, a half-written file read by the page, or one dead machine that stops the rest.
Every name here is made up.
"""

from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[2] / "lib" / "machinereadings.py"
ADDRESS = "192.0.2.7"  # a documentation address: the fake ssh writes it in its messages, and it must go nowhere
MEM = "MemTotal: 1000 kB\nMemAvailable: 250 kB\n"

# `ssh <options> -- <target> <command>`: the target decides how it answers
FAKE_SSH = r"""#!/bin/sh
printf '%s\n' "$*" >> "$SHIM/calls"
while [ "$#" -gt 0 ] && [ "$1" != -- ]; do [ "$1" = -O ] && exit 0; shift; done
shift
target=$1
shift
case "$target" in
    hang*) sleep 30; exit 255 ;;
    flood*) exec yes aaaaaaaaaaaaaaaa ;;
    errflood*) exec yes aaaaaaaaaaaaaaaa >&2 ;;
    down*) echo "ssh: connect to host @ADDR@ port 22: Connection timed out" >&2; exit 255 ;;
    locked*) echo "someone@@ADDR@: Permission denied (publickey)." >&2; exit 255 ;;
esac
export HOME="$SHIM/homes/$target"
input=$(mktemp "$SHIM/in.XXXXXX")
cat > "$input"
if grep -q /proc/stat "$input"; then
    echo probe >> "$SHIM/probes"
    cat "$HOME/probe" 2>/dev/null
    rc=$?
else
    sh -c "$*" < "$input"
    rc=$?
fi
rm -f "$input"
exit $rc
""".replace("@ADDR@", ADDRESS)


def load():
    spec = importlib.util.spec_from_file_location("sala_lib_machinereadings", LIB)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Box:
    def __init__(self, root: Path) -> None:
        self.root = root
        script(root / "bin" / "ssh", FAKE_SSH)
        (root / "homes").mkdir()
        (root / "tmp").mkdir()
        self.state = root / "state"
        self.out = root / "out dir's" / "machine-readings.json"  # a space and a quote: every path is quoted

    def home(self, target: str, claude: str | None = "9.8.7", sala: bool = True, busy: int = 100) -> str:
        """A machine that answers: its claude, sala checkout and what its /proc says. The checkout's short commit."""
        home = self.root / "homes" / target
        home.mkdir(parents=True, exist_ok=True)
        (home / "probe").write_text(f"boot-1\n6.0.0-generic\ncpu {busy} 0 0 100 0 0 0 0 0 0\n{MEM}")
        if claude:
            script(home / ".local" / "bin" / "claude", f"#!/bin/sh\necho '{claude} (Claude Code)'\n")
        if not sala:
            return ""
        repo = home / "salamander"
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(home),
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        script(repo / "bin" / "salamander", "#!/bin/sh\n")
        (home / ".local" / "bin").mkdir(parents=True, exist_ok=True)
        (home / ".local" / "bin" / "sala").symlink_to(repo / "bin" / "salamander")
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(repo), *args], env=env, check=True)
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def config(self, machines: dict[str, str], puts: list[tuple[str, Path]] | None = None, extra: str = "") -> Path:
        text = f"state = {json.dumps(str(self.state))}\n"
        for name, target in machines.items():
            text += f"[machines.{json.dumps(name)}]\nssh = {json.dumps(target)}\n"
        for target, path in [("web-box", self.out)] if puts is None else puts:
            text += f"[[put]]\nssh = {json.dumps(target)}\npath = {json.dumps(str(path))}\n"
        f = self.root / "readings.toml"
        f.write_text(text + extra)
        return f

    def run(self, config: Path, *args: str) -> subprocess.CompletedProcess:
        (self.root / "homes" / "web-box").mkdir(exist_ok=True)
        env = {
            "PATH": f"{self.root}/bin:/usr/bin:/bin",
            "SHIM": str(self.root),
            "HOME": str(self.root / "homes" / "here"),
            "TMPDIR": str(self.root / "tmp"),
        }
        return subprocess.run(
            [sys.executable, str(LIB), "collect", "--config", str(config), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def in_process(self, monkeypatch) -> None:
        monkeypatch.setenv("PATH", f"{self.root}/bin:/usr/bin:/bin")
        monkeypatch.setenv("SHIM", str(self.root))

    def doc(self) -> dict:
        return json.loads(self.out.read_text())

    def calls(self) -> str:
        p = self.root / "calls"
        return p.read_text() if p.exists() else ""

    def probes(self) -> int:
        p = self.root / "probes"
        return len(p.read_text().splitlines()) if p.exists() else 0


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def test_the_file_says_who_answered_and_what_they_run(box):
    commit = box.home("alpha")
    before = int(time.time())
    r = box.run(box.config({"alpha-box": "alpha", "beta-box": "down-beta"}))
    assert r.returncode == 0, r.stdout + r.stderr
    d = box.doc()
    assert set(d) == {"schema", "written", "machines", "test_slots"} and d["schema"] == 1
    assert before <= d["written"] <= time.time() and d["test_slots"]["at"] >= before
    assert d["test_slots"] == {"at": d["test_slots"]["at"], "ok": False, "bad": 0, "hosts": {}}
    a, b = d["machines"]["alpha-box"], d["machines"]["beta-box"]
    keys = {"read_at", "last_seen", "online", "versions", "cpu", "mem", "points", "why"}
    assert set(a) == set(b) == keys
    assert a["online"] is True and a["versions"] == {"claude": "9.8.7", "sala": commit}
    assert a["mem"] == 75.0 and a["cpu"] is None and a["points"] == [] and a["why"] == {"cpu": "none_here"}
    assert a["read_at"] >= before and a["last_seen"] == a["read_at"]
    assert (
        b["online"] is False
        and b["versions"] is None
        and b["cpu"] is None
        and b["mem"] is None
        and b["last_seen"] is None
    )
    assert b["why"] == dict.fromkeys(("online", "versions", "cpu", "mem"), "unreachable") and b["read_at"] >= before
    assert ADDRESS not in box.out.read_text() + r.stdout + r.stderr
    assert box.out.stat().st_mode & 0o777 == 0o644 and os.listdir(box.out.parent) == ["machine-readings.json"]


def test_a_refused_login_is_unknown_not_offline(box):
    r = box.run(box.config({"gamma-box": "locked"}))
    g = box.doc()["machines"]["gamma-box"]
    assert g["online"] is None and g["why"]["online"] == "no_login" and g["why"]["versions"] == "no_login"
    assert ADDRESS not in box.out.read_text() + r.stdout + r.stderr


def test_a_machine_with_no_claude_and_no_sala_says_none_here(box):
    box.home("alpha", claude=None, sala=False)
    box.run(box.config({"alpha-box": "alpha"}))
    a = box.doc()["machines"]["alpha-box"]
    assert a["online"] is True and a["versions"] is None and a["why"]["versions"] == "none_here"


@pytest.mark.parametrize("place", [".npm-global/bin", ".nvm/versions/node/v22.1.0/bin", ".bun/bin", ".volta/bin"])
def test_a_claude_installed_outside_the_logins_path_is_found(box, place):
    box.home("alpha", claude=None, sala=False)
    script(box.root / "homes" / "alpha" / place / "claude", "#!/bin/sh\necho '3.2.1 (Claude Code)'\n")
    box.run(box.config({"alpha-box": "alpha"}))
    assert box.doc()["machines"]["alpha-box"]["versions"] == {"claude": "3.2.1", "sala": ""}


def test_a_named_ssh_config_goes_to_every_ssh(box):
    box.home("alpha")
    conf = box.root / "ssh.conf"
    conf.write_text("")
    f = box.config({"alpha-box": "alpha"})
    f.write_text(f"ssh_config = {json.dumps(str(conf))}\n" + f.read_text())
    r = box.run(f)
    assert r.returncode == 0, r.stderr
    calls = box.calls().splitlines()
    assert calls and all(line.startswith(f"-F {conf} ") for line in calls), calls


@pytest.mark.parametrize("name", ["absent.conf", "."])
def test_a_missing_ssh_config_is_a_config_error(box, name):
    f = box.config({"alpha-box": "alpha"})
    f.write_text(f"ssh_config = {json.dumps(str(box.root / name))}\n" + f.read_text())
    r = box.run(f)
    assert r.returncode == 2 and "ssh_config must name a regular file" in r.stderr and not box.calls()


def test_this_box_is_asked_without_ssh(box):
    box.home("here")
    r = box.run(box.config({"here-box": ""}, puts=[("", box.out)]))
    assert r.returncode == 0, r.stderr
    assert box.doc()["machines"]["here-box"]["versions"]["claude"] == "9.8.7" and box.calls() == ""


def test_last_seen_outlives_the_machine_going_away(box):
    box.home("alpha")
    box.run(box.config({"alpha-box": "alpha"}))
    seen = box.doc()["machines"]["alpha-box"]["last_seen"]
    box.run(box.config({"alpha-box": "down"}))
    a = box.doc()["machines"]["alpha-box"]
    assert a["online"] is False and a["last_seen"] == seen


def test_a_health_sample_is_taken_only_when_the_last_is_a_period_old_and_old_points_stay_out(box):
    box.home("alpha", busy=100)
    cfg = box.config({"alpha-box": "alpha"})
    box.run(cfg)
    box.run(cfg)
    assert box.probes() == 1  # the second run came within the period
    f = box.state / "alpha-box.json"
    doc = json.loads(f.read_text())
    now = int(time.time())
    doc["last"]["t"] = now - 300
    doc["points"] = [[now - 25 * 3600, 1, None, 2, None, 300], [now - 600, 3, None, 4, None, 300]]
    f.write_text(json.dumps(doc))
    (box.root / "homes" / "alpha" / "probe").write_text(f"boot-1\n6.0.0-generic\ncpu 250 0 0 150 0 0 0 0 0 0\n{MEM}")
    box.run(cfg)
    a = box.doc()["machines"]["alpha-box"]
    assert box.probes() == 2 and [p[1] for p in a["points"]] == [3, 75.0]
    assert a["cpu"] == 75.0 and a["mem"] == 75.0 and a["why"] == {}


def test_a_failed_put_fails_the_run_and_the_others_still_happen(box):
    box.home("alpha")
    other = box.root / "second" / "r.json"
    r = box.run(box.config({"alpha-box": "alpha"}, puts=[("down-web", box.out), ("web-box", other)]))
    assert r.returncode != 0
    assert json.loads(other.read_text())["machines"]["alpha-box"]["online"] is True and not box.out.exists()
    assert ADDRESS not in r.stdout + r.stderr and "put 1" in r.stdout + r.stderr


def test_two_runs_never_overlap(box):
    box.home("alpha")
    cfg = box.config({"alpha-box": "alpha"})
    box.state.mkdir()
    with open(box.state / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        r = box.run(cfg)
    assert r.returncode == 0 and "another run" in r.stdout and box.calls() == "" and not box.out.exists()


def test_dry_run_prints_each_command_and_runs_nothing(box):
    r = box.run(
        box.config(
            {"alpha-box": "alpha", "here-box": "", "beta-box": f"someone@{ADDRESS}"},
            puts=[("web-box", box.out), ("", box.root / "local.json")],
        ),
        "--dry-run",
    )
    assert r.returncode == 0, r.stderr
    assert box.calls() == "" and not box.state.exists() and not box.out.exists()
    for words in (
        "alpha-box: ssh -o BatchMode=yes",
        "-- alpha 'sh -s'",
        "here-box: sh -s",
        "put 1: ssh",
        "put 2: sh -c",
        "mv -f",
    ):
        assert words in r.stdout, (words, r.stdout)
    assert ADDRESS not in r.stdout and "<target>" in r.stdout


SLOTS = """from __future__ import annotations
from dataclasses import dataclass

@dataclass
class Run:
    session: str
    label: str
    since: float

def reading(dir, now):
    host = {"total": 3, "running": [Run("proj-ab12", "demo: pytest", now).__dict__], "waiting": []}
    return {"at": int(now), "ok": True, "bad": 0, "hosts": {dir.rsplit("/", 1)[-1]: host}}

if __name__ == "__main__":
    raise SystemExit("run as a program")
"""


@pytest.mark.parametrize("target", ["slots", ""])
def test_the_test_slots_reading_is_copied(box, target):
    box.home("slots", sala=False)
    mod = box.root / "testslots.py"
    mod.write_text(SLOTS)
    extra = f'[test_slots]\nssh = "{target}"\nmodule = "{mod}"\ndir = "/srv/slot-dir"\n'
    box.run(box.config({}, extra=extra))
    t = box.doc()["test_slots"]
    assert t["ok"] is True and t["hosts"]["slot-dir"]["total"] == 3
    assert t["hosts"]["slot-dir"]["running"][0]["label"] == "demo: pytest"


@pytest.mark.parametrize("how", ["raises", "missing", "down", "not a dict"])
def test_a_test_slots_failure_is_ok_false_and_the_run_goes_on(box, how):
    mod = box.root / "testslots.py"
    if how != "missing":
        mod.write_text(
            {
                "raises": "def reading(d, n):\n    raise ValueError('x')\n",
                "down": SLOTS,
                "not a dict": "def reading(d, n):\n    return [1]\n",
            }[how]
        )
    (box.root / "homes" / "slots").mkdir()
    extra = f'[test_slots]\nssh = "{"down" if how == "down" else "slots"}"\nmodule = "{mod}"\ndir = "/srv/x"\n'
    r = box.run(box.config({}, extra=extra))
    assert r.returncode == 0, r.stderr
    t = box.doc()["test_slots"]
    assert (
        t["ok"] is False
        and t["hosts"] == {}
        and t["at"] > 0
        and ADDRESS not in box.out.read_text() + r.stdout + r.stderr
    )


@pytest.mark.parametrize("text", [None, "not [toml", "state = 3\n", "state = '/tmp/x'\nmachines = 1\n"])
def test_a_config_that_cannot_be_used_stops_before_any_ssh(box, text):
    f = box.root / "bad.toml"
    if text is not None:
        f.write_text(text)
    r = box.run(f)
    assert r.returncode != 0 and "Traceback" not in r.stderr and box.calls() == ""


def test_the_file_stays_under_1_mib_by_dropping_the_oldest_points(box):
    now = int(time.time())
    names = [f"box-{i:02d}" for i in range(40)]
    box.state.mkdir()
    for name in names:
        box.home(name, claude=None, sala=False)
        points = [[now - 300 * k, 12.3, 1.5, 45.6, 0.5, 300] for k in range(1000, 0, -1) if 300 * k < 23 * 3600]
        points = [[t + j, *rest] for t, *rest in points for j in range(4)]
        last = {"t": now, "boot": "boot-1", "total": 200, "busy": 100, "mem": 75.0, "cpu_us": None, "mem_us": None}
        doc = {"schema": 1, "side": "linux", "last": last, "points": points}
        (box.state / f"{name}.json").write_text(json.dumps(doc))
    r = box.run(box.config({n: n for n in names}))
    assert r.returncode == 0, r.stderr
    assert box.out.stat().st_size < 1024 * 1024
    kept = [p[0] for m in box.doc()["machines"].values() for p in m["points"]]
    assert len(kept) > 10000 and max(kept) > now - 600 and min(kept) > now - 23 * 3600 + 3600


def test_the_test_slots_time_is_this_runs_and_every_host_is_kept_idle_ones_too(box):
    run = {"session": "proj-ab12", "label": "pytest test_demo.py", "since": 7}
    idle = {"total": 4, "running": [], "waiting": []}
    hosts = {"busy-box": {"total": 2, "running": [run], "waiting": [run]}, "idle-box": idle}
    mod = box.root / "testslots.py"
    mod.write_text(f"def reading(d, now):\n    return {{'at': 5, 'ok': True, 'bad': 1, 'hosts': {hosts!r}}}\n")
    before = int(time.time())
    box.run(box.config({}, extra=f'[test_slots]\nssh = ""\nmodule = "{mod}"\ndir = "/srv/x"\n'))
    t = box.doc()["test_slots"]
    assert t["at"] >= before and t["hosts"] == hosts and t["ok"] is True and t["bad"] == 1


def test_a_hanging_host_is_cut_at_its_total_time_and_holds_no_other_back(box, monkeypatch):
    mod = load()
    box.home("alpha")
    box.in_process(monkeypatch)
    monkeypatch.setattr(mod, "HOST_S", 2)
    saved: list[dict] = []
    monkeypatch.setattr(mod, "encode", lambda doc: saved.append(doc) or b"")
    machines = {f"hang-{i}": f"hang-{i}" for i in range(12)} | {"alpha-box": "alpha"}
    start = time.monotonic()
    assert mod.collect({"state": box.state, "machines": machines, "puts": [], "slots": None}) == 0
    assert time.monotonic() - start < 8
    got = saved[0]["machines"]
    assert got["alpha-box"]["online"] is True and got["hang-11"]["online"] is False
    assert got["hang-11"]["why"]["online"] == "unreachable"


def test_only_the_forms_fields_of_the_test_slots_go_into_the_file(box):
    mod = box.root / "testslots.py"
    said = "{'at': 1, 'ok': True, 'bad': 0, 'hosts': {}, 'token': 'x', 'log': '/p'}"
    mod.write_text(f"def reading(d, now):\n    return {said}\n")
    box.run(box.config({}, extra=f'[test_slots]\nssh = ""\nmodule = "{mod}"\ndir = "/srv/x"\n'))
    assert set(box.doc()["test_slots"]) == {"at", "ok", "bad", "hosts"}


SLOTS_MODULE = 'def reading(d, now):\n'


def slots_run(box, body: str) -> subprocess.CompletedProcess:
    mod = box.root / "testslots.py"
    mod.write_text(SLOTS_MODULE + body)
    return box.run(box.config({}, extra=f'[test_slots]\nssh = ""\nmodule = "{mod}"\ndir = "/srv/x"\n'))


def strict(text: str) -> dict:
    def never(word: str):
        raise AssertionError(word)

    return json.loads(text, parse_constant=never)


def test_the_test_slots_answer_is_rebuilt_field_by_field(box):
    body = f"""    run = {{"session": "proj-ab12", "label": "demo: pytest", "since": 7}}
    run.update({{"ip": "{ADDRESS}", "path": "/var/tmp/x"}})
    bad = [{{"session": "{ADDRESS}", "label": "x" * 100_000, "since": float("nan")}},
           {{"session": "/var/tmp/x", "label": "pytest /var/tmp/x/test_a.py", "since": float("inf")}},
           {{"session": "a@b", "label": "{ADDRESS}", "since": True}},
           {{"session": "host.example.com", "label": "host.example.com"}}]
    host = {{"total": 1e308, "running": [run] + bad, "waiting": [run] * 500, "address": "{ADDRESS}"}}
    hosts = {{"box-a": host, "{ADDRESS}": host, "/srv": host, "192-0-2-7": host, "box-b": 5}}
    hosts.update({{f"h{{i}}": {{}} for i in range(100)}})
    return {{"at": 1, "ok": True, "bad": float("nan"), "hosts": hosts, "token": "x"}}
"""
    r = slots_run(box, body)
    assert r.returncode == 0, r.stderr
    text = box.out.read_text()
    assert len(text.encode()) < 1024 * 1024
    assert ADDRESS not in text and "/home" not in text and "example.com" not in text
    t = strict(text)["test_slots"]
    assert set(t) == {"at", "ok", "bad", "hosts"} and t["ok"] is True and isinstance(t["bad"], int)
    assert "box-a" in t["hosts"] and len(t["hosts"]) <= 20 and "192-0-2-7" not in t["hosts"]
    a = t["hosts"]["box-a"]
    assert set(a) == {"total", "running", "waiting"} and a["total"] == 0 and len(a["waiting"]) == 200
    assert a["running"][0] == {"session": "proj-ab12", "label": "demo: pytest", "since": 7}
    assert a["running"][1:] == [{"session": "", "label": "", "since": 0}] * 4


@pytest.mark.parametrize("body", ['    print("[" * 100000)\n    raise SystemExit(0)\n',
                                  '    print("x" * 3_000_000)\n    raise SystemExit(0)\n'])
def test_a_reply_too_deep_or_too_long_is_ok_false_and_the_run_goes_on(box, body):
    r = slots_run(box, body)
    assert r.returncode == 0 and "Traceback" not in r.stderr, r.stderr
    assert box.doc()["test_slots"]["ok"] is False and box.doc()["test_slots"]["hosts"] == {}


@pytest.mark.parametrize("target", ["flood-a", "errflood-a"])
def test_a_host_that_floods_is_cut_and_said_to_be_in_error(box, target):
    start = time.monotonic()
    r = box.run(box.config({"a-box": target}))
    assert r.returncode == 0 and time.monotonic() - start < 15, r.stderr
    a = box.doc()["machines"]["a-box"]
    assert a["versions"] is None and a["why"]["versions"] in ("error", "unreachable")


def test_remote_words_that_are_not_readings_stay_out(box):
    box.home("alpha", claude=ADDRESS, sala=False)
    (box.root / "homes" / "alpha" / "probe").write_text(
        "boot-1\n6.0.0\ncpu 1 0 0 1 0 0 0 0 0 0\nMemTotal: 1 kB\nMemAvailable: 1" + "0" * 300 + " kB\n")
    script(box.root / "homes" / "alpha" / "salamander" / "x", "")
    box.run(box.config({"alpha-box": "alpha"}))
    a = strict(box.out.read_text())["machines"]["alpha-box"]
    assert ADDRESS not in box.out.read_text() and a["versions"] is None and a["why"]["versions"] == "error"
    assert a["mem"] is None and a["why"]["mem"] == "error" and a["points"] == []


@pytest.mark.parametrize("claude, sala, want", [
    ("2.1.5", "abc1234", ("2.1.5", "abc1234")), ("2.1.5-beta.1", "0f0f", ("2.1.5-beta.1", "0f0f")),
    ("192.0.2.7", "my-host", ("", "")), ("host.example.com", "ABCDEFG", ("", "")), ("1e302", "1" * 60, ("", ""))])
def test_a_version_looks_like_one(claude, sala, want):
    mod = load()
    got, _ = mod._versions(f"answered\nclaude {claude}\nsala {sala}\n")
    assert (got or {"claude": "", "sala": ""}) == dict(zip(("claude", "sala"), want, strict=True))


def test_the_puts_run_at_once_each_with_its_own_limit_and_the_run_fits_a_minute(box, monkeypatch):
    mod = load()
    assert mod.HOST_S + mod.PUT_S < 60
    unit = (LIB.parents[1] / "systemd" / "machine-readings.service").read_text()
    assert "TimeoutStartSec=60" in unit
    box.in_process(monkeypatch)
    monkeypatch.setattr(mod, "PUT_S", 2)
    other = box.root / "other.json"
    puts = [("hang-1", str(box.out)), ("hang-2", str(box.out)), ("hang-3", str(box.out)), ("web-box", str(other))]
    (box.root / "homes" / "web-box").mkdir()
    start = time.monotonic()
    assert mod.collect({"state": box.state, "machines": {}, "puts": puts, "slots": None}) == 1
    assert time.monotonic() - start < 5 and other.exists()


def test_a_put_refuses_a_folder_and_makes_its_folders_readable(box):
    box.out.mkdir(parents=True)
    deep = box.root / "new" / "deeper" / "r.json"
    mask = os.umask(0o077)
    try:
        r = box.run(box.config({}, puts=[("web-box", box.out), ("web-box", deep)]))
    finally:
        os.umask(mask)
    assert r.returncode == 1 and "put 1 failed" in r.stderr and os.listdir(box.out) == []
    assert deep.parent.stat().st_mode & 0o777 == 0o755 and deep.parent.parent.stat().st_mode & 0o777 == 0o755


@pytest.mark.parametrize("signum", [signal.SIGHUP, signal.SIGINT, signal.SIGTERM])
def test_a_put_that_is_signalled_leaves_no_temporary_file(box, signum):
    own = box.root / "putsh"   # this test's own copy of sh, so the signal goes to a binary that is its own
    shutil.copy(os.path.realpath("/bin/sh"), own)
    folder = box.root / "dest"
    argv = load().put_argv("", str(folder / "r.json"), 10)
    p = subprocess.Popen([str(own), *argv[1:]], stdin=subprocess.PIPE, env={"PATH": "/usr/bin:/bin"},
                         preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
    try:
        end = time.monotonic() + 10
        while not (folder.is_dir() and os.listdir(folder)):
            assert time.monotonic() < end
            time.sleep(0.02)
        time.sleep(0.2)
        assert os.readlink(f"/proc/{p.pid}/exe") == str(own)
        p.send_signal(signum)
        time.sleep(0.2)
        p.stdin.close()
        p.wait(timeout=10)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    assert os.listdir(folder) == []
