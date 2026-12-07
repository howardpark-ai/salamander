"""What the Stop hook recorded about each turn's end: a "pre-answer" (an open strip line or background work was still there) or an "answer".

`sala hook stop` (lib/hook.sh, THE REPLY CLASS) appends one JSON line per turn to <state>/replyclass/<session id>.jsonl:
{"v": 1, "session": str, "at": epoch seconds, "open_lines": int, "background": int, "class": "pre-answer" | "answer"}. This module only reads it.
readyauto.py asks it for the answer gate. A missing or damaged file reads as no record, never as an error.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

CLASSES = ("pre-answer", "answer")
TAIL_BYTES = 256 * 1024


def _folder() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return (Path(v) if v else Path.home() / ".local" / "state") / "salamander" / "replyclass"


def records(session_id: str, folder: Path | None = None) -> list[dict]:
    """The session's records, oldest first. A line that is not a record of the shape above is skipped."""
    if not isinstance(session_id, str) or not session_id or "/" in session_id or session_id.startswith("."):
        return []
    try:
        with open((folder or _folder()) / f"{session_id}.jsonl", "rb") as f:   # the tail only (the hook keeps a file short; an older, longer one is not read whole); a bad byte spoils its line alone
            cut = max(0, f.seek(0, 2) - TAIL_BYTES)
            f.seek(cut)
            raw = f.read()
    except OSError:
        return []
    text = raw.decode("utf-8", "replace")
    if cut:
        text = text.split("\n", 1)[-1]   # the first line of a tail may be cut in half
    out = []
    for line in text.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if (isinstance(r, dict) and r.get("class") in CLASSES and isinstance(r.get("at"), int) and not isinstance(r.get("at"), bool)
                and isinstance(r.get("open_lines"), int) and isinstance(r.get("background"), int)):
            out.append(r)
    out.sort(key=lambda r: r["at"])
    return out


def last_at_or_before(session_id: str, at: float, folder: Path | None = None) -> dict | None:
    """The newest record of the session with `at` (epoch seconds) at or before the given time; None when there is none."""
    best = None
    for r in records(session_id, folder):
        if r["at"] <= at:
            best = r
    return best


def first_at_or_after(session_id: str, at: float, within: float, folder: Path | None = None) -> dict | None:
    """The oldest record of the session with `at` (epoch seconds) from the given time up to `within` seconds later; None when there is none. The hook writes a
    turn's record when the turn ends, so the record of a reply is the first one at or after the reply's time, never the one before it."""
    for r in records(session_id, folder):
        if at <= r["at"] <= at + within:
            return r
    return None
