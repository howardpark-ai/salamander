"""Whether a session is a throwaway, the only kind whose lines the test mark may hide (chatstore.py, LINES A TEST SENT).

The definition is not here: it is what `sala op retire` takes with no words (lib/op.sh), asked through
lib/throwaway-check.sh. Anything that cannot be determined is no throwaway."""

from __future__ import annotations

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "lib" / "throwaway-check.sh"
TIMEOUT = 60


def check(name: str, pane: str = "", socket: str = "") -> tuple[str, str]:
    """(the registry row's id, "") for a throwaway, else ("", why not). `pane`: it must be in `name`'s tmux session."""
    try:
        p = subprocess.run(["bash", str(SCRIPT), name, pane, socket], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return "", f"the check did not run ({type(e).__name__})"
    said = p.stdout.strip().splitlines()
    if p.returncode == 0 and said:
        return said[-1], ""
    return "", said[-1] if said else "the check failed"
