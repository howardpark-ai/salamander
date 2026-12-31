"""What the server itself words or trims for a view whose data it does not hold yet (SALA_VIEWS_MOVING, config.py)."""

from __future__ import annotations

from pathlib import Path

from . import pagetitle as PT
from .apphelpers import ui_lang

STATIC = Path(__file__).parent / "static"


def sentence(prefs_path: Path) -> str:
    """The one sentence, in the page's saved language: for the answers the server words itself."""
    return PT.words(STATIC, ui_lang(prefs_path))["moving.note"]


def only_here(out: dict, here: str) -> dict:
    """The job list without what is another machine's: its rows, its copies of a row and its machine line."""
    jobs = []
    for row in out["jobs"]:
        copies = [c for c in row.get("copies") or [] if c["machine"] == here]
        if row["machine"] == here:
            jobs.append({**row, **({"copies": copies, "machines": [here]} if copies else {})})
    return {**out, "jobs": jobs, "machines": [m for m in out["machines"] if m.get("machine") == here]}
