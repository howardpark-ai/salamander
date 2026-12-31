#!/usr/bin/env python3
"""The hooks' write into the chat store (web/src/sala_web/chatstore.py): `python3 -I -S lib/chatstore.py stop|prompt`, the hook payload on stdin. Standard library
only, a file write and no network, so it works with the web server down. It never fails the turn: every error is one line on stderr and exit 0. The one
thing printed on stdout is a Stop's `block`, for the owed scheduled message whose send was refused. Needs SALA_STATE_DIR (sala's state dir) and SALA_REG_DIR (the registry of live sessions, which names the session by its id).

  stop     the payload's last_assistant_message is the session's final reply; background_tasks and session_crons give the count stored with it. A turn_end line
           follows, for every Stop. A payload with
           stop_hook_active true means the last reply was blocked and the session writes again: that earlier line is voided first.
  prompt   the payload's prompt is what reached the session (a typed line, or a message delivered to it: chatstore.write_input tells them apart).

The file is kept under the session's registry id (sala's <state>/sessions.json row of that name) when it has one, else under the name: the hook calls the module's own writers,
which move a file kept under the name or an old name to the id first (chatstore.py, MOVING TO THE ID), so the hook and the web server pick the same file. SALA_CHAT_STORE=off turns it off: no line is written, and for a session under the send-only rule only the span written that way is kept (chatstore.note_off). The file's limits (a roll of old lines to a gz after the write, the 14 days of a session with no chat screen) and the file name of a session
name outside the name rule are the module's (chatstore.py, LIMITS AND NAMES); a roll that fails never fails the write. A session with no live row in sala's
sessions.json (a claude run sala never registered) writes nothing; one with a row writes under the row's name, whatever name its own claude goes by."""

from __future__ import annotations

import glob
import json
import os
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _records(reg: str):
    """The records of the CLI's registry of live sessions."""
    for f in glob.glob(os.path.join(reg, "*.json")):
        try:
            with open(f, encoding="utf-8") as fh:
                r = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(r, dict):
            yield r


def registered(state: str, reg: str, sid: str) -> dict | None:
    """The live row of sala's own registry that the conversation belongs to, None for a run sala never registered (sessions.registered_rows, the one identity check,
    as the web server asks it). The CLI's record gives the process to look at: for a conversation parked in a background job, the pane's claude that parked it."""
    from sala_web import sessions as S
    rows = [r for r in _records(reg) if isinstance(r.get("pid"), int)]
    host = next((r for r in rows if r.get("sessionId") == sid), {})
    for pane in rows:
        parked = pane.get("parkedJobId")
        if isinstance(parked, str) and parked and pane.get("tmux"):
            job = S.job_row(parked, rows, pane["pid"])
            if job is not None and job.get("sessionId") == sid:
                host = pane
    s = S.Session(pid=host.get("pid", 0), session_id=sid, name=str(host.get("name") or ""), cwd="", status="", tmux=str(host.get("tmux") or ""))
    row = S.registered_rows([s], S.load_registry_rows(Path(state) / "sessions.json"), S.own_pane_check(Path(reg)))[0]
    return row if row is not None and isinstance(row.get("name"), str) and row["name"] else None


def run(verb: str) -> None:
    sys.path.insert(0, os.path.join(ROOT, "web", "src"))
    from sala_web import chatstore as CS
    from sala_web import tz
    d = json.load(sys.stdin)
    sid = d.get("session_id") if isinstance(d, dict) else None
    if not isinstance(sid, str) or not sid or "/" in sid or sid.startswith("."):
        return
    state = os.environ.get("SALA_STATE_DIR", "")
    row = registered(state, os.environ.get("SALA_REG_DIR", ""), sid) if state else None
    if row is None:
        return
    name = row["name"]
    try:
        zone = tz.zone()
    except Exception:      # noqa: BLE001 - no zone is the process's own: the day is still written
        zone = None
    if not CS.enabled():
        CS.note_off(Path(state), name, prompting=verb == "prompt")      # no line is written; only that the chat session wrote the old way
        return
    if verb == "stop":
        if d.get("stop_hook_active") is True:
            CS.void_last(Path(state), name, zone)
        bg = sum(len(d[k]) for k in ("background_tasks", "session_crons") if isinstance(d.get(k), list))
        CS.write_reply(Path(state), name, d.get("last_assistant_message"), bg, zone, continued=d.get("stop_hook_active") is True)
        CS.write_turn_end(Path(state), name, bg, zone, continued=d.get("stop_hook_active") is True)      # every Stop: the turn is over (the wheel reads this), reply or not
        tp = d.get("transcript_path")
        if d.get("stop_hook_active") is not True and isinstance(tp, str) and tp:      # once a turn: the owed scheduled message, refused, is not set aside
            if reason := CS.briefing_left(Path(state), name, Path(tp)):
                print(json.dumps({"decision": "block", "reason": reason}))
    elif verb == "prompt":
        CS.write_input(Path(state), name, d.get("prompt"), "hook-prompt", zone)
        CS.mark_if_chat(Path(state), name)


def main() -> int:
    try:
        if len(sys.argv) == 2 and sys.argv[1] in ("stop", "prompt"):
            run(sys.argv[1])
    except BaseException as e:      # noqa: BLE001 - a hook never fails a turn
        print(f"chat store: {type(e).__name__}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
