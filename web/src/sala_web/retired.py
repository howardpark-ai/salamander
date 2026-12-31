"""A retired session's conversations: the archive of copied chats beside the registry, and which file holds a
conversation.

The archive is `<sala state>/retired-chats/`: `index.json`, a list of rows with the registry's field names (`id`,
`name`, `aliases`, `project`, `retired_at`, `transcripts`), and `<conversation id>.jsonl` per conversation. It is a
folder of its own because Claude Code deletes old transcripts in its projects folder by age, and sala's usage counts
would count a copy there again. A person or another tool fills it; sala only reads it. """

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

from . import sessions as S
from . import transcript as TR

FOLDER = "retired-chats"
INDEX_BYTES = 20 << 20   # an index larger than this gives no rows
# a conversation id goes into a path: nothing but a UUID
CONVERSATION_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


log = logging.getLogger("sala_web.retired")
_too_large: set[str] = set()   # the indexes already said to be over INDEX_BYTES


def _text(v: object) -> str:
    return v if isinstance(v, str) else ""


def _talks(row: dict) -> list[dict]:
    talks = row.get("transcripts")
    return [t for t in talks if isinstance(t, dict)] if isinstance(talks, list) else []


def load_archive_rows(state_dir: Path) -> list[dict]:
    """The archive's rows, each as a retired registry row marked `archived`; [] when the index is missing, unreadable,
    malformed or over INDEX_BYTES."""
    path = state_dir / FOLDER / "index.json"
    try:
        with open(path, "rb") as f:
            data = f.read(INDEX_BYTES + 1)
        if len(data) > INDEX_BYTES:
            if str(path) not in _too_large:
                _too_large.add(str(path))
                log.warning("%s is over %d bytes: no archived chat is listed", path, INDEX_BYTES)
            return []
        index = json.loads(data.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(index, list):
        return []
    out = []
    for r in index:
        if not isinstance(r, dict) or not _text(r.get("id")):
            continue
        aliases = r.get("aliases")
        out.append(
            {
                "id": r["id"],
                "name": _text(r.get("name")),
                "aliases": [a for a in aliases if isinstance(a, str)] if isinstance(aliases, list) else [],
                "project": _text(r.get("project")),
                "retired_at": _text(r.get("retired_at")) or None,
                "transcripts": _talks(r),
                "state": "retired",
                "archived": True,
            }
        )
    return out


def rows(state_dir: Path, archive: list[dict] | None = None) -> list[dict]:
    """The registry's rows and the archive's, one a session id: the registry's row wins, and a retired one also lists
    the archive's conversations. `archive`: load_archive_rows' answer, where the caller has it."""
    out = {r["id"]: r for r in S.load_registry_rows(state_dir / "sessions.json")}
    for a in load_archive_rows(state_dir) if archive is None else archive:
        r = out.get(a["id"])
        if r is None:
            out[a["id"]] = a
        elif r.get("state") == "retired":
            out[a["id"]] = {**r, "transcripts": a["transcripts"] + _talks(r)}
    return list(out.values())


def conversations(row: dict) -> list[str]:
    """The row's conversation ids, the newest first (by `at`, else the later in the list); an id that is no UUID, or
    one the page never shows (transcript.hidden), is left out."""
    at: dict[str, tuple[str, int]] = {}
    for i, t in enumerate(_talks(row)):
        cid = _text(t.get("id"))
        if CONVERSATION_ID.fullmatch(cid) and not TR.hidden(cid):
            at[cid] = max(at.get(cid, ("", 0)), (_text(t.get("at")), i))
    return sorted(at, key=at.__getitem__, reverse=True)


def _inside(path: Path, folder: Path) -> Path | None:
    """`path` resolved, when it is a readable file that really lies in `folder`."""
    try:
        real = path.resolve(strict=True)
        if real.is_relative_to(folder.resolve()) and real.is_file() and os.access(real, os.R_OK):
            return real
    except (OSError, RuntimeError):
        pass
    return None


def archived(state_dir: Path, cid: str) -> Path | None:
    """The archive's copy of a conversation."""
    if not CONVERSATION_ID.fullmatch(cid) or TR.hidden(cid):
        return None
    folder = state_dir / FOLDER
    return _inside(folder / f"{cid}.jsonl", folder)


def conversation_file(state_dir: Path, projects_dir: Path, cwd: str, cid: str) -> Path | None:
    """The file of a conversation: the archive's copy, else the one in the projects folder."""
    if not CONVERSATION_ID.fullmatch(cid) or TR.hidden(cid):
        return None
    if path := archived(state_dir, cid):
        return path
    try:
        found = TR.transcript_path(projects_dir, cwd, cid)
    except OSError:
        return None
    return _inside(found, projects_dir) if found else None


def catalog(state_dir: Path) -> tuple[list[tuple[dict, str]], set[str]]:
    """((row, conversation id) of every conversation the read-only view serves, the one retired last first: a retired
    row's, less any that a row which is not retired also lists; the ids among them that an archive row lists). No
    conversation file is looked at."""
    archive = load_archive_rows(state_dir)
    every = rows(state_dir, archive)
    taken = {c for r in every if r.get("state") != "retired" for c in conversations(r)}
    retired = sorted(
        (r for r in every if r.get("state") == "retired"), key=lambda r: _text(r.get("retired_at")), reverse=True
    )
    served = [(r, c) for r in retired for c in conversations(r) if c not in taken]
    return served, {c for r in archive for c in conversations(r)}
