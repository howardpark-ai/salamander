"""Whether `salamander move` has a session on its way off this machine: lib/move.sh keeps `<state
dir>/moves/<name>/journal` from before it touches the session until the move is done or undone. A message taken here
in that time would stay in this machine's outbox after the session had gone, so it is refused and the page keeps its
text. Standard library only (tests/move.sh imports this file alone)."""
from __future__ import annotations

from pathlib import Path


def why(state_dir: Path | str, name: str) -> str | None:
    if not (Path(state_dir) / "moves" / name / "journal").exists():
        return None
    return (f"'{name}' is moving to another machine, so the message was not sent: send it there once the move is done "
            f"(a move that stopped half way: salamander move --settle {name})")
