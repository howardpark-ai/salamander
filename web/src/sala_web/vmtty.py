"""A linked machine's full terminal in this page's own view: ttyd's front, with the connection relayed (ttyd.py). It is
the Shell drawer's shell, switched on by SALA_SHELL_HOST on the page server and SALA_PEER_SHELL on that machine.

Its two sides:
  there  WS /api/shell/tty, for the linked page's admin (peer_guard.shell_allowed): that machine's own ttyd, attached to
         its shell session (shell_session).
  here   GET /vm-shell/ (this server's own ttyd page, never one of the other machine's), GET /vm-shell/token (a one-use
         token, which ttyd's page sends as AuthToken) and WS /vm-shell/ws (the relay). The signed-in admin only, asked at
         each of the three.

None of these is a route of the app's. Door answers them only while they are switched on and asked by the right caller;
anything else goes on into the app, which answers it as it answers any address it does not know."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import socket
import time
from typing import cast
from urllib.parse import parse_qsl

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import farterm as FT
from . import peers as PR
from . import shelllink as SL
from . import tmuxio as T
from . import ttyd as TY
from . import vmhosts as VM
from .apphelpers import _cross_origin
from .config import SHELL_SESSION, chat_session
from .peer_guard import ADMIN_MARK, KEY_FILE_ENVS, SHELL, WS_POLICY_CLOSE, is_peer, key_matches, shell_allowed

log = logging.getLogger("sala_web.vmtty")

PAGE = "/vm-shell/"       # not under /tty, which a proxy hands to ttyd itself
OPEN_S = 10.0             # for the opening message of a socket just accepted
TICKET_S = 60.0
TICKETS_MAX = 64
_TMUX_NAME = re.compile(r"[A-Za-z0-9_-]+")   # what sala-web-ttyd-attach takes and tmux keeps as written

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
    and gone once taken whether or not it was good. Each is for one signed-in admin and one terminal (`whom`)."""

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
    name = SHELL_SESSION
    if not _TMUX_NAME.fullmatch(name) or FT._serves(name) or name == chat_session():
        return None
    try:
        await T.ensure_shell_session(settings)
        await T.run_tmux(settings, "set-option", "-t", "=" + name + ":", "detach-on-destroy", "on")
    except (T.TmuxError, OSError, TimeoutError):
        return None
    return name


def _leaf(scope: Scope, path: str) -> str | None:
    """Which of the page server's three addresses this asks for: "" the page, "token", "ws"; None for no such one."""
    if not path.startswith(PAGE):
        return None
    leaf = path[len(PAGE):]
    if scope["type"] == "websocket":
        return leaf if leaf == "ws" else None
    return leaf if leaf in ("", "token") and scope["method"] == "GET" else None


class Door:
    """ASGI middleware, the innermost (app.py): every check before it has passed, and it asks its own."""

    def __init__(self, app: ASGIApp, settings, owners, collector, tickets: Tickets):
        self.app, self.settings, self.owners = app, settings, owners
        self.collector, self.tickets = collector, tickets

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope["path"].removeprefix(scope.get("root_path", ""))
            if (scope["type"] == "websocket" and path == SHELL[1] and is_peer(scope)
                    and scope.get(ADMIN_MARK) is True):     # PeerGuard marks it once it has checked shell_allowed
                await self._from_peer(WebSocket(scope, receive, send))
                return
            leaf = _leaf(scope, path)
            if leaf is not None:
                conn = HTTPConnection(scope)
                who = await run_in_threadpool(self._who, conn, SL.shell_host())
                if who is not None:
                    peer, user = who
                    whom = (user, peer.label, "shell")
                    if leaf == "ws":
                        await self._browser(WebSocket(scope, receive, send), peer, user, whom)
                        return
                    response = self._token(whom) if leaf == "token" else await self._page(conn)
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)

    def _who(self, conn: HTTPConnection, host: str) -> tuple[VM.Peer, str] | None:
        """(the machine, the admin's address) when this connection may have a terminal there; None otherwise. Blocking."""
        peer = VM.chat_host(host) if host else None
        asking = cast(Request, conn)      # the sign-in rules read headers and cookies alone
        if peer is None or not peer.loopback or is_peer(conn.scope) or _cross_origin(asking):
            return None
        # a browser always names where a websocket comes from, and nothing else stops another site's page opening one
        if conn.scope["type"] == "websocket" and not conn.headers.get("origin"):
            return None
        if not PR.may_see(self.owners, asking):
            return None
        user = self.owners.email_of(asking)
        return (peer, user) if user else None

    async def _page(self, conn: HTTPConnection) -> Response:
        # ttyd's page takes any of its options from its own address
        if any(k != "arg" for k, _ in parse_qsl(conn.url.query, keep_blank_values=True)):
            return PlainTextResponse("Not Found", 404)
        try:
            html = await TY.page(self.settings)
        except VM.Failed:
            return PlainTextResponse(
                "No terminal: this page is drawn by this server's own terminal service (sala-web-ttyd.service), and its "
                f"socket {self.settings.ttyd_socket} is absent or does not answer.", 503, headers=PAGE_HEADERS)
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

    async def _browser(self, ws: WebSocket, peer: VM.Peer, user: str, whom: tuple) -> None:
        """The page's socket: its token first, and only then is the other machine asked."""

        async def may() -> bool:
            return await run_in_threadpool(self._who, ws, SL.shell_host()) == (peer, user)

        await ws.accept(subprotocol="tty" if "tty" in ws.scope.get("subprotocols", ()) else None)
        far = None
        try:
            opened = TY.parse_opening(await asyncio.wait_for(TY.received(ws), OPEN_S))
            if opened is None or not self.tickets.take(opened[1], whom) or not await may():
                log.info("vm shell refused: time=%s host=%s user=%r: no good token", FT.now(), peer.label, user)
                return
            version = await self.collector.read_version(peer)
            if VM.speak(self.collector.other_version(peer)) is None:
                raise VM.Failed("version")
            far = await VM.websocket(peer, SHELL[1], user=user, version=version)
            await far.send_bytes(TY.opening(opened[0]))
            log.info("vm shell opened: time=%s host=%s user=%r", FT.now(), peer.label, user)
            try:
                await TY.relay(ws, far, may, TY.from_far)
            finally:
                log.info("vm shell closed: time=%s host=%s user=%r", FT.now(), peer.label, user)
        except VM.Failed as e:
            log.info("vm shell refused: time=%s host=%s user=%r: %s", FT.now(), peer.label, user, e)
        except (TimeoutError, WebSocketDisconnect):
            pass
        finally:
            if far is not None:
                far.close()
            await TY.close(ws)      # nothing but Enter opens it again

    async def _from_peer(self, ws: WebSocket) -> None:
        """The linked page server's socket, with this machine's own ttyd on the other end."""
        user = ws.headers.get(VM.USER_HEADER, "").strip().lower()
        here = socket.gethostname().split(".")[0]

        def allowed() -> bool:
            return key_matches(ws.headers) in KEY_FILE_ENVS and shell_allowed(ws.headers)   # nor read-only now

        async def may() -> bool:
            return allowed()

        session = await shell_session(self.settings)
        if session is None:
            log.warning("peer shell refused: host=%s: no shell session to give", here)
            await TY.close(ws, WS_POLICY_CLOSE)
            return
        try:
            far = await TY.connect(self.settings, session)
        except VM.Failed:
            log.warning("peer shell refused: host=%s: the terminal service does not answer at %s", here,
                        self.settings.ttyd_socket)
            await TY.close(ws, WS_POLICY_CLOSE)
            return
        try:
            await ws.accept()
            log.info("peer shell opened: time=%s host=%s user=%r", FT.now(), here, user)
            try:
                opened = TY.parse_opening(await asyncio.wait_for(TY.received(ws), OPEN_S))
                # ttyd starts the command with this message: the session is asked for again, so that a shell which has
                # exited since is made anew and the attach never ends up at its "type a session name" prompt
                if opened is None or not allowed() or await shell_session(self.settings) != session:
                    return
                await far.send_bytes(TY.opening(opened[0]))
                await TY.relay(ws, far, may)
            except (TimeoutError, VM.Failed, WebSocketDisconnect):
                pass
            finally:
                log.info("peer shell closed: time=%s host=%s user=%r", FT.now(), here, user)
        finally:
            far.close()
            await TY.close(ws)
