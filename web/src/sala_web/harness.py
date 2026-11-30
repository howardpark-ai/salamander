"""The Harness page (GET /api/harness): the rules sessions must follow and the harness (a hook, a scheduled job, an audit, or only
text) that enforces each, read from one JSON file another program writes. Nothing is written and nothing is asked of any
machine; the file is small, so it is parsed again on each request, never cached.

The file (docs/harness-catalog.md has the same description):

  {"generated_at": "<ISO-8601 UTC>",
   "rows": [{"harness": str,        a file:line or a job name
             "rule": str,           what it enforces, one line
             "kind": str,           mod | hook | tool | server-check | job | skill | rulebook (any other word is shown as written)
             "is_code": bool,       true when code enforces the rule: the Code chip; false: the Text chip. Absent: in neither chip
             "lead": str | null,    the lead session of the project that holds it; null or missing = none given
             "where": str,          where it lives
             "strength": "block" | "notify" | "report" | "text-only",
             "virtues": {"strength": str, "token": str, "speed": str, "compute": str, "availability": str,
                                  "coherence": str}}]}   (short values, such as "0"; coherence: the harnesses agree with one another)

Extra keys, in the file or in a row, are ignored. A row without a harness or without a rule is dropped and counted ("skipped").
A kind or strength this page does not know is kept as it was given (the page shows it as it is). A missing "virtues" object (or a
missing or non-text member of it) gives blank values, never an error; a number is kept as its text. Every value is cut to LIMIT
characters. A missing, unreadable, too big or malformed file gives "ok": false and a "reason" in plain words, never an exception.

Where the file is: $SALA_HARNESS_CATALOG (also a line in sala's config file), else DEFAULT_PATH in the home folder.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAX_BYTES = 2_000_000   # a catalog is a few hundred short rows; anything bigger is not one
MAX_ROWS = 5000
LIMIT = 600
DEFAULT_PATH = Path("~/.local/share/sala/harness-catalog.json")
STRENGTHS = ("block", "notify", "report", "text-only")
VIRTUES = ("strength", "token", "speed", "compute", "availability", "coherence")


def default_path(configured: str = "") -> Path:
    """The catalog's path: the setting when it is set, else DEFAULT_PATH under the home folder."""
    return Path(configured).expanduser() if configured.strip() else DEFAULT_PATH.expanduser()


def _text(v: Any) -> str:
    if isinstance(v, bool):
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    return v.strip()[:LIMIT] if isinstance(v, str) else ""


def _row(r: Any) -> dict | None:
    if not isinstance(r, dict):
        return None
    harness = r.get("harness").strip()[:LIMIT] if isinstance(r.get("harness"), str) else ""
    rule = r.get("rule").strip()[:LIMIT] if isinstance(r.get("rule"), str) else ""
    if not harness or not rule:
        return None
    v = r.get("virtues") if isinstance(r.get("virtues"), dict) else {}
    lead = r.get("lead").strip()[:LIMIT] if isinstance(r.get("lead"), str) else ""
    return {"harness": harness, "rule": rule, "kind": _text(r.get("kind")),
            "is_code": r["is_code"] if isinstance(r.get("is_code"), bool) else None,
            "lead": lead or None, "where": _text(r.get("where")), "strength": _text(r.get("strength")),
            "virtues": {k: _text(v.get(k)) for k in VIRTUES}}


def load(path: Path) -> dict:
    """The catalog as {"ok", "path", "generated_at", "rows", "skipped"} plus a "reason" when ok is false."""
    out: dict = {"ok": False, "path": str(path), "generated_at": None, "rows": [], "skipped": 0}
    try:
        if path.stat().st_size > MAX_BYTES:
            out["reason"] = "the catalog file is too big to be one"
            return out
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        out["reason"] = "no catalog file yet"
        return out
    except OSError:
        out["reason"] = "the catalog file cannot be read"
        return out
    except (ValueError, RecursionError):   # RecursionError: a file of 100000 nested [ is no catalog
        out["reason"] = "the catalog file is not valid JSON"
        return out
    if not isinstance(data, dict) or not isinstance(data.get("rows"), list):
        out["reason"] = "the catalog file has no list of rows"
        return out
    rows = [_row(r) for r in data["rows"][:MAX_ROWS]]
    out["rows"] = [r for r in rows if r]
    out["skipped"] = len(data["rows"]) - len(out["rows"])
    out["generated_at"] = _text(data.get("generated_at")) or None
    out["ok"] = True
    return out


def collect(path_setting: str = "") -> dict:
    return load(default_path(path_setting))


__all__ = ["load", "collect", "default_path", "DEFAULT_PATH", "STRENGTHS", "VIRTUES"]
