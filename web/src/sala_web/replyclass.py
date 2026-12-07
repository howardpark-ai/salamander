"""What the Stop hook recorded about each turn's end: a "pre-answer" (an open strip line or background work was still there) or an "answer".

`sala hook stop` (lib/hook.sh, THE REPLY CLASS) appends one JSON line per turn to <state>/replyclass/<session id>.jsonl:
{"v": 1, "session": str, "at": epoch seconds, "open_lines": int, "background": int, "class": "pre-answer" | "answer"}. This module only reads it.
Nothing in the web app calls it yet (stage G1 of the answer gate). A missing or damaged file reads as no record, never as an error.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

CLASSES = ("pre-answer", "answer")


def _folder() -> Path:
    v = os.environ.get("XDG_STATE_HOME")
    return (Path(v) if v else Path.home() / ".local" / "state") / "salamander" / "replyclass"


def records(session_id: str, folder: Path | None = None) -> list[dict]:
    """The session's records, oldest first. A line that is not a record of the shape above is skipped."""
    if not isinstance(session_id, str) or not session_id or "/" in session_id or session_id.startswith("."):
        return []
    try:
        text = ((folder or _folder()) / f"{session_id}.jsonl").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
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
