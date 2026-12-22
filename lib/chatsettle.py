"""`sala chat settle <record id> <message id>`: close one open promise record by naming the reply that answered it and that the chat has shown.
`sala chat remove <record id>` (here `--remove <record id>`): take that row off the panel because the owner asked for it.

The rules are web/src/sala_web/promises.py `settle` and `remove`. Exit 1: refused, nothing changed, with the reason; exit 2: a wrong call."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def transcripts_of(state: Path, record_id: str) -> list[str]:
    """The conversation files of the session that made the record, the current one first: where a reply the log names by its transcript id is looked up."""
    sys.path.insert(0, str(HERE))
    import sessions
    from sala_web import chatstore, promises, sessionref
    rec = next((r for r in promises.all_records(state) if r["id"] == record_id), None) or {}
    rows = chatstore._registry_rows(state)
    row = sessionref.find(rows, str(rec.get("sid") or "")) or sessionref.find(rows, str(rec.get("session") or "")) or {}
    projects = os.environ.get("SALA_PROJECTS") or os.path.expanduser("~/.claude/projects")
    files = (sessions.transcript_file(projects, str(t.get("id") or "")) for t in reversed(row.get("transcripts") or []))
    return [f for f in files if f]


def main(argv: list[str]) -> int:
    removing = argv[:1] == ["--remove"]
    ids = argv[1:] if removing else argv
    if len(ids) != (1 if removing else 2) or any(i.startswith("-") or not i for i in ids):
        print("usage: sala chat remove <record id>" if removing else "usage: sala chat settle <record id> <message id>", file=sys.stderr)
        return 2
    state = os.environ.get("SALA_STATE_DIR") or ""
    if not state:
        print("sala chat: SALA_STATE_DIR is not set", file=sys.stderr)
        return 2
    sys.path.insert(0, str(HERE.parent / "web" / "src"))
    from sala_web import promises
    now = int(time.time() * 1000)
    if removing:
        why = promises.remove(Path(state), ids[0], now)
    else:
        why = promises.settle(Path(state), ids[0], ids[1], now, transcripts_of(Path(state), ids[0]))
    if why:
        print(f"sala chat {'remove' if removing else 'settle'}: refused: {why}", file=sys.stderr)
        return 1
    print(f"removed {ids[0]}" if removing else f"closed {ids[0]} by {ids[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
