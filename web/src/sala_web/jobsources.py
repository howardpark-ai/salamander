"""Jobs the Jobs page lists that neither machine's own reading holds: Windows scheduled tasks and the jobs of a second user.

Both are off unless set (the way SALA_JOBS_PEER is), both are read only, and nothing is stored: the last good answer lives in memory.

  SALA_JOBS_WINDOWS_HOSTS   ssh aliases of Windows machines, space separated. Each is asked for its scheduled tasks (outside \\Microsoft\\)
                            with a PowerShell command that only reads; only the tasks job-boards.tsv names are shown.
  SALA_JOBS_STATUS_FILE     an absolute path on the peer machine (SALA_JOBS_PEER) of a file another user there writes with
                            `python3 -m sala_web.jobs --status PATH`. It is read with `cat` over the peer's ssh.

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
from .config import sala_setting

TTL = 60.0              # seconds an answer is served before it is read again
TIMEOUT = 30.0          # seconds for one machine's whole ssh call
STATUS_MAX_AGE = 900.0  # seconds: a status file written longer ago than this is not the state now
CLOCK_SKEW = 300.0      # how far in the future `written` may be
MAX_BYTES = 4_000_000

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
_NOT_RUN, _RUNNING = 267011, 267009
_NO_RESULT = {267008, 267010, 267012, 267013, 267045, _RUNNING, _NOT_RUN}   # ready, disabled, no more runs, not scheduled, queued...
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
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _task_last(t: dict, now: float) -> dict | None:
    code, ran = _number(t.get("result")), _number(t.get("last"))
    # a running task's code is the running one, or the refusal of a second start: neither is how a run ended
    if t["state"] == "Running" or code is None or int(code) in _NO_RESULT or not ran or ran < _NEVER_BEFORE:
        return None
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

def parse_status(text: str) -> dict:
    """The file `jobs --status` writes; ValueError for anything else."""
    doc = json.loads(text)
    if not (isinstance(doc, dict) and doc.get("format") == 1 and _number(doc.get("written")) is not None
            and all(isinstance(doc.get(k), str) and doc[k] for k in ("machine", "user")) and isinstance(doc.get("jobs"), list)
            and all(isinstance(j, dict) and isinstance(j.get("name"), str) and j["name"] and j.get("state") in ("on", "off") for j in doc["jobs"])):
        raise ValueError("no status file")
    return doc


def status_label(doc: dict) -> str:
    return f"{doc['machine']} ({doc['user']})"


def is_old(doc: dict, now: float) -> bool:
    return not -CLOCK_SKEW <= now - doc["written"] <= STATUS_MAX_AGE


def status_rows(doc: dict, now: float, stale: bool = False) -> list[dict]:
    """The file's rows, read only, under the writer's machine and user, their times worded at `now`."""
    stale = stale or is_old(doc, now)
    keep = _row().keys()
    rows = []
    for j in doc["jobs"]:
        row = _row(**{k: v for k, v in j.items() if k in keep})
        row.update(machine=status_label(doc), user=doc["user"], switchable=False, readonly=True, stale=stale, group=None)
        for k in ("next", "last"):
            if not isinstance(row[k], dict):
                row[k] = None
        rows.append(JB.reword(row, now))
    return rows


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

    def _ask(self, argv: list[str], parse: Callable[[str], object]) -> tuple[str, object]:
        rc, out = (self._run or JB.run_ssh)(argv, TIMEOUT)
        if rc == 255:
            return "unreachable", None
        if rc != 0 or len(out) > MAX_BYTES:
            return "unreadable", None
        try:
            return "ok", parse(out)
        except (ValueError, RecursionError):
            return "unreadable", None

    def _configured(self) -> list[tuple[tuple, Callable[[], tuple[str, object]]]]:
        got = [(("windows", h), lambda h=h: self._ask(windows_argv(h), parse_windows))
               for h in sala_setting("SALA_JOBS_WINDOWS_HOSTS").split() if JB.HOST_RE.match(h)]
        path, peer = sala_setting("SALA_JOBS_STATUS_FILE").strip(), JB.peer_host()
        if path.startswith("/") and JB.HOST_RE.match(peer):
            got.append((("status", peer, path), lambda: self._ask(_ssh(peer, f"cat -- {shlex.quote(path)}"), parse_status)))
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
                    rows += status_rows(data, now, stale=lost)
                    if state == "ok" and is_old(data, now):
                        state = "stale"
                machines.append({"machine": name, "state": state, **({"kept": True} if lost and data is not None else {})})
        return machines, rows, running
