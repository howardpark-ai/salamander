"""The forced command another machine's screen reads this machine through (remote.py is that other side). It is named
in authorized_keys (web/contrib/remote-read-install.py writes the line), so whatever the key's holder asks for, only
this runs, and it answers two reads and nothing else:

    list                              this machine's sessions, live and sleeping
    read <session id> <n> [<before>]  up to n messages of a listed session's conversation, ending at cursor <before>

The request is SSH_ORIGINAL_COMMAND, matched whole against those two shapes. A session id is only ever compared with
the listed sessions' own; no argument is a path or part of a command. It writes one JSON line and changes nothing.
Standard library only: it runs under the system's python3, with no environment of sala-web's."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

if __package__ in (None, ""):   # run as a file (the forced command) with -I: the package's parent is not on the path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web.config import Settings

READ_RE = re.compile(r"read ([0-9a-fA-F-]{8,64}) ([0-9]{1,4})(?: ([0-9]{1,18}))?")
MAX_N = 2000


def _listed(settings: Settings) -> list[S.Session]:
    live = S.read_live_sessions(settings)
    return live + S.read_sleeping_sessions(settings, live)


def _list(settings: Settings) -> dict:
    rows = []
    for s in _listed(settings):
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        reply = TR.latest_model(path) if path else {}
        rows.append({"sessionId": s.session_id, "name": s.name, "status": s.status, "lane": s.lane,
                     "sleeping": s.sleeping, "model": reply.get("model"), "effort": reply.get("effort")})
    return {"sessions": rows}


def _read(settings: Settings, session_id: str, n: int, before: str | None) -> dict:
    s = next((x for x in _listed(settings) if x.session_id == session_id), None)
    if s is None:
        return {"error": "session"}
    path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
    if not path:
        return {"messages": [], "before": 0, "start": True}
    if before is None:
        msgs, cursor, _ = TR.read_tail_page(path, s.session_id, n)
        return {"messages": msgs, "before": cursor, "start": cursor == 0}
    try:
        msgs, cursor, at_start = TR.read_before(path, s.session_id, before, n)
    except TR.BadCursor:
        return {"error": "cursor"}
    return {"messages": msgs, "before": cursor, "start": at_start}


def main() -> int:
    asked = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    read = READ_RE.fullmatch(asked)
    if asked == "list":
        answer = _list(Settings())
    elif read and 1 <= int(read[2]) <= MAX_N:
        answer = _read(Settings(), read[1], int(read[2]), read[3])
    else:
        print("refused", file=sys.stderr)
        return 2
    print(json.dumps(answer))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
