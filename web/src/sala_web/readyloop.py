"""The ready-auto loop, moved out of app.py's create_app: it sends the chat session's ready rows by itself and removes the answered ones (readyauto.py).

`ready_loop(st, settings, chat_doc, ready_taps, reply_ref, enqueue, live_and_sleeping, tick_s)` takes the shared state as `st` and returns the pair
`(ready_auto_tick, ready_auto_loop)`, two coroutine functions with no arguments. The lifespan in app.py starts the loop as a task and stops it by
`st.shutting_down` and `st.ready_stop`; `app.state.ready_auto_tick` is the tick. The answer gate's memo and its logged-error set are made in this
call, one pair per app, as they were in create_app. The helpers of create_app that the ready-tap path, the outbox routes and the chat routes also use
stay there and are passed in: `chat_doc` (`_chat_doc`), `ready_taps` (`_ready_taps`), `reply_ref` (`_reply_ref`), `enqueue` (`_enqueue`) and
`live_and_sleeping` (`_live_and_sleeping`). `tick_s` is a getter that returns app.py's READY_AUTO_TICK at each use, so a test that sets it on `app`
still takes effect. The code moved as it was, except for the names these arguments change.
"""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from . import chatturns as CT
from . import motion as MO
from . import outbox as OB
from . import readyauto as RA
from . import tmuxio as T
from . import transcript as TR
from . import tz as TZ
from .apphelpers import log
from .config import chat_session, owner_name, ready_auto


def ready_loop(st, settings, chat_doc, ready_taps, reply_ref, enqueue, live_and_sleeping, tick_s):
    gate_memo: dict[str, tuple[tuple, bool]] = {}   # per session: (the transcript's and the reply class file's signature, whether the gate is open)
    gate_errors: set[str] = set()

    def _ready_tapped(name: str) -> set[tuple[str, int]]:
        return {(e["reply"]["text"], e["reply"]["at"]) for e in st.outbox.entries(name) if (e.get("reply") or {}).get("ready")}

    def _ready_gate_open(session_id: str, path: Path | None, owner: str) -> bool:
        """Whether the chat's last message leaves the answer gate open (readyauto.last_is_open). Read again only when the transcript or the reply class
        file changed. Any error means open (a gate that cannot be read never stops the sends), logged once per kind of error."""
        try:
            try:
                stat = path.stat() if path else None
            except OSError:
                stat = None
            key = (str(path), stat and stat.st_size, stat and stat.st_mtime_ns, RA.record_sig(session_id))
            hit = gate_memo.get(session_id)
            if hit is not None and hit[0] == key:
                return hit[1]
            auto_tap = lambda text: text.startswith(OB.READY_TAP) and "Sala sent this ready row itself" in text   # sala's own tap is not a message of the owner's
            last = CT.last_message_of(path, owner, auto_tap) if path else None
            open_ = RA.last_is_open(last, session_id)
            if len(gate_memo) > 50:
                gate_memo.clear()
            gate_memo[session_id] = (key, open_)
            return open_
        except Exception as ex:
            kind = type(ex).__name__
            if kind not in gate_errors:
                gate_errors.add(kind)
                log.warning("ready-auto: the answer gate could not be read, it stays open: %s", kind)
            return True

    async def _ready_auto_tick() -> None:
        """One look at the chat session's ready rows (readyauto.py), with the switch on (config.ready_auto): a row the chat has answered leaves the list for
        good, and the oldest row not yet sent is sent as the owner's tap would send it (the same text, `outbox.ready_tap_text`, and the same outbox path,
        `_enqueue`) while the session is idle. No session, no pane, a sleeping session or a busy one sends nothing and is no error."""
        name = chat_session()
        if not name or not ready_auto():
            return
        gone: list[tuple[str, int]] = []
        doc = await chat_doc(name, ready_taps(name), answers=True, answered_out=gone)
        if not ready_auto():   # switched off while the read ran: nothing is removed or sent
            return
        for text, at in gone:
            try:
                await run_in_threadpool(MO.confirm, settings.motion_dir, name, text, at)
            except OSError as ex:   # the page leaves the row out all the same (chatpage.assemble); the line is tried again at the next look
                log.warning("ready-auto: %s: an answered line was not removed: %s", name, type(ex).__name__)
        rows = await run_in_threadpool(live_and_sleeping)
        s = next((x for x in rows if x.name == name), None)
        if s is None or s.sleeping or not s.pid or not s.pane_id or s.status != "idle" or not ready_auto():   # the switch again: the reads above took time
            return
        ready_rows = [m for m in doc.get("motion", []) if "ready" in m]
        gate = lambda r: False   # closed unless the reads below ran: a row that could not go before the reads and can now waits for the next look
        if ready_rows and not any(ready_taps(name).values()) and RA.candidates(ready_rows, st.ready_marker, _ready_tapped(name))[0]:   # the answer gate (readyauto.py), read only while a row could be sent: its reads are here, ahead of the lines below, which have no await
            path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
            owner = owner_name()
            open_ = await run_in_threadpool(_ready_gate_open, s.session_id, path, owner)
            board_doc = None if open_ else await st.board.get([x.name for x in rows])
            now = time.time()
            gate = lambda r: open_ or RA.row_urgent(r, board_doc, now, owner)
            if not ready_auto():
                return
        # from here to the outbox's add there is no await that lets another tap in
        taps = ready_taps(name)
        tapped = _ready_tapped(name)
        row, done = RA.pick(ready_rows, st.ready_marker, tapped, any(taps.values()), gate)
        for key in done:
            st.ready_marker.mark(key)
        if row is None:
            return
        st.ready_marker.mark(RA.row_key(row))   # before the send: whatever becomes of the turn, the row is never sent twice
        item = row.get("item") if isinstance(row.get("item"), dict) else None
        text = OB.ready_tap_text(row["text"], OB.ready_when(row["ready"], time.time(), TZ.zone()), (item.get("ref") or item.get("id")) if item else None, auto=True)
        reply = reply_ref(name, {"text": row["text"], "at": row["at"], "ready": row["ready"]}, text)
        if isinstance(reply, Response):
            return   # a line the tap's own checks refuse is not sent by this either
        cid = "ra-" + RA.row_key(row).rsplit(":", 1)[-1] + f"-{row['ready']}"
        try:
            await enqueue(name, s, text, [], cid, reply, "auto")
        except T.TmuxError as ex:
            log.warning("ready-auto: %s: tmux failed: %s", name, str(ex)[:120])

    async def _ready_auto_loop() -> None:
        """Sends the chat session's ready rows by itself and removes the answered ones (`_ready_auto_tick`). Never raises."""
        while not st.shutting_down.is_set():
            try:
                await _ready_auto_tick()
            except Exception as e:
                log.warning("ready-auto: %s: %s", type(e).__name__, " ".join(str(e).split())[:200])
            try:
                await asyncio.wait_for(st.ready_stop.wait(), tick_s())
            except asyncio.TimeoutError:
                pass

    return _ready_auto_tick, _ready_auto_loop
