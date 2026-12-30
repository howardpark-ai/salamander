"""The recurring jobs of the machines this page reads, with each copy's on/off switch and run-now
(GET /api/jobs, POST /api/jobs/<job>/switch and /run).

One row a job: name, group (its section's title from the job-groups.tsv of the machine that shows the page, looked up by name for the rows of both machines, None for none; the answer's `groups` lists the titles in order), held (the job is on but a systemd start condition holds it back on this machine), use (one phrase; use_ko the unit file's Korean one, "" when it has none), machine, state (on | off), lane, owner (the job's X-Project=), schedule in plain words (plain_parts: the same as data, which the page words itself in Korean), next run, last result.
The rows come from what the schedules reading holds (schedules.py: systemd, never a write) with two additions read from the state folder:

  job-off/<job>         the marker `sala job off` leaves: the job is off while the file exists (lib/unitjob.py). Read at each answer, so a switch shows at once.
  job-runs/<job>.jsonl  the run records (jobruns.py): the last result is the newest record, else what systemd says of the last run.

This machine is read directly. The other machine (SALA_JOBS_PEER: an ssh alias; else the first host of SALA_FLEET_HOSTS) is reached over ssh with
a short connect timeout. The read is `python3 -m sala_web.jobs`, which prints that machine's own rows as JSON and writes nothing. The one write is
`python3 -m sala_web.jobs --act on|off|run NAME --by WHO` (`act`), which runs `sala job` there, so the name is resolved against that machine's own
job list and the log line is that machine's. An answer that does not come is a state ("unreachable": ssh did not connect or took too long;
"unreadable": it connected and the command failed or printed something else; "off": no other machine is set), never an error for the page.

Each linked VM (SALA_PEERS_FILE) sends its job list with its session list, read as peers.py reads that
(`peer_listing` is what it sends,
jobsources.py `vm_listing` what is taken of it). Those rows are read only.

Jobs that neither reading holds (Windows scheduled tasks, a second user's status file) come from jobsources.py. That user writes its
file with `python3 -m sala_web.jobs --status PATH`: this machine's rows of its own units and crontab, secrets starred, readable by the file's group.
That user's jobs are switched and run through their own command (job_door.py, `peer_act` with `user`), when SALA_JOBS_STATUS_USER names them.

The switch and run-now are lib/unitjob.py's `on` / `off` / `run` verbs, run as `sala job VERB NAME --by WHO`: the same code as the command line.

The page's scope is the signed-in user's boards, not a machine: `arrange` turns board()'s rows of all machines
into one row a job name,
(a second user's job of a name is a row of its own), each row
with its `board` (from job-boards.tsv, by name, on this machine) and `machines`.
Which machines a row belongs to is `holders`, the one rule for it:
a copy it does not pick is a leftover and is not shown.
`copies` carry each picked copy's state, last result and whether it has a switch (the page
shows a failure of any of them). `boards_of` says which boards a user may see.
A job's runs on the other machine are read the same way as its rows: `python3 -m sala_web.jobs --runs NAME`, read only, kept a short while.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import selectors
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from . import job_door as JOB_DOOR
from . import jobruns as JR
from . import schedules as SCH
from . import tz as TZ
from .config import sala_setting

PEER_TIMEOUT = 15.0     # seconds for the whole ssh call
CONNECT_TIMEOUT = 4     # seconds ssh waits for the connection
MAX_BYTES = 4_000_000   # the most one ssh call may answer: more is not read
PEER_TTL = 30.0         # the other machine's answer is kept this long
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,100}$")   # no leading dash: never an ssh option
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,59}$")           # lib/unitjob.py NAME_RE
REMOTE_CMD = 'cd "$HOME/salamander/web/src" && python3 -m sala_web.jobs'
SWITCH_TIMEOUT = 60.0
WHO_RE = re.compile(r"^[A-Za-z0-9._%+@-]{1,100}$")          # what a signed-in address is made of; it goes on a command line
ACTIONS = ("on", "off", "run")
USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
DOOR = "/usr/local/libexec/sala-job-door"       # job_door.py, installed: the one command a second user's jobs are changed by
DOOR_SEND = f'{JOB_DOOR.PYTHON} -I "$HOME/salamander/web/src/sala_web/job_door.py" send'   # its socket's client, on the other machine
LIST_MAX = 200                  # the most jobs one machine's list sends another, or has taken from it
# what goes with a VM's session list, and how much of each
LIST_TEXT = {"use": 500, "use_ko": 500, "schedule": 300, "lane": 40, "owner": 120}
ACK = "sala-job-action"         # the key only an answer to --act carries: a version without it prints its job list, which is no success
ZONE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+)*$")   # an IANA zone name: safe to put on a command line

Runner = Callable[[list[str], float], "tuple[int, str]"]


def off_names(state_dir: Path) -> set[str]:
    """The jobs whose marker file is there."""
    try:
        return {p.name for p in (Path(state_dir) / "job-off").iterdir() if NAME_RE.match(p.name)}
    except OSError:
        return set()


def wall_off_names() -> set[str]:
    """The walled jobs the root applier has switched off (lib/jobwall.py; SALA_WALL_STATE_DIR: where it keeps that)."""
    try:
        return {p.name for p in (Path(os.environ.get("SALA_WALL_STATE_DIR") or "/var/lib/sala-jobs") / "off").iterdir() if NAME_RE.match(p.name)}
    except OSError:
        return set()


def last_result(row: dict) -> dict | None:
    """The newest finished run: the run record's, else systemd's own word for the last run; while a run is under way and there is no record, the
    run before it from the journal, else "running" with the time this run began. None when there is none."""
    rec = row.get("record") or row.get("previous")
    if rec:
        return {"result": rec["result"], "summary": rec.get("summary") or "", "when": (rec.get("start") or {}).get("when")}
    res = row.get("result") or {}
    if res.get("state") in ("ok", "failed"):
        return {"result": res["state"], "summary": res.get("text") or "", "when": (row.get("last") or {}).get("when")}
    if res.get("state") == "running":
        return {"result": "running", "summary": "", "when": (row.get("last") or {}).get("when")}
    return None


def job_rows(reading: dict, state_dir: Path, machine: str, epochs: bool = False) -> list[dict]:
    """The rows of one machine from a Schedules reading and its state folder. `epochs`: each last run carries its time as a number beside its
    words, so a reader can word it again later (`reword`)."""
    off, wall_off = off_names(state_dir), wall_off_names()
    rows = []
    for t in reading.get("timers") or []:
        name = str(t.get("name") or "").removesuffix(".timer")
        if not name:
            continue
        walled = bool(t.get("walled"))   # a system unit under its own user: its switch is written to its record, and only root can start it by hand
        marked = name in wall_off if walled else t.get("scope") == "user" and name in off
        # the timer is not running and no start condition is why: stopped, disabled or masked by hand
        stopped = bool(t.get("stopped"))
        is_off = marked or stopped
        nxt = None if is_off else t.get("next")
        last = last_result(t)
        if last and epochs:
            ran = ((t.get("record") or t.get("previous") or {}).get("start") or t.get("last") or {}).get("epoch")
            last = {**last, "epoch": ran} if ran else last
        rows.append({
            "name": name, "use": t.get("summary") or "", "use_ko": t.get("summary_ko") or "", "machine": machine, "state": "off" if is_off else "on",
            # `sala job on` starts only what `off` stopped
            "switchable": (walled or t.get("scope") == "user") and (marked or not stopped),
            "walled": walled,
            "held": bool(t.get("held")) and not (walled and is_off),
            "lane": t.get("lane"), "owner": t.get("project"),
            "group": t.get("group"), "schedule": t.get("plain") or "", "plain_parts": t.get("plain_parts"), "next": nxt, "last": last,
            "kind": "timer", "flags": t.get("flags") or [], "flow": t.get("flow"), "lane_note": t.get("lane_note"),
        })
    rows.extend(cron_rows(reading.get("cron") or [], machine, {r["name"] for r in rows}))
    return rows


def reword(row: dict, now: float | None = None) -> dict:
    """A row read earlier or elsewhere with its "today 08:45" words counted now, in this page's zone; a time with no epoch is left as it is."""
    out = dict(row)
    nxt, last = row.get("next"), row.get("last")
    if isinstance(nxt, dict) and isinstance(nxt.get("epoch"), (int, float)):
        out["next"] = SCH.zone_time(nxt["epoch"], now)
    if isinstance(last, dict) and isinstance(last.get("epoch"), (int, float)):
        out["last"] = {**last, "when": SCH.when_text(last["epoch"], now)}
    return out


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


def peer_listing(reading: dict, state_dir: Path) -> list[dict] | None:
    """This machine's timers as they go with its session list to a machine that holds its peer key:
    no crontab line (it is a command), no
    unit's flags or links, secrets starred, text cut. None while there is no reading yet."""
    if reading.get("pending"):
        return None
    out: list[dict] = []
    for r in job_rows(reading, state_dir, machine_name(), epochs=True):
        if r["kind"] != "timer" or len(out) >= LIST_MAX:
            continue
        r = _starred(r)   # before any cut: a secret cut in two no longer looks like one
        nxt, last = r["next"], r["last"]
        out.append({
            "name": r["name"], "state": r["state"], "held": r["held"], "plain_parts": r["plain_parts"],
            **{k: (r[k] or "")[:n] for k, n in LIST_TEXT.items()},
            "next": {"epoch": nxt["epoch"]} if nxt and nxt.get("epoch") is not None else None,
            "last": {"result": last["result"], "summary": (last.get("summary") or "")[:300],
                     "when": last.get("when"), "epoch": last.get("epoch")} if last else None,
        })
    return out


def remote_cmd() -> str:
    """The command that runs on the other machine. It carries this page's display zone (SALA_TZ=<zone>): that machine words its times, its "today"
    and "tomorrow" and its schedules' clock hours in the zone this page shows, from its own zone, not in its own (UTC) as if they were ours."""
    key = getattr(TZ.zone(), "key", "") or ""
    return REMOTE_CMD.replace("&& python3", f"&& SALA_TZ={key} python3") if ZONE_RE.match(key) else REMOTE_CMD


def machine_name() -> str:
    return socket.gethostname()


def local_answer(reading: dict, state_dir: Path, epochs: bool = False) -> dict:
    return {"machine": machine_name(), "state": "ok", "system_read": bool((reading.get("scopes") or {}).get("system", True)),
            "jobs": job_rows(reading, state_dir, machine_name(), epochs), "groups": clean_groups(reading.get("groups"))}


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
    """(exit status, stdout); 255 when ssh is not there or takes too long. No more than MAX_BYTES is kept: a longer answer is (1, "") and the
    command is stopped as soon as it passes the limit."""
    try:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return 255, ""
    end, got = time.monotonic() + timeout, bytearray()
    try:
        with selectors.DefaultSelector() as ready:
            ready.register(p.stdout, selectors.EVENT_READ)
            while True:
                left = end - time.monotonic()
                if left <= 0 or not ready.select(left):
                    return 255, ""
                chunk = os.read(p.stdout.fileno(), 65536)
                if not chunk:
                    break
                got += chunk
                if len(got) > MAX_BYTES:
                    return 1, ""
        return p.wait(max(0.0, end - time.monotonic())), got.decode("utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return 255, ""
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        p.stdout.close()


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
    rows = [{**{k: v for k, v in j.items() if k not in ("vm", "aliases")}, "machine": name,
             "switchable": j.get("switchable") is True and j.get("kind") != "cron"
             and bool(NAME_RE.match(str(j.get("name"))))} for j in jobs]
    seen = {"machine": name, "state": "ok", "jobs": rows,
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
        self._good: tuple[str, dict] | None = None   # the last answer that had rows, and whose host it was

    def get(self, fresh: bool = False) -> dict:
        host = self._host()
        with self._lock:
            if not fresh and self._answer is not None and self._key == host and self._clock() - self._at < PEER_TTL:
                return self._answer
            self._answer = self._kept(host, peer_answer(host, self._run))
            self._key, self._at = host, self._clock()
            return self._answer

    def host(self) -> str:
        return self._host()

    def forget(self) -> None:
        """The next `get` asks again (an action has just changed that machine); the last good rows are still kept for when it does not answer."""
        with self._lock:
            self._answer = None

    def act(self, action: str, name: str, who: str) -> tuple[str, int, str]:
        try:
            return peer_act(self._host(), action, name, who, self._run)
        finally:
            self.forget()

    def _kept(self, host: str, got: dict) -> dict:
        """A machine that stops answering keeps its last rows, each marked `stale`: never dropped, never read as success."""
        if got["state"] == "ok":
            self._good = (host, got)
        elif got["state"] in ("unreachable", "unreadable") and self._good and self._good[0] == host:
            good = self._good[1]
            return {**good, "state": got["state"], "reason": got.get("reason"), "kept": True, "jobs": [{**reword(j), "stale": True} for j in good["jobs"]]}
        return got


def board(reading: dict, state_dir: Path, peers: PeerCache, fresh: bool = False, sources=None, vms=None) -> dict:
    """The page's answer: {"machines": [{machine, state, system_read?, reason?}],
    "jobs": [rows of all machines], "pending"?, "refreshing"?}.
    `vms`: jobsources.vm_listing's answer for the linked VMs;
    `unread` then names those whose list was not read (jobrecords.py `stand_ins`).
    `pending`: this machine has no reading yet. `refreshing`: the rows are the old reading and a new one is being read (the Reload button, or a reading
    gone stale); in both the page asks again shortly. `error` (+ `generated`, the kept reading's time): the last reading failed; with `pending` no
    earlier rows exist, without it the rows are the earlier reading."""
    if reading.get("pending"):
        mine = {"machine": machine_name(), "state": "pending", "jobs": []}
    else:
        mine = local_answer(reading, state_dir)
    theirs = peers.get(fresh)
    machines = [{k: v for k, v in m.items() if k not in ("jobs", "groups")} for m in (mine, theirs)]
    more_machines, more, reading_more = sources.get(fresh) if sources else ([], [], False)   # jobsources.Sources: answers at once
    vm_machines, vm_rows, unread, reading_vms = vms or ([], [], [], False)
    more = [*more, *vm_rows]
    korean = SCH.ko_descriptions() if more else {}
    more = [{**j, "use_ko": j.get("use_ko") or korean.get(j["name"], "")} for j in more]
    machines += [*more_machines, *vm_machines]
    groups: list[dict] = []   # this machine's headings first, then the other's new ones: a title is one section on both
    for g in [*(mine.get("groups") or []), *(theirs.get("groups") or [])]:
        if all(g["title"] != x["title"] for x in groups):
            groups.append(g)
    titles, rules = SCH.job_groups()   # this machine's table decides every row by its name: the other machine has none of its own, or an older version
    for g in clean_groups(titles):
        if all(g["title"] != x["title"] for x in groups):
            groups.append(g)
    jobs = [{**j, "group": SCH.group_of(j["name"], rules) or j.get("group")} for j in [*mine["jobs"], *theirs["jobs"], *more]]
    safety = SCH.job_safety()   # this machine's list decides by name for every copy, as the groups table does
    jobs = [{**j, "safety": kind} if (kind := SCH.safety_of(j["name"], safety)) else j for j in jobs]
    out = {"machines": machines, "jobs": jobs, "groups": groups}
    if mine["state"] == "pending":
        out["pending"] = True
    if unread:
        out["unread"] = unread
    if reading.get("refreshing") or reading_more or reading_vms:
        out["refreshing"] = True
    if reading.get("error"):
        # the last reading failed (schedules.py: it keeps the last rows and says so; swr.py words the text, never an exception's own). The page
        # says so; `generated` (the kept reading's time, as the old Schedules tab showed it) only beside it, so a good reading adds nothing to the answer.
        out["error"] = str(reading["error"])
        if reading.get("generated") and not reading.get("pending"):
            out["generated"] = reading["generated"]
    return out


def boards_of(email: str, table: dict[str, str]) -> set[str]:
    """The boards a user may see, "" being the jobs with no board. The page is the owner's today, so every board of the table; the seam where a
    membership source (which boards this email belongs to) plugs in later."""
    return {*table.values(), ""}


def short(machine: str) -> str:
    """A host name as the job records hold it: its first part, lower case (lib/unitjob.py `this_host`)."""
    return machine.split(".", 1)[0].lower()


def holders(copies: list[dict]) -> list[dict]:
    """The one rule for the machines a job's row belongs to, of the copies of one job:
    those that run it (on, not held). With none that runs,
    a linked VM's (jobs belong to a board and run in its VM),
    else those switched on, else all. Of these, those that were reached, if any."""
    on = [c for c in copies if c["state"] == "on"]
    pool = [c for c in on if not c.get("held")] or [c for c in copies if c.get("vm")] or on or copies
    return [c for c in pool if not c.get("stale")] or pool


def arrange(out: dict, table: dict[str, str], allowed: set[str] | None = None,
            records: list[dict] | None = None) -> dict:
    """board()'s answer with one row a job name and each row's board. `holders` picks the copies a row has:
    `machines` lists their machines,
    `copies` each one's own state, next run, last result and switch,
    and the row's own are those of this machine's copy when it is picked,
    else of the first. A crontab line's name is made from its program's file name,
    so two machines' lines are one row only when the command
    and the schedule are the same too.
    Another user's job of the same name is another job: it is a row of its own. A linked VM's word alone
    takes over nothing: its copy joins the name's row
    only when `records` (the job records) place that job on that VM, and is otherwise a row
    of its own.
    `allowed` (a set of boards, "" for none) drops the rows of other boards; None keeps all. The row says
    `readonly` when no copy
    of it has a switch anywhere.
    A viewer who does not see every board gets only the machines of the rows they see (`seen_machines`)."""
    here = machine_name()
    placed = {(r["name"], short(r["machine"])) for r in records or []}
    by: dict[tuple, list[dict]] = {}
    for r in out["jobs"]:
        cron = r.get("kind") == "cron"
        user = r.get("user") or ""
        key = (r["name"], user, r.get("use"), r.get("schedule")) if cron else (r["name"], user)
        if r.get("vm") and not any((r["name"], a) in placed for a in r.get("aliases") or []):
            key = (r["name"], user, "vm", r["machine"])
        by.setdefault(key, []).append(r)
    rows = []
    for (name, *_), every_copy in by.items():
        copies = holders(every_copy)
        rep = next((c for c in copies if c["machine"] == here), copies[0])
        board_name = table.get(name, "")
        if allowed is not None and board_name not in allowed:
            continue
        on = any(c["state"] == "on" for c in copies)
        running = any(c["state"] == "on" and not c.get("held") for c in copies)
        rows.append({**{k: v for k, v in rep.items() if k != "vm"}, "board": board_name,
                     "machines": [c["machine"] for c in copies],
                     "switchable": bool(rep.get("switchable")),
                     "walled": bool(rep.get("walled")), "held": on and not running,
                     "stale": any(c.get("stale") for c in copies), "readonly": all(c.get("readonly") for c in copies),
                     "copies": [{"machine": c["machine"], "state": c["state"], "held": bool(c.get("held")), "next": c.get("next"), "last": c.get("last"),
                                 "stale": bool(c.get("stale")), "readonly": bool(c.get("readonly")),
                                 "switchable": bool(c.get("switchable")), "walled": bool(c.get("walled")),
                                 "noruns": bool(c.get("noruns")),
                                 **({"aliases": c["aliases"]} if c.get("aliases") else {})} for c in copies]})
    every = allowed is None or allowed >= {*table.values(), ""}
    return {**out, "jobs": rows, "machines": out["machines"] if every else seen_machines(out["machines"], rows)}


def seen_machines(machines: list[dict], rows: list[dict]) -> list[dict]:
    """The machine entries of a viewer of some boards: those that hold a copy of a row they see. The first entry is this machine's and the page
    reads it by place, so with none of their rows on it, it stays without its name."""
    named = [c["machine"] for r in rows for c in r["copies"]]
    # a Windows machine that holds one task name in two folders names those rows "host (\\folder\\)"
    seen = [m for m in machines if m["machine"] in named or any(n.startswith(m["machine"] + " (\\") for n in named)]
    if machines and machines[0] not in seen:
        seen.insert(0, {"machine": "", "state": machines[0]["state"]})
    return seen


def peer_runs(host: str, name: str, run: Runner | None = None) -> dict:
    """One job's runs on the other machine, over ssh with a command that only reads. {"state", "runs", "reason"?}; the state is a word, never an error."""
    run = run or run_ssh
    if not host:
        return {"state": "off", "runs": [], "reason": "no other machine is set (SALA_JOBS_PEER)"}
    if not HOST_RE.match(host) or not NAME_RE.match(name):
        return {"state": "unreadable", "runs": [], "reason": "the host or the job name is not valid"}
    rc, out = run(["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT_TIMEOUT}", "-o", "StrictHostKeyChecking=accept-new",
                   host, f"{remote_cmd()} --runs {name}"], PEER_TIMEOUT)
    if rc == 255:
        return {"state": "unreachable", "runs": [], "reason": "ssh did not connect, or took longer than it may"}
    try:
        got = json.loads(out)
        runs = got["runs"]
        assert isinstance(runs, list) and all(isinstance(x, dict) for x in runs)
    except (ValueError, KeyError, TypeError, AssertionError):
        return {"state": "unreadable", "runs": [], "reason": f"the command there answered no run list (exit {rc})"}
    return {"state": "ok", "runs": runs}


class PeerRuns:
    """The other machine's runs of a job, kept PEER_TTL seconds a job name (at most 64 names; the table is emptied when full)."""

    def __init__(self, run: Runner | None = None, host: Callable[[], str] = peer_host, clock: Callable[[], float] = time.monotonic):
        self._run, self._host, self._clock = run, host, clock
        self._lock = threading.Lock()
        self._kept: dict[tuple[str, str], tuple[float, dict]] = {}

    def get(self, name: str, fresh: bool = False) -> dict:
        host = self._host()
        with self._lock:
            hit = self._kept.get((host, name))
            if hit and not fresh and self._clock() - hit[0] < PEER_TTL:
                return hit[1]
            answer = peer_runs(host, name, self._run)
            if len(self._kept) >= 64:
                self._kept.clear()
            self._kept[(host, name)] = (self._clock(), answer)
            return answer


def runs_answer(name: str, reading: dict, state_dir: Path) -> dict | None:
    """This machine's runs of one job, as GET /api/schedules/<job>/runs answers them; None for a name that is no job here."""
    if not JR.NAME_RE.match(name):
        return None
    row = next((t for t in reading.get("timers", []) if str(t.get("name", "")).removesuffix(".timer") == name), None)
    service = (row.get("service") if row else "") or f"{name}.service"
    file_job = service.removesuffix(".service")
    runs_dir = Path(state_dir) / "job-runs"
    if row is None and not (runs_dir / f"{file_job}.jsonl").is_file():
        return None
    out = JR.history(runs_dir, file_job, (row or {}).get("scope", "user"), service, journal=row is not None)
    out["job"] = name
    return out


def switch(sala_cmd: list[str], name: str, to: str, who: str) -> tuple[int, str]:
    """Run `sala job on|off|run NAME --by WHO` (the verb's own code); (exit status, its words)."""
    argv = [*sala_cmd, "job", to, name, "--by", who]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=SWITCH_TIMEOUT, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, type(e).__name__
    return p.returncode, (p.stdout if p.returncode == 0 else p.stderr).strip()


def peer_act(host: str, action: str, name: str, who: str, run: Runner | None = None, user: str = "") -> tuple[str, int, str]:
    """Switch or run one job on the other machine: (state, exit status, words). `state` is "ok" when that machine answered for this very action
    (the status and words are then its `sala job`'s), else "off" | "unreachable" | "older" (it answered its job list, or something else).
    `user` names a second user there: the job is that user's, reached through DOOR's socket where it is installed, else by the one sudo rule
    for DOOR, and by nothing else. The socket unit, not `user`, says who runs DOOR."""
    run = run or run_ssh
    if action not in ACTIONS or not NAME_RE.match(name) or not HOST_RE.match(host or "") or (user and (user == "root" or not USER_RE.match(user))):
        return "off", 2, ""
    who = who if WHO_RE.match(who) else "owner"
    ask = f"{action} {name} --by {shlex.quote(who)}"
    command = (f"if [ -S {JOB_DOOR.SOCKET} ]; then {DOOR_SEND} {ask}; else sudo -n -u {user} {DOOR} {ask}; fi" if user
               else f"{remote_cmd()} --act {ask}")
    rc, out = run(["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT_TIMEOUT}", "-o", "StrictHostKeyChecking=accept-new",
                   host, command], SWITCH_TIMEOUT + PEER_TIMEOUT)
    if rc == 255:
        return "unreachable", rc, ""
    try:
        got = json.loads(out)
        assert got[ACK] == [action, name] and isinstance(got["rc"], int)
    except (ValueError, KeyError, TypeError, AssertionError):
        return "older", rc, ""
    return "ok", got["rc"], str(got.get("message") or "")


def act(argv: list[str]) -> int:
    """`--act on|off|run NAME --by WHO`, the one write the other machine's page may ask of this one. Anything else is refused and runs nothing;
    `sala job` resolves the name against this machine's own list. The answer is JSON that names the action it answers."""
    if len(argv) != 4 or argv[0] not in ACTIONS or not NAME_RE.match(argv[1]) or argv[2] != "--by" or not WHO_RE.match(argv[3]):
        print("usage: python3 -m sala_web.jobs --act on|off|run NAME --by WHO", file=sys.stderr)
        return 2
    action, name, _, who = argv
    sala = os.environ.get("SALA_WEB_SALA_CMD", "").split() or [str(Path(__file__).resolve().parents[3] / "bin" / "salamander")]   # this checkout's: an ssh shell's PATH may not have `sala`
    rc, words = switch(sala, name, action, who)
    print(json.dumps({ACK: [action, name], "rc": rc, "message": words}))
    return 0


def status_doc(reading: dict, state_dir: Path, now: float) -> dict:
    """What another user of this machine leaves for the page to read: its own units and crontab (the system's are the login user's to list)."""
    timers = [t for t in reading.get("timers") or [] if t.get("scope") == "user"]
    rows = job_rows({**reading, "timers": timers}, state_dir, machine_name(), epochs=True)
    return {"format": 1, "written": int(now), "machine": machine_name(), "user": getpass.getuser(), "jobs": _starred(rows)}


def _starred(v):
    """v with the secrets starred in every string it holds (schedules.py `redact`): the file leaves its writer's account."""
    if isinstance(v, str):
        return SCH.redact(v)
    if isinstance(v, list):
        return [_starred(x) for x in v]
    if isinstance(v, dict):
        return {k: _starred(x) for k, x in v.items()}
    return v


def write_status(path: Path, doc: dict) -> None:
    """Replace `path` in one step, readable by the file's group (the folder's set-group-ID bit says which group) and by no other user."""
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f)
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def main() -> int:
    """`python3 -m sala_web.jobs`: this machine's rows as JSON on stdout, for the other machine's read. Writes nothing.
    `--status PATH` writes `status_doc` to PATH instead; `--act` is `act`. Any other arguments are refused."""
    args = sys.argv[1:]
    if args[:1] == ["--act"]:
        return act(args[1:])
    if args and not (len(args) == 2 and args[0] in ("--runs", "--status")):
        print("usage: python3 -m sala_web.jobs [--runs NAME | --status PATH | --act on|off|run NAME --by WHO]", file=sys.stderr)
        return 2
    from .config import Settings
    state_dir = Settings().sala_state_dir
    reading = SCH.collect(runs_dir=state_dir / "job-runs")
    if len(sys.argv) == 3 and sys.argv[1] == "--runs":
        answer = runs_answer(sys.argv[2], reading, state_dir)
        if answer is None:
            print(json.dumps({"error": "no such job", "runs": []}))
            return 1
        print(json.dumps(answer))
        return 0
    if len(sys.argv) == 3 and sys.argv[1] == "--status":
        write_status(Path(sys.argv[2]), status_doc(reading, state_dir, time.time()))
        return 0
    print(json.dumps(local_answer(reading, state_dir, epochs=True)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
