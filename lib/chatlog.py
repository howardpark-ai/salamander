#!/usr/bin/env python3
"""`sala chat log`: reads the delivered log, <sala state>/chat-rendered.log (and its rotated copy), the record of what the chat view put on a visible
screen. The format is written by web/src/sala_web/chatrendered.py (its docstring is the format): tab-separated time, session, id, kind, hash, text.
Read-only. Times are shown in SALA_TZ (an IANA name), else this machine's own zone.

  chat log --session NAME [--since T] [--until T] [--json]       the lines of the session, oldest first
  chat log --session NAME --check TEXT_OR_ID [--since T] [--until T]
                                                                 prints a line for each open request row of the session: `found ROW item ID state open`,
                                                                 `not found ROW` (no item), or `error ROW reason`, and `row ROW relay-unanswered` for a
                                                                 relay the front session ended its turn on with no line to the owner; then one last line:
                                                                 `check found`, `check not found` or `check error REASON`
  chat delivered --session NAME [--json] <message-id>...         per hand-off message id: was the reply that carried it drawn, and when (lib/chatdelivered.py)

T is HH:MM (today in that zone) or an ISO date or date and time (2026-12-04, 2026-12-04T18:35, with an offset or without: without, the zone's own).
Exit: 0 done (--check: a match, no unanswered relay and no error line), 1 --check found no match or an unanswered relay, 2 a call that is wrong or a --check that could not run to an answer (an error line).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

NAME = "chat-rendered.log"
MAX_TEXT = 400
PREFIX = 80            # characters of a message the log keeps (chatrendered.py)
_CTRL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
USAGE = """usage: sala chat log --session NAME [--since T] [--until T] [--json]
       sala chat log --session NAME --check TEXT_OR_ID [--since T] [--until T]
       sala chat delivered --session NAME [--json] <message-id>..."""


def fold(v):
    return " ".join(_CTRL.sub(" ", str(v)).split())


def zone():
    name = os.environ.get("SALA_TZ", "").strip()
    if name:
        try:
            return ZoneInfo(name)
        except Exception:
            pass
    return datetime.datetime.now().astimezone().tzinfo


def parse_time(raw, z, now=None):
    """A moment from HH:MM (today in `z`) or an ISO date or date-time; None when it is neither."""
    now = now or datetime.datetime.now(z)
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", raw)
    if m:
        return now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    try:
        t = datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=z)


def read(root, session):
    """The session's lines, oldest first: [{time (aware datetime), session, id, kind, hash, text}]. A missing file is no lines; a line that is not
    in the format (too few columns, a time no clock says) is skipped."""
    out = []
    for p in (os.path.join(root, NAME + ".1"), os.path.join(root, NAME)):
        try:
            f = open(p, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if len(c) < 5 or c[1] != session:
                    continue
                try:
                    t = datetime.datetime.fromisoformat(c[0])
                except ValueError:
                    continue
                if t.tzinfo is None:
                    continue
                out.append({"time": t, "session": c[1], "id": c[2], "kind": c[3], "hash": c[4], "text": c[5] if len(c) > 5 else ""})
    out.sort(key=lambda r: r["time"])
    return out


def matches(r, want):
    """Whether the line `r` is the message `want` names: its whole id, its hash (the 12 digits, whole, or the hash of the whole text `want` is), or its
    text taken whole: `want` cut at PREFIX characters equals the text the log kept (so "ok" is a stored "ok", never any message that has "ok" in it)."""
    w = fold(want)
    if not w:
        return False
    if w == r["id"] or w.lower() == r["hash"]:
        return True
    if hashlib.sha256(w[:MAX_TEXT].strip().encode("utf-8")).hexdigest()[:12] == r["hash"]:
        return True
    t = r["text"]
    return bool(t) and w[:PREFIX].rstrip().casefold() == t.casefold()


def ledger_lines(root, session, z, now_ms=None):
    """(lines, bad): one line per open row of the request ledger (<sala state>/chat-record/ledger, web/src/sala_web/chatledger.py) of `session`, oldest first, and
    whether any of them is an error. `found <row id> item <item id> state <state>` is a row the work was handed over for (the ledger holds its item id; `state` is the
    ledger row's own state, "open", not the board item's), `not found <row id>` a row with none, `error <row id> <reason>` a row whose item cannot be read, or a ledger
    line that is not an event but still shows the id of an open row of the session (a corrupt line that cannot be tied to the session prints nothing), or
    `error ledger <ExceptionName>` a ledger that cannot be read at all. The scan reads the same day files and applies the same line rule as the reader
    (chatledger.day_files, chatledger.valid). No open row, or no ledger, gives no line. Read-only: no
    network, no board call, no write."""
    d = os.path.join(root, "chat-record", "ledger")
    if not os.path.isdir(d):
        return [], False
    sys.dont_write_bytecode = True
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    now = now_ms if now_ms is not None else int(datetime.datetime.now().timestamp() * 1000)
    lines = []
    try:
        from sala_web import chatledger
        from sala_web import sessionref
        sid = sessionref.id_of(Path(root) / "sessions.json", session)      # the registry id the session's newer rows carry beside the name ("" when it has no row)
        rows = chatledger.fold(chatledger.events(root, now, zone=z))
        for r in rows:
            if r["state"] != "open" or not chatledger.mine(r, session, sid):
                continue
            if not isinstance(r["item"], str):
                lines.append("error %s item unreadable" % r["id"])
            else:
                lines.append("found %s item %s state %s" % (r["id"], r["item"], r["state"]) if r["item"] else "not found %s" % r["id"])
        mine = {i for r in rows if r["state"] == "open" and chatledger.mine(r, session, sid) for i in (r["id"], *r["aliases"])}
        for n in chatledger.day_files(root, now, zone=z):
            with open(os.path.join(d, n), encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        e = None
                    if chatledger.valid(e):
                        continue
                    m = re.search(r'"id"\s*:\s*"([^"]{1,160})"', line)
                    if m is not None and m.group(1) in mine:
                        lines.append("error %s unreadable ledger line" % m.group(1))
    except Exception as x:
        lines.append("error ledger %s" % fold(type(x).__name__))
    return lines, any(l.startswith("error ") for l in lines)


def relay_lines(root, session, now_ms=None, lo=None, hi=None):
    """(lines, bad): `row ROW relay-unanswered` for each relay that reached `session` (a store line from "other" to the session: a message a back session sent it) when the
    session's turn then ended (a `turn_end` line after the relay) and no store line addressed to "user" came after the relay: the front agent answered in its own pane
    only (the Stop hook stores a reply to a relay for "user" only when it opens with the owner's mark, so an unmarked one counts as not told). A voided (refused) reply does not count as an answer. Only relays of the ledger's look-back (and of --since/--until, when given) are read. `error store <ExceptionName>`
    (bad) when the store cannot be read. Read-only."""
    sys.dont_write_bytecode = True
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    now = now_ms if now_ms is not None else int(datetime.datetime.now().timestamp() * 1000)
    try:
        from pathlib import Path
        from sala_web import chatledger, chatrecord, chatstore
        raw = chatstore._raw(Path(root), session, stem=chatstore.write_stem(Path(root), session))
        voided = {d.get("ref") for d in raw if d.get("kind") == "void"}
        floor = now - chatledger.LOOKBACK_DAYS * chatrecord.DAY_MS
        out = []
        for i, d in enumerate(raw):
            ts = d.get("ts")
            if d.get("kind") != "text" or d.get("from") != "other" or d.get("to") != session or not isinstance(ts, int) or isinstance(ts, bool) or ts < floor:
                continue
            if (lo is not None and ts < lo.timestamp() * 1000) or (hi is not None and ts > hi.timestamp() * 1000):
                continue
            later = raw[i + 1:]
            owner = any(x.get("to") == "user" and x.get("kind") not in ("turn_end", "void", "claim") and x.get("id") not in voided and x.get("status") != "refused" for x in later)
            if not owner and any(x.get("kind") == "turn_end" for x in later):
                out.append("row %s relay-unanswered" % fold(d.get("id")))
        return out, False
    except Exception as x:
        return ["error store %s" % fold(type(x).__name__)], True


def main(argv, root, out=sys.stdout, err=sys.stderr):
    if len(argv) >= 1 and argv[0] in ("-h", "--help", "help"):
        print(USAGE, file=out)
        return 0
    if argv and argv[0] == "delivered":
        sys.dont_write_bytecode = True      # read-only: no compiled module is left in the checkout
        lib = os.path.dirname(os.path.abspath(__file__))
        if lib not in sys.path:      # `python3 -I` leaves the script's folder off the path
            sys.path.insert(0, lib)
        import chatdelivered
        return chatdelivered.main(argv[1:], root, out, err, zone())
    if not argv or argv[0] != "log":
        print("sala chat: unknown verb '%s' (log, delivered)" % (argv[0] if argv else ""), file=err)
        print(USAGE, file=err)
        return 2
    session = since = until = check = None
    as_json = False
    a = argv[1:]
    i = 0
    while i < len(a):
        k = a[i]
        if k in ("-h", "--help"):
            print(USAGE, file=out)
            return 0
        if k == "--json":
            as_json = True
            i += 1
            continue
        if k.startswith("--") and "=" in k:
            k, v = k.split("=", 1)
            a[i:i + 1] = [k, v]
        if k in ("--session", "--since", "--until", "--check") and i + 1 < len(a):
            v = a[i + 1]
            if k == "--session":
                session = v
            elif k == "--since":
                since = v
            elif k == "--until":
                until = v
            else:
                check = v
            i += 2
            continue
        print("sala chat log: %s '%s'" % ("needs a value:" if k in ("--session", "--since", "--until", "--check") else "unknown option", k), file=err)
        print(USAGE, file=err)
        return 2
    if not session:
        print("sala chat log: --session NAME is required", file=err)
        print(USAGE, file=err)
        return 2
    if check is not None and as_json:
        print("sala chat log: --check and --json do not go together", file=err)
        return 2
    z = zone()
    lo = hi = None
    for label, raw in (("--since", since), ("--until", until)):
        if raw is None:
            continue
        t = parse_time(raw, z)
        if t is None:
            print("sala chat log: %s '%s' is neither HH:MM nor an ISO date or time" % (label, raw), file=err)
            return 2
        if label == "--since":
            lo = t
        else:
            hi = t
    rows = [r for r in read(root, session) if (lo is None or r["time"] >= lo) and (hi is None or r["time"] <= hi)]
    if check is not None:
        lines, bad = ledger_lines(root, session, z)
        more, bad2 = relay_lines(root, session, None, lo, hi)
        lines += more
        for line in lines:
            print(line, file=out)
        if bad or bad2:
            print("check error %s" % fold(next(l for l in lines if l.startswith("error "))[len("error "):]), file=out)
            return 2
        if any(l.endswith(" relay-unanswered") for l in lines) or not any(matches(r, check) for r in rows):
            print("check not found", file=out)
            return 1
        print("check found", file=out)
        return 0
    if as_json:
        print(json.dumps([{"time": r["time"].astimezone(z).isoformat(timespec="seconds"), "session": r["session"], "id": r["id"], "kind": r["kind"],
                           "hash": r["hash"], "text": r["text"]} for r in rows], ensure_ascii=False), file=out)
        return 0
    for r in rows:
        print("\t".join((r["time"].astimezone(z).strftime("%Y-%m-%d %H:%M:%S"), r["kind"], r["id"], r["text"])), file=out)
    return 0


if __name__ == "__main__":
    state = os.environ.get("SALA_STATE_DIR") or os.path.join(os.path.expanduser("~"), ".local", "state", "salamander")
    sys.exit(main(sys.argv[1:], state))
