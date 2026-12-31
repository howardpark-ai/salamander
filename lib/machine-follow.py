#!/usr/bin/env python3
"""machine-follow.py -- run by machine-follow.service and machine-follow@<host>.service (systemd/, docs/units.md): the machines the
coordinator machine drives (the data file, machines.toml) follow what the coordinator runs. One script, one path unit, one timer.

Two modes, so a slow machine never holds up another (a stackshot deploy reaches a fast machine within minutes even while a slow one
waits on gbrain's release lock):

  machine-follow.py                 the dispatcher (machine-follow.service, started by the path unit and the 10 min timer; quick):
                                    take a fingerprint of what the machines follow (the stackshot and salamander commits, the Claude
                                    CLI version, the installed gbrain build), work out which machines are due (a followed thing differs
                                    from what the machine's last successful follow recorded in ~/.local/state/machine-follow/<host>.json,
                                    or its catch_up_minutes passed) and start machine-follow@<host>.service for each with
                                    `systemctl --user start --no-block`; an instance already active is left alone.
  machine-follow.py --host <host>   one machine's follow (machine-follow@<host>.service): decides again, waits until a gbrain install has
                                    been still for 60 s when the machine follows gbrain (a cutover rewrites bun.lock first and installs
                                    after it; up to 10 min, then the next dispatch tries again), probes the machine if it has `reach`,
                                    runs its step with its timeout_minutes, and writes the state only when the step exits 0.

A step's exit code: 0 followed; 75 (EX_TEMPFAIL) the machine is stopped, unreachable or not ready, nothing done, which is not a
failure (the next dispatch, or the retry_minutes after it, tries again, with no state written); anything else, or the step's
timeout_minutes, is a failure (the instance exits 1).

A machine entry may have a before_command (machines.toml): a second step run first, in the same instance, so one machine can follow
several things with independent steps (the Claude Code CLI, then gbrain). Both run every time; see run_steps.

  --dry-run   say which machines are due and why; start and run nothing, write nothing, touch no machine
  --force     with --host: treat the machine as due
  --clear HOST        with a version record: lift the block a failed rollback on HOST left on the servers, or drop its unfinished update
  --check-alive FILE  alert, and exit 1, when FILE (the dispatcher's beat) is missing or a day old; needs no data file

With SALA_MACHINE_FOLLOW_VERSIONS (same lookup) the machines follow a version record, a TOML file, instead of what this host runs: stages,
health checks, rollback of a server and alerts (docs/units.md, "machine-follow", "The version record"). Unset: none of that applies.

The data file (machines.toml: run_on, the host this runs on, and one [machines.<hostname>] entry per machine) is not part of this
repository: it is the owner's data. Its path is the setting SALA_MACHINE_FOLLOW_MACHINES (the process environment, else the line in sala's
config file, `~/.config/salamander/config`), default `~/.config/salamander/machine-follow.toml`. A missing file is one line and exit 2.
Environment (tests): MACHINE_FOLLOW_MACHINES (the data file, wins over the setting), MACHINE_FOLLOW_STATE (the state folder),
MACHINE_FOLLOW_SETTLE, MACHINE_FOLLOW_SETTLE_MAX, MACHINE_FOLLOW_POLL (seconds).

When the live gbrain runs on another box, SALA_MACHINE_FOLLOW_GBRAIN_PROBE (same lookup: the process environment, else sala's config file;
unset = this host's own install, as before) names a command (no shell) that prints the live version on its first line and, optionally,
the whole seconds that install has been still on a second. The gbrain fingerprint is that version and the settle wait uses that age
(without an age, this host's files). A command that fails or prints nothing makes the fingerprint 'unreadable', as a missing bun.lock does.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import signal
import socket
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

EX_TEMPFAIL = 75
THINGS = ("stackshot", "salamander", "claude-cli", "gbrain")
SETTLE = int(os.environ.get("MACHINE_FOLLOW_SETTLE", "60"))             # s a gbrain install must have been still
SETTLE_MAX = int(os.environ.get("MACHINE_FOLLOW_SETTLE_MAX", "600"))    # s to wait for that; the unit's TimeoutStartSec counts it
POLL = int(os.environ.get("MACHINE_FOLLOW_POLL", "10"))
BEFORE_MAX_MINUTES = 20     # a before_command never takes more of the entry's timeout_minutes than this: the command keeps the rest
_KEYS = {"follows", "command", "before_command", "timeout_minutes", "reach", "catch_up_minutes", "retry_minutes"}
_RECORD_KEYS = {"stage", "health_command", "rollback_command"}       # an entry's fields that exist only with a version record
STAGES = ("trial", "first", "rest", "server")                        # in the order they follow a new record
SERVER_MAX_MINUTES = 180    # with HEALTH_TIMEOUT and ROLLBACK_TIMEOUT it stays inside the instance unit's TimeoutStartSec
HEALTH_TIMEOUT, ROLLBACK_TIMEOUT, HOOK_TIMEOUT = 300, 1800, 60
POST_TIMEOUT, QUEUE_TIMEOUT = 30, 60      # one alert post; all the posts of one run
DAY = 86400
SALAMANDER = Path(__file__).resolve().parent.parent / "bin/salamander"
_sleep = time.sleep


class ConfigError(Exception):
    pass


@dataclass
class Machine:
    host: str
    follows: list[str]
    command: list[str]
    timeout_minutes: int
    reach: str | None = None
    catch_up_minutes: int = 0
    retry_minutes: int = 0
    before_command: list[str] | None = None
    stage: str = "rest"
    health_command: list[str] | None = None
    rollback_command: list[str] | None = None


def home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def sala_setting(name: str) -> str:
    """One sala setting, the way sala-web reads it (web/src/sala_web/config.py `sala_setting`): the process environment wins, else the
    line `NAME=value` in sala's config file ($SALA_CONFIG, default ~/.config/salamander/config; read as text, never sourced, so a quoted
    value, a trailing `# note`, an `export ` prefix and a leading $HOME or ~ are understood), else empty. The units carry no sala
    environment, so this is how a setting written once in sala's config reaches the script."""
    v = os.environ.get(name)
    if v:
        return v
    path = os.environ.get("SALA_CONFIG") or str(home() / ".config/salamander/config")
    found = ""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = re.match(r"\s*(?:export\s+)?" + re.escape(name) + r"=(.*)$", line.rstrip("\n"))
                if m:
                    found = _config_value(m.group(1))     # the last assignment wins, as in a sourced file
    except (OSError, UnicodeDecodeError):
        return ""
    return found


def _config_value(raw: str) -> str:
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        val = raw[1:end] if end > 0 else raw[1:]
    else:
        val = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    h = str(home())
    if val.startswith("~/") or val == "~":
        val = h + val[1:]
    return val.replace("${HOME}", h).replace("$HOME", h)


def machines_file() -> Path:
    v = os.environ.get("MACHINE_FOLLOW_MACHINES") or sala_setting("SALA_MACHINE_FOLLOW_MACHINES")
    return Path(v) if v else Path(os.environ.get("XDG_CONFIG_HOME") or home() / ".config") / "salamander/machine-follow.toml"


def state_dir() -> Path:
    return Path(os.environ.get("MACHINE_FOLLOW_STATE") or Path(os.environ.get("XDG_STATE_HOME") or home() / ".local/state") / "machine-follow")


def this_host() -> str:
    return socket.gethostname().split(".")[0]


def say(msg: str) -> None:
    print(f"machine-follow: {msg}", flush=True)


# ---- the data file ---------------------------------------------------------------------------------------------------------------
def read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"{path}: {e}") from e


def command_list(where: str, name: str, value) -> list[str]:
    if not isinstance(value, list) or not value or not all(isinstance(a, str) and a for a in value):
        raise ConfigError(f"{where}: {name} must be a non-empty list of strings")
    return list(value)


def load_machines(path: Path, record: bool = False) -> tuple[str, list[Machine]]:
    """-> (the host this runs on, the machines in file order). ConfigError names the entry and the field that is wrong.
    record: a version record is set, so entries may (and the trial and first ones must) name their stage."""
    data = read_toml(path)
    run_on = data.get("run_on")
    if not isinstance(run_on, str) or not run_on:
        raise ConfigError(f"{path}: run_on (the host this runs on) is missing")
    table = data.get("machines")
    if not isinstance(table, dict) or not table:
        raise ConfigError(f"{path}: no [machines.<hostname>] entry")
    known = _KEYS | _RECORD_KEYS if record else _KEYS
    out: list[Machine] = []
    for host, e in table.items():
        where = f"{path}: machines.{host}"
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
            raise ConfigError(f"{where}: not a hostname")
        if not isinstance(e, dict):
            raise ConfigError(f"{where}: not a table")
        if not record and "stage" in e:
            raise ConfigError(f"{where}: stage needs a version record (SALA_MACHINE_FOLLOW_VERSIONS)")
        if set(e) - known:
            raise ConfigError(f"{where}: unknown field {sorted(set(e) - known)} (known: {sorted(known)})")
        follows = e.get("follows")
        if not isinstance(follows, list) or not follows or any(t not in THINGS for t in follows):
            raise ConfigError(f"{where}: follows must be a non-empty list from {list(THINGS)}")
        command = command_list(where, "command", e.get("command"))
        cmds = {k: command_list(where, k, e[k]) for k in ("before_command", "health_command", "rollback_command") if k in e}
        nums = {}
        for k, required in (("timeout_minutes", True), ("catch_up_minutes", False), ("retry_minutes", False)):
            v = e.get(k, None if required else 0)
            if isinstance(v, bool) or not isinstance(v, int) or v < (1 if required else 0):
                raise ConfigError(f"{where}: {k} must be a whole number of minutes" + (" above 0" if required else ""))
            nums[k] = v
        reach = e.get("reach")
        if reach is not None and (not isinstance(reach, str) or not reach):
            raise ConfigError(f"{where}: reach must be a user@host string")
        stage = e.get("stage", "rest")
        if stage not in STAGES:
            raise ConfigError(f"{where}: stage must be one of {list(STAGES)}")
        if stage in ("trial", "first") and set(follows) != set(THINGS):
            raise ConfigError(f"{where}: a {stage} machine follows everything: {list(THINGS)}")
        if stage == "server":
            if "health_command" not in cmds or "rollback_command" not in cmds:
                raise ConfigError(f"{where}: a server needs health_command and rollback_command")
            if "before_command" in cmds:
                raise ConfigError(f"{where}: a server takes no before_command")
            if nums["timeout_minutes"] > SERVER_MAX_MINUTES:
                raise ConfigError(f"{where}: a server's timeout_minutes is at most {SERVER_MAX_MINUTES}")
        elif "rollback_command" in cmds:
            raise ConfigError(f"{where}: rollback_command is for a server")
        out.append(Machine(host, list(follows), command, reach=reach, stage=stage, **cmds, **nums))
    if record:
        for stage in ("trial", "first"):
            if sum(m.stage == stage for m in out) != 1:
                raise ConfigError(f"{path}: exactly one machine must have stage = \"{stage}\"")
    return run_on, out


def load_hooks(path: Path) -> dict[str, list[str]]:
    """The top-level takeover_command and beat_command: both required with a version record, not read without one."""
    data = read_toml(path)
    return {k: command_list(str(path), k, data.get(k)) for k in ("takeover_command", "beat_command")}


def versions_file() -> Path | None:
    v = sala_setting("SALA_MACHINE_FOLLOW_VERSIONS")
    return Path(v) if v else None


def load_record(path: Path) -> dict[str, str]:
    """The version record: the full commit id of stackshot and salamander, the version of claude-cli and gbrain."""
    data = read_toml(path)
    if set(data) != set(THINGS):
        raise ConfigError(f"{path}: the version record holds exactly {list(THINGS)}")
    for t, v in data.items():
        commit = t in ("stackshot", "salamander")
        if not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{40}" if commit else r"\d+(\.\d+)+([-+.][0-9A-Za-z.-]+)?", v):
            raise ConfigError(f"{path}: {t} must be " + ("a full commit id" if commit else "a version"))
    return {t: data[t] for t in THINGS}


# ---- what the coordinator runs ------------------------------------------------------------------------------------------------------------
def gbrain_dir() -> Path:
    return home() / ".bun/install/global"


def live_gbrain() -> tuple[str, int | None]:
    """The live gbrain install when it is not this host's: the setting SALA_MACHINE_FOLLOW_GBRAIN_PROBE (the process environment, else
    the line in sala's config file; unset or empty = this host's own install) is a command, run without a shell, that prints the live
    version on its first line and, optionally, on a second line the whole seconds the install has been still. -> (version, seconds or
    None); raises OSError, ValueError or SubprocessError when the command cannot run, fails, times out or prints no version."""
    argv = live_gbrain_command()
    r = subprocess.run(argv, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    lines = r.stdout.strip().splitlines() if r.returncode == 0 else []
    ver = " ".join(lines[0].split()) if lines else ""
    if not ver:
        raise ValueError("the live gbrain command printed no version")
    age = None
    if len(lines) > 1 and lines[1].strip().isascii() and lines[1].strip().isdecimal():
        age = int(lines[1].strip())
    return ver, age


def probe_configured() -> bool:
    """A non-blank SALA_MACHINE_FOLLOW_GBRAIN_PROBE: the live install is read through it, never from this host (even if it cannot be parsed)."""
    return bool(sala_setting("SALA_MACHINE_FOLLOW_GBRAIN_PROBE").strip())


def live_gbrain_command() -> list[str]:
    """The setting split into a command; raises ValueError when it does not parse (so it reads as a command that fails)."""
    argv = shlex.split(sala_setting("SALA_MACHINE_FOLLOW_GBRAIN_PROBE"))
    return [str(home()) + a[1:] if a.startswith("~/") else a for a in argv]


def _git_head(repo: Path) -> str:
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "unreadable"


def fingerprint(thing: str) -> str:
    """A string that changes when the thing changed on this host; 'unreadable' when it cannot be read (it then equals itself and
    cannot make a machine due, the catch-up still can). gbrain reads the live install when SALA_MACHINE_FOLLOW_GBRAIN_PROBE is set."""
    try:
        if thing in ("stackshot", "salamander"):
            return _git_head(home() / thing)
        if thing == "claude-cli":
            link = home() / ".local/bin/claude"
            return os.path.basename(os.path.realpath(link)) if link.exists() else "unreadable"
        if probe_configured():
            return live_gbrain()[0]     # a failed read raises into 'unreadable' below, like a missing bun.lock: never a guess
        g = gbrain_dir()
        ver = json.loads((g / "node_modules/gbrain/package.json").read_text(encoding="utf-8")).get("version", "?")
        return f"{ver}:{hashlib.sha256((g / 'bun.lock').read_bytes()).hexdigest()[:16]}"
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unreadable"


def settled() -> bool:
    """the gbrain install has been still for SETTLE s. With SALA_MACHINE_FOLLOW_GBRAIN_PROBE and an age on the command's second line,
    that age; a failed command is not settled. Otherwise this host's: bun.lock and the installed package, which a cutover writes after it."""
    if probe_configured():
        try:
            live = live_gbrain()
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        if live[1] is not None:
            return live[1] >= SETTLE
    g, now = gbrain_dir(), time.time()
    try:
        return all(now - p.stat().st_mtime >= SETTLE for p in (g / "bun.lock", g / "node_modules/gbrain/package.json"))
    except OSError:
        return False


def wait_settled() -> bool:
    waited = 0
    while not settled():
        if waited >= SETTLE_MAX:
            return False
        _sleep(POLL)
        waited += POLL
    return True


# ---- state ------------------------------------------------------------------------------------------------------------------------
def read_json(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def state_path(host: str) -> Path:
    return state_dir() / f"{host}.json"


def attempt_path(host: str) -> Path:
    return state_dir() / f"{host}.attempt.json"


def failed_probe(thing: str, value: str) -> bool:
    """The live gbrain read failed just now: unknown, so neither a reason to follow nor a value to record over a good one."""
    return thing == "gbrain" and value == "unreadable" and probe_configured()


def record_success(m: Machine, seen: dict[str, str]) -> None:
    now = time.time()
    old = (read_json(state_path(m.host)) or {}).get("followed")
    old = old if isinstance(old, dict) else {}
    followed = {t: old[t] if failed_probe(t, seen[t]) and old.get(t) not in (None, "unreadable") else seen[t] for t in m.follows}
    write_json(state_path(m.host), {"machine": m.host, "followed": followed, "at": datetime.now().astimezone().isoformat(timespec="seconds"), "at_epoch": int(now)})
    attempt_path(m.host).unlink(missing_ok=True)


def record_attempt(m: Machine, seen: dict[str, str], result: str) -> None:
    """A skip or a failure: what was seen is remembered (not as followed) so retry_minutes can hold the next try back."""
    write_json(attempt_path(m.host), {"machine": m.host, "seen": {t: seen[t] for t in m.follows}, "result": result, "at_epoch": int(time.time())})


# ---- who is due ---------------------------------------------------------------------------------------------------------------------
def due_reasons(m: Machine, cur: dict[str, str], now: float, force: bool = False, dirty: bool = False) -> tuple[list[str], str | None]:
    """-> (why the machine is due, [] if it is not; why it is held back although due, else None)."""
    state, reasons = read_json(state_path(m.host)), []
    if force:
        reasons.append("forced")
    elif state is None or not isinstance(state.get("followed"), dict):
        reasons.append("never followed")
    else:
        reasons += [f"{t} changed" for t in m.follows if state["followed"].get(t) != cur[t] and not failed_probe(t, cur[t])]
        if m.catch_up_minutes and now - state.get("at_epoch", 0) >= m.catch_up_minutes * 60:
            reasons.append(f"last followed more than {m.catch_up_minutes} min ago")
    if dirty and not reasons:
        reasons.append("the last run did not succeed")
    if reasons and not force:
        a = read_json(attempt_path(m.host))
        if m.retry_minutes and a and a.get("seen") == {t: cur[t] for t in m.follows} and now - a.get("at_epoch", 0) < m.retry_minutes * 60:
            return reasons, f"tried {int((now - a['at_epoch']) / 60)} min ago ({a.get('result')}), nothing new since: waits for the {m.retry_minutes} min retry"
    return reasons, None


# ---- running a step ----------------------------------------------------------------------------------------------------------------
def reachable(target: str) -> bool:
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", target, "true"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=40)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def run_command(argv: list[str], timeout_s: int, env: dict[str, str] | None = None) -> int:
    """Runs the step in its own process group; its output goes to ours (the journal). A step past its timeout is killed, 124."""
    argv = [str(home()) + a[1:] if a.startswith("~/") else a for a in argv]
    try:
        p = subprocess.Popen(argv, start_new_session=True, env=None if env is None else {**os.environ, **env})
    except OSError as e:
        print(f"machine-follow: cannot start {argv[0]}: {e}", file=sys.stderr, flush=True)
        return 127
    try:
        return p.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(p.pid, sig)
                p.wait(timeout=20)
                break
            except subprocess.TimeoutExpired:
                continue
            except ProcessLookupError:
                break
        return 124


def run_steps(m: Machine, env: dict[str, str] | None = None) -> int:
    """The machine's before_command (if any), then its command, within the one timeout_minutes. The command always runs, even after a
    before_command that failed; the before_command gets at most BEFORE_MAX_MINUTES so the command keeps the rest. The result is the
    command's if it failed, else the before_command's if it failed, else 75 if either was not ready, else 0."""
    total = m.timeout_minutes * 60
    extra = {} if env is None else {"env": env}
    if not m.before_command:
        return run_command(m.command, total, **extra)
    t0 = time.monotonic()
    rb = run_command(m.before_command, min(total, BEFORE_MAX_MINUTES * 60), **extra)
    if rb not in (0, EX_TEMPFAIL):
        say(f"{m.host}: before step failed ({'killed after its limit' if rb == 124 else f'exit {rb}'}): the main step still runs")
    rc = run_command(m.command, max(60, int(total - (time.monotonic() - t0))), **extra)
    if rc not in (0, EX_TEMPFAIL):
        return rc
    if rb not in (0, EX_TEMPFAIL):
        return rb
    return EX_TEMPFAIL if EX_TEMPFAIL in (rb, rc) else 0


def follow_one(m: Machine, reasons: list[str], seen: dict[str, str]) -> str:
    """-> 'followed' | 'skipped' | 'failed'; the state is written for 'followed' only."""
    if m.reach and not reachable(m.reach):
        say(f"{m.host}: not reachable (stopped?): nothing done, the next run tries again")
        record_attempt(m, seen, "skipped")
        return "skipped"
    say(f"{m.host}: following ({', '.join(reasons)})")
    rc = run_steps(m)
    if rc == 0:
        record_success(m, seen)
        say(f"{m.host}: followed")
        return "followed"
    if rc == EX_TEMPFAIL:
        record_attempt(m, seen, "skipped")
        say(f"{m.host}: not ready or not reachable: nothing done, the next run tries again")
        return "skipped"
    record_attempt(m, seen, "failed")
    say(f"{m.host}: FAILED " + (f"(killed after its {m.timeout_minutes} min limit)" if rc == 124 else f"(exit {rc})"))
    return "failed"


# ---- with a version record ------------------------------------------------------------------------------------------------------------
def marker_path(host: str) -> Path:
    return state_dir() / f"{host}.marker.json"      # a server update is under way (or was cut off)


def blocked_path(host: str) -> Path:
    return state_dir() / f"{host}.blocked.json"     # its rollback failed: no server is updated until --clear


def failed_path(host: str) -> Path:
    return state_dir() / f"{host}.failed.json"      # what it failed to update to: not tried again until the record changes


def dirty_path(host: str) -> Path:
    return state_dir() / f"{host}.dirty.json"       # a run started and has not succeeded: what it runs is not known


def behind_path(host: str) -> Path:
    return state_dir() / f"{host}.behind.json"


def blocked_hosts() -> list[str]:
    return sorted(p.name.removesuffix(".blocked.json") for p in state_dir().glob("*.blocked.json"))


def unfinished_hosts() -> list[str]:
    return sorted(p.name.removesuffix(".marker.json") for p in state_dir().glob("*.marker.json"))


def read_marker(host: str) -> dict | None:
    """The marker, or None when it does not hold what a rollback needs."""
    d = read_json(marker_path(host))
    ok = d and isinstance(d.get("run_id"), str) and d["run_id"] and isinstance(d.get("from"), dict)
    return d if ok and isinstance(d.get("to"), dict) and all(isinstance(d["to"].get(t), str) for t in THINGS) else None


def followed(host: str) -> dict:
    d = (read_json(state_path(host)) or {}).get("followed")
    return d if isinstance(d, dict) else {}


def level(m: Machine, record: dict[str, str]) -> bool:
    """The machine runs the recorded versions of what it follows, and nothing about its last update is open."""
    old = followed(m.host)
    return all(old.get(t) == record[t] for t in m.follows) and not any(p(m.host).exists() for p in (dirty_path, failed_path, marker_path, blocked_path))


def waiting_for(m: Machine, machines: list[Machine], record: dict[str, str]) -> list[str]:
    """The machines that must be level first: every one of an earlier stage, and for a server the servers above it in the data file."""
    rank = STAGES.index(m.stage)
    above = machines[:machines.index(m)]
    return [x.host for x in machines if (STAGES.index(x.stage) < rank or (m.stage == "server" and x in above and x.stage == "server")) and not level(x, record)]


def record_due(m: Machine, machines: list[Machine], record: dict[str, str], now: float, force: bool = False) -> tuple[list[str], str | None]:
    """due_reasons, plus what a version record adds: an interrupted update, a block, a failed update and the stage order."""
    reasons, held = due_reasons(m, record, now, force, dirty_path(m.host).exists())     # also a record that went back after a failed run
    failed = read_json(failed_path(m.host))
    same = bool(failed) and failed.get("seen") == {t: record[t] for t in m.follows}
    interrupted = m.stage == "server" and marker_path(m.host).exists()
    if interrupted:
        reasons, held = ["an update was interrupted"], None
    if not reasons:
        return reasons, None
    if m.stage == "server" and blocked_hosts():
        return reasons, f"server updates are blocked by a failed rollback on {', '.join(blocked_hosts())} (--clear <host>)"
    if interrupted:
        return reasons, None
    if m.stage == "server" and unfinished_hosts():
        return reasons, f"waits for the unfinished update of {', '.join(unfinished_hosts())}"
    if same and not force:
        return reasons, "the update to these versions failed: waits for a new record or --force"
    waiting = waiting_for(m, machines, record)
    if waiting:
        return reasons, f"waits for {', '.join(waiting)}"
    return reasons, held


def env_name(thing: str) -> str:
    return thing.upper().replace("-", "_")


def step_env(to: dict[str, str], old: dict[str, str], run_id: str) -> dict[str, str]:
    env = {"MACHINE_FOLLOW_RUN_ID": run_id}
    for t in THINGS:
        name = env_name(t)
        env[f"MACHINE_FOLLOW_TO_{name}"] = to[t]
        env[f"MACHINE_FOLLOW_FROM_{name}"] = old.get(t, "")
    return env


def queue_alert(key: str, head: str, lines: list[str]) -> None:
    """One alert per key, ever: written first, posted by flush_alerts until a post succeeds."""
    p = state_dir() / "alerts" / f"{key}.json"
    if not p.exists():
        write_json(p, {"head": head, "lines": lines, "sent": False})


def post_alert(head: str, lines: list[str], timeout_s: int) -> bool:
    env = {"SALA_NOTIFY_TIMEOUT": str(max(1, timeout_s - 10))}     # the notify command ends before this kill
    return run_command([str(SALAMANDER), "alert", head, *lines], timeout_s, env=env) == 0


def flush_alerts() -> bool:
    """Posts what is queued, within QUEUE_TIMEOUT. -> nothing is left unposted."""
    folder = state_dir() / "alerts"
    if not folder.is_dir():
        return True
    end, done = time.monotonic() + QUEUE_TIMEOUT, True
    with open(folder / ".lock", "w") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    return False
                _sleep(1)
        for p in sorted(folder.glob("*.json")):
            a = read_json(p)
            if not a or a.get("sent"):
                continue
            left = int(end - time.monotonic())
            if left > 0 and post_alert(a["head"], a["lines"], min(POST_TIMEOUT, left)):
                write_json(p, {**a, "sent": True})
            else:
                done = False
    if not done:
        say("an alert could not be posted: it stays queued")
    return done


def healthy(m: Machine, env: dict[str, str]) -> bool:
    return not m.health_command or run_command(m.health_command, HEALTH_TIMEOUT, env=env) == 0


def settle_success(m: Machine, record: dict[str, str]) -> str:
    record_success(m, record)
    for p in (marker_path(m.host), failed_path(m.host), dirty_path(m.host)):
        p.unlink(missing_ok=True)
    say(f"{m.host}: followed")
    return "followed"


def roll_back(m: Machine, record: dict[str, str], mark: dict, interrupted: bool) -> str:
    """Rolls a server back to before the run in the marker. 75 keeps the marker (a later run tries again); a rollback that leaves the
    server healthy records a failed update; anything else blocks every server."""
    run_id, to = mark["run_id"], mark["to"]
    env = step_env(to, mark["from"], run_id)
    if interrupted:
        env["MACHINE_FOLLOW_INTERRUPTED"] = "1"
    rc = run_command(m.rollback_command, ROLLBACK_TIMEOUT, env=env)
    if rc == EX_TEMPFAIL:
        alert_unfinished(m.host, run_id)
        record_attempt(m, record, "skipped")
        say(f"{m.host}: the rollback is not ready: the next run tries again")
        return "skipped" if interrupted else "failed"
    write_json(failed_path(m.host), {"seen": {t: to[t] for t in m.follows}, "at_epoch": int(time.time())})
    record_attempt(m, record, "failed")
    after = {**env, **{f"MACHINE_FOLLOW_TO_{k}": env[f"MACHINE_FOLLOW_FROM_{k}"] for k in map(env_name, THINGS)}, "MACHINE_FOLLOW_ROLLED_BACK": "1"}
    if rc == 0 and healthy(m, after):
        marker_path(m.host).unlink(missing_ok=True)
        queue_alert(f"failed-{m.host}-{run_id}", f"The update of {m.host} failed and was rolled back", ["It is tried again when the version record changes"])
        say(f"{m.host}: FAILED, rolled back")
    else:
        write_json(blocked_path(m.host), {"run_id": run_id, "at_epoch": int(time.time())})    # before the marker goes
        marker_path(m.host).unlink(missing_ok=True)
        queue_alert(f"rollback-{m.host}-{run_id}", f"URGENT: the rollback of {m.host} failed",
                    ["No server is updated until the block is cleared", f"After repairing it: machine-follow.py --clear {m.host}"])
        say(f"{m.host}: FAILED, and its rollback failed: servers are blocked until --clear {m.host}")
    return "failed"


def alert_unfinished(host: str, run_id: str) -> None:
    queue_alert(f"interrupted-{host}-{run_id}", f"The update of {host} did not finish",
                ["It is rolled back, not run again", f"If it stays stuck, repair it, then: machine-follow.py --clear {host}"])


def follow_record(m: Machine, reasons: list[str], record: dict[str, str]) -> str:
    """follow_one with a version record. -> 'followed' | 'skipped' | 'failed'."""
    unfinished = m.stage == "server" and marker_path(m.host).exists()
    mark = read_marker(m.host) if unfinished else None
    if unfinished and not mark:
        write_json(blocked_path(m.host), {"at_epoch": int(time.time()), "why": "unreadable marker"})
        queue_alert(f"marker-{m.host}-{int(marker_path(m.host).stat().st_mtime)}", f"URGENT: an update of {m.host} left an unreadable marker",
                    ["No server is updated until the block is cleared", f"After repairing it: machine-follow.py --clear {m.host}"])
        say(f"{m.host}: FAILED, its update marker is unreadable: servers are blocked until --clear {m.host}")
        return "failed"
    if mark:
        alert_unfinished(m.host, mark["run_id"])
    if m.reach and not reachable(m.reach):
        say(f"{m.host}: not reachable (stopped?): nothing done, the next run tries again")
        record_attempt(m, record, "skipped")
        return "skipped"
    if mark:
        return roll_back(m, record, mark, True)
    run_id = f"{datetime.now():%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"
    old = {t: v.split(":")[0] for t, v in followed(m.host).items() if isinstance(v, str) and v != "unreadable"}
    env = step_env(record, old, run_id)
    mark = {"run_id": run_id, "to": record, "from": old}
    write_json(dirty_path(m.host), {"run_id": run_id})
    if m.stage == "server":
        write_json(marker_path(m.host), mark)
    say(f"{m.host}: following ({', '.join(reasons)}), run {run_id}")
    rc = run_steps(m, env)
    if rc == EX_TEMPFAIL:
        marker_path(m.host).unlink(missing_ok=True)
        record_attempt(m, record, "skipped")
        say(f"{m.host}: not ready or not reachable: nothing done, the next run tries again")
        return "skipped"
    if rc == 0 and healthy(m, env):
        return settle_success(m, record)
    if m.stage == "server":
        return roll_back(m, record, mark, False)
    record_attempt(m, record, "failed")
    if m.stage == "trial" or m.health_command:
        write_json(failed_path(m.host), {"seen": {t: record[t] for t in m.follows}, "at_epoch": int(time.time())})
    if m.stage == "trial":
        queue_alert(f"failed-{m.host}-{run_id}", f"The trial update on {m.host} failed", ["No other machine follows this version record"])
    say(f"{m.host}: FAILED " + ("(the health check)" if rc == 0 else f"(exit {rc})"))
    return "failed"


def note_behind(machines: list[Machine], record: dict[str, str], now: float) -> None:
    for m in machines:
        p = behind_path(m.host)
        if level(m, record):
            p.unlink(missing_ok=True)
            continue
        since = (read_json(p) or {}).get("since")
        if since is None:
            since = int(now)
            write_json(p, {"since": since})
        if now - since >= DAY:
            reasons, held = record_due(m, machines, record, now)
            last = (read_json(attempt_path(m.host)) or {}).get("result")
            why = held or (f"its last run {'was not ready' if last == 'skipped' else 'failed'}" if last else ", ".join(reasons))
            queue_alert(f"behind-{m.host}-{since}", f"{m.host} has been behind the version record for a day",
                        [f"Why: {why}", "Details: the journal of machine-follow"])


def taken_over(hooks: dict[str, list[str]]) -> bool:
    """Whether the follower this one replaces is out of the way: takeover_command is asked until its first success."""
    done = state_dir() / "takeover.done"
    if done.exists():
        return True
    if run_command(hooks["takeover_command"], HOOK_TIMEOUT) != 0:
        return False
    write_json(done, {"at_epoch": int(time.time())})
    return True


def check_alive(beat: Path, dry_run: bool) -> int:
    """What machine-follow-alarm.service runs: the dispatcher writes its beat through beat_command after every good run."""
    try:
        mtime = beat.stat().st_mtime
    except OSError:
        mtime = None
    if mtime is not None:
        if not dry_run:
            for p in (state_dir() / "alerts").glob("alarm-missing-*.json"):
                p.unlink(missing_ok=True)
        if time.time() - mtime < DAY:
            say("the beat is current")
            return 0
    what = "there is no beat" if mtime is None else "the beat is more than a day old"
    say(f"{beat}: {what}")
    if not dry_run:
        queue_alert(f"alarm-{'missing' if mtime is None else int(mtime)}-{int(time.time() // DAY)}", "machine-follow is not running well: " + what,
                    ["Look at its units on the host that runs it", f"Details: {beat} on {this_host()}"])
        flush_alerts()
    return 1


def fingerprints(things) -> dict[str, str]:
    return {t: fingerprint(t) for t in sorted(set(things))}


def instance_unit(host: str) -> str:
    return f"machine-follow@{host}.service"


def instance_active(host: str) -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", instance_unit(host)], timeout=30).returncode == 0


def start_instance(host: str) -> bool:
    """Starts the host's instance without waiting for it (it can run for hours); the dispatcher is done in a moment."""
    return subprocess.run(["systemctl", "--user", "start", "--no-block", instance_unit(host)], timeout=30).returncode == 0


def dispatch(machines: list[Machine], dry_run: bool, record: dict[str, str] | None = None, hooks: dict | None = None) -> int:
    """machine-follow.service: start the instance of every due machine that has none running. Settles nothing, runs no step."""
    hooks = hooks or {}
    if record and dry_run and not (state_dir() / "takeover.done").exists():
        say("would ask takeover_command before starting anything")
    elif record and not dry_run and not taken_over(hooks):
        say("takeover_command says the old follower is not out of the way: nothing started")
        return 1
    cur = record or fingerprints(t for m in machines for t in m.follows)
    now, rc = time.time(), 0
    for m in machines:
        reasons, held = record_due(m, machines, record, now) if record else due_reasons(m, cur, now)
        if not reasons:
            say(f"{m.host}: current")
        elif held:
            say(f"{m.host}: due ({', '.join(reasons)}) but {held}")
        elif dry_run:
            say(f"{m.host}: would start {instance_unit(m.host)} ({', '.join(reasons)})")
        elif instance_active(m.host):
            say(f"{m.host}: due ({', '.join(reasons)}), {instance_unit(m.host)} is still running: left alone")
        elif start_instance(m.host):
            say(f"{m.host}: due ({', '.join(reasons)}): started {instance_unit(m.host)}")
        else:
            say(f"{m.host}: could not start {instance_unit(m.host)}")
            rc = 1
    if record and not dry_run:
        note_behind(machines, record, now)
        if not flush_alerts():
            rc = 1
        if rc == 0 and run_command(hooks["beat_command"], HOOK_TIMEOUT) != 0:
            say("beat_command failed")
            rc = 1
    return rc


def try_lock(name: str):
    """-> the open, locked file, or None when another run holds it."""
    state_dir().mkdir(parents=True, exist_ok=True)
    f = open(state_dir() / name, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def follow_host(m: Machine, force: bool, dry_run: bool, machines: list[Machine] | None = None, record: dict[str, str] | None = None) -> int:
    """machine-follow@<host>.service: one machine, start to end. 0 unless its step failed."""
    locks = []
    try:
        if not dry_run:
            # one server is updated at a time, so the servers share a second lock
            for name in [f"{m.host}.lock"] + (["servers.lock"] if m.stage == "server" else []):
                lock = try_lock(name)
                if lock is None:
                    say(f"{m.host}: another run is in progress: nothing done")
                    return 0
                locks.append(lock)
        if record:
            reasons, held = record_due(m, machines, record, time.time(), force)
        else:
            cur = fingerprints(m.follows)
            reasons, held = due_reasons(m, cur, time.time(), force)
        if reasons and not held and not dry_run and not record and "gbrain" in m.follows:
            # a cutover rewrites bun.lock first and installs the package after it: wait until it has been still, then look again
            if not wait_settled():
                say(f"{m.host}: {this_host()}'s gbrain install is still changing after 10 min: nothing done, the next run tries again")
                return 0
            cur = fingerprints(m.follows)
            reasons, held = due_reasons(m, cur, time.time(), force)
        if not reasons:
            say(f"{m.host}: current")
        elif held:
            say(f"{m.host}: due ({', '.join(reasons)}) but {held}")
        elif dry_run:
            say(f"{m.host}: would follow ({', '.join(reasons)})")
        elif record:
            result = follow_record(m, reasons, record)
            flush_alerts()
            return 1 if result == "failed" else 0
        else:
            return 1 if follow_one(m, reasons, cur) == "failed" else 0
        return 0
    finally:
        for lock in locks:
            lock.close()


def clear_block(host: str, machines: list[Machine], dry_run: bool) -> int:
    """Lifts the block of a failed rollback, or drops an unfinished update: that one is not tried again for the same record."""
    stuck = sorted(set(blocked_hosts()) | set(unfinished_hosts()))
    if host not in stuck:
        print(f"machine-follow: {host} has nothing to clear (blocked or unfinished: {', '.join(stuck) or 'none'})", file=sys.stderr)
        return 2
    if dry_run:
        say(f"{host}: would be cleared")
        return 0
    lock = try_lock(f"{host}.lock")
    if lock is None:
        print(f"machine-follow: {host}: a run is in progress: nothing cleared", file=sys.stderr)
        return 1
    with lock:
        mark = read_marker(host)
        m = next((m for m in machines if m.host == host), None)
        if mark and m:
            write_json(failed_path(host), {"seen": {t: mark["to"][t] for t in m.follows}, "at_epoch": int(time.time())})
        marker_path(host).unlink(missing_ok=True)
        blocked_path(host).unlink(missing_ok=True)
    say(f"{host}: cleared")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="machine-follow.py", description="Bring the machines this host drives to what this host runs.")
    ap.add_argument("--host", help="follow this one machine now (full hostname): what machine-follow@<host>.service runs")
    ap.add_argument("--dry-run", action="store_true", help="say which machines are due and why; start and run nothing, write nothing")
    ap.add_argument("--force", action="store_true", help="with --host: treat the machine as due")
    ap.add_argument("--clear", metavar="HOST", help="lift the block of a failed rollback on HOST, or drop its unfinished update")
    ap.add_argument("--check-alive", metavar="FILE", help="alert and exit 1 when the dispatcher's beat FILE is missing or a day old")
    args = ap.parse_args(argv)
    if args.check_alive:
        return check_alive(Path(args.check_alive), args.dry_run)
    if args.force and not args.host:
        print("machine-follow: --force needs --host", file=sys.stderr)
        return 2
    if not machines_file().is_file():
        print(f"machine-follow: {machines_file()}: no such data file (set SALA_MACHINE_FOLLOW_MACHINES in sala's config)", file=sys.stderr)
        return 2
    versions = versions_file()
    try:
        run_on, machines = load_machines(machines_file(), record=versions is not None)
        hooks = load_hooks(machines_file()) if versions else {}
        if this_host() != run_on:
            print(f"machine-follow: run this on {run_on}, not on {this_host()}", file=sys.stderr)
            return 64
        if args.clear:
            return clear_block(args.clear, machines, args.dry_run)      # before the record is read: a broken record must not keep a block
        record = load_record(versions) if versions else None
    except ConfigError as e:
        print(f"machine-follow: {e}", file=sys.stderr)
        return 2
    if not args.host:
        return dispatch(machines, args.dry_run, record, hooks)
    m = next((m for m in machines if m.host == args.host), None)
    if m is None:
        print(f"machine-follow: {args.host} is not in {machines_file().name}", file=sys.stderr)
        return 2
    if record and not args.dry_run and not taken_over(hooks):
        say(f"{m.host}: takeover_command says the old follower is not out of the way: nothing done")
        return 1
    return follow_host(m, args.force, args.dry_run, machines, record)


if __name__ == "__main__":
    sys.exit(main())
