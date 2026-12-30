"""The terminal of one session, for a page on another machine (fartty.py there): GET /api/s/{pid}/tty, a websocket.

A pty here runs `tmux attach-session` for that session, so the page draws what a terminal on this machine would. The
client is never typed into: keys go to the session's own pane with send-keys (in copy mode, to the copy commands of
termkeys.COPY), and of the tmux keys only prefix [ (copy mode) and prefix prefix are answered. The prefix is the asking
machine's tmux's, so the keys do here what they do there. The client gets the mouse alone, as termkeys.MouseGate lets it
through. The socket closes when the session ends, when its active pane changes, or
when the client shows any other session; while such a client is attached, detach-on-destroy is on for the session so
that tmux never moves it to one, and the value before is put back after the last one.

Frames are JSON text. From the other machine: {"size": [columns, rows], "prefix": "C-a"} first, {"size"} on each change,
and {"keys": base64, "more": bool} while SALA_PEER_SEND is on ("more": the input goes on in the next frame). To it:
{"data": base64} of what the client drew, which that machine filters, and {"end": word} before closing.

Only a peer's request is served (peer_guard.py checked its key, the owner and the exchange number): this machine's
own pages use ttyd as before. A machine of an older number than these frames (its page server is updated after this one)
is sent the one frame its terminal page reads, {"screen": UPDATING in Korean, "input": false}, and closed: no pane is
read and nothing it sends is taken."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import fcntl
import json
import logging
import os
import signal
import struct
import termios
import time
from datetime import datetime
from typing import NamedTuple

from starlette.concurrency import run_in_threadpool
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import sessions as S
from . import termkeys as TK
from . import tmuxio as T
from . import vmhosts as VM
from .config import SHELL_SESSION, sala_setting
from .peer_guard import CHAT, WS_POLICY_CLOSE, is_peer, key_matches, peer_owner, send_on

log = logging.getLogger("sala_web.farterm")

# the line of a terminal that is off while one of the two machines has the newer frames and the other not yet (Korean as
# escapes: static/i18n-ko.js is the only file that holds Hangul)
UPDATING = {
    "ko": "\uc774 VM\uc740 \uc5c5\ub370\uc774\ud2b8 \uc911\uc774\ub77c \ud130\ubbf8\ub110\uc744 \uc7a0\uc2dc "
          "\uc4f8 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4.",
    "en": "This VM is being updated, so its terminal is off for a moment.",
}

LOOK_S = 0.3
GUARD_S = 5.0
SIZE_S = 10.0                  # for the first frame, the page's size
ATTACH_S = 5.0                 # for the client to show in list-clients
INPUT_MAX = 1 << 20            # one input of the page, whole: a paste
PART_MAX = 8192                # the bytes of one frame of it
MESSAGE_MAX = 4 * PART_MAX     # one frame, before it is read as JSON
SEND_BYTES = 1000              # one send-keys -H: a tmux command holds 16 KB
OUTPUT_MAX = 32768             # also what one frame of it holds: fartty.py takes no large one
TERM = "xterm-256color"        # what ttyd says it is
STATE = "|".join(f"#{{{name}}}" for name in (
    "client_pid", "session_id", "pane_id", "pane_mode", "pane_left", "pane_top", "pane_width", "pane_height",
    "window_offset_x", "window_offset_y", "status", "status-position", "client_width", "client_height",
    "window_width", "window_height"))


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

    async def wait(self, n: int = 1) -> None:
        """take, once there is room."""
        while True:
            if self.take(n):
                return
            await asyncio.sleep(0.02)


def rates() -> tuple[Rate, Rate]:
    """Frames and bytes of typing one socket may send: above what the asking machine paces itself to (fartty.py)."""
    return Rate(200, 600), Rate(256 * 1024, 2 * INPUT_MAX)


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


async def _serves(settings, tmux_id: str) -> bool:
    """Whether the tmux session of id `tmux_id` runs sala itself, or is the Shell drawer's, which no page of another
    machine gets."""
    listed = await T.run_tmux(settings, "list-sessions", "-F", "#{session_id} #{session_name}")
    ids = {label: ident for ident, label in (line.split(" ", 1) for line in listed.splitlines())}
    served = ("sala-server", SHELL_SESSION, sala_setting("SALA_RC_SESSION").strip() or "claude-rc")
    return tmux_id in {ids.get(label) for label in served}


async def _pane_of(settings, pid: int, session_id: str) -> str | None:
    """The pane of that very session; None for another one at this pid, or a session that runs sala itself."""
    s = await run_in_threadpool(S.find_session, settings, pid)
    if s is None or s.session_id != session_id or not s.pane_id:
        return None
    try:
        top = await T.pane_pid(settings, s.pane_id)
        inside = await T.run_tmux(settings, "display-message", "-p", "-t", s.pane_id, "#{session_id}")
        served = await _serves(settings, inside.strip())
    except (T.TmuxError, TimeoutError):
        return None
    return s.pane_id if S.is_same_or_descendant(s.pid, top) and not served else None


async def stop(tasks: list[asyncio.Task]) -> None:
    """Cancels a socket's tasks and waits for them. Not gather: cancelled while it waits, gather raises a CancelledError
    without the caller's cancel message, so the anyio scope that cancelled us does not know its own and lets it out."""
    for t in tasks:
        if t.done() and not t.cancelled():
            t.exception()      # read, so asyncio does not log it as never retrieved
        t.cancel()
    await asyncio.wait(tasks)


class State(NamedTuple):
    """What the attached client shows now."""
    session: str
    pane: str
    mode: str
    box: TK.Box
    fits: bool          # the window has the client's size


def read_state(line: str) -> State:
    """One STATE line of list-clients."""
    f = line.split("|")
    session, pane, mode = f[1], f[2], f[3]
    left, top, width, height, off_x, off_y = (int(v or 0) for v in f[4:10])
    lines = 0 if f[10] == "off" else int(f[10]) if f[10].isdigit() else 1
    columns, rows, window_width, window_height = (int(v or 0) for v in f[12:16])
    # a window larger than the client is cut to what shows: past that are the status lines, whose clicks and wheel
    # tmux's own bindings turn into a switch of session or window
    x, y = max(left - off_x, 0), max(top - off_y, 0)
    right, bottom = min(left - off_x + width, columns), min(top - off_y + height, rows - lines)
    box = TK.Box(x, y + (lines if f[11] == "top" else 0), max(right - x, 0), max(bottom - y, 0))
    return State(session, pane, mode, box, (columns, rows - lines) == (window_width, window_height))


# (tmux socket, session) -> [clients of it here, its own detach-on-destroy before the first; "" when it had none]
_KEPT: dict[tuple[str, str], list] = {}


class Attached:
    """A tmux client of one session on a pty of its own: what it draws is read, and only mouse reports are written."""

    def __init__(self, settings, session: str, pane: str, prefix: bytes | None):
        self.settings, self.session, self.pane, self.prefix = settings, session, pane, prefix
        self.pty = -1
        self.proc: asyncio.subprocess.Process | None = None
        self.kept: tuple[str, str] | None = None
        self.gate, self.prefixed, self.resized = TK.MouseGate(), False, 0.0

    async def open(self, columns: int, rows: int) -> None:
        await self._keep()
        self.pty, slave = os.openpty()
        try:
            self.size(columns, rows)
            socket = self.settings.tmux_socket_name
            env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")} | {"TERM": TERM}
            self.proc = await asyncio.create_subprocess_exec(
                "tmux", *(["-L", socket] if socket else []), "-u", "-T", "RGB", "attach-session", "-E",
                "-t", self.session, stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
        finally:
            os.close(slave)
        os.set_blocking(self.pty, False)

    async def _keep(self) -> None:
        """The client is to leave when its session ends: a user's tmux.conf may have tmux move it to another session."""
        key = (self.settings.tmux_socket_name or "", self.session)
        if (kept := _KEPT.get(key)) is None:
            before = await T.run_tmux(self.settings, "show-options", "-t", self.session, "-v", "detach-on-destroy")
            kept = _KEPT.setdefault(key, [0, before.strip()])      # the first to have read it, before any of us set it
        kept[0] += 1
        self.kept = key
        await T.run_tmux(self.settings, "set-option", "-t", self.session, "detach-on-destroy", "on")

    async def _give_back(self) -> None:
        """detach-on-destroy as it was, once no client of the session is left here."""
        key, self.kept = self.kept, None
        if key is None:
            return
        kept = _KEPT[key]
        kept[0] -= 1
        if kept[0]:
            return
        del _KEPT[key]
        value = [kept[1]] if kept[1] else []
        with contextlib.suppress(T.TmuxError, TimeoutError, OSError):      # the session may have ended
            await T.run_tmux(self.settings, "set-option", *([] if value else ["-u"]), "-t", self.session,
                             "detach-on-destroy", *value)

    def size(self, columns: int, rows: int) -> None:
        fcntl.ioctl(self.pty, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))
        self.signal_size()

    def signal_size(self) -> None:
        """The pty is not the client's controlling terminal, so the change is told to it here. It also makes this
        client the latest one, which tmux's window-size "latest" sizes the window by."""
        if self.proc is not None and self.proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self.proc.send_signal(signal.SIGWINCH)

    async def read(self, seconds: float) -> bytes | None:
        """What the client has drawn, b"" when nothing came in `seconds`, None once it has gone."""
        loop = asyncio.get_running_loop()
        ready = loop.create_future()

        def readable() -> None:
            if not ready.done():
                ready.set_result(None)

        loop.add_reader(self.pty, readable)
        try:
            await asyncio.wait_for(ready, seconds)
        except TimeoutError:
            return b""
        finally:
            loop.remove_reader(self.pty)
        await asyncio.sleep(0.01)      # a redraw arrives whole
        got = bytearray()
        while len(got) < OUTPUT_MAX:
            try:
                piece = os.read(self.pty, 8192)
            except BlockingIOError:
                break
            except OSError:
                piece = b""
            if not piece:
                return bytes(got) or None
            got += piece
        return bytes(got)

    async def state(self) -> State | None:
        """None while, or once, tmux lists no such client."""
        if self.proc is None:
            return None
        try:
            listed = await T.run_tmux(self.settings, "list-clients", "-F", STATE)
        except T.TmuxError:      # the last session ended, and the server with it
            return None
        mine = str(self.proc.pid)
        return next((read_state(x) for x in listed.splitlines() if x.split("|", 1)[0] == mine), None)

    def on_its_pane(self, state: State) -> bool:
        """Its own session and pane, in no mode but copy mode (tmux's choosers list other sessions)."""
        return state.session == self.session and state.pane == self.pane and state.mode in ("", "copy-mode")

    async def _run(self, *args: str) -> None:
        with contextlib.suppress(T.TmuxError):      # copy mode that just ended takes no copy command
            await T.run_tmux(self.settings, *args)

    async def _copy(self, key: TK.Key) -> bool:
        """One key in copy mode: its command of termkeys.COPY, or nothing. False once it has left copy mode."""
        if not (command := TK.COPY.get(key.name or key.raw)):
            return True
        await self._run("send-keys", "-t", self.pane, "-X", command)
        return not command.endswith("cancel")

    async def type(self, data: bytes) -> bool:
        """One whole input of the page's terminal; False when the client no longer shows the session's pane."""
        state = await self.state()
        if state is None or not self.on_its_pane(state):
            return False
        if not state.fits and time.monotonic() - self.resized > 1:     # someone else typed last: be the latest again
            self.resized = time.monotonic()
            self.signal_size()
        pane, copying, raw = self.pane, state.mode == "copy-mode", bytearray()

        async def flush() -> None:
            for at in range(0, len(raw), SEND_BYTES):      # -H: bytes for the pane itself, past every tmux binding
                await T.run_tmux(self.settings, "send-keys", "-t", pane, "-H",
                                 *(f"{b:02x}" for b in raw[at:at + SEND_BYTES]))
            raw.clear()

        for token in TK.tokens(data):
            if isinstance(token, TK.Mouse):
                await flush()
                if report := self.gate.report(token, state.box):
                    with contextlib.suppress(BlockingIOError):
                        os.write(self.pty, report)
                    if token.button & 32 == 0:
                        await asyncio.sleep(0.03)    # tmux acts on it before a later key is judged
                        state = await self.state()
                        if state is None or not self.on_its_pane(state):
                            return False
                        copying = state.mode == "copy-mode"
            elif isinstance(token, TK.Paste):
                self.prefixed = False
                if not copying and token.text:
                    await flush()      # bracketed only where the pane's program asked for that
                    await T.paste(self.settings, pane, token.text.decode("utf-8", "replace"))
            elif self.prefixed:
                self.prefixed = False
                if token.raw == b"[" and not copying:
                    await flush()
                    await self._run("copy-mode", "-t", pane)
                    copying = True
                elif token.raw == self.prefix:      # prefix twice: the prefix key itself, as send-prefix does
                    if copying:
                        copying = await self._copy(token)
                    else:
                        raw += token.raw
            elif token.raw == self.prefix:
                self.prefixed = True
            elif copying:
                copying = await self._copy(token)
            elif token.name:
                await flush()
                await T.run_tmux(self.settings, "send-keys", "-t", pane, "--", token.name)
            else:
                raw += token.raw
        await flush()
        return True

    async def close(self) -> None:
        if self.pty >= 0:
            os.close(self.pty)
            self.pty = -1
        try:
            if self.proc is None or self.proc.returncode is not None:
                return
            with contextlib.suppress(ProcessLookupError):
                self.proc.terminate()      # this client, started here
            try:
                await asyncio.wait_for(self.proc.wait(), 2)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    self.proc.kill()
                await self.proc.wait()
        finally:
            await self._give_back()      # only now: the client has left


async def _look(ws: WebSocket, client: Attached) -> str:
    """Sends what the client draws, each piece only after tmux says the client still shows this pane."""
    held, seen, clock = bytearray(), False, asyncio.get_running_loop()
    began = clock.time()
    while True:
        got = await client.read(LOOK_S)
        if got is None:
            return "gone"
        held += got
        state = await client.state()
        if state is None:
            if seen or clock.time() - began > ATTACH_S or len(held) > 4 * OUTPUT_MAX:
                return "gone"
            continue
        if not client.on_its_pane(state):
            return "moved"
        seen = True
        for at in range(0, len(held), OUTPUT_MAX):
            await ws.send_text(json.dumps({"data": base64.b64encode(bytes(held[at:at + OUTPUT_MAX])).decode()}))
        held.clear()


async def _watch(ws: WebSocket, settings, pid: int, session_id: str, pane: str) -> str:
    clock = asyncio.get_running_loop()
    guard_at = clock.time()
    while True:
        await asyncio.sleep(LOOK_S)
        if await _pane_of(settings, pid, session_id) != pane:
            return "gone"
        if clock.time() - guard_at >= GUARD_S:      # the key or the owner list can change under an open one
            guard_at = clock.time()
            if not (key_matches(ws.headers) and peer_owner(ws.headers)):
                return "off"


async def _type(ws: WebSocket, settings, client: Attached, pid: int, session_id: str) -> str:
    frames, octets = rates()
    held = bytearray()
    while True:
        text = await ws.receive_text()
        if len(text) > MESSAGE_MAX:
            return "big"
        try:
            doc = json.loads(text)
            if "size" in doc:
                size = TK.size_of(doc["size"])
                if size is None:
                    return "bad"
                if not frames.take():
                    return "rate"
                client.size(*size)
                continue
            part = base64.b64decode(doc["keys"], validate=True)
            more = doc.get("more") is True
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            return "bad"
        if not part or len(part) > PART_MAX:
            return "bad"
        if not (frames.take() and octets.take(len(part))):
            log.warning("peer terminal: pid %d: typing too fast", pid)
            return "rate"
        held += part
        if len(held) > INPUT_MAX:
            return "big"
        if more:
            continue
        data, held = bytes(held), bytearray()
        if not send_on():
            continue
        if await _pane_of(settings, pid, session_id) != client.pane:
            return "gone"
        if not await client.type(data):
            return "moved"


async def _target(settings, pane: str) -> str | None:
    """The tmux id of the session whose active pane is `pane`; None when another pane is in front."""
    session = (await T.run_tmux(settings, "display-message", "-p", "-t", pane, "#{session_id}")).strip()
    active = (await T.run_tmux(settings, "display-message", "-p", "-t", f"{session}:", "#{pane_id}")).strip()
    return session if active == pane else None


def routes(settings) -> list[WebSocketRoute]:
    async def terminal(ws: WebSocket) -> None:
        if not is_peer(ws.scope):
            await ws.close(WS_POLICY_CLOSE)
            return
        if (VM.number(ws.headers.get(VM.VERSION_HEADER)) or 0) < CHAT["WS", "/api/s/{pid:int}/tty"].since:
            await ws.accept()
            await ws.send_text(json.dumps({"screen": UPDATING["ko"], "input": False}))
            await ws.close()
            return
        pid = ws.path_params["pid"]
        s = await run_in_threadpool(S.find_session, settings, pid)
        pane = None
        if s is not None and ws.query_params.get("sid") == s.session_id:
            pane = await _pane_of(settings, pid, s.session_id)
        if s is None or pane is None:
            await ws.close(WS_POLICY_CLOSE)
            return
        await ws.accept()
        log.info("peer terminal opened: time=%s pid=%d session=%s", now(), pid, s.session_id)
        client, tasks, end = None, [], ""
        try:
            first = await asyncio.wait_for(ws.receive_text(), SIZE_S)
            hello = json.loads(first) if len(first) <= MESSAGE_MAX else {}
            size = TK.size_of(hello.get("size"))
            session = await _target(settings, pane)
            if size is None:
                end = "bad"
            elif session is None:
                end = "moved"
            else:
                client = Attached(settings, session, pane, TK.prefix_byte(hello.get("prefix")))
                await client.open(*size)
                tasks = [asyncio.create_task(_look(ws, client)),
                         asyncio.create_task(_watch(ws, settings, pid, s.session_id, pane)),
                         asyncio.create_task(_type(ws, settings, client, pid, s.session_id))]
                done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    if (e := t.exception()) is None:
                        end = t.result()
                    elif not isinstance(e, WebSocketDisconnect):
                        log.warning("peer terminal ended: pid %d: %s", pid, type(e).__name__)
        except (T.TmuxError, TimeoutError, OSError, ValueError, AttributeError, RecursionError) as e:
            log.warning("peer terminal not opened: pid %d: %s", pid, type(e).__name__)
        except WebSocketDisconnect:
            pass
        finally:
            log.info("peer terminal closed: time=%s pid=%d session=%s", now(), pid, s.session_id)
            try:
                if tasks:
                    await stop(tasks)
            finally:
                if client is not None:      # after the tasks, which read its pty; also when the wait above is cancelled
                    await client.close()
            try:
                if end:
                    await ws.send_text(json.dumps({"end": end}))
                await ws.close()
            except (RuntimeError, WebSocketDisconnect):
                pass

    return [WebSocketRoute("/api/s/{pid:int}/tty", terminal)]
