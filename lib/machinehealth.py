#!/usr/bin/env python3
"""machinehealth.py: each machine's CPU and memory over the last 24 hours, for the web Machines tab (docs/machine-health.md).

  machinehealth.py sample [--dry-run]   one reading of every listed machine (a job runs it every 5 minutes): this box's /proc is read
                                        here, another machine's over ssh with BatchMode (no prompt, no window, nothing installed).
                                        --dry-run says whom it would ask and asks nobody.

One file a machine, `<dir>/<name in lower case>.json` (SALA_MACHINE_HEALTH_DIR, else $XDG_STATE_HOME/machine-health):

  {"schema": 1, "side": "linux" | "wsl", "last": {the last reading's raw counters}, "points": [[t, cpu, cpu_wait, mem, mem_wait, seconds], ...]}

A point is the interval of `seconds` that ends at t (epoch s), its figures in percent: cpu = time the CPUs were busy (/proc/stat), cpu_wait = time at least one
task waited for a CPU (PSI cpu `some`), mem = memory not available at t (MemTotal - MemAvailable), mem_wait = time every non-idle task
was stalled on memory at once (PSI memory `full`). A wait is null on a kernel without PSI. Both waits come from PSI's cumulative
`total=`, so nothing between two readings is missed. A machine that was not reached, restarted, or was last read more than MAX_STEP_S
ago gets no point: a gap, never a zero. Points older than KEEP_S are dropped; a malformed stored point or reading is skipped.

THE OVERLOAD RULE (work falling behind, as apart from high use): cpu_wait >= CPU_LIMIT or mem_wait >= MEM_LIMIT over one point.
`some` and `full` are as the Linux kernel defines them (Documentation/accounting/psi, J. Weiner, April 2018,
https://docs.kernel.org/accounting/psi.html); the two limits are sala's own choice, that document names none.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PERIOD_S = 300
MAX_STEP_S = 660            # two readings further apart than this make no point, and the graph's line breaks there
WINDOW_S = 24 * 3600
KEEP_S = 48 * 3600
CPU_LIMIT = 50.0
MEM_LIMIT = 10.0
SSH_TIMEOUT = 30
OUT_MAX = 64 * 1024         # bytes a command may write before it is cut
OVER = -1000                # its exit code then
HOLD_S = 1800               # how long a login that gave no reading is left alone
MAX_BYTES = 1024 * 1024
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
REFUSED_RE = re.compile(rb"Permission denied|Too many authentication failures|Host key verification failed")

# POSIX sh, run as is on this box and on another over ssh's stdin; it only reads /proc
PROBE = """cat /proc/sys/kernel/random/boot_id || exit 1
cat /proc/sys/kernel/osrelease
head -n 1 /proc/stat
grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
sed 's/^/psi-cpu /' /proc/pressure/cpu 2>/dev/null
sed 's/^/psi-mem /' /proc/pressure/memory 2>/dev/null
sed 's/^/mid /' /etc/machine-id 2>/dev/null
exit 0
"""


def _lib(file: str, name: str):
    """A module of this folder loaded by path (machine-follow.py has a hyphen; the web app loads these files from outside)."""
    mod = sys.modules.get(name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / file)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return mod


def parse(text: str, now: float) -> dict | None:
    """The PROBE's output as one raw reading; None when it is not a Linux machine's."""
    lines = text.splitlines()
    try:
        raw = {"t": int(now), "boot": lines[0].strip(), "side": "wsl" if "microsoft" in lines[1].lower() else "linux",
               "cpu_us": None, "mem_us": None}
        mem = {}
        for ln in lines[2:]:
            w = ln.split()
            if w[0] == "cpu":          # user nice system idle iowait irq softirq steal (guest time is inside user)
                ticks = [int(x) for x in w[1:9]]
                raw["total"] = sum(ticks)
                raw["busy"] = raw["total"] - ticks[3] - ticks[4]
            elif w[0] in ("MemTotal:", "MemAvailable:"):
                mem[w[0]] = int(w[1])
            elif w[0] == "mid":        # the OS install's own id, which a rename keeps; only a digest of it is kept
                raw["mid"] = hashlib.sha256(w[1].encode()).hexdigest()[:16]
            elif (w[0], w[1]) == ("psi-cpu", "some"):
                raw["cpu_us"] = int(w[-1].removeprefix("total="))
            elif (w[0], w[1]) == ("psi-mem", "full"):
                raw["mem_us"] = int(w[-1].removeprefix("total="))
        raw["mem"] = round(100 * (1 - mem["MemAvailable:"] / mem["MemTotal:"]), 1)
        return raw if raw["boot"] and "busy" in raw else None
    except (IndexError, KeyError, ValueError, ZeroDivisionError):
        return None


def point(last: dict | None, raw: dict) -> list | None:
    """The point between two readings, or None where there is none to give (see the module's head)."""
    if not last or last.get("boot") != raw["boot"]:
        return None
    dt = raw["t"] - last.get("t", 0)
    ticks = raw["total"] - last.get("total", 0)
    if not 0 < dt <= MAX_STEP_S or ticks <= 0:
        return None

    def wait(key: str) -> float | None:
        a, b = last.get(key), raw[key]
        return None if a is None or b is None or b < a else round(min(100.0, (b - a) / (dt * 10_000)), 1)

    cpu = round(max(0.0, min(100.0, 100 * (raw["busy"] - last["busy"]) / ticks)), 1)
    return [raw["t"], cpu, wait("cpu_us"), raw["mem"], wait("mem_us"), dt]


def _num(v) -> bool:
    return isinstance(v, (int, float))


def _good_point(p) -> bool:
    return isinstance(p, list) and len(p) == 6 and all(_num(p[i]) for i in (0, 1, 3, 5)) and all(p[i] is None or _num(p[i]) for i in (2, 4))


def _good_last(r) -> bool:
    return (isinstance(r, dict) and isinstance(r.get("boot"), str) and all(_num(r.get(k)) for k in ("t", "total", "busy", "mem"))
            and all(r.get(k) is None or _num(r[k]) for k in ("cpu_us", "mem_us")))


def read_doc(path: Path) -> dict:
    """A machine's file; {} when it is missing, too big or not one. What is malformed inside it is left out."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return {}
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict) or doc.get("schema") != 1:
        return {}
    points = doc.get("points")
    doc["points"] = [p for p in points if _good_point(p)] if isinstance(points, list) else []
    if not _good_last(doc.get("last")):
        doc.pop("last", None)
    return doc


def doc_path(folder: Path, name: str) -> Path | None:
    return folder / f"{name.lower()}.json" if NAME_RE.fullmatch(name) else None


def adopt(folder: Path, path: Path, mid: str, listed: set[str]) -> None:
    """A renamed machine keeps its history: with no file under its new name, take the one that holds the same machine id and whose name is no longer listed."""
    for other in sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        if other.stem not in listed and (read_doc(other).get("last") or {}).get("mid") == mid:
            os.replace(other, path)
            return


def record(folder: Path, name: str, raw: dict, listed: set[str] | None = None) -> None:
    path = doc_path(folder, name)
    if path is None:
        return
    if listed is not None and raw.get("mid") and not path.exists():
        adopt(folder, path, raw["mid"], listed)
    doc = read_doc(path)
    points = [p for p in doc.get("points", []) if p[0] > raw["t"] - KEEP_S]
    new = point(doc.get("last"), raw)
    if new:
        points.append(new)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"schema": 1, "side": raw["side"], "last": raw, "points": points}, f, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _over(p: list, i: int, limit: float) -> bool:
    return p[i] is not None and p[i] >= limit


def view(doc: dict, now: float) -> dict | None:
    """What the page draws for one machine: the last 24 hours' points and, for cpu and mem, the peak of use ([t, %, overloaded then]),
    the peak of waiting ([t, %] or null without PSI) and the seconds spent overloaded. None when there is no point in the window."""
    points = [p for p in doc.get("points", []) if now - WINDOW_S < p[0] <= now + PERIOD_S]
    if not points:
        return None
    out = {"side": "wsl" if doc.get("side") == "wsl" else "linux", "from": now - WINDOW_S, "to": now,
           "maxStep": MAX_STEP_S, "points": points}
    for key, use, wait, limit in (("cpu", 1, 2, CPU_LIMIT), ("mem", 3, 4, MEM_LIMIT)):
        top = max(points, key=lambda p: p[use])
        waited = [p for p in points if p[wait] is not None]
        worst = max(waited, key=lambda p: p[wait]) if waited else None
        out[key] = {"limit": limit, "use": [top[0], top[use], _over(top, wait, limit)], "wait": [worst[0], worst[wait]] if worst else None,
                    "overS": sum(p[5] for p in points if _over(p, wait, limit))}
    return out


# ---- the job ---------------------------------------------------------------------------------------------------------

def state_dir(setting) -> Path:
    v = setting("SALA_MACHINE_HEALTH_DIR")
    if v:
        return Path(v).expanduser()
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "machine-health"


def targets(setting) -> list[tuple[str, str | None]]:
    """(name, ssh target) for every machine the Machines tab lists; "" is this box, None a machine with no way to reach it (no `Host`
    alias in the ssh file and not tagged as a fleet host)."""
    m = _lib("machines.py", "sala_lib_machines")
    names = setting("SALA_FLEET_NAMES") or None
    here = {n.lower() for n in m.self_names()}
    out = []
    also: dict = {}
    entries = m.machine_list(names, setting("SALA_MACHINE_FOLLOW_MACHINES") or None, status=m.tailnet_status(), also=also)
    for e in m.shown(entries, names):
        if also[e["name"].casefold()] & here:
            out.append((e["name"], ""))
        else:
            out.append((e["name"], e["ssh"] or (e["name"] if m.FLEET_HOST_TAG in e["tags"] else None)))
    return out


SSH_CONFIG = ""   # a file for `ssh -F`; "" the login's own. lib/machinereadings.py sets it from its config


def ssh_argv(target: str, command: str, opts: tuple[str, ...] = ()) -> list[str]:
    """What runs `command` on `target` ("" = `sh -s` here), the script on its stdin."""
    if not target:
        return ["sh", "-s"]
    config = ["-F", SSH_CONFIG] if SSH_CONFIG else []
    return ["ssh", *config, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", *opts, "--", target, command]


def run_limited(argv: list[str], script: str, timeout: float, cap: int = OUT_MAX,
                err: bytearray | None = None) -> tuple[int | None, str]:
    """`argv` with `script` on stdin: (exit code, stdout); (None, "") when it could not run or took longer than
    `timeout`, (OVER, "") when it wrote more than `cap` bytes on stdout or stderr. Its whole process group is killed
    then: a child left holding a pipe would keep the wait going. `err` gets what came on stderr."""
    if timeout <= 0:
        return None, ""
    end = time.monotonic() + timeout
    with tempfile.TemporaryFile() as inp:   # stdin from a file: writing to a child that does not read cannot block
        inp.write(script.encode())
        inp.seek(0)
        try:
            p = subprocess.Popen(argv, stdin=inp, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True)
        except OSError:
            return None, ""
    got = {p.stdout: bytearray(), p.stderr: bytearray()}
    rc = None
    try:
        with selectors.DefaultSelector() as sel:
            open_pipes = set(got)
            for pipe in got:
                sel.register(pipe, selectors.EVENT_READ)
            while time.monotonic() < end:
                ready = sel.select(0.05)
                for key, _ in ready:
                    data = os.read(key.fd, 65536)
                    if data:
                        got[key.fileobj] += data
                    else:
                        sel.unregister(key.fileobj)
                        open_pipes.discard(key.fileobj)
                if any(len(b) > cap for b in got.values()):
                    rc = OVER
                    break
                # an ssh shared connection process left behind may hold stderr open: exited and quiet is the end
                if p.stdout not in open_pipes and p.poll() is not None and (not ready or not open_pipes):
                    rc = p.returncode
                    break
    finally:
        if rc is None or rc == OVER:
            with contextlib.suppress(OSError):
                os.killpg(p.pid, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(timeout=5)
        p.stdout.close()
        p.stderr.close()
    if err is not None:
        err += got[p.stderr][:cap]
    return rc, "" if rc is None or rc == OVER else got[p.stdout].decode("utf-8", "replace")


def _ask(target: str, command: str, opts: tuple[str, ...] = (), script: str = PROBE,
         report: dict | None = None, deadline: float | None = None) -> tuple[int | None, str]:
    """`command` on `target` with `script` on stdin: (exit code, stdout); (None, "") when it could not run.
    `report` gets the exit code and `refused` (ssh said the login was refused): ssh's own words are looked at and
    dropped. `deadline` (time.monotonic) cuts the call short of SSH_TIMEOUT."""
    timeout = SSH_TIMEOUT if deadline is None else min(SSH_TIMEOUT, deadline - time.monotonic())
    err = bytearray()
    rc, out = run_limited(ssh_argv(target, command, opts), script, timeout, err=err)
    if rc is None:
        return None, ""
    if report is not None:
        report.update(rc=rc, refused=rc == 255 and bool(REFUSED_RE.search(err)))
    return rc, out if rc == 0 else ""


def probe(target: str, hold: Path | None = None, script: str = PROBE, report: dict | None = None,
          deadline: float | None = None) -> str:
    """The PROBE's output from `target` ("" = here); "" when it did not answer. ssh's own messages are not kept: they name addresses.
    A Windows machine's ssh login answers with a Windows command interpreter, where `sh` fails: when the other side was reached and the
    command failed (ssh's own failure is 255), the probe is asked of a WSL distribution that is already running. A stopped WSL is left
    stopped (no reading): started for each sample it would boot and shut down again between two, and no two readings would share a boot.
    Every login is a logon on the other machine, so the commands share one connection, and a login that gave no reading writes
    `hold`, which keeps the machine from being asked again for HOLD_S. `script` is what is run, the PROBE by default;
    `report` is filled as _ask says, from the first login; all of it ends by `deadline`."""
    if not target:
        return _ask("", "sh -s", script=script, report=report, deadline=deadline)[1]
    try:
        if hold and time.time() - hold.stat().st_mtime < HOLD_S:
            return ""
    except OSError:
        pass
    with tempfile.TemporaryDirectory(prefix="mh-") as tmp:
        sock = os.path.join(tmp, "c")
        opts = ("-o", f"ControlPath={sock}", "-o", f"ControlPersist={SSH_TIMEOUT}")
        try:
            # -M: this login opens the shared connection
            rc, out = _ask(target, "sh -s", ("-M", *opts), script, report, deadline)
            if rc in (None, 0, 255, OVER):
                return out
            listed = _ask(target, "wsl.exe --list --running --quiet", opts, deadline=deadline)[1]
            running = listed.replace("\0", "").splitlines()  # wsl.exe writes UTF-16
            distro = next((ln.strip() for ln in running if NAME_RE.fullmatch(ln.strip())), None)
            out = _ask(target, f"wsl.exe -d {distro} -e sh -s", opts, script, deadline=deadline)[1] if distro else ""
            if hold:
                if out:
                    hold.unlink(missing_ok=True)
                else:
                    hold.touch()
            return out
        finally:
            if os.path.exists(sock):
                last = None if deadline is None else max(deadline, time.monotonic() + 2)
                _ask(target, "", ("-o", f"ControlPath={sock}", "-O", "exit"), deadline=last)


def sample(dry: bool = False) -> int:
    setting = _lib("machine-follow.py", "sala_lib_machine_follow").sala_setting
    listed = targets(setting)
    if not listed:
        print("machine-health: no machine listed (SALA_FLEET_NAMES)", file=sys.stderr)
        return 1
    if dry:
        for name, target in listed:
            print(f"{name}: {'this box' if target == '' else 'no way to reach it' if target is None else 'over ssh'}")
        return 0
    folder = state_dir(setting)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / ".lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("machine-health: another run holds the lock")
            return 0

        def one(item: tuple[str, str | None]) -> bool:
            name, target = item
            path = doc_path(folder, name)
            hold = folder / f".{path.stem}.hold" if path else None
            raw = parse(probe(target, hold), time.time()) if target is not None else None
            if not raw:
                return False
            try:
                record(folder, name, raw, {n.lower() for n, _ in listed})
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as e:  # a bad file or a failed write is this machine's alone
                print(f"machine-health: {name}: not recorded ({type(e).__name__})", file=sys.stderr)
                return False
            return True

        with ThreadPoolExecutor(max_workers=8) as pool:
            read = list(pool.map(one, listed))
    missed = [name for (name, _), ok in zip(listed, read, strict=True) if not ok]
    print(f"machine-health: {sum(read)} of {len(listed)} read" + (f"; not read: {', '.join(missed)}" if missed else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="machinehealth.py")
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("sample").add_argument("--dry-run", action="store_true")
    return sample(ap.parse_args(argv).dry_run)


if __name__ == "__main__":
    sys.exit(main())
