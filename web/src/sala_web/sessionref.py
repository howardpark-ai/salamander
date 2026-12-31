"""A session's address that outlives a rename or a retire: GET /api/resolve/<ref> (routes_reads.py) and the page's /s/<ref>.

`ref` is a session's permanent registry id, a unique id prefix of 8 or more hex characters, a name, or an alias (a name the session had). The kinds are
tried in that order, as `resolve()` in lib/sessions.py does, and the first that matches anything decides. Several rows matching: the live one wins,
else the one retired last. Read-only: the registry file, the archive of copied chats (retired.py) and the project record are only read, and only the fields of `answer` leave the server.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

from . import retired as RT
from . import sessions as S

HEX_PREFIX = re.compile(r"[0-9a-f-]{8,}")   # as lib/sessions.py `_hex_prefix`: a prefix may reach past the first dash


def names_id(agent_id: str, ref: str) -> bool:
    """Whether `ref` addresses the id itself (find's rule: the whole id, or a hex prefix of 8 or more characters), not a name."""
    return bool(agent_id) and (ref == agent_id or (HEX_PREFIX.fullmatch(ref) is not None and agent_id.startswith(ref)))


def _pick(found: list[dict]) -> dict:
    live = [r for r in found if r.get("state") != "retired"]
    if live:
        return sorted(live, key=lambda r: (r.get("created") or "", r["id"]))[0]
    return sorted(found, key=lambda r: (r.get("retired_at") or "", r["id"]))[-1]


def find(rows: list[dict], ref: str) -> dict | None:
    """The row `ref` names. A row of the archive of copied chats (`archived`, retired.py) gives way to a row that is not
    retired: it neither wins over that one's former name nor makes its id prefix name two."""
    found = _find(rows, ref)
    if (found is None or found.get("archived")) and any(r.get("archived") for r in rows):
        return _find([r for r in rows if r.get("state") != "retired"], ref) or found
    return found


def _find(rows: list[dict], ref: str) -> dict | None:
    ref = (ref or "").strip()
    if not ref:
        return None
    found = [r for r in rows if r["id"] == ref]
    if not found and HEX_PREFIX.fullmatch(ref):
        found = [r for r in rows if r["id"].startswith(ref)]
        if len(found) != 1:
            found = []   # a prefix that names two sessions names none
    if not found:
        found = [r for r in rows if r.get("name") == ref]
    if not found:
        found = [r for r in rows if ref in (r.get("aliases") or [])]
    return _pick(found) if found else None


def id_of(registry: Path, ref: str) -> str:
    """The registry id of the session `ref` names (`find`'s rule), or "" when the registry has no such row. Read-only."""
    row = find(S.load_registry_rows(registry), ref)
    return row["id"] if row else ""


def pick(sessions: list, ref: str):
    """The session among `sessions` (objects with `name` and `agent_id`) that `ref` names: the one whose id it addresses (`names_id`; a prefix that fits two
    sessions fits none), else the one with that name. None when neither fits."""
    by_id = [x for x in sessions if names_id(getattr(x, "agent_id", None) or "", ref)]
    if len(by_id) == 1:
        return by_id[0]
    return next((x for x in sessions if x.name == ref), None)


def is_ref(s, ref: str) -> bool:
    """Whether the session `s` (an object with `name` and `agent_id`) is the one `ref` names: by its id first (`names_id`), else by its name. An empty `ref` names none.
    The test for a setting that holds a session's id or its name (SALA_CHAT_SESSION)."""
    return bool(ref) and (names_id(getattr(s, "agent_id", None) or "", ref) or bool(s.name) and s.name == ref)


def may_be_chat(s, ref: str) -> bool:
    """is_ref, and also `ref` as a former name or the conversation id of `s`. For whether a ! / # & line of `s` may run:
    in doubt the session is the chat."""
    return is_ref(s, ref) or bool(ref) and (ref in (getattr(s, "aliases", None) or ())
                                            or ref == getattr(s, "session_id", None))


def name_in(name: str, refs) -> bool:
    """Whether one of `refs` is the session name `name` (is_ref on the name alone: no id or id prefix matches)."""
    return any(is_ref(SimpleNamespace(name=name), ref) for ref in refs)


def lead_of(record: Path, key) -> str | None:
    """The front session of the project whose page key is `key`, from stackshot's project record (projects.json, schema 1); None for no record,
    no such project or no front session. With several, the one ending in -main, else the first by name."""
    if not key:
        return None
    try:
        with open(record, encoding="utf-8") as f:
            projects = (json.load(f) or {}).get("projects")
    except (OSError, ValueError, AttributeError):
        return None
    for p in (projects.values() if isinstance(projects, dict) else projects if isinstance(projects, list) else []):
        if not isinstance(p, dict) or p.get("key") != key or not isinstance(p.get("agents"), dict):
            continue
        fronts = sorted(n for n, a in p["agents"].items() if isinstance(a, dict) and a.get("front") is True)
        return next((n for n in fronts if n.endswith("-main")), fronts[0] if fronts else None)
    return None


def board_lead(roles: dict, rows: list[dict], agent_id: str) -> str | None:
    """The board's front agent, when `agent_id` is one of the board's own two agents on no project
    (sessions.board_pair, matched by registry id); else None. Its name is the one its registry row has now: the roles
    map keeps the name from before a rename until stackshot writes it again. With no row here, the map's name."""
    pair = S.board_pair(roles)
    front = pair.get("front")
    if front is None or agent_id not in [e["id"] for e in pair.values()]:
        return None
    return next((r.get("name") for r in rows if r["id"] == front["id"]), None) or front["name"]


def answer(registry: Path, record: Path, ref: str, roles: dict | None = None) -> dict:
    rows = RT.rows(registry.parent)   # the registry's, and the archive of copied chats' beside it
    row = find(rows, ref)
    if row is None:
        return {"found": False}
    lead = lead_of(record, row.get("project")) or board_lead(roles or {}, rows, row["id"])
    return {"found": True, "state": "retired" if row.get("state") == "retired" else "live", "name": row.get("name"), "agentId": row["id"],
            "project": row.get("project"), "role": row.get("role"), "retired_at": row.get("retired_at"), "lead": lead}
