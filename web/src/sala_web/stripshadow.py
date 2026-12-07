"""The shadow run of the new strip computation (stage G4a-3b-ii): one periodic tick that reads the chat session's facts (stripfacts.py), computes the rows the
new strip would show (stripproject.py) and writes one JSON line to <sala state>/strip-shadow.log beside the rows the live strip shows now. Nothing he sees changes.

It is OFF by default (config.strip_shadow, SALA_WEB_STRIP_SHADOW; read on each tick). With it off the tick returns at once: no read, no file. With it on, the
work (the transcript read, the projection, the file write) runs in a worker thread, never on a request's path, and it only reads: the facts come from the
transcript and chat-rendered.log, the rows the live strip shows from the stored motion lines (motion.read_lines, which GET /api/chat reads too, minus its sweep of
answered lines, which writes and so stays out of here). It writes nothing to the chat, the outbox, a session or a motion file.

Only the chat session has a strip, so only it is looked at (a strip row exists for no other session).

A line is written for a session when what it would say changed since the last tick (the rows of either side, the comparison, the cap flag); a tick that changed
nothing writes nothing. A line:

  at, time    when (epoch seconds; ISO 8601 in the owner's zone)
  session     the chat session's name
  new         the rows the new computation yields, {state, why, text} (text cut at TEXT characters), at most MAX_ROWS
  new_n       how many rows that is (rows of state "closed", the 10-minute "answered" line, are in `new` but not counted in the comparison)
  stored      the lines the live strip shows, {text, ready?}, at most MAX_ROWS
  stored_n    how many
  compare     "same" (the counts of live new rows and stored lines are equal), "differs", or "inconclusive" (the window hit the cap: a launch older than
              `oldest_covered` is not among the facts, so a difference proves nothing)
  differs     compare == "differs" (false for same and for inconclusive)
  window_capped, oldest_covered   as read_facts returns them (oldest_covered in epoch seconds, or null)
  ms          how long this session's tick took (the read, the projection, the stored read; not the file write)

A failing tick writes {"at", "time", "error": <exception class>, "msg": <first 200 characters>} and logs a warning; a tick that fails the same way as the one
before writes no second line. The loop never raises and never stops for it. The file is capped: when it reaches LOG_CAP bytes it moves to strip-shadow.log.1
(replacing the older copy), so the two files together hold at most about 2 x LOG_CAP bytes. Mode 600.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import os
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from . import motion as MO
from . import stripfacts as SF
from . import stripproject as SP
from . import transcript as TR
from . import tz as TZ
from .apphelpers import log
from .config import chat_session, strip_shadow

LOG_NAME = "strip-shadow.log"
LOG_CAP = 1024 * 1024
TICK_S = 10.0
MAX_ROWS = 20
TEXT = 40


def append(path: Path, line: dict) -> None:
    """One JSON line at the end of `path`; the file moves to `<path>.1` first when it has reached LOG_CAP."""
    data = (json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size + len(data) > LOG_CAP:
            os.replace(path, path.with_name(path.name + ".1"))
    except FileNotFoundError:
        pass
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def _stamp(now: float) -> dict:
    return {"at": int(now), "time": datetime.datetime.fromtimestamp(now, TZ.zone()).isoformat(timespec="seconds")}


def _state_of(s) -> str:
    return "asleep" if s.sleeping else ("alive" if s.pid else "dead")


class Shadow:
    """The memory of the tick: the facts cache and what each session's last line said. One per app."""

    def __init__(self, settings):
        self.settings = settings
        self.cache: dict = {}
        self.last: dict[str, tuple] = {}
        self.last_error = ""

    @property
    def path(self) -> Path:
        return self.settings.sala_state_dir / LOG_NAME

    def look(self, s, now: float) -> None:
        """The facts, the projection and the stored lines of session `s`, and a line in the log when it changed. Blocking; runs in a worker thread."""
        t0 = time.perf_counter()
        path = TR.transcript_path(self.settings.projects_dir, s.cwd, s.session_id)
        if path is None:
            return
        state = self.settings.sala_state_dir
        facts = SF.read_facts(path, [state / "chat-rendered.log.1", state / "chat-rendered.log"], now, None, self.cache)
        facts["session"] = {"state": _state_of(s)}
        rows = SP.project(facts, now)
        stored = MO.read_lines(self.settings.motion_dir, s.name)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        capped = bool(facts["window_capped"])
        live = sum(1 for r in rows if r.state != SP.CLOSED)
        compare = "inconclusive" if capped else ("same" if live == len(stored) else "differs")
        new = [{"state": r.state, "why": r.why, "text": r.text[:TEXT]} for r in rows[:MAX_ROWS]]
        old = [{"text": str(x.get("text", ""))[:TEXT], **({"ready": True} if "ready" in x else {})} for x in stored[:MAX_ROWS]]
        sig = (json.dumps(new), json.dumps(old), compare, capped)
        if self.last.get(s.name) == sig:
            self.last_error = ""
            return
        append(self.path, {**_stamp(now), "session": s.name, "new": new, "new_n": len(rows), "stored": old, "stored_n": len(stored), "compare": compare,
                           "differs": compare == "differs", "window_capped": capped, "oldest_covered": facts["oldest_covered"], "ms": ms})
        self.last[s.name] = sig   # remembered only once the line is written: a failed write is tried again at the next tick
        self.last_error = ""

    def fail(self, ex: Exception, now: float) -> None:
        """An error line (once per kind and message until a tick succeeds) and a warning; never raises."""
        msg = " ".join(str(ex).split())[:200]
        key = f"{type(ex).__name__}:{msg}"
        if key == self.last_error:
            return
        self.last_error = key
        log.warning("strip-shadow: %s: %s", type(ex).__name__, msg)
        try:
            append(self.path, {**_stamp(now), "error": type(ex).__name__, "msg": msg})
        except Exception:
            pass


def strip_shadow_loop(st, settings, live_and_sleeping, tick_s=lambda: TICK_S):
    """Returns `(tick, loop)`, two coroutine functions with no arguments, as readyloop.ready_loop does. The lifespan in app.py starts `loop` as a task; it ends
    by `st.shutting_down` and `st.ready_stop`. `live_and_sleeping` is app.py's `_live_and_sleeping`."""
    shadow = Shadow(settings)

    async def tick() -> None:
        if not strip_shadow():
            return
        name = chat_session()
        if not name:
            return
        now = time.time()
        try:
            rows = await run_in_threadpool(live_and_sleeping)
            s = next((x for x in rows if x.name == name), None)
            if s is not None:
                await run_in_threadpool(shadow.look, s, now)
        except Exception as ex:
            await run_in_threadpool(shadow.fail, ex, now)

    async def loop() -> None:
        """Never raises."""
        while not st.shutting_down.is_set():
            try:
                await tick()
            except Exception as ex:   # the tick catches its own; this is the last guard of the loop
                log.warning("strip-shadow: %s", type(ex).__name__)
            try:
                await asyncio.wait_for(st.ready_stop.wait(), tick_s())
            except asyncio.TimeoutError:
                pass

    return tick, loop
