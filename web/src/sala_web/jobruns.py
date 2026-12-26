"""A scheduled job's run history (GET /api/schedules/<job>/runs, and the "last run" of the Jobs page).

Read only. Two sources, the first wins:

  record   the job's own file, <sala state folder>/job-runs/<job>.jsonl, one JSON line a run, written by lib/jobrun.py (the wrapper `sala job add` puts in front of every
           new job's ExecStart=; docs/units.md, "The run record"): {"v":1,"job","start","end","result" (ok | failed | skipped),"exit","summary","reason"}. The last
           lib/jobrun.py RUN_KEEP runs are kept there; this file reads them all and answers the newest MAX_RUNS.
  logs     for a job with no record yet (no wrapper, or it has not run since): its journal, `journalctl [--user] -u <service>`, one run per systemd invocation:
           when the run began and ended, `ok` or `failed` from systemd's own lines about it, the summary from the job's own output (the last
           `sala-run-summary:` line, else its last line), the reason from the line before a failure. Nothing is written; these rows say `source: "logs"` and the
           page marks them "from logs". A run whose end the journal does not show is `unknown`.

Nothing here starts a job, writes a file or calls out; the journal is read with `journalctl -n LOG_LINES` and a timeout.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import Callable

from . import schedules as SCH

MAX_RUNS = 100          # runs in an answer
RUNS_JUDGED = 500       # records read to judge whether a failure is a single one (all lib/jobrun.py keeps)
LOG_LINES = 1500        # journal lines read for a job with no record
LOG_RUNS = 30           # runs made of them
TEXT_MAX = 300
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_.@\\-]{0,200}$")   # a unit name: also the file's name, so no slash and no leading dot
SUMMARY_PREFIX = "sala-run-summary:"
SKIPPED_PREFIX = "sala-run-skipped:"
RESULTS = ("ok", "failed", "skipped")
FIELDS = "MESSAGE,SYSLOG_IDENTIFIER,_SYSTEMD_INVOCATION_ID,INVOCATION_ID,USER_INVOCATION_ID,PRIORITY"
FAILED_LINE = re.compile(r"Failed with result|Main process exited, code=\w+, status=(?!0/)|Failed to start|Failed to run|Failed at step|Start request repeated too quickly", re.I)
OK_LINE = re.compile(r"Deactivated successfully|^Finished |^Succeeded\.?$", re.I)


def clip(text, n: int = TEXT_MAX) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


ITEM_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}/[0-9]{1,9}$")   # lib/jobrun.py ITEM_RE


def item_of(rec: dict) -> str:
    """The board item a record names ("" for an old record or one whose value is not a board reference)."""
    item = rec.get("item")
    return item if isinstance(item, str) and ITEM_RE.match(item) else ""


def run_row(rec: dict, now: float | None = None) -> dict:
    """One record as the API gives it: times as zone_time, text redacted (a job's line may carry a token)."""
    end = rec.get("end")
    return {"start": SCH.zone_time(rec["start"], now), "end": SCH.zone_time(end, now) if isinstance(end, (int, float)) else None,
            "seconds": round(end - rec["start"], 1) if isinstance(end, (int, float)) and end >= rec["start"] else None,
            "result": rec["result"], "exit": rec.get("exit") if isinstance(rec.get("exit"), int) else None,
            "summary": SCH.redact(clip(rec.get("summary"))), "reason": SCH.redact(clip(rec.get("reason"))), "item": item_of(rec), "source": "record"}


def read_records(runs_dir: Path, job: str, limit: int = MAX_RUNS) -> list[dict]:
    """The job's recorded runs, newest first, at most `limit` (the order the file keeps is the order they ended; a line that does not parse is skipped)."""
    if not NAME_RE.match(job):
        return []
    try:
        lines = (Path(runs_dir) / f"{job}.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for raw in reversed(lines):
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("result") in RESULTS and isinstance(rec.get("start"), (int, float)) and not isinstance(rec.get("start"), bool):
            out.append(rec)
            if len(out) >= limit:
                break
    return out


def last_record(runs_dir: Path | None, job: str) -> dict | None:
    """The newest record, shaped for a row of /api/schedules: {"result", "summary", "reason", "start"} and "item" when the record names one, or None (no wrapper yet, or no run since)."""
    if runs_dir is None:
        return None
    got = read_records(runs_dir, job, 1)
    if not got:
        return None
    r = run_row(got[0])
    out = {"result": r["result"], "summary": r["summary"], "reason": r["reason"], "start": r["start"]}
    if r["item"]:
        out["item"] = r["item"]
    return out


def _jobrun_lib():
    """lib/jobrun.py of the sala checkout this app runs from: the one rule for "failed once" and "fails often" is there. None when it is not there."""
    path = Path(__file__).resolve().parents[3] / "lib" / "jobrun.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("sala_lib_jobrun", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def failed_once(runs_dir: Path | None, job: str, now: float | None = None) -> bool:
    """The job's newest record is a failure between good runs, of a job that does not fail often."""
    lib = _jobrun_lib()
    return bool(lib and runs_dir is not None and lib.failed_once(read_records(runs_dir, job, RUNS_JUDGED), now))


def previous_run(scope: str, service: str, current: str, run: Callable[[list[str]], tuple[int, str]], now: float | None = None) -> dict | None:
    """The newest run before the one under way (`current`: its invocation id), as the journal shows it: {"result", "summary", "start"}.
    None when the journal holds no earlier run or not its end: an older run never stands for it."""
    if not current:
        return None
    rows = logs_rows(scope, service, run, now, skip=current)
    return {k: rows[0][k] for k in ("result", "summary", "start")} if rows and rows[0]["result"] in RESULTS else None


def logs_rows(scope: str, service: str, run: Callable[[list[str]], tuple[int, str]], now: float | None = None, skip: str = "") -> list[dict]:
    """The runs the journal shows for a service, newest first, without the invocation `skip`; [] when there is no journal, or nothing in it."""
    if not service or not NAME_RE.match(service):
        return []
    rc, out = run(["journalctl", *(["--user"] if scope == "user" else []), "-u", service, "-n", str(LOG_LINES), "-o", "json",
                   f"--output-fields={FIELDS}", "--no-pager", "-q"])
    if rc != 0:
        return []
    runs: dict[str, dict] = {}
    order: list[str] = []
    for raw in out.splitlines():
        try:
            e = json.loads(raw)
            usec = float(e.get("__REALTIME_TIMESTAMP", 0))
        except (ValueError, AttributeError, TypeError):
            continue
        key = e.get("_SYSTEMD_INVOCATION_ID") or e.get("INVOCATION_ID") or e.get("USER_INVOCATION_ID")
        msg = e.get("MESSAGE")
        if not key or not isinstance(key, str) or key == skip or not isinstance(msg, str):
            continue
        r = runs.get(key)
        if r is None:
            r = runs[key] = {"start": usec / 1e6, "end": usec / 1e6, "result": None, "lines": [], "why": ""}
            order.append(key)
        r["start"], r["end"] = min(r["start"], usec / 1e6), max(r["end"], usec / 1e6)
        if e.get("SYSLOG_IDENTIFIER") == "systemd":
            if FAILED_LINE.search(msg):
                r["result"], r["why"] = "failed", r["why"] or msg
            elif OK_LINE.search(msg) and r["result"] is None:
                r["result"] = "ok"
        elif msg.strip():
            r["lines"].append(msg.strip())
    rows = []
    for key in sorted(order, key=lambda k: runs[k]["start"], reverse=True)[:LOG_RUNS]:
        r = runs[key]
        said = [l for l in r["lines"] if l.startswith(SUMMARY_PREFIX)]
        skipped = [l for l in r["lines"] if l.startswith(SKIPPED_PREFIX)]
        result = r["result"] or "unknown"
        if result == "ok" and skipped:
            result = "skipped"
        last = r["lines"][-1] if r["lines"] else ""
        summary = said[-1][len(SUMMARY_PREFIX):] if said else skipped[-1][len(SKIPPED_PREFIX):] if skipped and result == "skipped" else last
        reason = ""
        if result == "failed":
            plain = [l for l in r["lines"] if not l.startswith(SUMMARY_PREFIX)]
            reason = plain[-1] if plain else r["why"]
        rows.append({"start": SCH.zone_time(r["start"], now), "end": SCH.zone_time(r["end"], now), "seconds": round(r["end"] - r["start"], 1),
                     "result": result, "exit": None, "summary": SCH.redact(clip(summary)) or (clip(r["why"]) if result == "failed" else ""),
                     "reason": SCH.redact(clip(reason)), "source": "logs"})
    return rows


def history(runs_dir: Path, job: str, scope: str, service: str, run: Callable[[list[str]], tuple[int, str]] = SCH.run_cmd, now: float | None = None, journal: bool = True) -> dict:
    """{"job", "source": record | logs | none, "runs": [...]}: the record when the job has one, else what the journal shows (never, with journal=False)."""
    recs = read_records(runs_dir, job)
    if recs:
        return {"job": job, "source": "record", "runs": [run_row(r, now) for r in recs]}
    rows = logs_rows(scope, service, run, now) if journal else []
    return {"job": job, "source": "logs" if rows else "none", "runs": rows}
