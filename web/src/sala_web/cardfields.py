"""THE FIXED LIST of what GET /api/cards carries from the machine that holds the fleet cards' numbers to the machine
that shows them (cardfeed.py): both ends run `clean(CARDS, ...)`, the sender before it answers and the reader on what
it got, which it does not trust.

A record holds the fields named here and no other; a value of the wrong type, too long or outside its word list is left
out, and a record that lacks a field its card cannot be drawn without (`need`) is left out whole. Numbers, times, states
from a word list and short names: never a token, key, account, session, path, command or free text (a job's summary, an
error's words, a dormant reason set by hand).
"""

from __future__ import annotations

import math
import re

from . import bedrockcard as BR
from . import jobs as JB
from . import machines as MCH
from . import spend as SPD

_DROP = object()   # "left out"

# the reasons sala writes itself (sessions.js REASON_WORDS); any other, one set by hand included, goes as ""
REASONS = ("credit used up", "usage check refused", "login no longer reports max", "monthly api usage cap", "no seat",
           "set by hand")
ERROR_KINDS = ("failed", "rate_limited", "sign_in", "refused")
RESULTS = ("ok", "failed", "skipped", "running", "stopped", "retry", "unknown")

# what no name or label here may look like: markup, a control character, an address, a path, an account number or a key
_NEVER = re.compile(r"[<>\x00-\x1f\x7f-\x9f\u2028\u2029]|\S@\S+\.\S|://|(?:^|[\s=(])(?:~|\.{0,2})/\S|\b[A-Za-z]:\\"
                    r"|\barn:|\d{12}|\bsk-|\b(?:ghp|gho|ghs|github_pat)_|\b(?:AKIA|ASIA)[A-Z0-9]{8}|\beyJ|\bxox[abp]-"
                    r"|[A-Za-z0-9+=]{24,}")


def clean(spec, value):
    """`value` cut down to `spec`; None when nothing of it may pass."""
    got = spec(value)
    return None if got is _DROP else got


def left_out(rows: list) -> int:
    """How many of these job rows the list does not take: past JOB_ROWS, or a name, machine or state it has no place
    for."""
    return len(rows) - len(clean(_JOBS, {"rows": rows})["rows"])


def _num(v):
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) < 1e15
    return v if ok else _DROP


def _flag(v):
    return v if isinstance(v, bool) else _DROP


def _maybe(spec):
    """`spec`, or null where the card reads a missing figure."""
    return lambda v: None if v is None else spec(v)


def _pick(*words):
    return lambda v: v if isinstance(v, str) and v in words else _DROP


def _like(pattern, most=64):
    rx = re.compile(pattern)
    return lambda v: v if isinstance(v, str) and len(v) <= most and rx.fullmatch(v) else _DROP


def _text(most):
    return lambda v: v if isinstance(v, str) and len(v) <= most and not _NEVER.search(v) else _DROP


def _rec(need=(), **fields):
    def check(v):
        if not isinstance(v, dict):
            return _DROP
        out = {k: got for k, spec in fields.items() if k in v and (got := spec(v[k])) is not _DROP}
        return out if all(k in out for k in need) else _DROP
    return check


def _many(spec, most):
    return lambda v: [got for x in v[:most] if (got := spec(x)) is not _DROP] if isinstance(v, list) else _DROP


def _row(*specs):
    """A list of exactly these values in this order (a health reading); anything else drops the whole row."""
    def check(v):
        ok = isinstance(v, (list, tuple)) and len(v) == len(specs)
        ok = ok and all(s(x) is not _DROP for s, x in zip(specs, v, strict=True))
        return list(v) if ok else _DROP
    return check


_WHEN = _like(r"\d{4}-\d\d(-\d\d([T ][\d:.]{4,20}(Z|[+-]\d\d:?\d\d)?)?)?")
_LANE = _like(r"[a-z0-9][a-z0-9_-]{0,31}", 32)
_DORMANT = _rec(("reason",), reason=_pick("", *REASONS), since=_WHEN)

_QUOTA_LANE = _rec(
    ("lane",), lane=_LANE, plan=_text(32), dormant=_DORMANT, fetchedAt=_maybe(_num), nextTry=_num,
    errorKind=_pick(*ERROR_KINDS), configured=_flag, stale=_flag, pending=_flag,
    limits=_many(_rec(("label",), label=_text(48), percent=_maybe(_num), severity=_like(r"[a-z_]{1,16}"),
                      resetsAt=_maybe(_WHEN)), 16))

_TOKEN = _like(r"[a-z0-9_.]{1,48}")
_CREDIT = _rec(
    today=_WHEN, month=_WHEN, todayUsd=_num, monthUsd=_num, todayEstimatedUsd=_num, monthEstimatedUsd=_num,
    todayListPriceUsd=_num, monthListPriceUsd=_num, weekUsd=_maybe(_num), lastWeekUsd=_maybe(_num),
    lastMonthUsd=_maybe(_num), weekStart=_num, weekStartKnown=_flag, estimatedFrom=_maybe(_WHEN),
    exactThrough=_maybe(_WHEN), usageThrough=_maybe(_WHEN), calibratedOn=_maybe(_WHEN),
    listPriced=_many(_rec(("type", "count", "usd"), model=_maybe(_text(80)), type=_TOKEN, count=_num, usd=_num), 64),
    unpriced=_many(_rec(("type", "count"), model=_maybe(_text(80)), type=_TOKEN, count=_num), 64),
    dormant=_DORMANT, fetchedAt=_maybe(_num), pending=_flag, configured=_flag, errorKind=_pick(*ERROR_KINDS))

_AWS_ROW = _rec(("in", "out", "cacheRead", "cacheWrite"), **{"in": _num}, out=_num, cacheRead=_num, cacheWrite=_num,
                usd=_maybe(_num), partial=_flag)
_AWS = _rec(
    ("state",), state=_pick("ok", "pending", "cant_read", "not_connected"), reason=_pick(*BR.REASONS),
    pricesAsOf=_WHEN, fetchedAt=_maybe(_num), weekStart=_num, lastWeekStart=_num, monthStart=_num,
    lastMonthStart=_num, weekStartKnown=_flag,
    models=_many(_rec(("week",), model=_text(80), name=_text(80), week=_AWS_ROW), 32),
    total=_rec(("lastWeek", "month", "lastMonth"), lastWeek=_AWS_ROW, month=_AWS_ROW, lastMonth=_AWS_ROW))

_SPEND = _rec(
    month=_WHEN, since=_WHEN, fetchedAt=_maybe(_num), pending=_flag, errorKind=_pick(*ERROR_KINDS),
    lanes=_many(_rec(
        ("lane",), lane=_pick(*SPD.LANES), configured=_maybe(_flag), monthUsd=_num, weekUsd=_maybe(_num),
        lastWeekUsd=_maybe(_num), lastMonthUsd=_maybe(_num), weekStart=_num, weekStartKnown=_flag,
        weekNote=_pick("noCount", "noReset"), calls=_num, dormant=_DORMANT,
        models=_many(_rec(("model", "usd"), model=_text(80), usd=_num), 32),
        unpriced=_many(_rec(("model", "calls"), model=_text(80), calls=_num), 32),
        api_limit=_maybe(_rec(("limit", "tier"), limit=_num, tier=_num, pausedUntil=_WHEN, emailDate=_WHEN,
                              pauseEnded=_flag, stale=_flag, staleDays=_num)),
        aws=_AWS), 4))

_JOB = _rec(
    ("name", "machine", "state"), name=_like(JB.NAME_RE.pattern.strip("^$"), 60), machine=_text(80),
    kind=_pick("timer", "cron"), state=_pick("on", "off"), held=_flag, walled=_flag, stale=_flag,
    lane=_maybe(_LANE), schedule=_text(120), next=_maybe(_num), result=_pick(*RESULTS), lastRun=_maybe(_num),
    view=_pick("mine", "server"), tab=_pick("recurring", "condition", "oneoff", "history"),
    takes=_flag)   # that machine takes a switch and run-now for this job from another one (SALA_PEER_JOBS)
JOB_ROWS = 500
_JOBS = _rec(("rows",), at=_maybe(_num), rows=_many(_JOB, JOB_ROWS), left=_num)   # left: rows this list can not hold

_PEAK = _rec(("limit", "use"), limit=_num, use=_row(_num, _num, _flag), wait=_maybe(_row(_num, _num)), overS=_num)
_HEALTH = _rec(("from", "to", "maxStep", "points", "cpu", "mem"), side=_pick("wsl", "linux"), maxStep=_num, to=_num,
               points=_many(_row(_num, _num, _maybe(_num), _num, _maybe(_num), _num), 3000), cpu=_PEAK, mem=_PEAK,
               **{"from": _num})
_VERSION = _text(40)
_MACHINE = _rec(
    ("name", "rows", "alerts", "follow"), name=_text(80), online=_maybe(_flag), alert=_flag,
    rows=_many(_rec(("package", "version", "state"), package=_text(64), version=_VERSION,
                    state=_pick(*MCH.ROW_STATES), latest=_VERSION), 64),
    alerts=_many(_rec(("kind",), kind=_pick("setup", "update"), at=_maybe(_num), step=_text(48), what=_text(64),
                      to=_VERSION, **{"from": _VERSION}), 32),
    follow=_rec(("kind",), kind=_pick("publisher", "follows", "self", "unreported", "unknown"), source=_text(80),
                at=_maybe(_num)),
    health=_maybe(_HEALTH))
_MACHINES = _rec(("cards",), at=_maybe(_num), cards=_many(_MACHINE, 64))

CARDS = _rec(quota=_rec(("lanes",), lanes=_many(_QUOTA_LANE, 8)), credit=_CREDIT, spend=_SPEND, jobs=_JOBS,
             machines=_MACHINES)
