"""Said-vouch: sala tells the board which words of a front agent's transcript the owner typed himself.

The board lets a front agent's relay of the owner's words lift a wait only when the words are proven human-typed. The board cannot read a transcript; sala
can. So this task reads each front agent's transcript as it grows and, for a NEW message the owner typed (chatturns.classify_user says `by: human`: not sala's own
line, a peer's, a task notice, a hook's or an sdk prompt), posts it to the board:

  POST <board>/client/said-vouch   Authorization: Bearer <sala's pass>   {"sender": "sala", "agent": <front agent>, "text": <the message>, "ts": <epoch seconds>}

The pass is the one formpass.py trades for (sala's own key, never the machine token: with no pass nothing is sent). The message goes only to the address sala's other board calls use
(the client.url file). The text is the owner's words: it is never written to a log or to the state file.

What is vouched. A message of at most TEXT_MAX characters and at least TEXT_MIN characters that are not whitespace, not older than MAX_AGE_S (the board keeps a
vouch 15 minutes), and not a `!` shell command. The text is what classify_user returns (system reminders and paste markers taken off, the ends trimmed: the board
squeezes whitespace itself) and `ts` is the message's own time, never later than now.

Where it reads. Per front agent (the roles map says `front`, a Slack agent left out; the list is read on every cycle) the transcript is statted each CYCLE_S; only a file that grew is
read, from the byte offset kept for it, whole lines only (a line still being written waits). A transcript first seen reads its last FIRST_WINDOW bytes and vouches nothing
older than MAX_AGE_S. The state file ($XDG_STATE_HOME/salamander/said-vouch.json) holds, per agent, the transcript's file name, the byte offset read up to and
the last uuids vouched: ids and offsets only, so a restart does not replay (a message vouched twice is harmless to the board: same id).

When it fails. A 404 (the board has no such endpoint yet), a 5xx, a network error or no pass: the offset stays before that message and the task waits BACKOFF_FIRST_S, doubling to
BACKOFF_MAX_S, then tries again; a 401 or 403 is first sent once more with a new pass, and backs off the same way if that is refused too; a 400 skips that one message alone (the board will never take it; no wait, the rest goes on in the same cycle). One log line per cause (the status
alone) until a call succeeds. Nothing here raises into the web service or runs on its event loop.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Callable

from . import board as B
from . import chatturns as CT
from . import formpass as FP
from . import projpick as PP
from . import transcript as TR
from .sessionref import board_lead
from .sessions import role_entry, roles_by_id

log = logging.getLogger("sala_web.vouch")

SENDER = "sala"                  # the key's label (lib/stackshot_key.py LABEL): the board accepts `sala` and `sala-...`
FILE_NAME = "said-vouch.json"
FORMAT_VERSION = 1
TEXT_MAX = 4000
TEXT_MIN = 8                     # characters that are not whitespace
MAX_AGE_S = 15 * 60              # the board keeps a vouch this long; an older message is not worth a call
CYCLE_S = 4.0                    # how often the transcripts are statted
FIRST_WINDOW = 2 << 20           # a transcript seen the first time is read from this far back
READ_MAX = 8 << 20               # the most one read takes in (a restart after a long stop skips the older part: it is past MAX_AGE_S anyway)
UUIDS_KEEP = 50
BACKOFF_FIRST_S = 30.0
BACKOFF_MAX_S = 600.0
TIMEOUT = 15.0
STATE_AGENTS_MAX = 200
SAVE_EVERY_S = 60.0

Target = tuple[str, Path]        # (a front agent's name, its transcript)


def eligible(text: str) -> bool:
    """Whether a message's text may be vouched: at most TEXT_MAX characters, at least TEXT_MIN that are not whitespace."""
    return len(text) <= TEXT_MAX and sum(1 for c in text if not c.isspace()) >= TEXT_MIN


def make_poster(url_path: Path) -> Callable[[dict], int]:
    """The call, blocking: body -> the board's HTTP status, 0 when it was not reached, -1 when there is no address or no pass. Never raises; nothing it returns
    or logs carries the pass, the address or the text."""

    def post(body: dict) -> int:
        try:
            base = B.read_url(url_path)
        except B.ConfigError:
            return -1
        pw = FP.form_pass(base)
        if not pw:
            return -1                       # sala's own pass or nothing: the machine token is not what this call takes
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        rep = PP._send(f"{base}/client/said-vouch", "POST", pw, data, TIMEOUT)
        if rep.status in (401, 403):
            FP.forget(base)                 # a restart of the board ends every pass: trade a new one and send the same body once more, now
            pw = FP.form_pass(base)
            if pw:                          # none traded: the refusal stands
                rep = PP._send(f"{base}/client/said-vouch", "POST", pw, data, TIMEOUT)
        return rep.status

    return post


class Vouching:
    """The state and the rules; `cycle` is one pass over the front agents' transcripts (blocking: run it in a thread)."""

    def __init__(self, state_path: Path, post: Callable[[dict], int], now: Callable[[], float] = time.time, mono: Callable[[], float] = time.monotonic):
        self.state_path, self.post, self.now, self.mono = state_path, post, now, mono
        self._state: dict[str, dict] | None = None
        self.delay = 0.0              # the current back-off, 0 = none
        self.wait_until = 0.0         # monotonic time before which nothing is posted
        self._saved_at = -1e9
        self.logged: object = None    # the cause of the last line logged; None after a success

    # ── the state file ───────────────────────────────────────────────────────
    def _load(self) -> dict[str, dict]:
        if self._state is None:
            out: dict[str, dict] = {}
            try:
                saved = json.loads(self.state_path.read_text())
                rows = saved.get("agents") if isinstance(saved, dict) else None
                for name, e in (rows.items() if isinstance(rows, dict) else ()):
                    if isinstance(name, str) and isinstance(e, dict) and isinstance(e.get("file"), str) and isinstance(e.get("offset"), int) \
                            and not isinstance(e.get("offset"), bool) and e["offset"] >= 0:
                        uuids = [u for u in e.get("uuids", []) if isinstance(u, str)][-UUIDS_KEEP:] if isinstance(e.get("uuids"), list) else []
                        out[name] = {"file": e["file"], "offset": e["offset"], "uuids": uuids}
            except (OSError, ValueError):
                pass                  # none yet, or unreadable: every transcript is first seen again (the age limit bounds what is vouched)
            self._state = out
        return self._state

    def _save(self) -> None:
        rows = self._load()
        for name in list(rows)[:-STATE_AGENTS_MAX]:
            del rows[name]
        tmp = None
        self._saved_at = self.mono()
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, tmp = tempfile.mkstemp(dir=self.state_path.parent, prefix=".said-vouch-", suffix=".tmp")
            with os.fdopen(fd, "w") as f:
                json.dump({"version": FORMAT_VERSION, "agents": rows}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.state_path)
            tmp = None
        except OSError:
            pass                      # kept in memory; the next change writes again
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass

    # ── failures ─────────────────────────────────────────────────────────────
    def _fail(self, cause: int) -> None:
        self.delay = BACKOFF_FIRST_S if not self.delay else min(self.delay * 2, BACKOFF_MAX_S)
        self.wait_until = self.mono() + self.delay
        if cause != self.logged:
            self.logged = cause
            what = "no pass or no board address" if cause == -1 else "the board was not reached" if cause == 0 else f"the board answered {cause}"
            log.warning("said-vouch: %s; waiting %d s before the next try", what, int(self.delay))

    def _ok(self) -> None:
        self.delay, self.wait_until, self.logged = 0.0, 0.0, None

    # ── reading ──────────────────────────────────────────────────────────────
    def _candidates(self, path: Path, start: int, size: int, mid_line: bool) -> tuple[list[tuple[int, dict]], int]:
        """([(the byte offset after the line, the classified message)] for the whole lines in [start, size) that the owner typed, the offset after the last whole line).
        `mid_line`: `start` may lie inside a line, so the first (partial) line is left out."""
        if size - start > READ_MAX:
            start, mid_line = size - READ_MAX, True
        with path.open("rb") as f:
            f.seek(start)
            raw = f.read(size - start)
        cut = raw.rfind(b"\n")
        if cut < 0:
            return [], start
        raw = raw[:cut + 1]
        pos = start
        out: list[tuple[int, dict]] = []
        for i, p in enumerate(raw.split(b"\n")[:-1]):
            at, pos = pos, pos + len(p) + 1
            if (i == 0 and mid_line) or not p or (b'"user"' not in p and b'"queued_command"' not in p):
                continue
            try:
                d = json.loads(p)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("type") not in ("user", "attachment"):
                continue
            e = CT.classify_user(TR.as_delivered(path, at, d))
            if e is not None and e.get("by") == "human" and not e.get("bang") and e.get("ts") is not None:
                out.append((pos, e))
        return out, start + len(raw)

    # ── one pass ─────────────────────────────────────────────────────────────
    def cycle(self, targets: list[Target]) -> None:
        """Vouch what is new in each target's transcript. Returns at once while backing off."""
        if self.mono() < self.wait_until:
            return
        rows = self._load()
        for name, path in targets:
            try:
                size = path.stat().st_size
            except OSError:
                continue
            e = rows.get(name)
            if e is None or e["file"] != path.name or size < e["offset"]:
                e = rows[name] = {"file": path.name, "offset": max(0, size - FIRST_WINDOW), "uuids": []}
                first = True
                mid = e["offset"] > 0
            else:
                first = mid = False
            if size == e["offset"] and not first:
                continue
            try:
                found, end = self._candidates(path, e["offset"], size, mid)
            except OSError:
                continue
            now = self.now()
            for pos, m in found:
                key = m["uuid"] or f"@{pos}"          # a message with no uuid is told apart by its offset; an empty uuid is never kept
                if key in e["uuids"]:
                    continue
                ts = m["ts"] // 1000
                if now - ts > MAX_AGE_S or not eligible(m["text"]):
                    continue
                status = self.post({"sender": SENDER, "agent": name, "text": m["text"], "ts": min(ts, int(now))})
                if 200 <= status < 300:
                    self._ok()
                    e["uuids"] = (e["uuids"] + [key])[-UUIDS_KEEP:]
                    e["offset"] = pos
                    self._save()
                    continue
                if status == 400:     # the board will never take this one: skip it alone (no back-off; the other messages and agents go on)
                    log.warning("said-vouch: the board answered 400 for a message of %s; skipped", name)
                    e["uuids"] = (e["uuids"] + [key])[-UUIDS_KEEP:]
                    e["offset"] = pos
                    self._save()
                    continue
                self._fail(status)
                self._save()
                return
            if end != e["offset"]:
                e["offset"] = end
                if self.mono() - self._saved_at > SAVE_EVERY_S:
                    self._save()      # an offset that moved with nothing vouched is kept at most this often; a restart rereads from the older one, the uuids and the age limit keep it from replaying


def front_targets(sessions, roles: dict, path_of: Callable[[object], Path | None],
                  roster: dict | None = None) -> list[Target]:
    """(name, transcript) for each live front agent: the roles map says `front` (by the session's id; by its name only
    for an entry with no id). One session is taken without a map entry: the board's own front agent on no project
    (`roster`: its name is the board's front setting and its entry carries the front flag; no map entry has its name)
    whose registry row says front. A Slack agent (the owner reads it in Slack) is left out. `path_of(session)` finds
    the transcript."""
    out: list[Target] = []
    by_id = roles_by_id(roles)
    for s in sessions:
        e = role_entry(s, roles, by_id)
        front = e.get("role") == "front"
        if roster and not e and s.name not in roles and getattr(s, "row_role", None) == "front":
            front = board_lead(roster, s.name) == s.name and roster["agents"][s.name].get("front") is True
        if not front or s.surface == "slack" or e.get("surface") == "slack":
            continue
        path = path_of(s)
        if path:
            out.append((s.name, path))
    return out
