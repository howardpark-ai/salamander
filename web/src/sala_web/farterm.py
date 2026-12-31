"""The terminal of one session, for a page on another machine (front.py relays it): GET /api/s/{pid}/tty, a websocket.

It is not a tmux client and not ttyd: it shows the text of the session's own pane and types into that pane, so no tmux
key, window, other session or Shell can be reached through it. What goes out is plain text ({"screen": "..."}), with no
escape sequence of the pane's; what comes in is {"keys": "..."}, typed only while SALA_PEER_SEND is on.

Only a peer's request is served (peer_guard.py checked its key, the owner and the version): this machine's own pages use
ttyd as before."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime

from starlette.concurrency import run_in_threadpool
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import sessions as S
from . import shelllink as SL
from . import tmuxio as T
from .config import sala_setting
from .peer_guard import KEY_FILE_ENVS, WS_POLICY_CLOSE, is_peer, key_matches, peer_owner, send_on

log = logging.getLogger("sala_web.farterm")

LOOK_S = 0.3
GUARD_S = 5.0
KEYS_MAX = 4096
SCREEN_MAX = 200_000
MESSAGE_MAX = 8 * KEYS_MAX     # one frame from the page, before it is read as JSON


class Rate:
    """At most `burst` at once and `per_second` after that."""

    def __init__(self, per_second: float, burst: float):
        self.per_second, self.burst, self.left, self.at = per_second, burst, burst, time.monotonic()

    def take(self, n: int = 1) -> bool:
        now = time.monotonic()
        self.left, self.at = min(self.burst, self.left + (now - self.at) * self.per_second), now
        if n > self.left:
            return False
        self.left -= n
        return True


def rates() -> tuple[Rate, Rate]:
    """Messages and bytes of typing one socket may send."""
    return Rate(40, 120), Rate(2048, 16384)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _serves(name: str) -> bool:
    """A tmux session that runs sala itself, which no page gets a terminal into."""
    return name in ("sala-server", sala_setting("SALA_RC_SESSION").strip() or "claude-rc")


async def _pane_of(settings, pid: int, session_id: str) -> str | None:
    """The pane of that very session; None for another one at this pid, or a session that runs sala itself."""
    s = await run_in_threadpool(S.find_session, settings, pid)
    if s is None or s.session_id != session_id or not s.pane_id:
        return None
    try:
        top = await T.pane_pid(settings, s.pane_id)
        name = await T.run_tmux(settings, "display-message", "-p", "-t", s.pane_id, "#{session_name}")
    except (T.TmuxError, TimeoutError):
        return None
    return s.pane_id if S.is_same_or_descendant(s.pid, top) and not _serves(name.strip()) else None


async def stop(tasks: list[asyncio.Task]) -> None:
    """Cancels a socket's tasks and waits for them. Not gather: cancelled while it waits, gather raises a CancelledError
    without the caller's cancel message, so the anyio scope that cancelled us does not know its own and lets it out."""
    for t in tasks:
        if t.done() and not t.cancelled():
            t.exception()      # read, so asyncio does not log it as never retrieved
        t.cancel()
    await asyncio.wait(tasks)


def routes(settings) -> list[WebSocketRoute]:
    async def terminal(ws: WebSocket) -> None:
        if not is_peer(ws.scope) or await run_in_threadpool(SL.no_local_shell, settings):
            await ws.close(WS_POLICY_CLOSE)
            return
        pid = ws.path_params["pid"]
        s = await run_in_threadpool(S.find_session, settings, pid)
        if s is None or ws.query_params.get("sid") != s.session_id or await _pane_of(settings, pid,
            s.session_id) is None:
            await ws.close(WS_POLICY_CLOSE)
            return
        await ws.accept()
        log.info("peer terminal opened: time=%s pid=%d session=%s", now(), pid, s.session_id)

        async def look() -> None:
            last, guard_at = None, 0.0
            clock = asyncio.get_running_loop()
            while True:
                pane = await _pane_of(settings, pid, s.session_id)
                if pane is None:
                    return
                if clock.time() - guard_at >= GUARD_S:      # the key or the owner list can change under an open one
                    guard_at = clock.time()
                    if not (key_matches(ws.headers) in KEY_FILE_ENVS and peer_owner(ws.headers)):  # nor read-only now
                        return
                screen = await T.run_tmux(settings, "capture-pane", "-p", "-t", pane)     # no -e: text alone
                doc = {"screen": screen[-SCREEN_MAX:], "input": send_on()}
                if doc != last:
                    await ws.send_text(json.dumps(doc))
                    last = doc
                await asyncio.sleep(LOOK_S)

        async def type_() -> None:
            messages, octets = rates()
            while True:
                text = await ws.receive_text()
                if len(text) > MESSAGE_MAX:
                    return
                try:
                    keys = json.loads(text).get("keys")
                except (ValueError, AttributeError, KeyError, RecursionError):
                    return
                if not isinstance(keys, str) or not 0 < len(keys) <= KEYS_MAX:
                    return
                if not (messages.take() and octets.take(len(keys.encode("utf-8", "replace")))):
                    log.warning("peer terminal: pid %d: typing too fast", pid)
                    return
                if not send_on():
                    continue
                pane = await _pane_of(settings, pid, s.session_id)
                if pane is None:
                    return
                data = keys.encode("utf-8", "replace")      # -H: bytes for the pane itself, past every tmux binding
                await T.run_tmux(settings, "send-keys", "-t", pane, "-H", *(f"{b:02x}" for b in data))

        tasks = [asyncio.create_task(look()), asyncio.create_task(type_())]
        try:
            done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                if (e := t.exception()) and not isinstance(e, WebSocketDisconnect):
                    log.warning("peer terminal ended: pid %d: %s", pid, type(e).__name__)
        finally:
            log.info("peer terminal closed: time=%s pid=%d session=%s", now(), pid, s.session_id)
            await stop(tasks)
            try:
                await ws.close()
            except (RuntimeError, WebSocketDisconnect):
                pass

    return [WebSocketRoute("/api/s/{pid:int}/tty", terminal)]
