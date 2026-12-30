"""Jobs the Jobs page lists that neither machine's own reading holds:
Windows scheduled tasks and the jobs of a second user. Also what is
taken of a linked VM's job list (`vm_listing`; peers.py reads it).

Both are off unless set (the way SALA_JOBS_PEER is), both are read here, and nothing is stored: the last good answer lives in memory.

  SALA_JOBS_WINDOWS_HOSTS   ssh aliases of Windows machines, space separated. Each is asked for its scheduled tasks (outside \\Microsoft\\)
                            with a PowerShell command that only reads; only the tasks job-boards.tsv names are shown.
  SALA_JOBS_STATUS_FILE     an absolute path on the peer machine (SALA_JOBS_PEER) of a file another user there writes with
                            `python3 -m sala_web.jobs --status PATH`. It is read over the peer's ssh (`read_command`).
  SALA_JOBS_STATUS_USER     that user's name. Set, the timers in the file have a switch and run-now, through job_door.py and nothing else.

The file is another user's, so nothing in it is taken as it stands: every row is built from fields whose type and size were checked, and a
value that fails is dropped.

A request never waits: `Sources.get` answers from memory and starts a read in a thread once the answer is TTL old. A machine that does not
answer keeps its last rows, each marked `stale` (the page says "not reached"), and so does a status file older than STATUS_MAX_AGE.
"""

from __future__ import annotations

import base64
import json
import re
import shlex
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from . import jobs as JB
from . import schedules as SCH
from . import tz as TZ
from . import vmhosts as VM
from .config import sala_setting

TTL = 60.0              # seconds an answer is served before it is read again
TIMEOUT = 30.0          # seconds for one machine's whole ssh call
STATUS_MAX_AGE = 900.0  # seconds: a status file written longer ago than this is not the state now
CLOCK_SKEW = 300.0      # how far in the future `written` may be
READ_TIMEOUT = 20       # seconds the peer itself gives the read, so a stuck one ends there
_LIMIT = 1e11           # a number past this is no time, span or exit code (as an epoch: the year 5138)
VM_ROW_MAX = 8000       # characters of one job of a VM's list, as JSON
_VM_FIELDS = ("name", "state", "held", "use", "use_ko", "lane", "owner", "schedule", "plain_parts", "next", "last")
_RESULTS = ("ok", "failed", "skipped", "unknown", "running", "stopped", "retry")   # the results the page has words for

# ---- Windows scheduled tasks ------------------------------------------------------------------------------------------

_PS = r"""
$ProgressPreference='SilentlyContinue'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$tasks=Get-ScheduledTask -ErrorAction Stop | Where-Object { $_.TaskPath -notlike '\Microsoft\*' }
$offset=[int][TimeZoneInfo]::Local.GetUtcOffset((Get-Date)).TotalMinutes
$rows=@(foreach($t in $tasks){
  $i=$t | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue
  $next=$null; if($i.NextRunTime){$next=([DateTimeOffset]$i.NextRunTime).ToUnixTimeSeconds()}
  $last=$null; if($i.LastRunTime){$last=([DateTimeOffset]$i.LastRunTime).ToUnixTimeSeconds()}
  @{name=$t.TaskName; path=$t.TaskPath; state=[string]$t.State; next=$next; last=$last; result=$i.LastTaskResult; offset=$offset
    xml=[string](Export-ScheduledTask -TaskName $t.TaskName -TaskPath $t.TaskPath -ErrorAction SilentlyContinue)}
})
ConvertTo-Json -InputObject $rows -Compress -Depth 3
"""

_NEVER_BEFORE = 946684800          # 2000-01-01: Windows writes a date before this for "never ran"
_NOT_RUN, _RUNNING, _STOPPED = 267011, 267009, 267014   # _STOPPED: the last run was ended from outside, which is no failure
# Task Scheduler's other SCHED_S_ codes speak of the task, not of how a run ended: ready, disabled, no more runs, not scheduled, no valid
# triggers, event triggers only, some triggers failed, batch logon problem, queued
_NO_RESULT = {267008, 267010, 267012, 267013, 267015, 267016, 267035, 267036, 267045, _RUNNING, _NOT_RUN}
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _ssh(host: str, command: str) -> list[str]:
    return ["ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={JB.CONNECT_TIMEOUT}", "-o", "StrictHostKeyChecking=accept-new", host, command]


def windows_argv(host: str) -> list[str]:
    encoded = base64.b64encode(_PS.encode("utf-16-le")).decode("ascii")
    return _ssh(host, f"powershell -NoProfile -NonInteractive -EncodedCommand {encoded}")


def parse_windows(text: str) -> list[dict]:
    """The command's JSON as a list of tasks; ValueError for anything else."""
    got = json.loads(text.lstrip(chr(0xFEFF)))
    if not isinstance(got, list) or not all(isinstance(t, dict) and isinstance(t.get("name"), str) and isinstance(t.get("state"), str) for t in got):
        raise ValueError("no task list")
    return got


def _tag(e: ET.Element) -> str:
    return e.tag.rsplit("}", 1)[-1]


def _child(e: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in e if _tag(c) == name), None)


def _text(e: ET.Element | None, *path: str) -> str:
    for name in path:
        e = None if e is None else _child(e, name)
    return (e.text or "").strip() if e is not None else ""


def _duration(text: str) -> float:
    """An ISO 8601 duration ("PT5M", "P1D") in seconds; 0 for none."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", text)
    return sum(int(v or 0) * s for v, s in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0


def _clock(boundary: str, offset_min: int) -> tuple[str, int, date] | None:
    """A StartBoundary as (clock time in the page's zone, days it moves the date by, its date there); a boundary with no offset is in the task machine's own."""
    try:
        d = datetime.fromisoformat(boundary)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(timedelta(minutes=offset_min)))
    here = d.astimezone(TZ.zone())
    return here.strftime("%H:%M"), (here.date() - d.date()).days, here.date()


def _trigger(t: ET.Element, offset_min: int) -> tuple[str, dict | None]:
    """(plain words, the same as data for the page's Korean or None) for one trigger."""
    kind = _tag(t)
    if kind == "LogonTrigger":
        return "at sign-in", {"kind": "logon"}
    if kind == "BootTrigger":
        return "at startup", {"kind": "boot"}
    if kind not in ("CalendarTrigger", "TimeTrigger"):
        return "on an event", {"kind": "event"}
    every = _duration(_text(t, "Repetition", "Interval"))
    at = _clock(_text(t, "StartBoundary"), offset_min)
    if at is None:
        return "custom schedule", None
    hm, shift, day = at
    words, part = "custom schedule", None
    if kind == "TimeTrigger":
        if every:
            return SCH._span_words(every, True), {"kind": "every", **SCH._span(every)}
        return f"once on {day.strftime('%b')} {SCH.ordinal(day.day)} at {hm}", None
    by_day, by_week, by_month = (_child(t, n) for n in ("ScheduleByDay", "ScheduleByWeek", "ScheduleByMonth"))
    if by_day is not None:
        n = int(_text(by_day, "DaysInterval") or 1)
        if n == 1:
            if every:
                return SCH._span_words(every, True), {"kind": "every", **SCH._span(every)}
            words, part = f"every day at {hm}", {"kind": "days", "days": list(range(7)), "times": [hm]}
        else:
            words, part = f"every {n} days at {hm}", {"kind": "every", "n": n, "unit": "day", "at": [hm]}
    elif by_week is not None:
        days_of = _child(by_week, "DaysOfWeek")
        days = sorted((_WEEKDAYS.index(_tag(d)) + shift) % 7 for d in (days_of if days_of is not None else []) if _tag(d) in _WEEKDAYS)
        weeks = int(_text(by_week, "WeeksInterval") or 1)
        if days:
            words = f"{SCH._days_words(days)} at {hm}"
            if weeks > 1:
                words = f"{words}, one week in {weeks}"
            else:
                part = {"kind": "days", "days": days, "times": [hm]}
    elif by_month is not None:
        listed = _child(by_month, "DaysOfMonth")
        nums = [int(d.text) for d in (listed if listed is not None else []) if (d.text or "").isdigit()]
        months = _child(by_month, "Months")
        if len(nums) == 1 and 1 <= nums[0] + shift <= 28:
            some = months is not None and len(months) < 12
            words = f"on the {SCH.ordinal(nums[0] + shift)} of {'some months' if some else 'every month'} at {hm}"
            part = None if some else {"kind": "month", "day": nums[0] + shift, "times": [hm]}
        else:
            words = f"monthly at {hm}"
    else:
        words = f"monthly on chosen weekdays at {hm}"
    if every:
        return f"{words}, then {SCH._span_words(every, True)}", None
    return words, part


def task_schedule(xml: str, offset_min: int) -> tuple[str, list[dict] | None, str]:
    """(schedule in plain words, the same as data or None, the task's description) from its exported XML."""
    try:
        root = ET.fromstring(xml)
    except (ET.ParseError, ValueError):
        return "", None, ""
    triggers = _child(root, "Triggers")
    got = []
    for t in triggers if triggers is not None else []:
        if _text(t, "Enabled").lower() == "false":
            continue
        try:
            got.append(_trigger(t, offset_min))
        except (ValueError, OverflowError):
            got.append(("custom schedule", None))
    got = got or [("on demand", {"kind": "demand"})]
    words, parts = [w for w, _ in got], [p for _, p in got]
    description = _text(root, "RegistrationInfo", "Description")
    return "; ".join(words), parts if all(parts) else None, description.splitlines()[0] if description else ""


def _number(v) -> float | None:
    """v when it is a number a clock can hold: an int or a float within _LIMIT, so no NaN, no infinity and no huge integer."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and -_LIMIT <= v <= _LIMIT else None


def _task_last(t: dict, now: float) -> dict | None:
    code, ran = _number(t.get("result")), _number(t.get("last"))
    # a running task's code is the running one, or the refusal of a second start, and its record keeps nothing of the run before
    if t["state"] == "Running":
        return {"result": "running", "summary": "", "when": SCH.when_text(ran, now) if ran and ran >= _NEVER_BEFORE else None}
    if code is None or int(code) in _NO_RESULT or not ran or ran < _NEVER_BEFORE:
        return None
    if int(code) == _STOPPED:
        return {"result": "stopped", "summary": "", "when": SCH.when_text(ran, now)}
    failed = int(code) != 0
    return {"result": "failed" if failed else "ok", "summary": f"exit status 0x{int(code) & 0xFFFFFFFF:08X}" if failed else "", "when": SCH.when_text(ran, now)}


def _row(**kw) -> dict:
    """A row as jobs.job_rows makes one, for a job this page can only read."""
    row = {"name": "", "use": "", "use_ko": "", "machine": "", "state": "on", "switchable": False, "held": False, "lane": None, "owner": None,
           "group": None, "schedule": "", "plain_parts": None, "next": None, "last": None, "kind": "timer", "flags": [], "flow": None,
           "lane_note": None, "readonly": True, "stale": False, "user": ""}
    row.update(kw)
    return row


def windows_rows(tasks: list[dict], host: str, table: dict[str, str], now: float, stale: bool = False) -> list[dict]:
    """One row a task the board table names; two folders of a machine holding one name are two copies, each named by its folder."""
    machine = host.rsplit("@", 1)[-1]
    named = [t for t in tasks if t["name"] in table]
    twice = {t["name"] for t in named if sum(u["name"] == t["name"] for u in named) > 1}
    rows = []
    for t in named:
        offset = int(_number(t.get("offset")) or 0)
        words, parts, description = task_schedule(str(t.get("xml") or ""), offset)
        off = t["state"] == "Disabled"
        nxt = _number(t.get("next"))
        rows.append(_row(name=t["name"], use=description, machine=f"{machine} ({t.get('path')})" if t["name"] in twice else machine,
                         state="off" if off else "on", schedule=words, plain_parts=parts, stale=stale,
                         next=None if off else SCH.zone_time(nxt, now), last=_task_last(t, now)))
    return rows


# ---- the second user's status file ------------------------------------------------------------------------------------

_SPANS = ("sec", "min", "hour", "day")
_CAUSES = ("system", "type", "table", "watch")


def _str(v) -> str | None:
    """v when it is a string the page's answer can carry: it encodes as UTF-8 (no half of a surrogate pair)."""
    if not isinstance(v, str):
        return None
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return v


def _whole(v) -> bool:
    return isinstance(v, int) and _number(v) is not None and v >= 0


def _epoch(v) -> float | None:
    n = _number(v)
    return n if n is not None and n >= 0 else None


def _times(v) -> list[str] | None:
    return v if isinstance(v, list) and all(_str(x) is not None for x in v) else None


def _span(v) -> dict | None:
    return {"n": v["n"], "unit": v["unit"]} if isinstance(v, dict) and _whole(v.get("n")) and v.get("unit") in _SPANS else None


def _date(v) -> str | None:
    if not (isinstance(v, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v)):
        return None
    try:
        date.fromisoformat(v)
    except ValueError:
        return None
    return v


def _part(p) -> dict | None:
    """One `plain_parts` entry the page can word (schedules.py `read_schedule` and the Windows trigger kinds), rebuilt from checked fields."""
    if not isinstance(p, dict):
        return None
    kind = p.get("kind")
    if kind in ("days", "month", "monthstep"):
        got = {"times": _times(p.get("times"))}
        if kind == "days":
            days = p.get("days")
            got["days"] = days if isinstance(days, list) and days and all(_whole(d) and d <= 6 for d in days) else None
        else:
            got.update({k: p[k] if _whole(p.get(k)) else None for k in (("day",) if kind == "month" else ("day", "n"))})
    elif kind == "date":
        got = {"date": _date(p.get("date")), "time": _str(p.get("time"))}
    elif kind in ("once", "afterRun"):
        got = {"span": _span(p.get("span"))}
    elif kind == "every":
        got = _span(p) or {"n": None}
        if "at" in p:
            got["at"] = _times(p["at"])
    elif kind in ("boot", "logon", "event", "demand"):
        got = {}
    else:
        return None
    if "first" in p:
        got["first"] = _span(p["first"])
    if p.get("from") == "start":
        got["from"] = "start"
    return None if any(v is None for v in got.values()) else {"kind": kind, **got}


def _parts(v) -> list[dict] | None:
    """All the parts or none: with one missing, the page's words would say less than the schedule does."""
    got = [_part(p) for p in v] if isinstance(v, list) else []
    return got if got and all(got) else None


def _flags(v) -> list[dict]:
    return [{"code": f["code"], "text": f["text"]} for f in (v if isinstance(v, list) else [])
            if isinstance(f, dict) and _str(f.get("code")) is not None and _str(f.get("text")) is not None]


def _flow(v) -> dict | None:
    if not (isinstance(v, dict) and isinstance(v.get("alert"), bool) and isinstance(v.get("retry"), bool)):
        return None
    cause = {"cause": v["cause"]} if v.get("cause") in _CAUSES else {}
    return {"alert": v["alert"], "retry": v["retry"], "why": _str(v.get("why")), "why_ko": _str(v.get("why_ko")), **cause}


def _last(v) -> dict | None:
    if not isinstance(v, dict) or _str(v.get("result")) is None:
        return None
    ran = _epoch(v.get("epoch"))
    return {"result": v["result"], "summary": _str(v.get("summary")) or "", "when": _str(v.get("when")), **({} if ran is None else {"epoch": ran})}


def _status_row(j: dict) -> dict | None:
    """A file's job as a row, field by field; None when its name cannot be shown. `next` keeps its number only: `reword` words it."""
    if _str(j["name"]) is None:
        return None
    nxt = _epoch(j["next"].get("epoch")) if isinstance(j.get("next"), dict) else None
    return _row(name=j["name"], state=j["state"], use=_str(j.get("use")) or "", use_ko=_str(j.get("use_ko")) or "", held=j.get("held") is True,
                lane=_str(j.get("lane")), owner=_str(j.get("owner")), schedule=_str(j.get("schedule")) or "", plain_parts=_parts(j.get("plain_parts")),
                next=None if nxt is None else {"epoch": nxt}, last=_last(j.get("last")), kind="cron" if j.get("kind") == "cron" else "timer",
                flags=_flags(j.get("flags")), flow=_flow(j.get("flow")), lane_note=_str(j.get("lane_note")))


def parse_status(text: str) -> dict:
    """The file `jobs --status` writes; ValueError for anything else. Its rows are still unchecked: `status_rows` builds them."""
    doc = json.loads(text)
    if not (isinstance(doc, dict) and doc.get("format") == 1 and _number(doc.get("written")) is not None
            and all(_str(doc.get(k)) for k in ("machine", "user")) and isinstance(doc.get("jobs"), list)
            and all(isinstance(j, dict) and isinstance(j.get("name"), str) and j["name"] and j.get("state") in ("on", "off") for j in doc["jobs"])):
        raise ValueError("no status file")
    return doc


def status_label(doc: dict) -> str:
    return f"{doc['machine']} ({doc['user']})"


def is_old(doc: dict, now: float) -> bool:
    return not -CLOCK_SKEW <= now - doc["written"] <= STATUS_MAX_AGE


def door_user() -> str:
    """The second user whose jobs may be switched ('' = nobody). From this machine's setting only: the file's own `user` is its writer's word."""
    user = sala_setting("SALA_JOBS_STATUS_USER").strip()
    return user if JB.USER_RE.match(user) and user != "root" else ""


def status_rows(doc: dict, now: float, stale: bool = False, door: str = "") -> list[dict]:
    """The file's rows (read only unless `door` is the writer's name and the writer says the job has a switch), under the writer's machine and user, their times worded at `now`."""
    stale = stale or is_old(doc, now)
    rows = []
    for j in doc["jobs"]:
        row = _status_row(j)
        if row is None:
            continue
        row.update(machine=status_label(doc), user=doc["user"], stale=stale)
        if door and doc["user"] == door and j.get("switchable") is True and row["kind"] == "timer" and JB.NAME_RE.match(row["name"]):
            row.update(switchable=True, readonly=False, noruns=True)   # its run records are that user's own: none are read
        rows.append(JB.reword(row, now))
    return rows


def read_command(path: str) -> str:
    """What runs on the peer: a plain file only (a pipe or a device would never end), no more than one byte past the limit, under a time limit."""
    q = shlex.quote(path)
    return f"timeout {READ_TIMEOUT} sh -c {shlex.quote(f'test -f {q} && head -c {JB.MAX_BYTES + 1} -- {q}')}"


# ---- a linked VM's job list -------------------------------------------------------------------------------------------

def _vm_row(j: object, machine: str, aliases: list[str], stale: bool, now: float) -> dict | None:
    """One job of a VM's list as a row under `machine`, the name this side has for that VM:
    nothing it says about which machine, a switch or
    a second user is taken. None for what is no job."""
    if not (isinstance(j, dict) and isinstance(j.get("name"), str) and JB.NAME_RE.fullmatch(j["name"])
            and j.get("state") in ("on", "off")):
        return None
    try:
        if len(json.dumps(j, ensure_ascii=False)) > VM_ROW_MAX:   # characters, not escapes: capped Korean text fits
            return None
        row = _status_row({k: j[k] for k in _VM_FIELDS if k in j})
    except (ValueError, TypeError, RecursionError):
        return None
    if row is None:
        return None
    if row["last"] and row["last"]["result"] not in _RESULTS:
        row["last"] = None
    row.update(machine=machine, aliases=aliases, vm=True, noruns=True, stale=stale)
    return JB.reword(row, now)


def vm_listing(lists: list[tuple[VM.Peer, str, list | None]], taken: set[str],
               now: float | None = None) -> tuple[list[dict], list[dict], list[dict], bool]:
    """(a machine entry a VM, their rows, the VMs with no list, whether one is still awaited)
    from peers.Collector.job_lists.
    `taken`: the
    short names of the machines read another way (this one, the ssh peer); a VM of such a name is not read twice.
    A VM is named by the
    peers file, by its label when no other machine or VM has it."""
    now = time.time() if now is None else now
    words = [w.lower() for peer, _state, _jobs in lists for w in {peer.label, peer.tag} if w]
    machines, rows, unread, awaited = [], [], [], False
    for peer, state, jobs in lists:
        aliases = sorted({w.lower() for w in (peer.label, peer.tag) if w})
        if taken & set(aliases):
            continue
        tag = peer.tag.lower()
        name = peer.tag if tag and tag not in taken and (tag == peer.label or words.count(tag) == 1) else peer.label
        stale = state in ("unreachable", "unreadable")
        got = [r for j in (jobs or [])[:JB.LIST_MAX] if (r := _vm_row(j, name, aliases, stale, now))]
        rows += got
        awaited = awaited or state == "pending"
        if jobs is None:
            unread.append({"machine": name, "aliases": aliases})
        machines.append({"machine": name, "state": state, **({"kept": True} if stale and jobs is not None else {})})
    return machines, rows, unread, awaited


# ---- reading behind the page ------------------------------------------------------------------------------------------

def _thread(f: Callable[[], None]) -> None:
    threading.Thread(target=f, daemon=True).start()


class _Source:
    """One machine's last answer: `state` (pending | ok | unreachable | unreadable) and `data`, the last good one."""

    def __init__(self, fetch: Callable[[], tuple[str, object]]):
        self.fetch = fetch
        self.state, self.data, self.at, self.running = "pending", None, None, False


class Sources:
    def __init__(self, run: JB.Runner | None = None, spawn: Callable = _thread, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], float] = time.time):
        self._run, self._spawn, self._clock, self._now = run, spawn, clock, now
        self._lock = threading.Lock()
        self._kept: dict[tuple, _Source] = {}
        self._done: dict[tuple[str, str], tuple[str, float]] = {}   # (machine label, job) -> (state asked for, when): newer than the file

    def acted(self, machine: str, name: str, state: str) -> None:
        """A switch the second user's command confirmed: shown until the file, written every few minutes, is newer."""
        with self._lock:
            self._done[(machine, name)] = (state, self._now())

    def door(self, machine: str, name: str) -> tuple[str, str] | None:
        """(ssh host, user) when `name` on the row label `machine` is a job of the second user that has a switch, else None."""
        user, peer = door_user(), JB.peer_host()
        path = sala_setting("SALA_JOBS_STATUS_FILE").strip()
        with self._lock:
            source = self._kept.get(("status", peer, path))
            data = source.data if source else None
        if not user or data is None or status_label(data) != machine:
            return None
        rows = status_rows(data, self._now(), door=user)
        return (peer, user) if any(job["name"] == name and job["switchable"] for job in rows) else None

    def _ask(self, argv: list[str], parse: Callable[[str], object]) -> tuple[str, object]:
        rc, out = (self._run or JB.run_ssh)(argv, TIMEOUT)
        if rc == 255:
            return "unreachable", None
        if rc != 0 or len(out) > JB.MAX_BYTES:
            return "unreadable", None
        try:
            return "ok", parse(out)
        except (ValueError, RecursionError):
            return "unreadable", None

    def _configured(self) -> list[tuple[tuple, Callable[[], tuple[str, object]]]]:
        # the other machine and the linked VMs run sala and are read their own way:
        # never asked as Windows, though the setting names them
        ours = {w.rsplit("@", 1)[-1].lower() for w in (JB.peer_host(), *(n
            for p in VM.hosts() for n in (p.label, p.tag))) if w}
        got = [(("windows", h), lambda h=h: self._ask(windows_argv(h), parse_windows))
               for h in sala_setting("SALA_JOBS_WINDOWS_HOSTS").split()
                   if JB.HOST_RE.match(h) and h.rsplit("@", 1)[-1].lower() not in ours]
        path, peer = sala_setting("SALA_JOBS_STATUS_FILE").strip(), JB.peer_host()
        if path.startswith("/") and JB.HOST_RE.match(peer):
            got.append((("status", peer, path), lambda: self._ask(_ssh(peer, read_command(path)), parse_status)))
        return got

    def _read(self, source: _Source) -> None:
        state, data = "unreadable", None
        try:
            state, data = source.fetch()
        finally:
            with self._lock:
                source.state, source.at, source.running = state, self._clock(), False
                if state == "ok":
                    source.data = data

    def get(self, fresh: bool = False) -> tuple[list[dict], list[dict], bool]:
        """(a machine entry per source, their rows, whether a read is under way). Never waits for a machine."""
        configured = self._configured()
        due = []
        with self._lock:
            for key, fetch in configured:
                source = self._kept.setdefault(key, _Source(fetch))
                if not source.running and (fresh or source.at is None or self._clock() - source.at >= TTL):
                    source.running = True
                    due.append(source)
        for source in due:
            self._spawn(lambda s=source: self._read(s))
        now, table = self._now(), SCH.job_boards()
        machines, rows, running = [], [], False
        with self._lock:
            for key, _fetch in configured:
                source = self._kept[key]
                running = running or source.running
                state, data, kind = source.state, source.data, key[0]
                name = key[1].rsplit("@", 1)[-1]
                lost = state in ("unreachable", "unreadable")
                if data is not None and kind == "windows":
                    rows += windows_rows(data, key[1], table, now, stale=lost)
                elif data is not None:
                    name = status_label(data)
                    got = status_rows(data, now, stale=lost, door=door_user())
                    for row in got:
                        state_asked, at = self._done.get((row["machine"], row["name"]), ("", 0.0))
                        if data["written"] < at:
                            row.update(state=state_asked, **({"next": None} if state_asked == "off" else {}))
                    rows += got
                    if state == "ok" and is_old(data, now):
                        state = "stale"
                machines.append({"machine": name, "state": state, **({"kept": True} if lost and data is not None else {})})
        return machines, rows, running
