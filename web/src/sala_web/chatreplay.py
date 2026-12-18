"""Replay a day of the chat record against the request ledger (chatledger.py) and list where they disagree.

    uv run --no-project python web/tools/ledger_replay.py [--state-dir DIR] [--day YYYY-MM-DD] [--zone Asia/Seoul] [--limit 40]

`expected` rebuilds, from first-hand records alone (the chat record's prompts and deliveries, and the delivered log of what the page drew), which requests
the person has had a reply to: a request is answered when a reply addressed to the person (a delivery whose `to` is not "peer") after it was drawn, where "after
it" means the first such reply and every later one up to the next prompt that follows a reply (one turn may write its reply twice, and the page draws either).
It is written on its own, with no call into the ledger's `windows`, so a fault of the ledger's rule shows as a disagreement and is not copied into the answer.
The ledger side is `chatledger.fold` of the day's ledger file (and the days before it, since a row outlives its day).

Disagreements, each a count and the row ids (the first 10 characters, `p:` or `o:` and the start of the uuid):
  open_but_answered      the ledger holds the row open, a reply addressed to the person was drawn after it            (a defect of the ledger or its feed)
  closed_but_unanswered  the ledger closed the row as `rendered`, no such reply was drawn after it                    (a defect of the ledger or its feed)
  answered_but_open is the same set as open_but_answered; it is printed once, under that name.
Also, for information (not disagreements): `open_unanswered_with_unrecorded_draw`, an open, unanswered row after which the page drew an assistant line that is no
delivery in the record (a text the session wrote in the middle of a turn): the person saw words but the record holds no reply to count.
Rows closed by a click or by the linked item finishing are neither (they close without a reply), and a row that is only an `o:` id has no record line to compare.
Reads only; prints no message text.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from . import chatledger as LG
from . import chatrecord as RC
from . import chatrendered as CR
from . import tz as TZ

BACK_DAYS = 3


def drawn_ids(root: Path) -> dict[str, float]:
    """{message uuid: epoch seconds it was drawn} for every assistant or user line of the delivered log (the first draw of an id)."""
    out: dict[str, float] = {}
    for d in CR.drawn_lines([root / (CR.LOG_NAME + ".1"), root / CR.LOG_NAME]):
        out.setdefault(d["uuid"], d["ts"])
    return out


def answered(rec: list[dict], drawn: dict[str, float]) -> dict[str, str]:
    """{prompt id: the delivery id whose drawing answered it} over record events `rec`. Prompts with no drawn reply are absent."""
    evs = sorted(rec, key=lambda e: (e["ts"], e["kind"] != "prompt"))
    out: dict[str, str] = {}
    for i, e in enumerate(evs):
        if e["kind"] != "prompt":
            continue
        first = next((j for j in range(i + 1, len(evs)) if evs[j]["kind"] == "delivery" and evs[j].get("to") != "peer"), None)
        if first is None:
            continue
        for x in evs[first:]:
            if x["kind"] == "prompt" and x["ts"] > evs[first]["ts"]:
                break                       # a prompt typed after a reply starts the next turn
            if x["kind"] == "delivery" and x.get("to") != "peer" and RC.uuid_of(x["id"]) in drawn:
                out[e["id"]] = x["id"]
                break
    return out


def compare(rec: list[dict], ledger_events: list[dict], drawn: dict[str, float]) -> dict:
    """The replay of `rec` (record events) and `drawn` (see drawn_ids) against `ledger_events`: {"rows", "open", "open_but_answered": [ids], "closed_but_unanswered":
    [ids], "open_unanswered_with_unrecorded_draw": [ids], "unjoined": n}."""
    rows = LG.fold(ledger_events)
    prompts = {e["id"]: e for e in rec if e["kind"] == "prompt"}
    got = answered(rec, drawn)
    known = {RC.uuid_of(e["id"]) for e in rec}      # every line the record holds: prompts, inbox items, deliveries
    ordered = sorted(prompts.values(), key=lambda e: e["ts"])
    out: dict = {"rows": len(rows), "open": sum(1 for r in rows if r["state"] == "open"), "open_but_answered": [], "closed_but_unanswered": [],
                 "open_unanswered_with_unrecorded_draw": [], "unjoined": 0}
    for r in rows:
        pid = next((i for i in (r["id"], *r["aliases"]) if i in prompts), None)
        if pid is None:
            out["unjoined"] += 1
            continue
        if r["state"] == "open" and pid in got and got[pid] != r.get("reopened_by"):      # the reply that closed a row before its late link is no answer to the reopened row
            out["open_but_answered"].append(r["id"])
        elif r["state"] == "closed" and r["why"] == "rendered" and pid not in got:
            out["closed_but_unanswered"].append(r["id"])
        elif r["state"] == "open":
            nxt = next((e["ts"] for e in ordered if e["ts"] > prompts[pid]["ts"]), None)
            lo = prompts[pid]["ts"] / 1000
            hi = float("inf") if nxt is None else nxt / 1000
            if any( lo <= t <= hi for u, t in drawn.items() if u not in known):
                out["open_unanswered_with_unrecorded_draw"].append(r["id"])
    return out


def replay(root: Path, day: str, zone=None, back: int = BACK_DAYS) -> dict:
    """compare() over the record of `day` and the `back` days before it, the ledger files of the same days, and the delivered log under `root`."""
    first = RC.day_of(_day_ms(day, zone) - back * RC.DAY_MS, zone)
    rec = RC.events_between(root, first, day)
    led: list[dict] = []
    d = LG._dir(root)
    for p in sorted(d.glob("*.jsonl")):
        if first <= p.stem <= day:
            led.extend(LG._read(p))
    got = compare(rec, led, drawn_ids(root))
    got["day"] = day
    return got


def _day_ms(day: str, zone) -> int:
    import datetime
    t = datetime.datetime.strptime(day, "%Y-%m-%d")
    t = t.replace(tzinfo=zone) if zone else t.astimezone()
    return int(t.timestamp() * 1000) + 12 * 3_600_000      # noon of the day: a day's start and its end are never mistaken for a neighbour


def render(res: dict, limit: int = 40) -> str:
    def ids(k: str) -> str:
        v = res[k]
        return ", ".join(i[:10] for i in v[:limit]) + (f" (+{len(v) - limit})" if len(v) > limit else "")
    lines = [f"day {res['day']}: rows {res['rows']}, open {res['open']}, unjoined (no record line) {res['unjoined']}"]
    for k in ("open_but_answered", "closed_but_unanswered", "open_unanswered_with_unrecorded_draw"):
        lines.append(f"{k}: {len(res[k])}" + (f"  [{ids(k)}]" if res[k] else ""))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--state-dir", type=Path, default=Path(os.environ.get("SALA_WEB_SALA_STATE") or Path.home() / ".local" / "state" / "salamander"))
    ap.add_argument("--day", help="YYYY-MM-DD in the owner's zone (default: the newest record file)")
    ap.add_argument("--zone", help="IANA zone name (default: SALA_TZ, else this machine's own)")
    ap.add_argument("--limit", type=int, default=40)
    a = ap.parse_args(argv)
    root = a.state_dir      # sala's state directory, the `root` of the record and ledger functions
    zone = ZoneInfo(a.zone) if a.zone else TZ.zone()
    day = a.day or (RC.days(root) or [""])[-1]
    if not day:
        print("no chat record under", root, file=sys.stderr)
        return 2
    res = replay(root, day, zone)
    print(render(res, a.limit))
    return 1 if (res["open_but_answered"] or res["closed_but_unanswered"]) else 0
