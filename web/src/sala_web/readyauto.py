"""A "Reply ready" row of the chat session is sent to the session by sala itself, with no tap.

The owner's tap on a ready row sends the session a turn (outbox.READY_TAP, tapReady in static/app.js, `POST /api/outbox/<name>` with `reply`
{text, at, ready}); the session answers it from live reads and the row leaves the list once the session has read the turn. This module is the
decision of doing the same by itself: which row, when. The delivery is the tap's own (app.py `_ready_auto_tick` calls the outbox path the tap
uses, with the text `outbox.ready_tap_text` makes), so the session gets the same words and the row leaves the same way.

THE RULES (`pick`), in the order they are asked:
  - one row at a time, oldest ready first: no row is sent while a tap's turn (the owner's or this module's) is still waiting to be read;
  - exactly once per row: a row is identified by `row_key` (its ready time, its time and its text); a row whose key the marker file holds is never
    sent, whatever became of the turn (a cancelled or failed one is not sent again either: the row is then a plain ready row for the owner's tap);
  - a row that already has a turn of the outbox, in any state (the owner tapped it), counts as sent and is marked, never sent again;
  - a row that became ready before the marker file was made (the first cycle of this feature on this machine) is left for the owner's tap, so
    that switching it on does not send the whole old list;
  - the row is sent only while the session is idle (the caller's check: the session is live, has its pane, and runs no turn and no dialog).

THE MARKER FILE, `<state dir>/ready-auto.json`: {"since": <epoch s>, "sent": {<row_key>: <epoch s>}}, written whole to a temporary file and renamed
into place, so a restart or a second cycle reads what the first one wrote. A key stays 14 days (a row that old has long left the list), at most MAX_KEYS.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

KEEP_S = 14 * 86400
MAX_KEYS = 500


def row_key(row: dict) -> str:
    """The identity of a ready row: the same on every poll of the same row, another for another line or another ready time."""
    digest = hashlib.sha256(str(row.get("text", "")).encode("utf-8")).hexdigest()[:16]
    return f"{row.get('ready')}:{row.get('at')}:{digest}"


class Marker:
    """The rows already sent, on disk. Read whole on every call (a few lines; the file is written by this process only)."""

    def __init__(self, path: Path, clock=time.time):
        self.path, self._clock = path, clock
        self._mem: set[str] = set()   # what this process marked: a marker that cannot be written still stops a second send until a restart

    def _read(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = None
        if not isinstance(d, dict) or not isinstance(d.get("sent"), dict) or isinstance(d.get("since"), bool) or not isinstance(d.get("since"), (int, float)):
            d = {"since": int(self._clock()), "sent": {}}
            self._write(d)
        return d

    def _write(self, d: dict) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, self.path)
        except OSError:
            pass   # not kept on disk: `_mem` still holds it for this run

    def since(self) -> float:
        return self._read()["since"]

    def has(self, key: str) -> bool:
        return key in self._mem or key in self._read()["sent"]

    def mark(self, key: str) -> None:
        self._mem.add(key)
        d = self._read()
        now = self._clock()
        sent = {k: t for k, t in d["sent"].items() if isinstance(t, (int, float)) and now - t < KEEP_S}
        sent[key] = int(now)
        if len(sent) > MAX_KEYS:
            sent = dict(sorted(sent.items(), key=lambda kv: kv[1])[-MAX_KEYS:])
        d["sent"] = sent
        self._write(d)


def pick(rows: list[dict], marker: Marker, tapped: set[tuple[str, int]], waiting: bool) -> tuple[dict | None, list[str]]:
    """(the row to send now or None, the keys of rows that already have a turn and are to be marked). `rows`: the chat's ready rows (`ready` in the
    row), `tapped`: the (text, at) of every row the outbox holds a tap's turn for, in any state, `waiting`: whether a tap's turn still waits to be read."""
    since = marker.since()
    mark = []
    todo = []
    for r in sorted((r for r in rows if isinstance(r.get("ready"), int)), key=lambda r: (r["ready"], r.get("at") or 0, str(r.get("text")))):
        key = row_key(r)
        if marker.has(key):
            continue
        if (r.get("text"), r.get("at")) in tapped:
            mark.append(key)
            continue
        if r["ready"] < since:
            continue
        todo.append(r)
    return (None if waiting or not todo else todo[0]), mark
