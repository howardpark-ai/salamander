"""This machine's own ttyd (sala-web-ttyd.service, on its unix socket) and the parts of its protocol a relay needs.
vmtty.py decides who gets a terminal; nothing here does.

Read from ttyd 1.7.7 (src/protocol.c, src/server.h, html/src/components/terminal/xterm/index.ts): the websocket is at
<base>/ws with the subprotocol "tty", and a message's first byte is its kind. To ttyd: the opening JSON object
{"AuthToken", "columns", "rows"}, which starts the command; then "0" typed bytes, "1" a resize (JSON), "2" pause and "3"
resume. From ttyd: "0" output, "1" the window title, "2" preferences for the page (JSON). The page fetches <base>/token
before every connect, a reconnect included, and sends what it got as AuthToken."""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import json
import logging
from collections.abc import Awaitable, Callable

import h11
import wsproto
from starlette.websockets import WebSocket, WebSocketDisconnect
from wsproto import events as WE

from . import farterm as FT
from . import vmhosts as VM
from .peer_guard import WS_POLICY_CLOSE, send_on
from .signin_gate import Relayed

log = logging.getLogger("sala_web.ttyd")

INPUT, RESIZE, PAUSE, RESUME = b"0", b"1", b"2", b"3"     # to ttyd
OUTPUT, TITLE, PREFERENCES = b"0", b"1", b"2"             # from ttyd
# what the page is told in place of another machine's preferences, some of which switch features on in the browser
# (file transfer, images): what sala-web-ttyd.service sets, and nothing else
OWN_PREFERENCES = PREFERENCES + b'{"titleFixed":"tmux"}'
# one message to ttyd: its kind byte and up to 1 MiB typed or pasted. The server's ws_max_size too (app.py).
INPUT_MAX = 1 + (1 << 20)
# what a terminal's socket may hold unsent, in place of VM.Socket's own limit: a whole message, and what a TLS link's
# drain() leaves behind (up to 512 KiB)
UNSENT_MAX = 2 * INPUT_MAX
OUTPUT_MAX = 1 << 20      # one message from ttyd
PAGE_MAX = 4 << 20
SECONDS = 10.0            # to connect to ttyd and to have its page
GUARD_S = 5.0             # how often an open terminal is asked about again
CLOSE_S = 5.0             # a browser that reads nothing does not hold the close


def _size(raw: bytes) -> tuple[int, int] | None:
    """(columns, rows) of a JSON object that holds both as whole numbers, held within what a terminal can be."""
    try:
        doc = json.loads(raw)
        got = doc.get("columns"), doc.get("rows")
    except (ValueError, RecursionError, AttributeError):
        return None
    if not all(type(n) is int for n in got):
        return None
    return max(1, min(got[0], 10_000)), max(1, min(got[1], 10_000))


def _sized(size: tuple[int, int], **more: str) -> bytes:
    return json.dumps({**more, "columns": size[0], "rows": size[1]}).encode()


def parse_opening(data: bytes) -> tuple[tuple[int, int], str] | None:
    """(the size, the AuthToken) of a page's first message; None when it is not one."""
    if not data.startswith(b"{") or len(data) > 4096 or (size := _size(data)) is None:
        return None
    token = json.loads(data).get("AuthToken")
    return size, token if isinstance(token, str) else ""


def opening(size: tuple[int, int]) -> bytes:
    """The first message as it goes on: written anew, with no token. Neither ttyd asks for one."""
    return _sized(size, AuthToken="")


def to_ttyd(data: bytes, typing: bool) -> bytes | None:
    """What goes on for a message sent after the opening one: b"" nothing (typing while it is off), None for a message
    that is none of ttyd's, which ends the terminal."""
    kind = data[:1]
    if kind == INPUT:
        return data if typing else b""
    if kind == RESIZE:
        size = _size(data[1:])
        return None if size is None else RESIZE + _sized(size)
    return data if data in (PAUSE, RESUME) else None


def from_far(data: bytes) -> bytes:
    """What the page is shown of another machine's message: output and title as they are, this server's own preferences
    in place of that machine's, and nothing else."""
    if data[:1] in (OUTPUT, TITLE):
        return data
    return OWN_PREFERENCES if data[:1] == PREFERENCES else b""


def _base(settings) -> str:
    return settings.path_prefix + "/tty"      # sala-web-ttyd.service's --base-path


async def _open(settings) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    try:
        return await asyncio.wait_for(asyncio.open_unix_connection(str(settings.ttyd_socket)), SECONDS)
    except (OSError, TimeoutError):
        raise VM.Failed("unreachable") from None


async def page(settings) -> bytes:
    """ttyd's page, as this machine's ttyd serves it; VM.Failed when its socket is absent or does not answer with it."""
    reader, writer = await _open(settings)
    try:
        conn = h11.Connection(h11.CLIENT, max_incomplete_event_size=65536)
        headers = [("Host", "localhost"), ("Accept-Encoding", "identity"), ("Connection", "close")]
        writer.write(conn.send(h11.Request(method="GET", target=_base(settings) + "/", headers=headers))
                     + conn.send(h11.EndOfMessage()))
        answer = await VM.answered(reader, writer, conn, SECONDS)
        if answer.status != 200:
            raise VM.Failed("shape")
        body = await answer.read(PAGE_MAX)
        return gzip.decompress(body) if answer.headers.get("content-encoding") == "gzip" else body
    except (OSError, EOFError, TimeoutError, h11.ProtocolError):
        raise VM.Failed("unreachable") from None
    finally:
        writer.transport.abort()


async def connect(settings, session: str) -> VM.Socket:
    """A terminal of this machine's ttyd on the tmux session `session` (sala-web-ttyd-attach); the command starts when
    the opening message is sent. Nothing of another machine's request is in the address or the headers."""
    writer: asyncio.StreamWriter | None
    reader, writer = await _open(settings)
    try:
        conn = wsproto.WSConnection(wsproto.ConnectionType.CLIENT)
        writer.write(conn.send(WE.Request(host="localhost", target=f"{_base(settings)}/ws?arg={session}",
                                          subprotocols=["tty"],
                                          extra_headers=[(b"origin", b"http://localhost")])))  # ttyd --check-origin
        sock = VM.Socket(reader, writer, conn)
        await sock.accepted(SECONDS)
        writer = None
        return sock
    except (OSError, TimeoutError, wsproto.utilities.ProtocolError):
        raise VM.Failed("unreachable") from None
    finally:
        if writer is not None:
            writer.transport.abort()


async def received(ws: WebSocket) -> bytes:
    """The next message of an accepted socket, text or binary."""
    got = await ws.receive()
    if got["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(got.get("code", 1000))
    data = got.get("bytes")
    return data if data is not None else (got.get("text") or "").encode("utf-8", "replace")


async def close(ws: WebSocket, code: int = 1000) -> None:
    """ttyd's page opens a socket again by itself after any code but 1000, where it waits for Enter."""
    with contextlib.suppress(RuntimeError, WebSocketDisconnect, TimeoutError):
        await asyncio.wait_for(ws.close(code), CLOSE_S)


async def relay(ws: WebSocket, far: VM.Socket, may: Callable[[], Awaitable[bool]],
                shown: Callable[[bytes], bytes] = lambda data: data, held: Relayed | None = None) -> None:
    """A terminal after its opening message, until either end closes or `may` says no; both are closed. `ws` is who asks
    for it, `far` is nearer the command. `may` is asked before every message that goes to the command, and by a task of
    its own, so that a send nobody reads cannot keep a terminal open. Output is never dropped: each message is sent
    before the next one is read. Once `held` is over nothing goes either way, and both are closed at once."""

    far.UNSENT_MAX = UNSENT_MAX

    def over() -> bool:
        return held is not None and held.over()

    async def down() -> int:
        while (data := await far.receive_bytes(OUTPUT_MAX)) is not None:
            if over():
                return 1000
            if data := shown(data):
                await ws.send_bytes(data)
        return 1000 if far.close_code == 1000 else 1011

    async def up() -> int:
        while True:
            data = await received(ws)
            if not await may():
                return WS_POLICY_CLOSE
            if over():      # after may(), which waits: nothing is typed once the sign-ins have ended
                return 1000
            if len(data) > INPUT_MAX:
                return 1009
            passed = to_ttyd(data, send_on())
            if passed is None:
                return 1003
            if passed:
                await far.send_bytes(passed)

    async def guard() -> int:
        while True:
            await asyncio.sleep(GUARD_S)
            if not await may():
                return WS_POLICY_CLOSE

    async def ended(one: Relayed) -> int:
        await one.wait()
        return 1000

    tasks = [asyncio.create_task(t()) for t in (down, up, guard)]
    if held is not None:
        tasks.append(asyncio.create_task(ended(held)))
    code = 1011
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if (e := t.exception()) is None:
                code = t.result()
            elif not isinstance(e, WebSocketDisconnect):
                log.warning("terminal relay ended: %s", type(e).__name__)
    finally:
        far.close()      # first: a cancelled wait below must not leave it open
        await FT.stop(tasks)
        await close(ws, 1000 if over() else code)     # 1000: ttyd's page does not open it again by itself
