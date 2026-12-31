"""A linked machine's full terminals in this page's own view: ttyd's front, with the connection relayed (ttyd.py).

There are two, each switched on by its own settings, on the page server and on that machine:
  the Shell drawer's shell    SALA_SHELL_HOST          SALA_PEER_SHELL
  one session's terminal      SALA_VM_TERMINAL_HOSTS   SALA_PEER_TERMINAL

Their two sides:
  there  WS /api/shell/tty and WS /api/session/tty/{sid}, for the linked page's admin (peer_guard.shell_allowed,
         terminal_allowed): that machine's own ttyd, attached to its shell session (shell_session), or to the tmux
         session its own list has that session in (session_terminal).
  here   for the shell GET /vm-shell/ (this server's own ttyd page, never one of the other machine's), GET
         /vm-shell/token (a one-use token, which ttyd's page sends as AuthToken) and WS /vm-shell/ws (the relay); for a
         session the same three under /vm-term/{host}/{sid}/. Only for the signed-in admin whose address
         SALA_PEER_ADMIN_EMAIL names here too (shelllink.admin), asked at each of them.
         Wherever signin_gate.close_terminals ends this server's web terminals it ends these relays too, and no token or
         socket from before that opens one.

None of these is a route of the app's. Door answers them only while they are switched on and asked by the right caller;
anything else goes on into the app, which answers it as it answers any address it does not know."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import socket
import time
from typing import NamedTuple, cast
from urllib.parse import parse_qsl

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import farterm as FT
from . import sessions as S
from . import shelllink as SL
from . import tmuxio as T
from . import ttyd as TY
from . import vmhosts as VM
from .apphelpers import _cross_origin
from .config import SHELL_SESSION, chat_session
from .peer_guard import (
    ADMIN_MARK,
    KEY_FILE_ENVS,
    SESSION_ID,
    SESSION_TTY,
    SHELL,
    WS_POLICY_CLOSE,
    is_peer,
    key_matches,
    linked_terminal,
)
from .signin_gate import Relayed, Relays

log = logging.getLogger("sala_web.vmtty")

SHELL_PAGE = "/vm-shell/"       # not under /tty, which a proxy hands to ttyd itself
SESSION_PAGE = "/vm-term/"      # then {host}/{sid}/
OPEN_S = 10.0             # for the opening message of a socket just accepted
TICKET_S = 60.0
TICKETS_MAX = 64
_TMUX_NAME = re.compile(r"[A-Za-z0-9_-]+")   # what sala-web-ttyd-attach takes and tmux keeps as written
_ATTACH_NAME = re.compile(r"[A-Za-z0-9._-]+")   # what sala-web-ttyd-attach takes
LEAVE_S, LEAVE_STEP_S = 5.0, 0.25               # for a closed terminal's tmux client to be gone

PAGE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "frame-ancestors 'self'", "Permissions-Policy": "clipboard-read=()"}
# Ahead of ttyd's own script in the page: what the other machine's terminal shows may set the clipboard and never read
# it, and sets it only while this is the terminal in front of the reader. ttyd 1.7.7 writes it with execCommand("copy")
# when a selection changes; the rest is held shut for a ttyd that does more.
CLIPBOARD_GUARD = b"""<script>(() => {
const front = () => { const f = window.frameElement;
  return document.visibilityState === "visible" && document.hasFocus() && (!f || f.getClientRects().length > 0); };
const c = navigator.clipboard;
if (c) {
  const text = c.writeText && c.writeText.bind(c), items = c.write && c.write.bind(c);
  const no = () => Promise.reject(new Error("this terminal is not in front"));
  c.readText = () => Promise.resolve("");
  c.read = () => Promise.resolve([]);
  c.writeText = (t) => (front() && text ? text(t) : no());
  c.write = (d) => (front() && items ? items(d) : no());
}
const command = document.execCommand.bind(document);
document.execCommand = (name, ...rest) => {
  const k = String(name).toLowerCase();
  if (k === "paste" || ((k === "copy" || k === "cut") && !front())) return false;
  return command(name, ...rest);
};
})();</script>"""


class Tickets:
    """One-use tokens for a terminal's socket, kept as appgoogle.AppGoogle keeps its nonces: random, in memory, bounded,
    and gone once taken whether or not it was good. Each is for one signed-in admin, one terminal and one count of the
    sign-ins' ends (`whom`)."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._live: dict[str, tuple[tuple, float]] = {}

    def new(self, whom: tuple) -> str | None:
        now = self.clock()
        for k in [k for k, (_, until) in self._live.items() if until <= now]:
            del self._live[k]
        if len(self._live) >= TICKETS_MAX:
            return None
        token = secrets.token_urlsafe(32)
        self._live[token] = (whom, now + TICKET_S)
        return token

    def take(self, token: str, whom: tuple) -> bool:
        """True when `token` was issued for `whom` and is still live. It is gone either way."""
        held = self._live.pop(token, None)
        return held is not None and held[0] == whom and held[1] > self.clock()


async def shell_session(settings) -> str | None:
    """The tmux session the Shell drawer of a linked page attaches, made when it is missing and set so that a client on
    it ends with it and never moves on to another session. None when there is none to give. The one place this choice is
    made."""
    tmux_name = SHELL_SESSION
    if not _TMUX_NAME.fullmatch(tmux_name) or FT._serves(tmux_name) or tmux_name == chat_session():
        return None
    try:
        await T.ensure_shell_session(settings)
        await T.run_tmux(settings, "set-option", "-t", "=" + tmux_name + ":", "detach-on-destroy", "on")
    except (T.TmuxError, OSError, TimeoutError):
        return None
    return tmux_name


async def session_terminal(settings, sid: str) -> str | None:
    """The tmux session a linked page's terminal of session `sid` attaches, as this machine's own Terminal view would:
    the one the pane of that very session is in, found in this machine's own list. None for an id the list does not
    have, or a session that runs sala itself."""
    try:
        live = await run_in_threadpool(S.read_live_sessions, settings)
        found = next((x for x in live if x.session_id == sid), None)
        if found is None or (pane := await FT._pane_of(settings, found.pid, sid)) is None:
            return None
        name = (await T.run_tmux(settings, "display-message", "-p", "-t", pane, "#{session_name}")).strip()
    except (T.TmuxError, OSError, TimeoutError):
        return None
    return name if _ATTACH_NAME.fullmatch(name) else None


async def _windows(settings, name: str) -> list[tuple[str, int, int, str]]:
    """(window, columns, rows, its own window-size option or "") of each window of a tmux session."""
    form = "#{window_id} #{window_width} #{window_height}"
    out = await T.run_tmux(settings, "list-windows", "-t", "=" + name, "-F", form)
    got = []
    for line in out.splitlines():
        window, width, height = line.split()
        mode = await T.run_tmux(settings, "show-options", "-w", "-q", "-v", "-t", window, "window-size")
        got.append((window, int(width), int(height), mode.strip()))
    return got


async def _restore(settings, name: str, noted: list) -> None:
    """Once no client is on the session, each window that is no longer the size it was gets that size, and then the
    window-size option it had: resize-window leaves it on "manual". A client that stays decides the size itself."""
    for _ in range(int(LEAVE_S / LEAVE_STEP_S)):
        await asyncio.sleep(LEAVE_STEP_S)      # first: a client closed this moment may not be gone, or not yet there
        try:
            clients = await T.run_tmux(settings, "list-clients", "-t", "=" + name, "-F", "#{client_pid}")
        except T.TmuxError:
            return      # the session has ended, as the drawer's does with its shell: no window is left to put back
        if not clients.strip():
            break
    else:
        return
    now = {window: (width, height) for window, width, height, _ in await _windows(settings, name)}
    for window, width, height, mode in noted:
        if now.get(window) in (None, (width, height)):
            continue
        await T.run_tmux(settings, "resize-window", "-t", window, "-x", str(width), "-y", str(height))
        put = ["-t", window, "window-size", mode] if mode else ["-u", "-t", window, "window-size"]
        await T.run_tmux(settings, "set-option", "-w", *put)


class Sizes:
    """The window sizes of the tmux sessions this server's linked terminals are on. With no client left on a session,
    tmux keeps its windows at the last client's size, so each is noted before the first such terminal attaches and put
    back when the last one has gone."""

    def __init__(self):
        self._open: dict[str, int] = {}
        self._noted: dict[str, list] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def note(self, settings, name: str) -> None:
        """Before a terminal attaches; TmuxError, OSError, TimeoutError or ValueError when the sizes cannot be had."""
        async with self._locks.setdefault(name, asyncio.Lock()):
            if not self._open.get(name):
                self._noted[name] = await _windows(settings, name)
            self._open[name] = self._open.get(name, 0) + 1

    async def put_back(self, settings, name: str) -> None:
        """After it has gone, however it went."""
        async with self._locks.setdefault(name, asyncio.Lock()):
            self._open[name] -= 1
            if self._open[name]:
                return
            del self._open[name]
            try:
                await _restore(settings, name, self._noted.pop(name))
            except (T.TmuxError, OSError, TimeoutError, ValueError) as e:
                log.warning("linked terminal: the window size of %r was not put back: %s", name, type(e).__name__)


class Asked(NamedTuple):
    leaf: str      # "" the page, "token", "ws"
    host: str      # the linked machine it names, or the shell's (SALA_SHELL_HOST)
    sid: str       # the session; "" for the shell


def _named(asked: Asked) -> bool:
    """This server's own switch still names that machine for that terminal."""
    return asked.host in SL.terminal_hosts() if asked.sid else asked.host == SL.shell_host()


def _asked(scope: Scope, path: str) -> Asked | None:
    """Which of the page server's addresses this asks for; None for no such one."""
    if path.startswith(SHELL_PAGE):
        asked = Asked(path[len(SHELL_PAGE):], SL.shell_host(), "")
    elif path.startswith(SESSION_PAGE):
        parts = path[len(SESSION_PAGE):].split("/")
        if len(parts) != 3 or not SESSION_ID.fullmatch(parts[1]):
            return None
        asked = Asked(parts[2], parts[0], parts[1])
    else:
        return None
    if not (asked.host and _named(asked)):
        return None
    if scope["type"] == "websocket":
        return asked if asked.leaf == "ws" else None
    return asked if asked.leaf in ("", "token") and scope["method"] == "GET" else None


class Door:
    """ASGI middleware, the innermost (app.py): every check before it has passed, and it asks its own."""

    def __init__(self, app: ASGIApp, settings, owners, collector, tickets: Tickets, relays: Relays):
        self.app, self.settings, self.owners = app, settings, owners
        self.collector, self.tickets, self.relays = collector, tickets, relays
        self.sizes = Sizes()
        self._putting: set[asyncio.Task] = set()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope["path"].removeprefix(scope.get("root_path", ""))
            # PeerGuard marks a peer's request here once it has checked shell_allowed or terminal_allowed
            if (scope["type"] == "websocket" and is_peer(scope) and scope.get(ADMIN_MARK) is True
                    and (theirs := linked_terminal(path))
                    and not await run_in_threadpool(SL.no_local_shell, self.settings)):
                await self._from_peer(WebSocket(scope, receive, send), *theirs)
                return
            if (asked := _asked(scope, path)) is not None:
                conn = HTTPConnection(scope)
                since = self.relays.ended     # read first: a sign-out from here on ends what this request would open
                who = await run_in_threadpool(self._who, conn, asked.host)
                if who is not None:
                    peer, user = who
                    if asked.leaf == "ws":
                        with self.relays.held(since) as held:
                            await self._browser(WebSocket(scope, receive, send), peer, user, asked, held)
                        return
                    whom = (user, peer.label, asked.sid, since)
                    response = self._token(whom) if asked.leaf == "token" else await self._page(conn)
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)

    def _who(self, conn: HTTPConnection, host: str) -> tuple[VM.Peer, str] | None:
        """(the machine, the admin's address) when this connection may have a terminal there, else None. Blocking."""
        peer = VM.chat_host(host) if host else None
        if peer is None or not peer.loopback or _cross_origin(cast(Request, conn)):   # which reads headers alone
            return None
        # a browser always names where a websocket comes from, and nothing else stops another site's page opening one
        if conn.scope["type"] == "websocket" and not conn.headers.get("origin"):
            return None
        user = SL.admin(self.owners, conn)
        return (peer, user) if user else None

    async def _page(self, conn: HTTPConnection) -> Response:
        # ttyd's page takes any of its options from its own address
        if any(k != "arg" for k, _ in parse_qsl(conn.url.query, keep_blank_values=True)):
            return PlainTextResponse("Not Found", 404)
        try:
            html = await TY.page(self.settings)
        except VM.Failed:
            return PlainTextResponse(
                "No terminal: this page is drawn by this server's own terminal service (sala-web-ttyd.service), "
                f"and its socket {self.settings.ttyd_socket} is absent or does not answer.", 503, headers=PAGE_HEADERS)
        if b"<head>" not in html:
            return PlainTextResponse("No terminal: this server's ttyd gave a page sala-web does not know.", 502,
                                     headers=PAGE_HEADERS)
        return Response(html.replace(b"<head>", b"<head>" + CLIPBOARD_GUARD, 1), media_type="text/html",
                        headers=PAGE_HEADERS)

    def _token(self, whom: tuple) -> Response:
        token = self.tickets.new(whom)
        if token is None:
            return JSONResponse({}, status_code=429, headers={"Cache-Control": "no-store"})
        return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})

    async def _browser(self, ws: WebSocket, peer: VM.Peer, user: str, asked: Asked, held: Relayed) -> None:
        """The page's socket: its token first, and only then is the other machine asked."""
        target = SESSION_TTY[1].format(sid=asked.sid) if asked.sid else SHELL[1]
        said = f"host={peer.label} user={user!r}" + (f" session={asked.sid}" if asked.sid else "")
        kind = "vm session terminal" if asked.sid else "vm shell"

        async def may() -> bool:
            return await run_in_threadpool(lambda: _named(asked) and self._who(ws, peer.label) == (peer, user))

        await ws.accept(subprotocol="tty" if "tty" in ws.scope.get("subprotocols", ()) else None)
        far = None
        try:
            opened = TY.parse_opening(await asyncio.wait_for(TY.received(ws), OPEN_S))
            if opened is None or not self.tickets.take(opened[1], (user, peer.label, asked.sid, held.since)):
                log.info("%s refused: time=%s %s: no good token", kind, FT.now(), said)
                return
            if not await may() or held.over():      # a switch or the reader's standing changed since the handshake
                log.info("%s refused: time=%s %s: no longer allowed", kind, FT.now(), said)
                return
            version = await self.collector.read_version(peer)
            if VM.speak(self.collector.other_version(peer)) is None:
                raise VM.Failed("version")
            far = await VM.websocket(peer, target, user=user, version=version)
            if held.over():      # a sign-out while this was connecting: the command is never started
                log.info("%s refused: time=%s %s: sign-in ended", kind, FT.now(), said)
                return
            await far.send_bytes(TY.opening(opened[0]))
            log.info("%s opened: time=%s %s", kind, FT.now(), said)
            try:
                await TY.relay(ws, far, may, TY.from_far, held)
            finally:
                log.info("%s closed: time=%s %s%s", kind, FT.now(), said, ": sign-in ended" if held.over() else "")
        except VM.Failed as e:
            word = str(e)      # a fixed word, never the other side's text
            log.info("%s refused: time=%s %s: %s", kind, FT.now(), said, word)
        except (TimeoutError, WebSocketDisconnect):
            pass
        finally:
            if far is not None:
                far.close()
            await TY.close(ws)      # nothing but Enter opens it again

    async def _from_peer(self, ws: WebSocket, allows, sid: str) -> None:
        """The linked page server's socket, with this machine's own ttyd on the other end."""
        user = ws.headers.get(VM.USER_HEADER, "").strip().lower()
        here = socket.gethostname().split(".")[0]
        said = f"host={here} user={user!r}" + (f" session={sid}" if sid else "")
        kind = "peer session terminal" if sid else "peer shell"

        def allowed() -> bool:
            return key_matches(ws.headers) in KEY_FILE_ENVS and allows(ws.headers)   # nor read-only now

        async def may() -> bool:
            return allowed()

        async def tmux_session() -> str | None:
            return await (session_terminal(self.settings, sid) if sid else shell_session(self.settings))

        async def serve(tmux_name: str) -> None:
            try:
                far = await TY.connect(self.settings, tmux_name)
            except VM.Failed:
                log.warning("%s refused: %s: the terminal service does not answer at %s", kind, said,
                            self.settings.ttyd_socket)
                return
            try:
                await ws.accept()
                log.info("%s opened: time=%s %s", kind, FT.now(), said)
                try:
                    opened = TY.parse_opening(await asyncio.wait_for(TY.received(ws), OPEN_S))
                    # ttyd starts the command with this message: the session is asked for again, so that one which has
                    # ended since never leaves the attach at its "type a session name" prompt (the shell is made anew)
                    if opened is None or not allowed() or await tmux_session() != tmux_name:
                        return
                    await far.send_bytes(TY.opening(opened[0]))
                    await TY.relay(ws, far, may)
                except (TimeoutError, VM.Failed, WebSocketDisconnect):
                    pass
                finally:
                    log.info("%s closed: time=%s %s", kind, FT.now(), said)
            finally:
                far.close()

        tmux_name = await tmux_session()
        if tmux_name is None:
            log.warning("%s refused: %s: no tmux session to give", kind, said)
            await TY.close(ws, WS_POLICY_CLOSE)
            return
        try:      # the windows keep their size through this, the drawer's shell and a session alike
            await self.sizes.note(self.settings, tmux_name)
        except (T.TmuxError, OSError, TimeoutError, ValueError):
            log.warning("%s refused: %s: the window sizes cannot be read", kind, said)
            await TY.close(ws, WS_POLICY_CLOSE)
            return
        try:
            await serve(tmux_name)
        finally:      # shielded: it is finished even when this request is cancelled under it
            task = asyncio.ensure_future(self.sizes.put_back(self.settings, tmux_name))
            self._putting.add(task)
            task.add_done_callback(self._putting.discard)
            await asyncio.shield(task)
            await TY.close(ws)
