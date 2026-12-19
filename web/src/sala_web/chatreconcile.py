"""The reconcile job: the last reply of a session that died before its Stop hook ran, put into the chat store.

The Stop hook writes a reply into the session's store file (chatstore.py) the moment the reply is written. A session killed first leaves the reply in its Claude
transcript only. Once a minute this job looks at every session that has no live process (a registry row whose process is gone, or a sleeping session), reads the
LAST reply from the end of its transcript (never the whole file), and when no store line holds that reply appends it as a line marked `recovered` (src "reconcile").

What it never does: touch a session with a live process (its hook is still to come); double a reply the hook wrote (the words are compared with the store's end,
once here and again under the store's file lock when it writes, so a hook write that lands in between is seen); fill in a reply that was refused when it was written (that
line is in the store as refused and its words match, so it counts as stored); recover into a session that has no store file or a reply older than the file's first
line (the store had not begun then, and a reply from before it is not a lost one); read more than the end of a transcript.

Stage 2 only writes the lines. The screen still reads the transcript. Stdlib plus the chat modules; every failure is a log line and the next tick tries again."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace

from starlette.concurrency import run_in_threadpool

from . import chatstore as CS
from . import chatturns as CT
from . import sessions as S
from . import transcript as TR

log = logging.getLogger("sala.chatreconcile")

TICK_S = 60
TAIL_FIRST = 256 * 1024       # the first read of a transcript's end; widened 4x at a time when it holds no reply
TAIL_CAP = 4 * 1024 * 1024    # and never past this


def last_reply(path: Path, first: int = TAIL_FIRST, cap: int = TAIL_CAP) -> dict | None:
    """The transcript's last reply, {"text", "ts" (epoch ms), "uuid"} (chatturns.reply_of), read from the end only; None when there is none within `cap` bytes of it."""
    try:
        size = path.stat().st_size
    except OSError:
        return None
    window = first
    with path.open("rb") as f:
        while True:
            start = max(0, size - window)
            f.seek(start)
            lines = f.read(size - start).split(b"\n")
            if start > 0:
                lines = lines[1:]      # cut mid-line
            for line in reversed(lines):
                if b'"assistant"' not in line or b'"text"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue      # the line still being written
                got = CT.reply_of(d, False) if isinstance(d, dict) else None
                if got is not None and isinstance(got.get("ts"), int):
                    return got
            if start == 0 or window >= cap:
                return None
            window = min(window * 4, cap)


def dead_sessions(settings) -> list[SimpleNamespace]:
    """The sessions with no live process: (name, session_id, cwd). A registry row whose process is gone (a killed session leaves its row) and a sleeping session
    (sala ended its claude on purpose). A name or a conversation a live process has is never listed; a name with several dead rows is listed once, with the row whose
    transcript changed last."""
    live_names: set[str] = set()
    live_ids: set[str] = set()
    dead: list[dict] = []
    try:
        files = list(Path(settings.sessions_dir).glob("*.json"))
    except OSError:
        files = []
    for f in files:
        try:
            d = json.loads(f.read_text())
            pid = int(d["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not isinstance(d, dict):
            continue
        if S.pid_alive(pid, d.get("procStart")):
            if isinstance(d.get("name"), str):
                live_names.add(d["name"])
            if isinstance(d.get("sessionId"), str):
                live_ids.add(d["sessionId"])
        else:
            dead.append(d)
    out: dict[str, tuple[float, SimpleNamespace]] = {}
    rows = [(d.get("name"), d.get("sessionId"), d.get("cwd", "")) for d in dead]
    live = [SimpleNamespace(name=n, session_id="") for n in live_names] + [SimpleNamespace(name="", session_id=i) for i in live_ids]      # all read_sleeping_sessions asks of a row
    try:
        rows += [(s.name, s.session_id, s.cwd) for s in S.read_sleeping_sessions(settings, live)]
    except Exception as e:      # noqa: BLE001 - the sleepers are an extra; the registry rows still count
        log.warning("reconcile: sleeping list failed: %s", type(e).__name__)
    for name, sid, cwd in rows:
        if not isinstance(name, str) or not name or not isinstance(sid, str) or not sid or name in live_names or sid in live_ids:
            continue
        path = TR.transcript_path(Path(settings.projects_dir), cwd if isinstance(cwd, str) else "", sid)
        try:
            mtime = path.stat().st_mtime if path else -1.0
        except OSError:
            mtime = -1.0
        if name not in out or mtime > out[name][0]:
            out[name] = (mtime, SimpleNamespace(name=name, session_id=sid, cwd=cwd if isinstance(cwd, str) else ""))
    return [v[1] for v in out.values()]


def _store_file(root: Path, name: str) -> Path:
    return CS._dir(root) / f"{CS.adopted_stem(root, name)}.jsonl"      # the writers' file: under the session's id once the files of its names are moved there


def reconcile(settings, root: Path, zone=None, seen: dict | None = None) -> list[str]:
    """One tick: the ids of the lines it appended. `seen` (kept by the caller between ticks) remembers a session whose transcript and store file are as they were at
    its last look, so a quiet dead session costs two stat calls."""
    seen = {} if seen is None else seen
    added: list[str] = []
    for s in dead_sessions(settings):
        try:
            store = _store_file(root, s.name)
            if not store.is_file():
                continue      # no hook ever wrote for it: nothing to put a recovered line beside
            path = TR.transcript_path(Path(settings.projects_dir), s.cwd, s.session_id)
            if path is None:
                continue
            ts, st = path.stat(), store.stat()
            key = (str(path), ts.st_size, ts.st_mtime_ns, st.st_size, st.st_mtime_ns)
            if seen.get(s.name) == key:
                continue
            reply = last_reply(path)
            if reply is not None:
                first = CS._first_ts(store)
                if (first is None or reply["ts"] >= first) and not CS.has_reply(root, s.name, reply["text"], reply["ts"]):
                    got = CS.append_recovered(root, s.name, reply["text"], reply["ts"], zone)
                    if got:
                        added.append(got)
                        st = store.stat()
                        key = (str(path), ts.st_size, ts.st_mtime_ns, st.st_size, st.st_mtime_ns)
            seen[s.name] = key
        except Exception as e:      # noqa: BLE001 - one session's trouble is a log line; the others go on
            log.warning("reconcile: %s failed: %s", s.name, type(e).__name__)
    if len(seen) > 2000:
        seen.clear()
    return added


async def reconcile_loop(st, settings, zone_of=lambda: None) -> None:
    """Every TICK_S seconds, `reconcile` on a worker thread. Never raises; is cancelled by the lifespan (and stops at `st.shutting_down`)."""
    seen: dict = {}
    while not st.shutting_down.is_set():
        await asyncio.sleep(TICK_S)      # the lifespan cancels the task at shutdown
        if st.shutting_down.is_set():
            break
        try:
            if CS.enabled():
                got = await run_in_threadpool(reconcile, settings, Path(settings.sala_state_dir), zone_of(), seen)
                if got:
                    log.info("reconcile: %d recovered", len(got))
        except Exception as e:      # noqa: BLE001
            log.warning("reconcile: tick failed: %s", type(e).__name__)
