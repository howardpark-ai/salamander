"""What the aws-platform and bedrock lanes cost in time slices: the record behind the lane cards' "This week", "Last week" and "Last month".

spend.py counts the KST month and keeps no times (its cache holds totals per transcript, lane and model), so it cannot give a week or a
past month. This module keeps one small record for those: `lane-hours.json` in the state dir, written by the daily job (usage_job.py) after
its count, read by the app at each /api/spend ask (a stat when nothing changed; no transcript is opened and nothing is asked of anyone).

THE RECORD. `{"v": 1, "generated": epoch s, "from": epoch s, "hours": {"2026-11-26T05": {"bedrock": 1.23, "aws-platform": 4.56}}}`: dollars at
LIST PRICES (spend.PRICES, the one table; a model with no price counts $0, as in the Usage tab) per UTC hour and lane, for every reply of the
window (the whole previous KST month and this one) on one of spend.LANES. The same reading as the Usage tab's count: a reply once (the first file
by path keeps it, the largest of each count), the lane at the reply's time (spend.Facts), only this machine's default transcripts folder (spend.py's
reach), only sessions that are or were on an AWS lane. Hours with no spend are absent. `from` says how far back the transcripts on disk are
known to reach: the start of the window, or when the oldest transcript on this machine is younger than that (Claude Code deletes old ones), the hour
after its time. A period that begins before `from` was not measured and has no figure (None; the card shows a dash), never $0.

THE PERIODS. Month: the KST calendar month, as spend.py's. Week: from the subscription lane's weekly reset (the week the ultra card and the Usage tab
use, `usage.week_bounds`); with no reset known, from Monday 00:00 in KST. An hour is the unit, so a week edge that is not on the hour is moved to the
nearest hour.

THE LAG. The record is as old as the daily job. `card_periods` adds to the week what the live month figure (spend.py) holds beyond the record's own
month sum (`since_the_count`), so a lane that began spending after the job is not $0.00 for a week whose month already has dollars. When the
Usage tab's count is newer than the record (a Reload), the count already holds that spend and nothing is added.
"""

from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import spend as SPD
from . import swr as SWR
from . import usage as USG

HOURS_FILE = "lane-hours.json"
SCAN_FILE = "lane-hours-scan.json"   # the reply cache of this count (usage.ScanCache), only for the sessions of the AWS lanes
VERSION = 1
HOUR = 3600
KST = SPD.KST


def hour_key(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H")


def snap(t: float) -> int:
    """A time moved to the nearest whole hour (epoch s)."""
    return int(math.floor(t / HOUR + 0.5)) * HOUR


month_start = SPD.month_start   # the first instant of the KST month `back` months before the one `now` is in


def week_edges(reset: float | None, now: float) -> tuple[float, float, bool]:
    """(start of this week, start of the one before, whether a reset gave it) as epoch s. The weekly reset rolled to the week now runs in
    (usage.week_bounds); with none, the latest Monday 00:00 KST."""
    if reset is not None:
        bounds, _ = USG.week_bounds(reset, now)
        return bounds[0][0], bounds[1][0], True
    d = datetime.fromtimestamp(now, KST)
    mon = (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return mon.timestamp(), (mon - timedelta(days=7)).timestamp(), False


def span_usd(hours: dict, lane: str, a: float, b: float | None) -> float:
    """Dollars of a lane for the hours from a (snapped) up to b (snapped; None: no end)."""
    ka, kb = hour_key(snap(a)), hour_key(snap(b)) if b is not None else None
    return sum(v.get(lane, 0.0) for k, v in hours.items() if k >= ka and (kb is None or k < kb))


def periods(doc: dict | None, lane: str, now: float, reset: float | None) -> dict:
    """The lane cards' period figures for one lane, whatever the record holds: weekUsd, lastWeekUsd, lastMonthUsd (dollars, or None when the
    record does not reach back to the start of that period, or has not yet reached its end, or there is no record: a period the record has not
    reached is a dash, never $0.00; a running week the record covers in part shows its lagging figure) and weekStart (epoch s of the week's first instant,
    weekStartKnown: whether a reset gave it)."""
    w0, w1, known = week_edges(reset, now)
    out = {"weekUsd": None, "lastWeekUsd": None, "lastMonthUsd": None, "weekStart": int(w0), "weekStartKnown": known}
    hours = (doc or {}).get("hours")
    cover = (doc or {}).get("from")
    gen = (doc or {}).get("generated")
    if not isinstance(hours, dict) or not isinstance(cover, (int, float)) or isinstance(gen, bool) or not isinstance(gen, (int, float)):
        return out
    reached = snap(gen)   # the record holds the hours before this one
    dt = datetime.fromtimestamp(now, timezone.utc)
    m0, m1 = month_start(dt).timestamp(), month_start(dt, 1).timestamp()
    for name, a, b in (("weekUsd", w0, None), ("lastWeekUsd", w1, w0), ("lastMonthUsd", m1, m0)):
        if snap(a) >= cover and (reached > snap(a) if b is None else reached >= snap(b)):
            out[name] = round(span_usd(hours, lane, a, b), 2)
    return out


def usage_weeks(answers: list, lane: str) -> dict:
    """The lane's this-week and last-week dollars from the Usage tab's saved answers (answers[0] and answers[1], as usage.get gives them): the same
    count and the same week windows the tab shows, so the card and the tab agree. weekUsd and lastWeekUsd are None where an answer is missing, still
    to be counted or empty of weeks; weekStart and weekStartKnown are the current week's, when its answer has them."""
    out: dict = {"weekUsd": None, "lastWeekUsd": None}
    for name, a in zip(("weekUsd", "lastWeekUsd"), answers):
        if not isinstance(a, dict) or a.get("noCount") or a.get("pending") or not a.get("weeks") or not isinstance(a.get("rows"), list):
            continue
        out[name] = round(sum(r[6] for r in a["rows"] if len(r) > 6 and r[1] == lane), 2)
    cur = answers[0] if answers and isinstance(answers[0], dict) else {}
    weeks = cur.get("weeks")
    if out["weekUsd"] is not None and isinstance(weeks, list) and weeks and isinstance(weeks[0].get("start"), (int, float)):
        out["weekStart"], out["weekStartKnown"] = int(weeks[0]["start"]), bool(cur.get("resetKnown"))
    return out


def since_the_count(doc: dict | None, lane: str, now: float, month_usd: float | None, month: str | None = None) -> float:
    """Dollars the lane spent since the record's hours end: the live month figure (spend.py, a few minutes old) less the record's own sum for the
    KST month so far. Both are counted at list prices from the same replies, so the difference is what the daily job has not seen yet. 0 when
    either side is unknown, when the figure is for another month than the one `now` is in (`month`, "YYYY-MM": the cached answer still holds
    last month right after a rollover or a restart), when the record does not reach back to the month's start, or when the record is ahead of the live figure."""
    hours, cover = (doc or {}).get("hours"), (doc or {}).get("from")
    if month != month_start(datetime.fromtimestamp(now, timezone.utc)).strftime("%Y-%m") or not isinstance(month_usd, (int, float)) or isinstance(month_usd, bool) or not isinstance(hours, dict) or not isinstance(cover, (int, float)):
        return 0.0
    m0 = month_start(datetime.fromtimestamp(now, timezone.utc)).timestamp()
    if snap(m0) < cover:
        return 0.0
    return max(0.0, month_usd - span_usd(hours, lane, m0, None))


def card_periods(doc: dict | None, lane: str, now: float, reset: float | None, answers: list, month_usd: float | None = None, month: str | None = None) -> dict:
    """`periods`, with the two week figures taken from the Usage tab's count where it has them (the daily lane-hours record can be missing or a day
    old). A week that neither knows is None with weekNote saying why: "noReset" (no weekly reset time to cut the week by) or "noCount" (not counted yet).
    The count and the record are as old as the daily job, so a lane that spent since then (a session moved onto it after 05:00 KST) would show
    $0.00 for a week its live month figure (`month_usd`) already has dollars in: this week adds what the month holds beyond the record's own month."""
    out = periods(doc, lane, now, reset)
    counted = usage_weeks(answers, lane)
    out.update({k: v for k, v in counted.items() if v is not None})
    # A Reload's count is newer than the record, so it already holds the spend since the record ended: adding the gap again would count it twice.
    cur, rec_at = answers[0] if answers and isinstance(answers[0], dict) else {}, (doc or {}).get("generated")
    newer = counted["weekUsd"] is not None and isinstance(cur.get("generated"), (int, float)) and isinstance(rec_at, (int, float)) and cur["generated"] > rec_at
    if out["weekUsd"] is not None and not newer:
        out["weekUsd"] = round(out["weekUsd"] + since_the_count(doc, lane, now, month_usd, month), 2)
    if out["weekUsd"] is None or out["lastWeekUsd"] is None:
        out["weekNote"] = "noCount" if out["weekStartKnown"] else "noReset"
    return out


def read(path: Path) -> dict | None:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if isinstance(doc, dict) and doc.get("v") == VERSION and isinstance(doc.get("hours"), dict) and isinstance(doc.get("from"), (int, float)):
        return doc
    return None


class Record:
    """The record file, read again only when it changed (the daily job wrote it)."""

    def __init__(self, path: Path):
        self.path = path
        self._stamp: int | None = None
        self._doc: dict | None = None

    def get(self) -> dict | None:
        stamp = USG.file_stamp(self.path)
        if stamp != self._stamp:
            self._doc, self._stamp = (read(self.path) if stamp is not None else None), stamp
        return self._doc


# ── the count (the daily job's) ───────────────────────────────────────────────
def count(settings, live: list, now: float, holder: dict) -> dict:
    """The record for the window ending now (blocking; `holder` keeps the reply cache between counts). Raises SpendError."""
    t = datetime.fromtimestamp(now, timezone.utc)
    since = month_start(t, 1).timestamp()
    cache = holder.get("scan")
    if cache is None:
        cache = holder["scan"] = USG.ScanCache(holder.get("path"), (since - USG.READ_MARGIN) * 1000)
    cache.widen_to((since - USG.READ_MARGIN) * 1000)
    facts = SPD.Facts(settings.sala_state_dir, live, SPD.load_observed(settings.state_dir / "spend-lanes.json"))
    root = settings.projects_dir
    wanted: dict[str, tuple[str, str]] = {}   # path -> (session id, folder name)
    oldest = None
    if root.is_dir():
        for p, folder, sid in USG.transcript_files(root, 0):
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            oldest = mtime if oldest is None else min(oldest, mtime)
            if mtime >= since and facts.aws_lanes_of(sid):
                try:
                    cache.scan(p)
                except OSError:
                    continue
                wanted[str(p)] = (sid, folder)
    for k in [k for k in cache.files if k not in wanted]:
        del cache.files[k]
        cache.dirty = True
    cache.save(force=True)

    merged: dict[str, list] = {}   # a reply once: the first file by path keeps it, the largest of each count
    for path in sorted(wanted):
        e = cache.files.get(path)
        if e is None:
            continue
        for mid, r in e["recs"].items():
            old = merged.get(mid)
            if old is None:
                merged[mid] = [wanted[path][0], r[0], r[1], list(r[2:])]
            elif r[2:] != old[3]:
                old[3] = [max(a, b) for a, b in zip(old[3], r[2:])]
    timelines: dict[str, object] = {}
    hours: dict[str, dict[str, float]] = {}
    for sid, ms, model, tok in merged.values():
        ts = ms / 1000.0
        if ts < since or ts >= now:
            continue
        tl = timelines.get(sid)
        if tl is None:
            tl = timelines[sid] = facts.timeline(sid)
        lane = tl.lane_at(ts)
        rate = SPD.PRICES.get(model)
        if lane not in SPD.LANES or rate is None:
            continue
        usd = sum(a * b for a, b in zip(tok, rate)) / 1e6
        row = hours.setdefault(hour_key(ts), {})
        row[lane] = row.get(lane, 0.0) + usd
    covered = since if oldest is not None and oldest <= since else (oldest if oldest is not None else now)
    return {"v": VERSION, "generated": int(now), "from": int(math.ceil(covered / HOUR)) * HOUR,
            "hours": {k: {lane: round(v, 6) for lane, v in row.items()} for k, row in sorted(hours.items())}}


def job(settings, live: list | None = None, now: float | None = None) -> str | None:
    """The daily job's step: make the record and write it (atomically). None when it did, else the failure in plain words (never an exception's text);
    the last record stays as it was."""
    from . import sessions as S
    try:
        holder = {"path": settings.state_dir / SCAN_FILE}
        doc = count(settings, S.read_live_sessions(settings) if live is None else live, datetime.now(timezone.utc).timestamp() if now is None else now, holder)
        SWR.write_atomic(settings.state_dir / HOURS_FILE, doc)
    except SPD.SpendError as e:
        return str(e)
    except Exception as e:
        return f"the lane hours could not be counted ({type(e).__name__})"
    return None


if __name__ == "__main__":
    from .config import Settings
    err = job(Settings())
    if err:
        print(f"sala-web lane hours failed: {err}", file=sys.stderr)
    sys.exit(1 if err else 0)
