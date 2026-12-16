"""The usage-limit card's reader: what the tail of a session's transcript says about a usage-limit stop (docs/stuck-question-recovery.md, *A usage card*).

The same records lib/watch.sh's limit watch reads (its USAGE-LIMIT WATCH comment is the description of their shapes; tests/fixtures/limit-*.jsonl are
samples): an assistant record with isApiErrorMessage true and either apiError "usage_limit_reached" or quotaLimits.status "rejected" is a usage-limit stop of a
login lane; quotaLimits.rateLimitType says which limit ("seven_day", "five_hour", "seven_day_<model>") and quotaLimits.resetsAt (or
apiErrorParams.rate_limit_info.resetsAt) is when it lifts, in epoch seconds. Not one of them: "model_requires_usage_credits" (one model only), the API lane's own
kinds (credit, workspace, monthly: no quotaLimits) and any other API error. A normal record (an assistant record that is no API error and not from the
"<synthetic>" model) after the stop is the session working again.

`card(path, now)` gives {"card": None} or {"card": {"state": "limit" | "done", ...}} and never any text of the record: the page words the card itself.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

TAIL_BYTES = 512 << 10
DONE_WINDOW = 60.0          # seconds: a session that worked again longer ago than this gets no "done" card
MAX_AGE = 7 * 86400.0       # a stop whose transcript has not been written in this long is no card


def _epoch(v: object) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        return None
    return float(v) / 1000.0 if v > 1e12 else float(v)


def _limit(d: dict) -> dict | None:
    """The stop a record is, as {"limit", "resetsAt"}, or None when it is no usage-limit stop."""
    if d.get("isApiErrorMessage") is not True or d.get("apiError") == "model_requires_usage_credits":
        return None
    q = d.get("quotaLimits") if isinstance(d.get("quotaLimits"), dict) else {}
    params = d.get("apiErrorParams") if isinstance(d.get("apiErrorParams"), dict) else {}
    info = params.get("rate_limit_info") if isinstance(params.get("rate_limit_info"), dict) else {}
    if d.get("apiError") != "usage_limit_reached" and q.get("status") != "rejected":
        return None
    kind = str(q.get("rateLimitType") or info.get("rateLimitType") or "")
    limit = "five_hour" if kind == "five_hour" else "week" if kind.startswith("seven_day") else "other"
    return {"limit": limit, "resetsAt": _epoch(q.get("resetsAt")) or _epoch(info.get("resetsAt"))}


def _normal(d: dict) -> bool:
    m = d.get("message") if isinstance(d.get("message"), dict) else {}
    return d.get("isApiErrorMessage") is not True and m.get("model") != "<synthetic>"


def _stamp(d: dict, fallback: float) -> float:
    try:
        return datetime.fromisoformat(str(d.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return fallback


def _records(path: Path) -> tuple[list[dict], float]:
    st = path.stat()
    with path.open("rb") as f:
        start = max(0, st.st_size - TAIL_BYTES)
        f.seek(start)
        raw = f.read()
    lines = raw.split(b"\n")
    if start:
        lines = lines[1:]   # the first line of the tail is cut
    out = []
    for ln in lines:
        if b'"assistant"' not in ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("type") == "assistant":
            out.append(d)
    return out, st.st_mtime


def card(path: Path | None, now: float) -> dict:
    """The card for the transcript at `path` at epoch `now`: the limit it stopped on, or done just after the session worked again, else none."""
    if path is None:
        return {"card": None}
    try:
        recs, mtime = _records(path)
    except OSError:
        return {"card": None}
    if now - mtime > MAX_AGE:
        return {"card": None}
    stop: dict | None = None
    worked: float | None = None
    for d in recs:
        lim = _limit(d)
        if lim is not None:
            stop, worked = lim, None
        elif stop is not None and _normal(d):
            worked = _stamp(d, mtime)
    if stop is None:
        return {"card": None}
    if worked is not None:
        return {"card": {"state": "done"}} if now - worked <= DONE_WINDOW else {"card": None}
    at = stop["resetsAt"]
    return {"card": {"state": "limit", "limit": stop["limit"], "resetsAt": int(at) if at else None, "passed": bool(at and at <= now)}}
