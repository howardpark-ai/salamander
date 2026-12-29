"""A second machine's sessions, read-only: their rows in the Agents list and their conversations, read over SSH with a
key that machine restricts to remoteread.py. Off unless SALA_REMOTE_HOST, SALA_REMOTE_USER and SALA_REMOTE_KEY (the
private key's path) are all set; SALA_REMOTE_LABEL names the machine on the page (default: the host).

A remote row is keyed `<label>:<session id>`. No session name here holds a ":" and no remote row has a pid, so every
route that acts on a session finds nothing for one.

The list never waits on SSH: it gets the last answer, and an old one is read again behind it. Each read is one log line
(kind, outcome, duration), never its content."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import NamedTuple

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import outbox as OB
from . import sessions as S
from . import transcript as TR
from .appconst import TAIL_N
from .apphelpers import _err
from .config import Settings, sala_setting

log = logging.getLogger("sala_web")

LIST_EVERY = 10.0      # an older list answer is read again, behind the request that found it
LIST_KEEP = 600.0      # how long the last good list stays up while the machine does not answer
LIST_TIMEOUT = 8.0
READ_TIMEOUT = 20.0
CONNECT_TIMEOUT = 5
_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,252}")   # a host or a user: never an ssh option
_LABEL = re.compile(r"[A-Za-z0-9._-]{1,63}")


class Target(NamedTuple):
    host: str
    user: str
    key: str
    label: str


def target() -> Target | None:
    """The configured second machine, or None: the feature is off."""
    host, user, key = (sala_setting(f"SALA_REMOTE_{w}") for w in ("HOST", "USER", "KEY"))
    label = sala_setting("SALA_REMOTE_LABEL") or host
    if not (_WORD.fullmatch(host) and _WORD.fullmatch(user) and _LABEL.fullmatch(label) and key):
        return None
    return Target(host, user, os.path.expanduser(key), label)


def _text(v: object) -> str | None:
    return v if isinstance(v, str) and v else None


def _session(x: object) -> dict | None:
    """One row of the far side's list, its fields checked; None for one that is not a session."""
    if not isinstance(x, dict):
        return None
    sid, name = x.get("sessionId"), x.get("name")
    if not (isinstance(sid, str) and TR.UUID_RE.fullmatch(sid) and isinstance(name, str) and name):
        return None
    optional = {k: _text(x.get(k)) for k in ("lane", "sleeping", "model", "effort")}
    return {"sessionId": sid, "name": name[:200], "status": _text(x.get("status")) or "", **optional}


def _without_images(msgs: list) -> list[dict]:
    """The messages without their pictures: an image's address is read from this machine's disk, not the file's."""
    out = []
    for m in msgs:
        if not isinstance(m, dict) or not isinstance(m.get("blocks"), list):
            continue
        blocks = []
        for b in m["blocks"]:
            if not isinstance(b, dict) or b.get("kind") in ("image", "file_image"):
                continue
            b = {k: v for k, v in b.items() if k != "localImages"}
            if "images" in b:
                b["images"] = []
            blocks.append(b)
        out.append({**m, "blocks": blocks})
    return out


class Remote:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._reset(None)

    def _reset(self, t: Target | None) -> None:
        self._target = t
        self._sessions: list[dict] | None = None
        self._good = self._tried = 0.0
        self._task: asyncio.Task | None = None

    async def _ask(self, t: Target, command: str, seconds: float) -> dict | None:
        """The far side's answer to one of its two reads, or None."""
        argv = [*self.settings.ssh_cmd, "-F", "/dev/null", "-T", "-i", t.key, "-l", t.user,
                "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=yes", "-o", f"ConnectTimeout={CONNECT_TIMEOUT}",
                "-o", "ClearAllForwardings=yes", "--", t.host, command]
        began, outcome, answer, proc = time.monotonic(), "error", None, None
        try:
            pipe, null = asyncio.subprocess.PIPE, asyncio.subprocess.DEVNULL
            proc = await asyncio.create_subprocess_exec(*argv, stdin=null, stdout=pipe, stderr=null)
            out, _ = await asyncio.wait_for(proc.communicate(), seconds)
            if proc.returncode != 0:
                outcome = f"exit-{proc.returncode}"
            else:
                got = json.loads(out.strip().rsplit(b"\n", 1)[-1])   # the last line: a login shell may print before it
                if isinstance(got, dict):
                    answer, outcome = got, "ok"
        except TimeoutError:
            outcome = "timeout"
        except (OSError, ValueError):
            pass
        finally:
            if proc and proc.returncode is None:
                proc.kill()
                await proc.wait()
            kind, ms = command.split(" ", 1)[0], (time.monotonic() - began) * 1000
            log.info("remote read kind=%s outcome=%s ms=%d", kind, outcome, ms)
        return answer

    async def _load(self, t: Target) -> None:
        got = await self._ask(t, "list", LIST_TIMEOUT)
        rows = got.get("sessions") if got else None
        if isinstance(rows, list) and t == self._target:
            self._sessions = [s for s in map(_session, rows) if s]
            self._good = time.monotonic()

    def _refresh(self, t: Target) -> asyncio.Task | None:
        """The read of the list that is out, started when the last one is old; None when nothing is due."""
        if t != self._target:
            self._reset(t)
        if self._task and not self._task.done():
            return self._task
        if self._tried and time.monotonic() - self._tried < LIST_EVERY:
            return None
        self._tried = time.monotonic()
        self._task = asyncio.create_task(self._load(t))
        return self._task

    def _kept(self) -> list[dict] | None:
        return self._sessions if self._sessions is not None and time.monotonic() - self._good < LIST_KEEP else None

    def rows(self, roles: dict[str, dict], types: dict[str, str] | None) -> list[dict]:
        """The far sessions as the Agents list's rows, from the kept answer; never waits."""
        t = target()
        if not t:
            return []
        self._refresh(t)
        far = {s["sessionId"]: s for s in self._kept() or []}
        sessions = [S.Session(pid=0, session_id=s["sessionId"], name=s["name"], cwd="", status=s["status"], tmux="",
                              lane=s["lane"], sleeping=s["sleeping"]) for s in far.values()]
        rows = S.overview_rows(sessions, roles, {}, types)
        for row in rows:
            for k in ("cwd", "tmuxSession", "startedAt"):
                row.pop(k)
            s = far[row["sessionId"]]
            row.update(S.running_model({}, None, {"model": s["model"], "effort": s["effort"]}, None))
            row.update(remote=t.label, key=f"{t.label}:{s['sessionId']}")
        return rows

    async def transcript(self, key: str, n: int, before: str | None) -> tuple[int, dict]:
        """(status, body) for one remote session's page of messages: the newest, or those before the cursor."""
        t = target()
        label, _, sid = key.partition(":")
        if not t or label != t.label or not TR.UUID_RE.fullmatch(sid):
            return 404, {"error": "no such session"}
        find = lambda: next((s for s in self._kept() or [] if s["sessionId"] == sid), None)  # noqa: E731
        if t != self._target or not find():   # a page opened on its own address, or a session newer than the kept list
            task = self._refresh(t)
            if task:
                await asyncio.shield(task)
        s = find()
        if not s:
            return (404, {"error": "no such session"}) if self._kept() is not None else (502, {"error": "unreachable"})
        got = await self._ask(t, f"read {sid} {n}" + (f" {before}" if before is not None else ""), READ_TIMEOUT)
        if got and got.get("error") == "cursor":
            return 400, {"error": "bad cursor"}
        if got and got.get("error") == "session":
            return 404, {"error": "no such session"}
        if not got or not isinstance(got.get("messages"), list) or not isinstance(got.get("before"), int):
            return 502, {"error": "unreachable"}
        return 200, {"session": {"name": s["name"], "sessionId": sid, "remote": t.label, "key": key},
                     "messages": OB.tap_view(_without_images(got["messages"])),
                     "before": got["before"], "start": bool(got.get("start"))}


def routes(remote: Remote) -> list[Route]:
    async def get_transcript(request: Request) -> Response:
        asked, before = request.query_params.get("n", ""), request.query_params.get("before")
        if before is not None and not (before.isascii() and before.isdigit() and len(before) <= 18):
            return _err(400, "bad cursor")
        n = max(1, min(2000, int(asked))) if asked.isascii() and asked.isdigit() and len(asked) <= 6 else TAIL_N
        status, body = await remote.transcript(request.path_params["key"], n, before)
        return JSONResponse(body, status_code=status)

    return [Route("/api/remote/{key}/transcript", get_transcript)]
