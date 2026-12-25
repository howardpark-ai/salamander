"""The read markers as they lie on disk (unread.ReadState writes them), for a process that has no web packages: `sala chat send` reads them with the standard
library only."""

from __future__ import annotations

import json
from pathlib import Path

from . import chatstore as CS

FILE_NAME = "read-state.json"


def rows(path: Path) -> dict[str, dict]:
    """{session key: its row} of the file at `path`; {} with no file, or one that cannot be read (every session is then on first sight again)."""
    out: dict[str, dict] = {}
    try:
        saved = json.loads(path.read_text())
        kept = saved.get("sessions") if isinstance(saved, dict) else None
        for name, e in (kept.items() if isinstance(kept, dict) else ()):
            if isinstance(name, str) and isinstance(e, dict) and isinstance(e.get("read"), (int, float)) \
                    and not isinstance(e.get("read"), bool):
                seen = e.get("seen")
                out[name] = {"read": int(e["read"]), "seen": int(seen) if isinstance(seen, (int, float)) else 0, **({"store": True} if e.get("store") is True else {})}
    except (OSError, ValueError):
        pass   # no file yet, or an unreadable one: never a flood of chips
    return out


def marker(web_state_dir: Path, root: Path, name: str) -> int | None:
    """The time (epoch ms) up to which the owner has read session `name` (`root`: sala's state folder), None when no marker was ever made. The file is read,
    never written."""
    row = CS._writer_row(root, name)
    kept = rows(Path(web_state_dir) / FILE_NAME)
    got = [kept[k]["read"] for k in ((row or {}).get("id"), name) if isinstance(k, str) and k in kept]
    return max(got, default=None)
