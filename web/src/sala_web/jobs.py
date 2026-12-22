"""The recurring jobs of both machines, with each one's on/off switch (GET /api/jobs, POST /api/jobs/<job>/switch).

One row a job: name, group (its section's title from the job-groups.tsv of the machine that shows the page, looked up by name for the rows of both machines, None for none; the answer's `groups` lists the titles in order), held (the job is on but a systemd start condition holds it back on this machine), use (one phrase; use_ko the unit file's Korean one, "" when it has none), machine, state (on | off), lane, owner (the job's X-Project=), schedule in plain words (plain_parts: the same as data, which the page words itself in Korean), next run, last result.
The rows come from what the schedules reading holds (schedules.py: systemd, never a write) with two additions read from the state folder:

  job-off/<job>         the marker `sala job off` leaves: the job is off while the file exists (lib/unitjob.py). Read at each answer, so a switch shows at once.
  job-runs/<job>.jsonl  the run records (jobruns.py): the last result is the newest record, else what systemd says of the last run.

This machine is read directly. The other machine (SALA_JOBS_PEER: an ssh alias; else the first host of SALA_FLEET_HOSTS) is read over ssh, read
only, with a short timeout: the command that runs there is `python3 -m sala_web.jobs`, which prints that machine's own rows as JSON and
writes nothing. An answer that does not come is a state ("unreachable": ssh did not connect or took too long; "unreadable": it connected and
the command failed or printed something else; "off": no other machine is set), never an error for the page, and never a write over ssh.

The switch itself is lib/unitjob.py's `on` / `off` verb, run as `sala job on|off NAME --by WHO`: the same code as the command line.
"""

from __future__ import annotations

import json
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from . import schedules as SCH
from . import tz as TZ
from .config import sala_setting

PEER_TIMEOUT = 15.0     # seconds for the whole ssh call
CONNECT_TIMEOUT = 4     # seconds ssh waits for the connection
PEER_TTL = 30.0         # the other machine's answer is kept this long
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,100}$")   # no leading dash: never an ssh option
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,59}$")           # lib/unitjob.py NAME_RE
REMOTE_CMD = 'cd "$HOME/salamander/web/src" && python3 -m sala_web.jobs'
SWITCH_TIMEOUT = 60.0
ZONE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+)*$")   # an IANA zone name: safe to put on a command line

Runner = Callable[[list[str], float], "tuple[int, str]"]


def off_names(state_dir: Path) -> set[str]:
    """The jobs whose marker file is there."""
    try:
        return {p.name for p in (Path(state_dir) / "job-off").iterdir() if NAME_RE.match(p.name)}
    except OSError:
        return set()


def last_result(row: dict) -> dict | None:
    """The newest run: the run record's, else systemd's own word for the last run; None when there is none."""
    rec = row.get("record")
    if rec:
        return {"result": rec["result"], "summary": rec.get("summary") or "", "when": (rec.get("start") or {}).get("when")}
    res = row.get("result") or {}
    if res.get("state") in ("ok", "failed"):
        return {"result": res["state"], "summary": res.get("text") or "", "when": (row.get("last") or {}).get("when")}
    return None


def job_rows(reading: dict, state_dir: Path, machine: str) -> list[dict]:
    """The rows of one machine from a Schedules reading and its state folder."""
    off = off_names(state_dir)
    rows = []
    for t in reading.get("timers") or []:
        name = str(t.get("name") or "").removesuffix(".timer")
        if not name:
            continue
        is_off = t.get("scope") == "user" and name in off
        nxt = None if is_off else t.get("next")
        rows.append({
            "name": name, "use": t.get("summary") or "", "use_ko": t.get("summary_ko") or "", "machine": machine, "state": "off" if is_off else "on",
            "switchable": t.get("scope") == "user", "held": bool(t.get("held")), "lane": t.get("lane"), "owner": t.get("project"),
            "group": t.get("group"), "schedule": t.get("plain") or "", "plain_parts": t.get("plain_parts"), "next": nxt, "last": last_result(t),
            "kind": "timer", "flags": t.get("flags") or [], "flow": t.get("flow"), "lane_note": t.get("lane_note"),
        })
    rows.extend(cron_rows(reading.get("cron") or [], machine, {r["name"] for r in rows}))
    return rows


def cron_name(command: str) -> str:
    """A name for a crontab line: "cron-" and the program's file name (cron-backup.sh), for the page's address and the row's key."""
    words = (command or "").split()
    while words and "=" in words[0] and not words[0].startswith("/"):
        words = words[1:]   # a leading NAME=value
    base = words[0].rsplit("/", 1)[-1] if words else ""
    slug = re.sub(r"[^a-z0-9_.-]+", "-", base.lower()).strip("-.")[:40]
    return "cron-" + (slug or "job")


def cron_rows(lines: list[dict], machine: str, taken: set[str]) -> list[dict]:
    """One row for each crontab line. A line has no on/off switch and keeps no run record, so those fields stay empty."""
    rows, used = [], set(taken)
    for c in lines:
        base = cron_name(c.get("command") or "")
        name, n = base, 1
        while name in used:
            n += 1
            name = f"{base}-{n}"
        used.add(name)
        rows.append({
            "name": name, "use": c.get("command") or "", "use_ko": "", "machine": machine, "state": "on", "switchable": False, "held": False,
            "lane": None, "owner": None, "group": None, "schedule": c.get("schedule") or "", "plain_parts": None, "next": None, "last": None,
            "kind": "cron", "flags": c.get("flags") or [], "flow": None, "lane_note": None,
        })
    return rows


def remote_cmd() -> str:
    """The command that runs on the other machine. It carries this page's display zone (SALA_TZ=<zone>): that machine words its times, its "today"
    and "tomorrow" and its schedules' clock hours in the zone this page shows, from its own zone, not in its own (UTC) as if they were ours."""
    key = getattr(TZ.zone(), "key", "") or ""
    return REMOTE_CMD.replace("&& python3", f"&& SALA_TZ={key} python3") if ZONE_RE.match(key) else REMOTE_CMD


def machine_name() -> str:
    return socket.gethostname()


def local_answer(reading: dict, state_dir: Path) -> dict:
    return {"machine": machine_name(), "state": "ok", "system_read": bool((reading.get("scopes") or {}).get("system", True)), "jobs": job_rows(reading, state_dir, machine_name()), "groups": clean_groups(reading.get("groups"))}


def clean_groups(groups) -> list[dict]:
    """The page's section headings, [{"title", "title_ko"}] in the owner's order (job-groups.tsv, read by schedules.py); anything else is dropped."""
    out = []
    for g in groups if isinstance(groups, list) else []:
        if isinstance(g, dict) and isinstance(g.get("title"), str) and g["title"]:
            ko = g.get("title_ko")
            out.append({"title": g["title"], "title_ko": ko if isinstance(ko, str) and ko else None})
    return out


def peer_host() -> str:
    """The other machine's ssh alias: SALA_JOBS_PEER, else the first plain host of SALA_FLEET_HOSTS ('' = none)."""
    own = sala_setting("SALA_JOBS_PEER").strip()
    if own:
        return own
    for w in sala_setting("SALA_FLEET_HOSTS").split():
        if not w.startswith("@"):
            return w
    return ""


def run_ssh(argv: list[str], timeout: float) -> tuple[int, str]:
    """(exit status, stdout); 255 when ssh is not there or takes too long."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return 255, ""
    return p.returncode, p.stdout


def peer_answer(host: str, run: Runner | None = None) -> dict:
    """The other machine's rows, read over ssh with a command that only reads. {"machine", "state", "jobs", "reason"?}."""
    run = run or run_ssh   # looked up now, so a test can stand in for ssh
    if not host:
        return {"machine": "", "state": "off", "jobs": [], "reason": "no other machine is set (SALA_JOBS_PEER)"}
    if not HOST_RE.match(host):
        return {"machine": host, "state": "unreadable", "jobs": [], "reason": "the host name is not an ssh alias"}
    rc, out = run(["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT_TIMEOUT}", "-o", "StrictHostKeyChecking=accept-new",
                   host, remote_cmd()], PEER_TIMEOUT)
    if rc == 255:
        return {"machine": host, "state": "unreachable", "jobs": [], "reason": "ssh did not connect, or took longer than it may"}
    try:
        got = json.loads(out)
        jobs = got["jobs"]
        assert isinstance(jobs, list) and all(isinstance(j, dict) for j in jobs)
    except (ValueError, KeyError, TypeError, AssertionError):
        return {"machine": host, "state": "unreadable", "jobs": [], "reason": f"the command there answered no job list (exit {rc})"}
    name = str(got.get("machine") or host)
    seen = {"machine": name, "state": "ok", "jobs": [{**j, "machine": name, "switchable": False} for j in jobs],
            "groups": clean_groups(got.get("groups"))}   # an older machine sends none; board() groups its jobs by this machine's table
    if isinstance(got.get("system_read"), bool):
        seen["system_read"] = got["system_read"]
    return seen


class PeerCache:
    """The other machine's last answer, kept PEER_TTL seconds so a page that asks often does not open an ssh each time."""

    def __init__(self, run: Runner | None = None, host: Callable[[], str] = peer_host, clock: Callable[[], float] = time.monotonic):
        self._run, self._host, self._clock = run, host, clock
        self._lock = threading.Lock()
        self._at = 0.0
        self._key = None
        self._answer: dict | None = None

    def get(self, fresh: bool = False) -> dict:
        host = self._host()
        with self._lock:
            if not fresh and self._answer is not None and self._key == host and self._clock() - self._at < PEER_TTL:
                return self._answer
            self._answer = peer_answer(host, self._run)
            self._key, self._at = host, self._clock()
            return self._answer


def board(reading: dict, state_dir: Path, peers: PeerCache, fresh: bool = False) -> dict:
    """The page's answer: {"machines": [{machine, state, system_read?, reason?}], "jobs": [rows of both machines], "pending"?, "refreshing"?}.
    `pending`: this machine has no reading yet. `refreshing`: the rows are the old reading and a new one is being read (the Reload button, or a reading
    gone stale); in both the page asks again shortly. `error` (+ `generated`, the kept reading's time): the last reading failed; with `pending` no
    earlier rows exist, without it the rows are the earlier reading."""
    if reading.get("pending"):
        mine = {"machine": machine_name(), "state": "pending", "jobs": []}
    else:
        mine = local_answer(reading, state_dir)
    theirs = peers.get(fresh)
    machines = [{k: v for k, v in m.items() if k not in ("jobs", "groups")} for m in (mine, theirs)]
    groups: list[dict] = []   # this machine's headings first, then the other's new ones: a title is one section on both
    for g in [*(mine.get("groups") or []), *(theirs.get("groups") or [])]:
        if all(g["title"] != x["title"] for x in groups):
            groups.append(g)
    titles, rules = SCH.job_groups()   # this machine's table decides every row by its name: the other machine has none of its own, or an older version
    for g in clean_groups(titles):
        if all(g["title"] != x["title"] for x in groups):
            groups.append(g)
    jobs = [{**j, "group": SCH.group_of(j["name"], rules) or j.get("group")} for j in [*mine["jobs"], *theirs["jobs"]]]
    out = {"machines": machines, "jobs": jobs, "groups": groups}
    if mine["state"] == "pending":
        out["pending"] = True
    if reading.get("refreshing"):
        out["refreshing"] = True
    if reading.get("error"):
        # the last reading failed (schedules.py: it keeps the last rows and says so; swr.py words the text, never an exception's own). The page
        # says so; `generated` (the kept reading's time, as the old Schedules tab showed it) only beside it, so a good reading adds nothing to the answer.
        out["error"] = str(reading["error"])
        if reading.get("generated") and not reading.get("pending"):
            out["generated"] = reading["generated"]
    return out


def switch(sala_cmd: list[str], name: str, to: str, who: str) -> tuple[int, str]:
    """Run `sala job on|off NAME --by WHO` (the verb's own code); (exit status, its words)."""
    argv = [*sala_cmd, "job", to, name, "--by", who]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=SWITCH_TIMEOUT, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, type(e).__name__
    return p.returncode, (p.stdout if p.returncode == 0 else p.stderr).strip()


def main() -> int:
    """`python3 -m sala_web.jobs`: this machine's rows as JSON on stdout, for the other machine's read. Writes nothing."""
    from .config import Settings
    state_dir = Settings().sala_state_dir
    reading = SCH.collect(runs_dir=state_dir / "job-runs")
    print(json.dumps(local_answer(reading, state_dir)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
