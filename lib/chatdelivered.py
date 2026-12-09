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
  drawn     that reply is in the drawn log (either log file): `reply` and `drawn_at` (the log's time, in the owner's zone) are filled

The drawn log began at some moment and a rotated copy is only so long: a reply drawn before that reads as `answered`, never as an error.
Exit: 0 the call worked (the states are the answer), 2 a wrong call (an id of another shape, more than 50, no or an unknown session, an option that is not one).
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys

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
    from sala_web import chatrendered, stripfacts
    return chatrendered, stripfacts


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
    except (OSError, ValueError, KeyError, TypeError):
        raise Wrong("no session '%s' (the registry is missing or unreadable)" % name)
    try:
        try:
            row = S.resolve(rows, name, True)
        except S.Unresolved as u:
            if u.kind != "none":
                raise
            row = S.resolve(rows, name)
    except S.Unresolved as u:
        raise Wrong(str(u))
    ts = [t for t in (row.get("transcripts") or []) if isinstance(t, dict) and t.get("id")]
    return S.transcript_file(projects, ts[-1]["id"]) if ts else None


def states(ids, transcript, drawn_paths, zone, note=sys.stderr):
    """{id: {state, reply, drawn_at}} for each of `ids`, from the transcript file (a path or None) and the drawn log files `drawn_paths` (the rotated copy first)."""
    CR, SF = _web()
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
    drawn = {}
    for d in sorted(CR.drawn_lines(drawn_paths), key=lambda d: d["ts"]):
        drawn.setdefault(d["uuid"], d["ts"])
    for i in ids:
        w = launch_of.get(i)
        if w is None:
            continue
        o = out[i]
        if i not in walk.replied:
            o["state"] = "waiting"
            continue
        o["state"] = "answered"
        end = ends.get(w["id"])           # the end of the launch exists once every message it sent has its reply: it digests in the turn the last reply landed in
        if end is None or end.get("turn") is None:
            continue
        after = [r for r in replies if r.get("turn") == end["turn"] and r["ts"] >= end["ts"] and not r.get("void")]
        if after:
            o["reply"] = after[0]["uuid"]
        hit = next((r for r in after if r["uuid"] in drawn), None)
        if hit is not None:
            o["state"], o["reply"] = "drawn", hit["uuid"]
            o["drawn_at"] = datetime.datetime.fromtimestamp(drawn[hit["uuid"]], zone).isoformat(timespec="seconds")
    if oldest is not None and any(o["state"] == "unknown" for o in out.values()):
        print("sala chat delivered: only the last part of the transcript is read (back to %s); an id sent before that reads unknown"
              % datetime.datetime.fromtimestamp(oldest, zone).isoformat(timespec="seconds"), file=note)
    return out


def main(argv, root, out=sys.stdout, err=sys.stderr, zone=None, registry_file=None, projects=None):
    """`root` is sala's state directory (the drawn log lives there). `registry_file` and `projects` default to the environment chat.sh passes
    (SALA_SESSIONS_FILE, SALA_PROJECTS)."""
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
    res = states(ids, path, [os.path.join(root, "chat-rendered.log.1"), os.path.join(root, "chat-rendered.log")], zone, err)
    if as_json:
        print(json.dumps(res, ensure_ascii=False), file=out)
    else:
        for i in ids:
            r = res[i]
            print(" ".join((i, r["state"]) + ((r["drawn_at"],) if r["drawn_at"] else ())), file=out)
    return 0
