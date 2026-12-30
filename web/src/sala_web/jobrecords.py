"""The job records on the stackshot board server, for the Jobs page: each job's class, trigger and whether it is archived, which no unit file
says. `client.py get jobs --all` prints them, one tab-separated line a job a machine; the page only reads. They answer to the job commands' own
sign-in (lib/unitjob.py `job_config`), never to a session's pass. Like jobsources.py, `Records.get` answers at once from memory and reads again
behind the answer. `place` puts each row of the page's answer under a view and a tab."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import jobs as JB, schedules as SCH
from .config import _job_records_cmd

TTL = 60.0
TIMEOUT = 30.0
NONE_LINE = "no job is recorded"
FIELDS = ("machine", "account", "name", "class", "trigger", "board", "member", "runs_as", "schedule", "state", "description")


def sign_in_env() -> dict[str, str]:
    """The environment of the read: the job sign-in's config when this box has one, and no session's pass."""
    env = {k: v for k, v in os.environ.items() if k != "STACKSHOT_CLIENT_PASS"}
    config = Path.home() / ".config" / "stackshot" / "jobs" / "stackshot.toml"
    if config.is_file():
        env["STACKSHOT_CONFIG"] = str(config)
    return env


def parse(out: str) -> list[dict]:
    """The records in the client's lines ("-" is an empty field). ValueError for output that is neither records nor "none recorded"."""
    records = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == len(FIELDS):
            records.append({k: "" if v == "-" else v for k, v in zip(FIELDS, parts)})
    if not records and out.strip() not in ("", NONE_LINE):
        raise ValueError("not the job records")
    return records


def _run(argv: list[str]) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=TIMEOUT, env=sign_in_env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        return 1, ""
    return p.returncode, p.stdout


def _thread(work: Callable[[], None]) -> None:
    threading.Thread(target=work, daemon=True).start()


class Records:
    def __init__(self, run: Callable = _run, spawn: Callable = _thread, clock: Callable[[], float] = time.monotonic):
        self._run, self._spawn, self._clock = run, spawn, clock
        self._lock = threading.Lock()
        self._kept: list[dict] | None = None
        self._state, self._at, self._running = "pending", None, False

    def _read(self, argv: list[str]) -> None:
        state, records = "unreadable", None
        try:
            rc, out = self._run(argv)
            if rc == 0 and len(out) <= JB.MAX_BYTES:
                state, records = "ok", parse(out)
        except ValueError:
            pass
        finally:
            with self._lock:
                self._state, self._at, self._running = state, self._clock(), False
                if records is not None:
                    self._kept = records

    def get(self, fresh: bool = False) -> tuple[str, list[dict], bool]:
        """(state, the last records read, whether a read is under way). `state`: off (this box has no stackshot client), pending, ok,
        unreadable (the last read failed: the records are the ones before it, if any)."""
        argv = _job_records_cmd()
        if not argv:
            return "off", [], False
        with self._lock:
            due = not self._running and (fresh or self._at is None or self._clock() - self._at >= TTL)
            if due:
                self._running = True
        if due:
            self._spawn(lambda: self._read(argv))
        with self._lock:
            return self._state, self._kept or [], self._running


def tab_of(records: list[dict]) -> str:
    """The tab of a job from its records, one a machine that has it. No record: recurring."""
    if records and all(r["state"] == "archived" for r in records):
        return "history"
    triggers = {r["trigger"] for r in records}
    return "oneoff" if "one-off" in triggers else "condition" if "on-demand" in triggers else "recurring"


def view_of(records: list[dict]) -> str:
    return "server" if any(r["class"] == "server" for r in records) else "mine"


def _last_run(name: str, reading: dict, state_dir: Path) -> dict | None:
    answer = JB.runs_answer(name, reading, state_dir)
    if not answer or not answer.get("runs"):
        return None
    run = answer["runs"][0]
    return {"result": run.get("result") or "unknown", "summary": run.get("summary") or "", "when": (run.get("start") or {}).get("when")}


def _by_job(records: list[dict]) -> dict[str, list[dict]]:
    """The job records grouped by job name."""
    by: dict[str, list[dict]] = {}
    for rec in records:
        by.setdefault(rec["name"], []).append(rec)
    return by


def stand_ins(out: dict, records: list[dict]) -> dict:
    """jobs.board's answer with a view-only copy for each recurring job the records enable
    on a linked VM whose list was not read
    (`unread`,
    taken off the answer), unless another machine's list already runs it. A list that was read is the word on its machine."""
    unread = out.get("unread") or []
    out = {k: v for k, v in out.items() if k != "unread"}
    by = _by_job(records)
    running ={j["name"] for j in out["jobs"] if j["state"] == "on" and not j.get("held") and not j.get("vm")
               and not j.get("user") and j.get("kind") != "cron"}
    _, rules = SCH.job_groups()
    more = []
    for vm in unread:
        for name, theirs in by.items():
            own = next((r for r in theirs if JB.short(r["machine"]) in vm["aliases"] and r["state"] == "enabled"), None)
            if own is None or name in running or not JB.NAME_RE.match(name) or tab_of(theirs) != "recurring":
                continue
            row = {"name": name, "use": own["description"], "use_ko": SCH.ko_descriptions().get(name, ""),
                   "machine": vm["machine"], "state": "on",
                   "switchable": False, "held": False, "stale": False, "readonly": True, "noruns": True,
                       "vm": True, "aliases": vm["aliases"],
                   "lane": None, "owner": None, "group": SCH.group_of(name, rules),
                       "schedule": own["schedule"], "plain_parts": None,
                   "next": None, "last": None, "kind": "timer", "flags": [], "flow": None, "lane_note": None}
            safety = SCH.safety_of(name, SCH.job_safety())
            more.append({**row, "safety": safety} if safety else row)
    return {**out, "jobs": [*out["jobs"], *more]}


def _record_row(name: str, records: list[dict], table: dict[str, str], reading: dict, state_dir: Path) -> dict:
    """A view-only row of a job that has a record and no timer on the page: a finished job, or one a condition starts. Its runs are read
    when it ran on this machine."""
    here = JB.machine_name()
    mine = next((r for r in records if JB.short(r["machine"]) == JB.short(here)), None)
    copies = JB.holders([{"machine": here if r is mine else r["machine"],
                          "state": "on" if r["state"] == "enabled" else "off",
                          "held": False,
                          "next": None, "last": None, "stale": False, "readonly": r is not mine,
                              "switchable": False, "noruns": False,
                          "record": r} for r in records])   # the same rule as the jobs a list holds (jobs.py)
    held_here = next((c for c in copies if c["record"] is mine), None)
    rep = held_here or copies[0]
    own = rep["record"]
    last = _last_run(name, reading, state_dir) if held_here else None
    if held_here:
        held_here["last"] = last
    copies = [{k: v for k, v in c.items() if k != "record"} for c in copies]
    _, rules = SCH.job_groups()
    row = {"name": name, "use": own["description"], "use_ko": SCH.ko_descriptions().get(name, ""),
           "machine": rep["machine"],
           "state": rep["state"], "switchable": False, "held": False, "stale": False,
               "readonly": True, "lane": None, "owner": None,
           "group": SCH.group_of(name, rules), "schedule": own["schedule"], "plain_parts": None, "next": None, "last": last, "kind": "timer",
           "flags": [], "flow": None, "lane_note": None, "board": table.get(name, ""), "machines": [c["machine"] for c in copies],
           "copies": copies}
    safety = SCH.safety_of(name, SCH.job_safety())
    return {**row, "safety": safety} if safety else row


def place(out: dict, got: tuple[str, list[dict], bool], table: dict[str, str], allowed: set[str] | None, reading: dict, state_dir: Path) -> dict:
    """jobs.arrange's answer with `view` (mine | server) and `tab` (recurring | condition | oneoff | history) on every row, the view-only rows
    of finished and condition jobs no timer lists, and `records` when the records could not be read. A view-only row passes `jobs.arrange`'s
    board check: the table's board of the name, `allowed` None keeping all."""
    state, records, running = got
    by = _by_job(records)
    rows, listed = [], set()
    for row in out["jobs"]:
        theirs = [r for r in by.get(row["name"], []) if not row.get("user") or r["account"] == row["user"]]
        holding = {JB.short(m) for c in row.get("copies") or [] for m in (c["machine"], *c.get("aliases", ()))}
        theirs = [r for r in theirs if JB.short(r["machine"]) in holding] or theirs
        if theirs and row.get("kind") != "cron":
            listed.add(row["name"])
        else:
            theirs = []
        row = {k: v for k, v in row.items() if k != "aliases"}
        copies = [{k: v for k, v in c.items() if k != "aliases"} for c in row.get("copies") or []]
        rows.append({**row, **({"copies": copies} if copies else {}), "view": view_of(theirs), "tab": tab_of(theirs)})
    for name, theirs in by.items():
        if allowed is not None and table.get(name, "") not in allowed:
            continue
        if name not in listed and JB.NAME_RE.match(name) and tab_of(theirs) != "recurring":
            rows.append({**_record_row(name, theirs, table, reading, state_dir), "view": view_of(theirs), "tab": tab_of(theirs)})
    more = {"records": state} if state in ("pending", "unreadable") else {}
    return {**out, "jobs": rows, **more, **({"refreshing": True} if running else {})}
