"""The terminal of a session on another machine, as this machine's page shows it: the same ttyd page a local session's
terminal is, with this server speaking ttyd's protocol to it and that machine's tmux client behind (farterm.py there).

    GET /api/vmtty/{host}/{pid}/{sid}/          ttyd's own page, read from this machine's ttyd on its socket
    GET /api/vmtty/{host}/{pid}/{sid}/token     {"token": ""}, which that page asks for before it connects
    WS  /api/vmtty/{host}/{pid}/{sid}/ws        ttyd 1.7.7's protocol (subprotocol "tty", binary frames)

Copy mode and prefix prefix (farterm.py) go by this machine's own tmux prefix, read for each connection.

The page sends {"AuthToken", "columns", "rows"} first, then a byte and a body: "0" input, "1" the new size as JSON, "2"
pause, "3" resume. It is sent "0" output and "2" preferences (JSON), never "1", a title.

Only an admin signed in here (peers.may_see), and only for a host of SALA_VM_CHAT_HOSTS. The other machine is trusted
less than this one: what it draws goes through termfilter.py. Logs name the opening and the closing, never a key or a
word of the screen.

A machine one exchange number behind has no terminal here until it is updated: the line is farterm.UPDATING, in the
page's language."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
from pathlib import Path
from typing import cast
from urllib.parse import quote

import h11
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import farterm as FT
from . import peers as PR
from . import termfilter as TF
from . import termkeys as TK
from . import tmuxio as T
from . import vmhosts as VM
from .appconst import PAGE_CSP
from .apphelpers import _cross_origin, _err, ui_lang
from .config import path_prefix
from .peer_guard import WS_POLICY_CLOSE, is_peer, send_on
from .request_log import plain_session

log = logging.getLogger("sala_web.fartty")

BASE = "/api/vmtty/{host}/{pid:int}/{sid}"
FAR = ("WS", "/api/s/{pid:int}/tty")      # the call made there (peer_guard.CHAT)
TTY_BYTES = 1 << 18            # one frame of the other machine
PAGE_MAX = 4 << 20
HELLO_S = 10.0
GUARD_S = 5.0
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
_PAGE_HEADERS = {**_HEADERS, "Content-Security-Policy": f"frame-ancestors 'self'; {PAGE_CSP}"}
PREFERENCES = {"enableZmodem": False, "enableTrzsz": False, "enableSixel": False}      # no files, no images
# what the terminal says when it is closed from this end; the other machine picks a word, never a line
ENDS = {
    "gone": "The session's terminal has ended.",
    "moved": "The session's active pane changed, so its terminal was closed.",
    "big": "That is too much to send at once: the terminal was closed.",
    "rate": "Too much was typed at once: the terminal was closed.",
    "lost": "Disconnected.",
}
REFUSED = ("The other machine refused the terminal. Its version of sala may be too far from this one (update the older "
           "one), or it does not serve your account.")
SILENT = "The other machine does not answer."
NO_PAGE = "This machine's ttyd does not answer, so no terminal can be drawn."


def _line(text: str) -> bytes:
    """An output frame that clears the screen of whatever was drawn and says one fixed line."""
    return b"0\x1b[0m\x1b[?1049l\x1b[?1000l\x1b[?1002l\x1b[?1003l\x1b[?1006l\x1b[2J\x1b[H" + text.encode() + b"\r\n"


async def _get(socket: Path, target: str) -> bytes | None:
    reader, writer = await asyncio.open_unix_connection(str(socket))
    try:
        conn = h11.Connection(h11.CLIENT, max_incomplete_event_size=65536)
        headers = [("Host", "localhost"), ("Accept-Encoding", "identity"), ("Connection", "close")]
        writer.write(conn.send(h11.Request(method="GET", target=target, headers=headers)) +
                     conn.send(h11.EndOfMessage()))
        status, kind, body = 0, b"", bytearray()
        while True:
            event = conn.next_event()
            if event is h11.NEED_DATA:
                conn.receive_data(await reader.read(65536))
            elif isinstance(event, h11.Response):
                status, kind = event.status_code, dict(event.headers).get(b"content-type", b"")
            elif isinstance(event, h11.Data):
                body += event.data
                if len(body) > PAGE_MAX:
                    return None
            elif isinstance(event, (h11.EndOfMessage, h11.ConnectionClosed)):
                return bytes(body) if status == 200 and b"text/html" in kind else None
    finally:
        writer.close()


async def ttyd_page(settings) -> bytes | None:
    """The page this machine's ttyd serves, under its base path (web/contrib/sala-web-ttyd.service: /tty, or with the
    path prefix in front)."""
    for target in dict.fromkeys((f"{path_prefix()}/tty/", "/tty/")):
        with contextlib.suppress(OSError, TimeoutError, h11.ProtocolError):
            if body := await asyncio.wait_for(_get(settings.ttyd_socket, target), 5):
                return body
    return None


def routes(settings, owners, collector: PR.Collector, prefs_path: Path) -> list[Route | WebSocketRoute]:
    async def admitted(conn: HTTPConnection) -> tuple[VM.Peer | None, str, str]:
        """(the host, the signed-in user, why not)."""
        peer = VM.chat_host(conn.path_params["host"])
        sid = conn.path_params["sid"]
        if peer is None or not sid.replace("-", "").isalnum() or not sid.isascii() or len(sid) > 64:
            return None, "", "not available"
        asking = cast(Request, conn)      # the sign-in rules read headers and cookies alone
        if is_peer(conn.scope) or not await run_in_threadpool(PR.may_see, owners, asking):
            return None, "", "owner only"
        user = await run_in_threadpool(owners.email_of, asking)
        return (peer, user, "") if user else (None, "", "owner only")

    async def page(request: Request) -> Response:
        _peer, _user, why = await admitted(request)
        if why:
            return _err(404 if why == "not available" else 403, why)
        body = await ttyd_page(settings)
        if body is None:
            return PlainTextResponse(NO_PAGE, status_code=502, headers=_HEADERS)
        return Response(body, media_type="text/html; charset=utf-8", headers=_PAGE_HEADERS)

    async def token(request: Request) -> Response:
        _peer, _user, why = await admitted(request)
        if why:
            return _err(404 if why == "not available" else 403, why)
        return JSONResponse({"token": ""}, headers=_HEADERS)

    async def terminal(ws: WebSocket) -> None:
        pid, sid = ws.path_params["pid"], ws.path_params["sid"]
        peer, user, why = await admitted(ws)
        # a browser always names where a websocket comes from, and nothing else stops another site's page opening one
        if not why and (not ws.headers.get("origin") or _cross_origin(cast(Request, ws))):
            why = "cross-origin request refused"
        if not why and peer is not None and not peer.loopback:
            why = "notLoopback"
        if why or peer is None:
            log.info("forward route=WS /api/vmtty refused=%s", why)
            await ws.close(WS_POLICY_CLOSE, why)
            return
        await ws.accept(subprotocol="tty" if "tty" in ws.scope.get("subprotocols", []) else None)
        log.info("forward time=%s host=%s session=%s pid=%d route=WS /api/vmtty status=open",
                 FT.now(), peer.label, plain_session(sid), pid)
        try:
            updating = FT.UPDATING[await run_in_threadpool(ui_lang, prefs_path)]
            await _relay(ws, owners, collector, peer, user, pid, sid, await tmux_prefix(settings), updating)
        finally:
            log.info("forward time=%s host=%s session=%s pid=%d route=WS /api/vmtty status=closed",
                     FT.now(), peer.label, plain_session(sid), pid)
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await ws.close(1000)      # ttyd's page waits for Enter then, and does not come back by itself

    return [Route(BASE + "/", page), Route(BASE + "/token", token), WebSocketRoute(BASE + "/ws", terminal)]


async def tmux_prefix(settings) -> str:
    """This machine's tmux prefix, so another machine's terminal answers the keys a local one does: "C-<letter>", ""
    for a prefix of another shape (then none is answered there), and C-b, tmux's own, when it cannot be read."""
    try:
        got = (await T.run_tmux(settings, "show-options", "-gv", "prefix")).strip()
    except (T.TmuxError, OSError, TimeoutError):
        return "C-b"
    return got if TK.prefix_byte(got) else ""


async def _incoming(ws: WebSocket) -> bytes:
    message = await ws.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    return message.get("bytes") or (message.get("text") or "").encode()


def _size(body: bytes) -> tuple[int, int] | None:
    try:
        doc = json.loads(body)
        return TK.size_of([doc["columns"], doc["rows"]])
    except (ValueError, TypeError, KeyError, RecursionError):
        return None


async def _relay(ws: WebSocket, owners, collector: PR.Collector, peer: VM.Peer, user: str, pid: int, sid: str,
                 prefix: str, updating: str) -> None:
    try:
        hello = await asyncio.wait_for(_incoming(ws), HELLO_S)
    except (TimeoutError, WebSocketDisconnect):
        return
    size = _size(hello)
    if size is None:
        return
    await ws.send_bytes(b"2" + json.dumps(PREFERENCES).encode())
    far = None
    try:
        version = await collector.read_version(peer)
        if not collector.may_ask(peer, FAR):      # the check every forwarded call passes (front.py)
            collector.recheck(peer)
            raise VM.Failed("updating" if VM.number(version) == VM.EXCHANGE - 1 else "version")
        far = await VM.websocket(peer, f"/api/s/{pid}/tty?sid={quote(sid)}", user=user, version=version)
        await far.send(json.dumps({"size": size, "prefix": prefix}))
    except VM.Failed as e:
        log.info("forward host=%s route=WS /api/vmtty failed=%s", peer.label, e)
        if far is not None:
            far.close()
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            said = updating if str(e) == "updating" else REFUSED if str(e) in ("version", "refused") else SILENT
            await ws.send_bytes(_line(said))
        return

    screen, gestures = TF.Screen(), TF.Gestures(TK.prefix_byte(prefix))
    flowing = asyncio.Event()
    flowing.set()

    async def down() -> str:
        while True:
            await flowing.wait()      # unread frames wait at the other machine
            text = await far.receive(TTY_BYTES)
            if text is None:
                return "lost"
            doc = json.loads(text)
            if "end" in doc:
                return doc["end"] if doc["end"] in ENDS else "lost"
            if out := screen.feed(base64.b64decode(doc["data"], validate=True)):
                await ws.send_bytes(b"0" + out)

    async def up() -> str:
        frames, octets = FT.Rate(100, 200), FT.Rate(128 * 1024, FT.INPUT_MAX)
        while True:
            got = await _incoming(ws)
            kind, body = got[:1], got[1:]
            if kind == b"0":
                if len(body) > FT.INPUT_MAX:
                    return "big"
                if not body or not send_on():
                    continue
                if gestures.saw(body):
                    screen.copy_asked()
                for at in range(0, len(body), FT.PART_MAX):      # a large paste goes in pieces, at a pace
                    part = body[at:at + FT.PART_MAX]
                    await frames.wait()
                    await octets.wait(len(part))
                    await far.send(json.dumps({"keys": base64.b64encode(part).decode(),
                                               "more": at + FT.PART_MAX < len(body)}))
            elif kind == b"1" and (new := _size(body)):
                await frames.wait()
                await far.send(json.dumps({"size": new}))
            elif kind == b"2":
                flowing.clear()
            elif kind == b"3":
                flowing.set()

    async def guard() -> str:
        while True:
            await asyncio.sleep(GUARD_S)
            if not await run_in_threadpool(PR.may_see, owners, cast(Request, ws)):
                return "lost"

    tasks = [asyncio.create_task(t()) for t in (down, up, guard)]
    end = ""
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if (error := t.exception()) is None:
                end = t.result()
            elif not isinstance(error, WebSocketDisconnect):
                log.warning("forward host=%s route=WS /api/vmtty ended: %s", peer.label, type(error).__name__)
                end = "lost"
    finally:
        far.close()      # first: a cancelled wait below must not leave it open
        await FT.stop(tasks)
        if end:
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await ws.send_bytes(_line(ENDS[end]))
