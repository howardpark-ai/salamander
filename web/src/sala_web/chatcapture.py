"""Live capture into the chat record (chatrecord.py): what reaches the chat session is written down while it arrives, with no page open.

`capture_loop(st, settings)` is the lifespan's task (app.py starts and cancels it). Each tick (TICK_S) it finds the chat session's transcript
(the session set as SALA_CHAT_SESSION, live or sleeping) and a `Watcher` reads only the bytes appended since the tick before. Each new
line goes through chatturns.classify_user: a line the person typed becomes a `prompt` event, a line something else delivered (a peer message,
a board message, a task notice, sala's own typing) becomes an `inbox_in` event, with the transcript's time as `ts`, which is when it reached
the session. A line with a distinct sent time (transcript.SENT_AT: a queued message carries the time it was sent too) keeps it as `sent`.
Hook and plugin turns (src "system") and a hook's follow-up lines are no item, as in chatrecord.backfill.
Every assistant line that is a final reply becomes one `delivery` event, id `d:<its uuid>`, built by chatrecord.delivery_event (the one function
chatrecord.backfill uses too): `to` is "human" when the turn the reply closes was the person's, else "peer" (the Watcher keeps a
chatturns.TurnBuilder across ticks to know the turn), and `addresses` keeps the ids of the reply's addressed marker (`<!-- addressed: i:<id>,i:<id> -->`,
chatrecord.parse_addressed) that the record holds as `inbox_in` events (the ones in the batch being written count), none when it has no marker. The
catch-up writes them too, and the id keeps a line met twice to one event. This module writes no `seen` event.

Cost. A transcript whose stat is unchanged costs that one stat. A grown one costs a read of the new bytes alone, from the end of the last
read minus 64 bytes, which are compared with what was read before (a file written over in place is not a plain append). A smaller file,
another inode, a mismatch, or more than READ_MAX new bytes starts again with a catch-up: chatrecord.backfill over the last seven days,
kept to the two kinds above. The catch-up also runs at the start, so a restart loses nothing; ids come from the transcript uuids, so a line
met twice is written once. Where the session's transcript is looked for is the work of read_live_sessions, which reads a registry folder and
asks the process table, so it is repeated every RESOLVE_EVERY ticks and not at each.

The blocking work runs in a thread. A tick that fails is logged and the loop goes on; the state moves forward only after the events
were written, so the next tick reads the same bytes again.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Callable

from starlette.concurrency import run_in_threadpool

from . import chatledger as LG
from . import chatrecord as RC
from . import chatturns as CT
from . import sessionref as SR
from . import sessions as S
from . import transcript as TR
from . import tz as TZ
from .apphelpers import log
from .config import chat_session

TICK_S = 30
RESOLVE_EVERY = 4              # ticks between two looks for the chat session's transcript (a recycled session is caught up the moment it is found)
KINDS = ("prompt", "inbox_in")  # the kinds the catch-up keeps of chatrecord.backfill (deliveries come from events_of)
SIG = 64                       # bytes before the end of a read kept to check that the file only grew
READ_MAX = 8 << 20             # more new bytes than this in one tick: a catch-up (bounded by chatturns.WINDOW_CAP) reads them instead
CHUNK = 64 << 10


def chat_transcript(settings) -> Path | None:
    """The chat session's transcript, or None (no chat session set, the session is gone, or it has no transcript yet). The setting names the session by its
    registry id (or a unique prefix of it) or by its name (sessionref.pick): the id keeps the transcript found across a rename."""
    name = chat_session()
    if not name:
        return None
    live = S.read_live_sessions(settings)
    sess = SR.pick(live + S.read_sleeping_sessions(settings, live), name)
    return TR.transcript_path(settings.projects_dir, sess.cwd, sess.session_id) if sess is not None else None


def events_of(lines: list[dict], builder: "CT.TurnBuilder | None" = None) -> list[dict]:
    """The events of parsed transcript lines (chatturns' parse, as delivered), in file order. The rules are chatrecord.backfill's. `builder` is the
    turn state of the lines before these (a fresh one: none); it takes these lines on, so the next call goes on from here."""
    out: list[dict] = []
    builder = builder or CT.TurnBuilder(True)
    for d in lines:
        builder.feed([d])
        if d.get("type") == "assistant":
            cur = builder.cur
            dl = RC.delivery_event(d, "human" if cur.by == "human" else "peer") if cur is not None else None
            if dl is not None:
                out.append(dl)
            continue
        e = CT.classify_user(d)
        if not e or not e["ts"] or not e["uuid"]:
            continue
        extra: dict = {}
        sent = CT._ms(d.get(TR.SENT_AT)) if d.get(TR.SENT_AT) else None
        if sent and sent != e["ts"]:
            extra["sent"] = sent
        if e["by"] == "human":
            kind, ident = "prompt", "p:" + e["uuid"]
        elif not e.get("cont") and e["src"]["kind"] != "system":
            kind, ident = "inbox_in", "i:" + e["uuid"]
            extra.update(src=e["src"]["kind"], frm=e["src"]["name"])
        else:
            continue
        try:
            out.append(RC.event(kind, ident, e["ts"], e["text"], **extra))
        except ValueError:
            continue            # an id of a shape the record refuses must not stop the others
    del builder.turns[:-1]      # only the open turn is of use to the next call
    return out


class Watcher:
    """The reader of one transcript. `tick(path, zone)` writes the new events to the record under `root` and returns how many it wrote."""

    def __init__(self, root: Path, now: Callable[[], float] = time.time) -> None:
        self.root = Path(root)
        self.now = now
        self._reset()

    def _reset(self) -> None:
        self.path: Path | None = None
        self.stamp: tuple | None = None     # (dev, inode, size, mtime_ns) at the last look
        self.end = 0                        # the byte after the last whole line read
        self.sig = b""                      # the SIG bytes before `end`
        self.builder = CT.TurnBuilder(True)   # the turns of the lines read, for the `to` of a delivery

    def tick(self, path: Path | None, zone) -> int:
        if path is None:
            self._reset()
            return 0
        try:
            st = path.stat()
        except OSError:
            self._reset()
            return 0
        stamp = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
        if path == self.path and stamp == self.stamp:
            return 0
        if path == self.path and self.stamp is not None and stamp[:2] == self.stamp[:2] and self.end <= st.st_size <= self.end + READ_MAX:
            got = self._more(path, st.st_size)
            if got is not None:
                evs = self._resolve(got[0])
                try:
                    n = RC.append(self.root, evs, zone) if evs else 0
                except Exception:
                    self._reset()       # the turn state has taken lines that were not written: start again with a catch-up
                    raise
                self.end, self.sig, self.stamp = got[1], got[2], stamp
                self._ledger(evs, zone)
                return n
        return self._catch_up(path, stamp, zone)

    def _resolve(self, evs: list[dict]) -> list[dict]:
        """`evs` with each `delivery` cut to the ids the record (or `evs` itself) holds as inbox items."""
        if not any(e["kind"] == "delivery" for e in evs):
            return evs
        known = {e["id"] for e in evs if e["kind"] == "inbox_in"}
        for day in RC.days(self.root):
            known.update(e["id"] for e in RC.events(self.root, day) if e["kind"] == "inbox_in")
        out, dropped = [], 0
        for e in evs:
            if e["kind"] == "delivery":
                ids = [i for i in e["addresses"] if i in known]
                dropped += len(e["addresses"]) - len(ids)
                e = {**e, "addresses": ids}
            out.append(e)
        if dropped:
            log.info("chat capture: %d addressed ids unknown", dropped)
        return out

    def _more(self, path: Path, size: int):
        """(events, new end, new sig) of the whole lines past `end`, or None when the file is not a plain append to what was read."""
        try:
            with path.open("rb") as f:
                f.seek(self.end - len(self.sig))
                raw = f.read(size - self.end + len(self.sig))
        except OSError:
            return None
        k = len(self.sig)
        if len(raw) != size - self.end + k or raw[:k] != self.sig:
            return None
        cut = raw.rfind(b"\n", k)
        if cut < 0:
            return [], self.end, self.sig        # no whole line yet (a line is still being written)
        evs = events_of(CT._parse_lines(path, raw[k:cut].split(b"\n"), self.end), self.builder)
        return evs, self.end + cut + 1 - k, raw[:cut + 1][-SIG:]

    def _line_end(self, path: Path, size: int) -> tuple[int, bytes]:
        """(the byte after the last newline among the first `size` bytes, the SIG bytes before it)."""
        with path.open("rb") as f:
            hi = size
            while hi > 0:
                lo = max(0, hi - CHUNK)
                f.seek(lo)
                at = f.read(hi - lo).rfind(b"\n")
                if at >= 0:
                    end = lo + at + 1
                    f.seek(max(0, end - SIG))
                    return end, f.read(min(SIG, end))
                hi = lo
        return 0, b""

    def _catch_up(self, path: Path, stamp: tuple, zone) -> int:
        end, sig = self._line_end(path, stamp[2])
        now_ms = int(self.now() * 1000)
        got = [e for e in RC.backfill(path, [], now_ms) if e["kind"] in KINDS]
        self.builder = CT.TurnBuilder(True)
        got += [e for e in events_of(RC.window_lines(path), self.builder) if e["kind"] == "delivery" and e["ts"] >= now_ms - RC.BACKFILL_DAYS * RC.DAY_MS]
        got = self._resolve(got)
        n = RC.append(self.root, got, zone) if got else 0
        self.path, self.stamp, self.end, self.sig = path, stamp, end, sig
        self._ledger(got, zone)
        return n

    def _ledger(self, evs: list[dict], zone) -> None:
        """The request ledger (chatledger.py): a row for each prompt among `evs` (one that has a row writes nothing, so a catch-up that meets lines again is safe), then
        the rows a reply drawn before capture met it closes, then the rows a later request has superseded (chatledger.supersede). One small append at most; a failure is logged and never stops the tick."""
        if not evs:
            return
        try:
            name = chat_session() or ""
            sid = SR.id_of(Path(self.root) / "sessions.json", name) if name else ""      # the registry id the rows carry beside the name (none when the name has no row)
            LG.open_from_record(self.root, evs, name, zone, int(self.now() * 1000), sid)
            if any(e["kind"] == "delivery" for e in evs):
                LG.settle(self.root, int(self.now() * 1000), zone)
            LG.supersede(self.root, int(self.now() * 1000), zone)
        except Exception as ex:
            log.warning("chat capture: ledger failed: %s", type(ex).__name__)


async def capture_loop(st, settings, resolve: Callable = chat_transcript, tick_s: float = TICK_S) -> None:
    """The lifespan's task: see the module text. Never raises (but a cancel), never blocks the event loop."""
    watcher = Watcher(settings.sala_state_dir)
    path: Path | None = None
    n = 0
    while not st.shutting_down.is_set():
        try:
            def once() -> int:
                nonlocal path
                if path is None or n % RESOLVE_EVERY == 0:
                    path = resolve(settings)
                return watcher.tick(path, TZ.zone())

            await run_in_threadpool(once)
        except Exception as e:
            log.warning("chat capture: %s", type(e).__name__)
        n += 1
        await asyncio.sleep(tick_s)
