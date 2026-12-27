#!/usr/bin/env python3
"""`sala chat delivered`: whether the reply that carried a hand-off message was drawn on the owner's chat screen, and when. Read-only: it writes no file and
takes no lock. Run by lib/chatlog.py (`python3 -I -S`), standard library only.

  chat delivered --session NAME [--json] <message-id>...      ids look like m-1a2b3c4d, at most 50 a call

The drawn log (chat-rendered.log, web/src/sala_web/chatrendered.py) is keyed by the transcript's reply uuid, not by the id of the message a session sent to a peer.
The pairing is the strip's, read from the web package (web/src/sala_web: stripfacts walks the transcript, stripproject says which reply digests an end), not copied:

  unknown   the session's current transcript holds no sent message with this id (its result said `message id m-...`). A transcript over 24 MiB is read from its end only: an older send
            reads unknown too, and a note on stderr says how far back the read went
  waiting   sent; no peer line whose header ends ` . re m-...` has landed
  answered  the peer's reply landed; the reply of the turn that digests it (the turn the end of the message's launch landed in, the first reply with words at or
            after the end: stripproject's `answer`) is not drawn yet, does not exist yet, or the launch's other messages are still unanswered. `reply` is that
            reply's uuid when it exists
  held      the reply is not drawn, and the owner's reply-hold hook keeps it back until the owner's next turn: a hold row of this conversation that was not shown yet
            matches one of those replies (its time within 300 s of the reply's; the texts equal, or their first characters, at least 20 and at most 160, agree at the start of the
            row's text, a short label before it allowed).
            `reply` is that reply's uuid, `drawn_at` is null. Nothing can draw it before the owner's next turn: the sender is waiting on the owner, not lost. A row the
            hook has marked shown does not make `held` (the state stays `answered`); a drawn reply is `drawn` whatever the hold file says
  A digest turn may answer with `sala chat send` (the chat store, web/src/sala_web/chatstore.py): then its messages, interim ones apart, are the reply too. One that was
  drawn reads `drawn` and one that waits behind an earlier answer (deliveryqueue.send_states) reads `held`; `reply` is the store line's id.

  drawn     that reply is in the drawn log (either log file): `reply` and `drawn_at` (the log's time, in the owner's zone) are filled
            or a promise record (<state>/chat-record/promises, web/src/sala_web/promises.py) of the owner's request this message was sent for closed `shown` at or after the
            peer's answer, by the digest turn's own reply: the peer needs no `re` header then. The join is the launch's turn -> the owner's message(s) of that turn -> the record
            whose `asked.mid` is that message. A record closed for another reason, or still open, does not count. `drawn_at` is then the record's close time

The drawn log began at some moment and a rotated copy is only so long: a reply drawn before that reads as `answered`, never as an error.
Exit: 0 the call worked (the states are the answer), 2 a wrong call (an id of another shape, more than 50, no or an unknown session, an option that is not one).
"""

from __future__ import annotations

import datetime
import json
import math
import os
import re
import sys
from pathlib import Path

HELD_FOLDER = "cos-held-replies"      # the reply-hold hook's folder, under $XDG_STATE_HOME (else ~/.local/state)
HELD_NEAR = 300       # seconds between a hold row's time and its reply's
HELD_HEAD = 160       # characters of the folded text that must agree
HELD_HEAD_MIN = 20    # fewest characters that may agree when the texts are not equal
HELD_LABEL = 40       # the head may start this far into the other text (a label before it)
HELD_TS_MAX = 1e12    # a hold row's time is a sane number of seconds below this, else the row is no row

MAX_IDS = 50
ID_RE = re.compile(r"m-[0-9a-f]{8}")
USAGE = "usage: sala chat delivered --session NAME [--json] <message-id>...   (ids look like m-1a2b3c4d, at most %d)" % MAX_IDS
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Wrong(Exception):
    """A call that is wrong: the sentence is printed with the usage, exit 2."""


def _web():
    """The strip's modules of the web package (stdlib only: web/src/sala_web/stripsource.py takes its logger by name), loaded from this checkout. Nothing is compiled
    to disk."""
    sys.dont_write_bytecode = True
    src = os.path.join(ROOT, "web", "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from sala_web import chatrendered, chatstore, chatsuperseded, deliveryqueue, promises, stripfacts
    return chatrendered, stripfacts, promises, chatstore, chatsuperseded, deliveryqueue


def transcript_of(name, registry_file, projects):
    """The path of the current conversation of session `name` (None: the registry row has none on this box), found the way `sala sessions transcript` finds it.
    Raises Wrong for a name the registry does not know or more than one session carries."""
    lib = os.path.dirname(os.path.abspath(__file__))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import sessions as S
    try:
        with open(registry_file, encoding="utf-8") as f:
            rows = json.load(f)["sessions"]
        if not isinstance(rows, dict):
            raise ValueError("no sessions object")
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Wrong("no session '%s' (the registry is missing or unreadable)" % name) from e
    try:
        try:
            row = S.resolve(rows, name, True)
        except S.Unresolved as u:
            if u.kind != "none":
                raise
            row = S.resolve(rows, name)
    except S.Unresolved as u:
        raise Wrong(str(u)) from u
    ts = [t for t in (row.get("transcripts") or []) if isinstance(t, dict) and t.get("id")]
    return S.transcript_file(projects, ts[-1]["id"]) if ts else None


def held_dir_default():
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), HELD_FOLDER)


def _fold(text):
    return " ".join(text.split()) if isinstance(text, str) else ""


def held_rows(transcript, held_dir):
    """The not-yet-shown hold rows of the conversation `transcript` (a file named <conversation id>.jsonl) as [(ts, folded text)]. An absent file, an unreadable
    one and a malformed line are nothing held. Read only: no lock."""
    path = os.path.join(held_dir, os.path.splitext(os.path.basename(transcript))[0] + ".jsonl")
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if not isinstance(r, dict) or r.get("shown"):
                    continue
                ts = r.get("ts")
                if isinstance(ts, (int, float)) and not isinstance(ts, bool) and abs(ts) < HELD_TS_MAX and math.isfinite(ts):    # the size test first: isfinite of a huge int overflows
                    t = _fold(r.get("text"))
                    if t:
                        rows.append((ts, t))
    except OSError:
        return []
    return rows


def _is_held(reply, rows):
    a = reply.get("text") or ""
    if not a:
        return False
    for ts, b in rows:
        if abs(ts - reply["ts"]) > HELD_NEAR:
            continue
        n = min(len(a), len(b), HELD_HEAD)
        if a == b:
            return True
        if n >= HELD_HEAD_MIN:
            short, long_ = (a, b) if len(a) <= len(b) else (b, a)
            if short[:n] in long_[:HELD_LABEL + n]:      # starts within the first HELD_LABEL characters of the other text
                return True
    return False


def _closed_records(PM, root):
    """The promise records under `root` (sala's state directory) that closed because their answer was shown, [] when there is none or they cannot be read."""
    if not root:
        return []
    try:
        return [r for _, r in PM.entries(Path(root)) if r.get("state") == PM.CLOSED and r.get("why") == PM.SHOWN]
    except Exception:       # records that cannot be read leave the answer to the drawn log
        return []


def _record_drawn(facts, launch, end, records, digest):
    """(the delivery's reply uuid, epoch seconds) when a record of the owner's request this hand-off was made for closed `shown` at or after the peer's answer `end`;
    else None. The join: the launch's turn is the turn of the owner's message(s) in the transcript, one of which is the record's `asked.mid`; a draw before the peer's
    answer answered something else. The closing reply (`closed_by`) must be one of the digest turn's replies `digest` (the record can outlive the turn: a later reply
    that closes it says nothing about the digest reply)."""
    turn = launch.get("turn")
    mine = {m["id"] for m in facts.get("messages", []) if not m.get("sala") and m.get("id") and (m.get("turn") or m["id"]) == turn} if turn is not None else set()
    hits = [r for r in records if (r.get("asked") or {}).get("mid") in mine and (r.get("closed_at") or 0) / 1000 >= end["ts"] and r.get("closed_by") in digest]
    if not hits:
        return None
    r = min(hits, key=lambda r: r["closed_at"])
    return r["closed_by"], r["closed_at"] / 1000


def _turn_sent(raw, since):
    """The sends (interim ones left out) in the store lines `raw` of the turn that was open at `since` (epoch seconds): from then to the Stop that closed it, and on
    through the Stops that continued a blocked one."""
    out, pending, closed = [], [], False
    for r in raw:
        ts = r.get("ts")
        if not isinstance(ts, int) or ts < since * 1000:
            continue
        if r.get("kind") == "turn_end":
            if closed and not r.get("continued"):
                return out
            out, pending, closed = out + pending, [], True
        elif r.get("src") == "send" and r.get("status") == "ok" and r.get("label") != "pre-answer":
            pending.append(r)
    return out if closed else pending


def _stored(CS, SUP, root, session):
    """(the raw store lines of `session`, {id: queue state} of its sends); nothing when there is no store to ask or it cannot be read."""
    if not root or not session:
        return [], {}
    try:
        raw = CS._raw(Path(root), session, stem=CS.write_stem(Path(root), session))
        return raw, CS.send_states(CS._fold(raw), SUP.released_at(Path(root)))
    except Exception:       # a store that cannot be read leaves the answer to the transcript and the drawn log
        return [], {}


def states(ids, transcript, drawn_paths, zone, note=sys.stderr, held_dir=None, root=None, session=None):
    """{id: {state, reply, drawn_at}} for each of `ids`, from the transcript file (a path or None), the drawn log files `drawn_paths` (the rotated copy first) and the
    reply-hold hook's rows for that conversation (in `held_dir`, default $XDG_STATE_HOME/cos-held-replies, read at the call). `root` and `session`: whose chat store holds
    the messages the session sent."""
    CR, SF, PM, CS, SUP, DQ = _web()
    out = {i: {"state": "unknown", "reply": None, "drawn_at": None} for i in ids}
    if transcript is None:
        return out
    walk, oldest = SF.read_walk(transcript)
    facts = walk.facts()
    launch_of = {}
    for w in facts["launched"]:           # an id sent twice: the first send, as the first reply (`replied`) is the one that counts
        if w["kind"] == "message":
            for i in w.get("ids", ()):
                launch_of.setdefault(i, w)
    ends = {}
    for e in facts["ends"]:
        ends.setdefault(e["id"], e)
    replies = sorted(facts["replies"], key=lambda r: (r["ts"], r["uuid"]))
    held = held_rows(str(transcript), held_dir or held_dir_default())
    drawn = {}
    for d in sorted(CR.drawn_lines(drawn_paths), key=lambda d: d["ts"]):
        drawn.setdefault(d["uuid"], d["ts"])
    records = _closed_records(PM, root)
    raw, queued = _stored(CS, SUP, root, session)
    for i in ids:
        w = launch_of.get(i)
        if w is None:
            continue
        o = out[i]
        if i not in walk.replied and w["id"] not in ends:     # the strip's own rule: a launch ends on a reply naming the id or on a later native message from the peer (stripfacts)
            o["state"] = "waiting"
            continue
        o["state"] = "answered"
        end = ends.get(w["id"])           # the end of the launch exists once every message it sent has its reply: it digests in the turn the last reply landed in
        if end is None or end.get("turn") is None:
            continue
        after = [r for r in replies if r.get("turn") == end["turn"] and r["ts"] >= end["ts"] and not r.get("void")]
        sends = [r["id"] for r in _turn_sent(raw, end["ts"])] if queued else []
        if sends or after:
            o["reply"] = sends[0] if sends else after[0]["uuid"]
        hit = next((u for u in [*sends, *(r["uuid"] for r in after)] if u in drawn), None)
        if hit is not None:
            o["state"], o["reply"] = "drawn", hit
            o["drawn_at"] = datetime.datetime.fromtimestamp(drawn[hit], zone).isoformat(timespec="seconds")
        else:
            seen = _record_drawn(facts, w, end, records, {*sends, *(r["uuid"] for r in after)})
            waits = next((u for u in sends if queued.get(u) == DQ.WAITING), None)
            if seen is not None:
                o["state"], o["reply"] = "drawn", seen[0]
                o["drawn_at"] = datetime.datetime.fromtimestamp(seen[1], zone).isoformat(timespec="seconds")
            elif waits is not None:
                o["state"], o["reply"] = "held", waits
            elif held:
                h = next((r for r in after if _is_held(r, held)), None)
                if h is not None:
                    o["state"], o["reply"] = "held", h["uuid"]
    if oldest is not None and any(o["state"] == "unknown" for o in out.values()):
        print("sala chat delivered: only the last part of the transcript is read (back to %s); an id sent before that reads unknown"
              % datetime.datetime.fromtimestamp(oldest, zone).isoformat(timespec="seconds"), file=note)
    return out


def main(argv, root, out=sys.stdout, err=sys.stderr, zone=None, registry_file=None, projects=None, held_dir=None):
    """`root` is sala's state directory (the drawn log lives there). `registry_file` and `projects` default to the environment chat.sh passes
    (SALA_SESSIONS_FILE, SALA_PROJECTS). `held_dir` is the reply-hold hook's folder (default: $XDG_STATE_HOME/cos-held-replies)."""
    as_json, session, ids = False, None, []
    a = list(argv)
    i = 0
    try:
        while i < len(a):
            k = a[i]
            if k in ("-h", "--help"):
                print(USAGE, file=out)
                return 0
            if k == "--json":
                as_json = True
            elif k == "--session" or k.startswith("--session="):
                if k == "--session":
                    i += 1
                    if i >= len(a):
                        raise Wrong("--session needs a value")
                    session = a[i]
                else:
                    session = k.split("=", 1)[1]
            elif k.startswith("-"):
                raise Wrong("unknown option '%s'" % k)
            else:
                if ID_RE.fullmatch(k) is None:
                    raise Wrong("'%s' is not a message id (m- and 8 lower-case hex digits)" % k)
                if k not in ids:
                    ids.append(k)
            i += 1
        if not session:
            raise Wrong("--session NAME is required")
        if not ids:
            raise Wrong("give at least one message id")
        if len(ids) > MAX_IDS:
            raise Wrong("at most %d message ids in one call" % MAX_IDS)
        reg = registry_file or os.environ.get("SALA_SESSIONS_FILE") or os.path.join(os.path.dirname(root.rstrip("/")), "sessions.json")
        path = transcript_of(session, reg, projects or os.environ.get("SALA_PROJECTS") or os.path.join(os.path.expanduser("~"), ".claude", "projects"))
    except Wrong as w:
        print("sala chat delivered: %s" % w, file=err)
        print(USAGE, file=err)
        return 2
    if zone is None:
        zone = datetime.datetime.now().astimezone().tzinfo
    res = states(ids, path, [os.path.join(root, "chat-rendered.log.1"), os.path.join(root, "chat-rendered.log")], zone, err, held_dir, root, session)
    if as_json:
        print(json.dumps(res, ensure_ascii=False), file=out)
    else:
        for i in ids:
            r = res[i]
            print(" ".join((i, r["state"]) + ((r["drawn_at"],) if r["drawn_at"] else ())), file=out)
    return 0
