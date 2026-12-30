"""<sala state>/undelivered-alarms.json: the alarms that did not arrive, for a watcher to read.
Its shape is what that reader expects:

    {"schema": 1, "alarms": {"<id>": {"kind": "promise"|"job", "since": <epoch s>, "last_try": <epoch s>,
                                     "tries": <n>}}}

An entry is made when a send fails (`since` is the first failure and is kept), and removed when the alarm is delivered
or is over (its promise settled, its job's run good again). A promise's one given up stays: nobody got it. The id is a
hash of the record or the unit, so the file holds no session name and no words. Written whole under a lock; a write that
fails is logged and stops nothing.

lib/jobalert.py loads this file by its path for the jobs' alarms, so its top imports the standard library only."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path

log = logging.getLogger("sala_web")

FILE = "undelivered-alarms.json"
PROMISE = "promise"
JOB = "job"


def _hashed(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def alarm_id(record: dict) -> str:
    return _hashed(f"{record.get('sid')}/{record['id']}")


def job_id(unit: str) -> str:
    return _hashed(f"job/{unit}")


@contextlib.contextmanager
def _locked(root: Path):
    fd = os.open(Path(root) / (FILE + ".lock"), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _read(path: Path) -> dict:
    try:
        alarms = json.loads(path.read_text(encoding="utf-8"))["alarms"]
        if isinstance(alarms, dict):
            return alarms
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError):
        pass
    log.error("alarms: %s is not in its shape, started afresh", FILE)
    return {}


def _change(root: Path, edit) -> None:
    path = Path(root) / FILE
    tmp = path.with_name(FILE + ".tmp")
    try:
        with _locked(root):
            old = _read(path)
            alarms = dict(old)
            edit(alarms)
            if alarms != old:
                text = json.dumps({"schema": 1, "alarms": alarms}, separators=(",", ":")) + "\n"
                tmp.write_text(text, encoding="utf-8")
                os.replace(tmp, path)
    except OSError as e:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        log.error("alarms: %s NOT written, an undelivered alarm may not show: %s", FILE, e.strerror or type(e).__name__)


def put(root: Path, ids: list[str], kind: str, now: int) -> None:
    """One more try of each of these alarms did not arrive."""

    def edit(alarms):
        for i in ids:
            had = alarms.get(i) or {}
            tries = had.get("tries", 0) + 1
            alarms[i] = {"kind": kind, "since": had.get("since", now), "last_try": now, "tries": tries}
    _change(root, edit)


def drop(root: Path, ids: list[str]) -> None:
    """These alarms arrived, or are over."""
    if not (Path(root) / FILE).exists():
        return

    def edit(alarms):
        for i in ids:
            alarms.pop(i, None)
    _change(root, edit)


def failed(root: Path, records: list[dict], now_ms: int) -> None:
    """One more try of each record's alarm did not arrive."""
    put(root, [alarm_id(r) for r in records], PROMISE, int(now_ms // 1000))


def given_up(root: Path, record: dict, now_ms: int) -> None:
    """No more tries: the entry stays, and is made from the record's alert when a failed write or a stop left none."""
    alert = record.get("alert") or {}
    since = int(alert.get("since", now_ms) // 1000)
    entry = {"kind": PROMISE, "since": since, "last_try": since, "tries": alert.get("tries", 0)}
    _change(root, lambda alarms: alarms.setdefault(alarm_id(record), entry))


def clear(root: Path, records: list[dict]) -> None:
    """These records' alarms arrived, or are over."""
    drop(root, [alarm_id(r) for r in records])


def sync(root: Path) -> None:
    """Drop the entries of records that are no longer open (settled by any road, `sala chat settle` included) or whose
    alarm was sent."""
    from . import promises as PM

    if (Path(root) / FILE).exists():
        clear(root, [r for _, r in PM.entries(root)
                     if r.get("state") != PM.OPEN or (r.get("alert") or {}).get("state") == "sent"])
