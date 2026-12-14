"""The chat record: sala's own account of the chat, an append-only list of events, one file for each day (<sala state>/chat-record/YYYY-MM-DD.jsonl).

The record is the single source of truth. What is still owed to the person (a prompt with no answer yet, received information nobody has answered)
is computed from the events by `unfulfilled_prompts` and `unaddressed_inbox` and never kept as a second copy. Four kinds of event:

  prompt    the person's own prompt. id `p:<transcript uuid>`.
  inbox_in  information that reached the session for them (a peer message, a task notice, a board message), with the time it was received.
            id `i:<transcript uuid>`. What waits for the person's next prompt is this, never a pre-written answer.
  delivery  an answer or message taken from the queue and written to the transcript. id `d:<transcript uuid of the reply>`. `addresses` lists the
            inbox ids the delivery answered (from the reply's addressed marker; may be empty), `to` whom the reply answers: "human" when
            it follows a turn the person started (it answers their prompts since the previous reply), "peer" when it follows only delivered
            turns. A delivery with no `to` (an earlier writer) or any other `to` counts as the person's.
  seen      the browser drew a prompt or a delivery. id `s:<id of what was drawn>`. `ref` names it. "Drawn" never means "delivered".

An event is one JSON object a line: {id, kind, ts, text, ...}. `ts` is epoch milliseconds, and the day file is the day of `ts` in the owner's
zone (None: this machine's own). Appending an event whose id the day's file already holds writes nothing, so a rerun of a backfill is safe.
All writers take one exclusive lock (chat-record/.lock), so two writers never lose or double a line. Files are never capped and never rotated:
a day is one file for good. Only chatcapture.py writes to it (the `prompt` and `inbox_in` events, as they arrive); `pending` and the command read it.
"""

from __future__ import annotations

import datetime
import fcntl
import json
import os
import re
import sys
from pathlib import Path

from . import chatrendered as CR
from . import chatturns as CT
from . import transcript as TR

DIR_NAME = "chat-record"
KINDS = ("prompt", "inbox_in", "delivery", "seen")
DAY_MS = 86_400_000
TEXT_MAX = 20_000                     # characters of a text one event keeps (transcript.py's own turn text cap is the same)
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}")
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def event(kind: str, ident: str, ts: int, text: str = "", **extra) -> dict:
    """One event as a dict. `ts` is epoch milliseconds. Raises ValueError for an unknown kind, an id of the wrong shape or a ts that is no integer."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    if not isinstance(ident, str) or ID_RE.fullmatch(ident) is None:
        raise ValueError(f"bad id {ident!r}")
    if isinstance(ts, bool) or not isinstance(ts, int) or ts <= 0:
        raise ValueError("ts is epoch milliseconds")
    return {"id": ident, "kind": kind, "ts": ts, "text": str(text)[:TEXT_MAX], **extra}


def uuid_of(ident: str) -> str:
    """The transcript uuid in an event id (`p:<uuid>`, `i:<uuid>`, `d:<uuid>`); an id with no prefix is the uuid itself."""
    return ident.split(":", 1)[1] if ":" in ident else ident


def day_of(ts_ms: int, zone=None) -> str:
    """The day (YYYY-MM-DD) of `ts_ms` in `zone`."""
    t = datetime.datetime.fromtimestamp(ts_ms / 1000, zone) if zone else datetime.datetime.fromtimestamp(ts_ms / 1000)
    return t.strftime("%Y-%m-%d")


def _dir(root: Path) -> Path:
    return Path(root) / DIR_NAME


def _read(path: Path) -> list[dict]:
    """The events of one day file in file order. A missing file is no events; a line that does not parse (a write cut short) is skipped."""
    out: list[dict] = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("kind") in KINDS and isinstance(e.get("id"), str) and isinstance(e.get("ts"), int):
                    out.append(e)
    except OSError:
        pass
    return out


def append(root: Path, events: list[dict], zone=None) -> int:
    """Append each event whose id its day's file does not hold yet; returns how many were written. `root` is sala's state directory. Under one
    exclusive lock. Raises OSError when a file cannot be written, and ValueError (before anything is written) for an event `event()` would refuse."""
    clean = [event(e["kind"], e["id"], e["ts"], e.get("text", ""), **{k: v for k, v in e.items() if k not in ("kind", "id", "ts", "text")})
             for e in events]
    if not clean:
        return 0
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    lock = os.open(d / ".lock", os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        held: dict[str, set[str]] = {}
        lines: dict[str, list[str]] = {}
        for e in clean:
            day = day_of(e["ts"], zone)
            if day not in held:
                held[day] = {x["id"] for x in _read(d / f"{day}.jsonl")}
            if e["id"] in held[day]:
                continue
            held[day].add(e["id"])
            lines.setdefault(day, []).append(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n")
        written = 0
        for day, rows in lines.items():
            fd = os.open(d / f"{day}.jsonl", os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a+", encoding="utf-8") as f:
                size = os.fstat(fd).st_size
                glue = "\n" if size and os.pread(fd, 1, size - 1) != b"\n" else ""    # a write cut short left no newline: end that line first, so this one is not glued onto it
                f.write(glue + "".join(rows))
            written += len(rows)
        return written
    finally:
        os.close(lock)


def events(root: Path, day: str) -> list[dict]:
    """The events of one day (YYYY-MM-DD), in the order they were appended."""
    if DAY_RE.fullmatch(day) is None:
        raise ValueError(f"bad day {day!r}")
    return _read(_dir(root) / f"{day}.jsonl")


def days(root: Path) -> list[str]:
    """The days that have a file, oldest first."""
    try:
        return sorted(p.name[:-6] for p in _dir(root).iterdir() if p.name.endswith(".jsonl") and DAY_RE.fullmatch(p.name[:-6]))
    except OSError:
        return []


def events_between(root: Path, first: str, last: str) -> list[dict]:
    """The events of the days `first` to `last`, both included, oldest day first."""
    out: list[dict] = []
    for day in days(root):
        if first <= day <= last:
            out.extend(_read(_dir(root) / f"{day}.jsonl"))
    return out


def unfulfilled_prompts(evs: list[dict]) -> list[dict]:
    """The prompts with no later answer, oldest first. A delivery answers every prompt before it (by `ts`; at the same `ts` the prompt comes
    first), unless its `to` is "peer": a reply to a peer message answers no prompt. A function of `evs` alone."""
    open_: list[dict] = []
    for e in sorted(evs, key=lambda e: (e["ts"], e["kind"] != "prompt")):
        if e["kind"] == "prompt":
            open_.append(e)
        elif e["kind"] == "delivery" and e.get("to") != "peer":
            open_ = []
    return open_


def unaddressed_inbox(evs: list[dict]) -> list[dict]:
    """The inbox items no delivery lists in its `addresses`, oldest first. A function of `evs` alone."""
    done = {a for e in evs if e["kind"] == "delivery" for a in e.get("addresses") or ()}
    return sorted((e for e in evs if e["kind"] == "inbox_in" and e["id"] not in done), key=lambda e: e["ts"])


def parse_addressed(text: str) -> list[str]:
    """The inbox ids of a reply's trailing `<!-- addressed: i:<id>,i:<id> -->` marker, in order, each once. Only a marker at the very end of `text` counts
    (trailing whitespace allowed); a marker anywhere else, or a malformed one, gives no ids."""
    m = CT.addressed_tail(text or "")
    return list(dict.fromkeys(x.strip() for x in m.group(1).split(","))) if m else []


def delivery_event(d: dict, to: str, known: "set[str] | frozenset[str] | None" = None) -> dict | None:
    """The `delivery` event of an assistant transcript line `d` that is a final reply (chatturns.reply_of, strict), or None. `to` is "human" or "peer"
    (see the module text). `addresses` is the ids of the reply's trailing marker, cut to `known` when that is given. Live capture and `backfill`
    both build every delivery here, so whichever writes first writes the event the other would have written (the id keeps the second one out)."""
    r = CT.reply_of(d, True)
    if r is None or not r["ts"] or not r["uuid"]:
        return None
    text = CT._texts(d["message"].get("content"))[0].strip()     # the whole reply: reply_of cuts a long one, and the marker is at its end
    ids = parse_addressed(text)
    if known is not None:
        ids = [i for i in ids if i in known]
    if to == "peer" and not ids and CT.is_empty_body(CT.strip_addressed(text)):
        return None      # nothing to read (only the label and the footer notes) in a turn the person did not start: the chat draws none, so no row (a reply that answers an inbox item keeps its row)
    try:
        return event("delivery", "d:" + r["uuid"], r["ts"], CT.strip_addressed(text), to=to, addresses=ids)
    except ValueError:
        return None


PENDING_DAYS = 7
PENDING_DAYS_MAX = 3650
PENDING_TEXT_MAX = 800     # characters of an item's text `pending` gives (the event keeps up to TEXT_MAX)


def pending(root: Path, now_ms: int, days: int = PENDING_DAYS, zone=None) -> list[dict]:
    """The inbox items received in the last `days` days that no delivery addresses, oldest first, as {id, ts, age_s, src, frm, text, truncated}. `text` is
    cut to PENDING_TEXT_MAX characters, and `truncated` says so. Reads the day files from `days` days back to today (in `zone`)."""
    cutoff = now_ms - days * DAY_MS
    evs = events_between(root, day_of(cutoff, zone), day_of(now_ms, zone))
    out = []
    for e in unaddressed_inbox(evs):
        if e["ts"] < cutoff:
            continue
        text = str(e.get("text") or "")
        out.append({"id": e["id"], "ts": e["ts"], "age_s": max(0, (now_ms - e["ts"]) // 1000), "src": e.get("src") or "", "frm": e.get("frm") or "",
                    "text": text[:PENDING_TEXT_MAX], "truncated": len(text) > PENDING_TEXT_MAX})
    return out


READY_DAYS = 30            # how many days back `ready_items` looks for a reply's delivery event (a reply the panel still lists is far younger)


def ready_items(root: Path, reply_uuid: str, now_ms: int, back: int = READY_DAYS, zone=None) -> "list[dict] | None":
    """The messages the reply `reply_uuid` answered, as [{id, text, ts, src, frm}] oldest first: `text` is cut to PENDING_TEXT_MAX characters with an ellipsis
    marker, `ts` is the time it was received (epoch ms). None when the record holds no delivery event `d:<reply_uuid>` in the last `back` days; [] when that
    delivery addresses nothing (a reply with no marker has no original). An addressed id the record does not hold is left out. Reads the day files newest
    first and stops at the one that holds the delivery (an addressed message is that day's or an older one's), so a recent reply costs one or two files."""
    want = f"d:{reply_uuid}"
    first = day_of(now_ms - max(1, back) * DAY_MS, zone)
    last = day_of(now_ms, zone)
    delivery = None
    found: dict[str, dict] = {}
    for day in reversed([d for d in days(root) if first <= d <= last]):
        evs = _read(_dir(root) / f"{day}.jsonl")
        for e in evs:
            if e["kind"] == "inbox_in":
                found.setdefault(e["id"], e)
            elif e["kind"] == "delivery" and e["id"] == want and delivery is None:
                delivery = e
        if delivery is not None:
            ids = [i for i in (delivery.get("addresses") or []) if isinstance(i, str)]
            if all(i in found for i in ids):
                break
    if delivery is None:
        return None
    out = []
    for i in dict.fromkeys(i for i in (delivery.get("addresses") or []) if isinstance(i, str)):
        e = found.get(i)
        if e is None:
            continue
        text = str(e.get("text") or "")
        if len(text) > PENDING_TEXT_MAX:
            text = text[:PENDING_TEXT_MAX] + "\u2026"
        out.append({"id": e["id"], "text": text, "ts": e["ts"], "src": e.get("src") or "", "frm": e.get("frm") or ""})
    out.sort(key=lambda x: x["ts"])
    return out


BACKFILL_DAYS = 7


def window_lines(transcript: Path) -> list[dict]:
    """The parsed lines of the tail of `transcript` that chatturns reads (CT.WINDOW_CAP bytes); none when it cannot be read."""
    try:
        size = transcript.stat().st_size
        return CT._read_window(transcript, size, min(size, CT.WINDOW_CAP)) if size else []
    except OSError:
        return []


def backfill(transcript: Path, rendered_logs: list[Path], now_ms: int, days_back: int = BACKFILL_DAYS) -> list[dict]:
    """The events of the last `days_back` days, built from the sources sala already has: the chat session's transcript (the tail
    chatturns reads) and the delivered log (chatrendered.py, `rendered_logs`, the rotated copy first). Returns them, oldest first, and
    writes nothing; `append` writes them, and a second write adds nothing (ids come from the transcript uuids and the log's message ids).

    What each source gives:
      a turn the person started   a `prompt` event;
      a line something else sent   an `inbox_in` event (`src` says whether a peer, the board, sala or a task), also when it reached a turn
                                   already open;
      every reply of a turn        a `delivery` event (delivery_event: `to` is "human" for a turn the person started, else "peer"; `addresses`
                                   are the inbox ids of the reply's marker);
      a line of the delivered log  a `seen` event for a prompt or a reply of the transcript (`ref`), at the log line's time.
    A turn started by a hook or plugin (src "system") is no inbox item. The transcript's time of an arriving line is the time it
    reached the session, which is the best "received" time the transcript holds."""
    cutoff = now_ms - days_back * DAY_MS
    lines = window_lines(transcript)
    drawn = {d["uuid"]: int(d["ts"] * 1000) for d in CR.drawn_lines(rendered_logs)}
    out: list[dict] = []
    refs: dict[str, str] = {}

    sent_at: dict[str, int] = {}      # a line with its own sent time (a queued message): `sent`, as chatcapture.events_of keeps it
    for d in lines:
        e = CT.classify_user(d)
        sent = CT._ms(d.get(TR.SENT_AT)) if e and e["uuid"] and d.get(TR.SENT_AT) else None
        if sent and sent != e["ts"]:
            sent_at[e["uuid"]] = sent

    def add(kind: str, ident: str, ts: int | None, text: str, **extra) -> str | None:
        if not ts or ts < cutoff or not ident:
            return None
        if kind in ("prompt", "inbox_in") and sent_at.get(uuid_of(ident)) not in (None, ts):
            extra["sent"] = sent_at[uuid_of(ident)]
        try:
            out.append(event(kind, ident, ts, text, **extra))
        except ValueError:
            return None
        return ident

    inbox: list[tuple[int, str]] = []
    for d in lines:     # every arriving line is an item, also one that reached a turn already open (the turn rule folds it into that turn)
        e = CT.classify_user(d)
        if e and e["by"] == "other" and not e.get("cont") and e["src"]["kind"] != "system":
            got = add("inbox_in", "i:" + e["uuid"], e["ts"], e["text"], src=e["src"]["kind"], frm=e["src"]["name"])
            if got:
                inbox.append((e["ts"], got))
    to_of: dict[str, str] = {}
    for t in CT.build_turns(lines, True):
        if t.by == "human":
            prompts = [t.user] + [r["extra_user"] for r in t.replies if r.get("extra_user")]
            for u in prompts:
                got = add("prompt", "p:" + u["uuid"], u["ts"], u["text"])
                if got:
                    refs[u["uuid"]] = got
        for r in t.replies:
            if not r.get("extra_user") and r["uuid"]:
                to_of[r["uuid"]] = "human" if t.by == "human" else "peer"
    known = {i for _, i in inbox}
    for d in lines:
        to = to_of.get(d.get("uuid") or "") if d.get("type") == "assistant" else None
        e = delivery_event(d, to, known) if to else None
        if e is not None and e["ts"] >= cutoff:
            out.append(e)
            refs[d["uuid"]] = e["id"]
    for uuid, ts in drawn.items():
        if uuid in refs:
            add("seen", "s:" + refs[uuid], ts, "", ref=refs[uuid])
    return sorted(out, key=lambda e: e["ts"])


def replay(evs: list[dict], zone=None) -> str:
    """The events as text, one line each (time, kind, id, the first 60 characters of the text), then what is still owed, computed from them."""
    rows = []
    for e in evs:
        when = datetime.datetime.fromtimestamp(e["ts"] / 1000, zone) if zone else datetime.datetime.fromtimestamp(e["ts"] / 1000)
        text = " ".join(str(e.get("text") or "").split())[:60]
        rows.append(f"{when:%H:%M:%S}  {e['kind']:<8}  {e['id']}  {text}".rstrip())
    rows.append(f"{len(evs)} events; {len(unfulfilled_prompts(evs))} unfulfilled prompts; {len(unaddressed_inbox(evs))} unaddressed inbox items")
    return "\n".join(rows)


def main(argv: list[str] | None = None, now_ms: int | None = None) -> int:
    """`python -m sala_web.chatrecord replay [DAY]` prints the record of a day (default: today). `pending [--now MS] [--days N]` prints the unaddressed inbox items as JSON. `backfill --transcript FILE` prints the
    events the last seven days would give and writes none; `--write` appends them. `--root DIR` names the state directory (default: sala's)."""
    import argparse
    import time

    from . import tz as TZ
    from .config import Settings

    ap = argparse.ArgumentParser(prog="python -m sala_web.chatrecord", description=main.__doc__)
    ap.add_argument("--root", type=Path, help="sala's state directory (default: the configured one)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("pending", help="print the inbox items nobody has addressed, as JSON")
    pp.add_argument("--now", type=int, help="epoch milliseconds to count ages from (default: the clock)")
    pp.add_argument("--days", type=int, default=PENDING_DAYS, help="how many days back to look (default: %(default)s)")
    rp = sub.add_parser("replay", help="print one day of the record")
    rp.add_argument("day", nargs="?", help="YYYY-MM-DD (default: today)")
    bp = sub.add_parser("backfill", help="build the last seven days from a transcript and the delivered log")
    bp.add_argument("--transcript", type=Path, required=True)
    bp.add_argument("--write", action="store_true", help="append the events to the record (default: only print them)")
    a = ap.parse_args(argv)
    root = a.root or Settings().sala_state_dir
    zone = TZ.zone()
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    if a.cmd == "pending":
        if not 1 <= a.days <= PENDING_DAYS_MAX:
            print(f"pending: --days must be from 1 to {PENDING_DAYS_MAX}", file=sys.stderr)
            return 2
        if a.now is not None and a.now < 0:
            print("pending: --now must be 0 or more (epoch milliseconds)", file=sys.stderr)
            return 2
        now = a.now if a.now is not None else now_ms
        print(json.dumps({"now_ms": now, "items": pending(root, now, a.days, zone)}, ensure_ascii=False))
        return 0
    if a.cmd == "replay":
        day = a.day or day_of(now_ms, zone)
        try:
            print(replay(events(root, day), zone))
        except ValueError as e:
            print(e, file=sys.stderr)
            return 2
        return 0
    logs = [root / (CR.LOG_NAME + ".1"), root / CR.LOG_NAME]
    got = backfill(a.transcript, logs, now_ms)
    print(replay(got, zone))
    if a.write:
        print(f"wrote {append(root, got, zone)} new events")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
