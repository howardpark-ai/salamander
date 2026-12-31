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


def vm_of(sleep_dir: Path | str, uuid: str) -> str | None:
    """The VM a sleeping conversation was put to sleep for (`sala op sleep --only NAME --for-move VM`, lib/common.sh,
    THE MOVE MARK), or None. Such a sleeper is never woken for a message here."""
    try:
        return Path(f"{sleep_dir}.moving", uuid).read_text().strip() or None
    except OSError:
        return None
