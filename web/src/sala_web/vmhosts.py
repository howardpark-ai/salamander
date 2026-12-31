"""The other machines (VM hosts) this one reaches, and how a request to one is made. Importable by itself: anything that
talks to a host (the forwarded chat, notifications) takes the list and the request from here.

SALA_PEERS_FILE names a JSON file, read at each call:

    {"peers": [{"name": "vm-a", "url": "https://127.0.0.1:18443", "key_file": "/path/vm-a.key",
                "cert_file": "/path/vm-a.crt"}]}

    hosts()                  every host of the file
    host(name)               one of them, or None
    await request(h, "GET", "/api/sessions", user=None, body=None, content_type=None, seconds=20)
                             an Answer: .status, .headers, `async for piece in .body()`, .close()

The certificate is pinned (the one in cert_file and no other), compared before the key is sent. A request is sent once
and never again: Failed.sent says whether any of it may have reached the host."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import ssl
import time
from pathlib import Path
from collections.abc import AsyncIterator
from typing import NamedTuple
from urllib.parse import urlsplit
import re

import h11
import wsproto
from wsproto import events as WE

from .config import config_path, sala_setting

log = logging.getLogger("sala_web.vmhosts")

FILE_ENV = "SALA_PEERS_FILE"
CHAT_ENV = "SALA_VM_CHAT_HOSTS"
NEVER_ENV = "SALA_NEVER_START_FILE"
HOME_ENV = "SALA_CHAT_HOST"
MAX_HOSTS = 8
KEY_HEADER = "x-sala-peer-key"
USER_HEADER = "x-sala-peer-user"  # who is signed in at the machine that asks
VERSION_HEADER = "x-sala-version"
FROM_HEADER = "x-sala-peer-from"  # set by the listener in front of the asked machine: the address that reached it
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
VERSION_WORD = re.compile(r"[A-Za-z0-9._-]{1,64}")  # another machine's version, fit to say back to it
# The number of the exchange format: what two machines say to each other (the routes of peer_guard, their fields and
# headers). Raised only when that changes, never for other code, so two releases talk across a deploy. A side serves its
# own number and the one before; a call that needs a newer format than the other side has is refused (Route.since).
EXCHANGE = 1
VERSION = str(EXCHANGE)  # what VERSION_HEADER says
# a release from before the numbers said one hash of its own code; its format is number 0
_CODE_HASH = re.compile(r"[0-9a-f]{16}")


def number(word: str | None) -> int | None:
    """The exchange number a header says; None for no header or one that says no number."""
    if word is None:
        return None
    if _CODE_HASH.fullmatch(word):
        return 0
    return int(word) if re.fullmatch(r"[0-9]{1,9}", word) else None


def serves(word: str | None, since: int = 0) -> bool:
    """Whether a request that says `word` is answered: this side's number or the one before, and at least `since`."""
    n = number(word)
    return n is not None and EXCHANGE - 1 <= n <= EXCHANGE and n >= since


def speak(theirs: str | None) -> str | None:
    """What to say to a machine last heard saying `theirs` (None: it says what this side says, or was not heard): this
    side's number, or the other's word when that is the one before (a code hash is said back, its release takes no
    other). None: the two are further apart, and nothing is written."""
    if theirs is None:
        return VERSION
    n = number(theirs)
    if n is None or not EXCHANGE - 1 <= n <= EXCHANGE + 1:
        return None
    return theirs if n < EXCHANGE else VERSION


class Peer(NamedTuple):
    label: str  # the peers file's "name"
    host: str
    port: int
    key_file: str
    cert_file: str
    tag: str = ""  # the peers file's "label": what the page shows for this machine. The name stays its address

    @property
    def loopback(self) -> bool:
        if self.host == "localhost":
            return True
        try:
            return ipaddress.ip_address(self.host).is_loopback
        except ValueError:
            return False


class Failed(Exception):
    """A request that gave nothing usable; the argument is a fixed word, never the other side's text."""

    def __init__(self, word: str, sent: bool = False):
        super().__init__(word)
        self.sent = sent


def _peer(x: object) -> Peer | None:
    if not isinstance(x, dict):
        return None
    name, url, key, cert = (x.get(k) for k in ("name", "url", "key_file", "cert_file"))
    if not (
        isinstance(name, str)
        and _NAME.fullmatch(name)
        and isinstance(url, str)
        and isinstance(key, str)
        and isinstance(cert, str)
    ):
        return None
    try:
        at = urlsplit(url)
        port = at.port
    except ValueError:
        return None
    if at.scheme != "https" or not at.hostname or port is None or at.path not in ("", "/") or at.query or at.username:
        return None
    tag = x.get("label")
    return Peer(name, at.hostname, port, key, cert, tag if isinstance(tag, str) and _NAME.fullmatch(tag) else "")


_good: dict[str, list[tuple[Peer, dict]]] = {}   # path -> its entries as last read whole


def _entries(keep: bool) -> list[tuple[Peer, dict]]:
    """(the host, its entry) for each host of SALA_PEERS_FILE, read now; [] when it is unset, unreadable or not of the
    shape above. With `keep`, a file that can not be read (gone, or caught half written) gives its last good list: for
    what must not be lifted by that, never for reaching a host. {"peers": []} is a good list."""
    path = sala_setting(FILE_ENV).strip()
    if not path:
        return []
    try:
        got = json.loads(Path(path).expanduser().read_text())["peers"]
        found = [(p, x) for x in got[:MAX_HOSTS] if (p := _peer(x))]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        log.warning("%s cannot be read as a list of peers", FILE_ENV)
        return _good.get(path, []) if keep else []
    _good[path] = list({p.label: (p, x) for p, x in found}.values())
    return _good[path]


def hosts(keep: bool = False) -> list[Peer]:
    """The hosts of SALA_PEERS_FILE (_entries)."""
    return [p for p, _ in _entries(keep)]


def _never_start() -> set[str]:
    """The names of SALA_NEVER_START_FILE, lower case, read as lib/common.sh name_list_scan reads them; none when it is
    unset or cannot be read."""
    path = sala_setting(NEVER_ENV).strip()
    if not path:
        return set()
    at = Path(config_path()).parent / Path(path).expanduser()   # an absolute path stays as it is
    try:
        text = at.read_bytes().decode("latin-1") if at.is_file() else ""
    except OSError:
        return set()
    words = (w for line in re.split(r"[\r\n]", text)
             for w in re.split(r"""[ \t,"']+""", line.removeprefix("\xef\xbb\xbf").split("#")[0]))
    return {w.lower() for w in words if re.fullmatch(r"[A-Za-z0-9_-]+", w)}


def released(keep: bool = False) -> dict[str, set[str]]:
    """Host name -> the session names (lower case) whose sleeping copy on this machine gives way to that host's session:
    in the host's own "released" list in SALA_PEERS_FILE and on the never-start list. A name two hosts list is released
    to neither. Nothing when either file cannot be read (`keep`: _entries). Nothing a host sends counts here."""
    lists = {}
    for p, x in _entries(keep):
        label = p.label
        names = x.get("released")
        if isinstance(names, list) and all(isinstance(n, str) for n in names):
            lists[label] = {n.lower() for n in names}
    never = _never_start()
    return {label: {n for n in names & never if sum(n in other for other in lists.values()) == 1}
            for label, names in lists.items()}


def host(name: str) -> Peer | None:
    return next((p for p in hosts() if p.label == name), None)


def chat_names() -> set[str]:
    """The hosts whose chats this machine serves as its own (SALA_VM_CHAT_HOSTS, comma list). Empty: none."""
    return {x.strip() for x in sala_setting(CHAT_ENV).split(",") if x.strip()}


def chat_hosts(keep: bool = False) -> list[Peer]:
    names = chat_names()
    return [p for p in hosts(keep) if p.label in names] if names else []


def chat_host(name: str) -> Peer | None:
    return next((p for p in chat_hosts() if p.label == name), None)


def chat_home(keep: bool = False) -> Peer | None:
    """The VM the owner's chat session lives in (SALA_CHAT_HOST), while it is one of chat_hosts(). None: it is here."""
    name = sala_setting(HOME_ENV).strip()
    return next((p for p in chat_hosts(keep) if p.label == name), None) if name else None


def credentials(peer: Peer) -> tuple[str, bytes]:
    """(the key, the pinned certificate in DER); Failed("files") or Failed("off")."""
    try:
        key = Path(peer.key_file).expanduser().read_text().strip()
        pin = ssl.PEM_cert_to_DER_cert(Path(peer.cert_file).expanduser().read_text().strip())
    except (OSError, ValueError):
        raise Failed("files") from None
    if not key:
        raise Failed("off")
    return key, pin


class Answer:
    """One answer: the status and headers are read, the body is read as it is asked for."""

    def __init__(self, reader, writer, conn, status: int, headers: dict[str, str], seconds: float):
        self._reader, self._writer, self._conn, self._seconds = reader, writer, conn, seconds
        self.status, self.headers = status, headers

    async def body(self, total: float | None = None, cap: int | None = None) -> AsyncIterator[bytes]:
        """The body in pieces; a wait longer than `seconds` between two ends it as Failed, and so do more than `total`
        seconds or `cap` bytes in all."""
        end, size = None if total is None else time.monotonic() + total, 0
        while True:
            wait = self._seconds if end is None else min(self._seconds, end - time.monotonic())
            if wait <= 0:
                raise Failed("unreachable", True)
            event = await _event(self._reader, self._conn, wait)
            if isinstance(event, h11.Data):
                size += len(event.data)
                if cap is not None and size > cap:
                    raise Failed("size", True)
                yield bytes(event.data)
            elif isinstance(event, h11.EndOfMessage):
                return
            else:
                raise Failed("unreachable", True)

    async def read(self, limit: int) -> bytes:
        """The whole body, at most `limit` bytes, within `seconds` in all."""

        async def all_of_it() -> bytes:
            raw = bytearray()
            async for piece in self.body():
                raw += piece
                if len(raw) > limit:
                    raise Failed("size", True)
            return bytes(raw)

        try:
            return await asyncio.wait_for(all_of_it(), self._seconds)
        except TimeoutError:
            raise Failed("unreachable", True) from None

    def close(self) -> None:
        self._writer.transport.abort()


async def _event(reader, conn, seconds: float):
    try:
        while (event := conn.next_event()) is h11.NEED_DATA:
            conn.receive_data(await asyncio.wait_for(reader.read(65536), seconds))
        return event
    except (OSError, TimeoutError, h11.ProtocolError):
        raise Failed("unreachable", True) from None


async def answered(reader, writer, conn, seconds: float) -> Answer:
    """The status and headers of the answer to a request already written, within `seconds` in all."""

    async def head():   # one deadline for all of it, however slowly it comes
        while not isinstance(event := await _event(reader, conn, seconds), h11.Response):
            if not isinstance(event, h11.InformationalResponse):
                raise Failed("unreachable", True)
        return event

    event = await asyncio.wait_for(head(), seconds)
    got = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in event.headers}
    return Answer(reader, writer, conn, event.status_code, got, seconds)


async def request(
    peer: Peer,
    method: str,
    target: str,
    *,
    user: str | None = None,
    body: bytes | None = None,
    content_type: str | None = None,
    version: str = VERSION,  # said as this side's: speak(), or the host's own word for a read of one further off
    seconds: float = 20.0,
    connect_seconds: float = 5.0,
) -> Answer:
    """One request to `peer`, sent once. The headers are these and no other: nothing of a browser's goes along."""
    key, pin = credentials(peer)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # the pin below is the check: the one certificate, before a byte of the request
    writer = None
    sent = False
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(peer.host, peer.port, ssl=ctx), connect_seconds
        )
        if writer.get_extra_info("ssl_object").getpeercert(binary_form=True) != pin:
            raise Failed("certificate")
        headers = [
            ("Host", f"{peer.host}:{peer.port}"),
            (KEY_HEADER, key),
            (VERSION_HEADER, version),
            ("Accept-Encoding", "identity"),
            ("Connection", "close"),
        ]
        if user:
            headers.append((USER_HEADER, user))
        if content_type:
            headers.append(("Content-Type", content_type))
        if body is not None:
            headers.append(("Content-Length", str(len(body))))
        conn = h11.Connection(h11.CLIENT, max_incomplete_event_size=65536)
        data = conn.send(h11.Request(method=method, target=target, headers=headers))
        if body:
            data += conn.send(h11.Data(data=body))
        data += conn.send(h11.EndOfMessage())
        sent = True
        writer.write(data)
        await asyncio.wait_for(writer.drain(), seconds)
        answer = await answered(reader, writer, conn, seconds)
        writer = None
        return answer
    except (OSError, TimeoutError, ValueError, h11.ProtocolError):
        raise Failed("unreachable", sent) from None
    finally:
        if writer is not None:
            writer.transport.abort()


class Socket:
    """An open websocket: text frames between two machines, binary ones where a terminal is relayed (ttyd.py)."""

    UNSENT_MAX = 1 << 16     # a host that pings or is typed to and does not read is dropped, not buffered for

    def _write(self, data: bytes) -> None:
        if self._writer.transport.get_write_buffer_size() > self.UNSENT_MAX:
            raise Failed("size", True)
        self._writer.write(data)

    def __init__(self, reader, writer, conn):
        self._reader, self._writer, self._conn = reader, writer, conn
        self._part: list = []   # the frames of the message being read
        self._size = 0
        self._events: list = []
        self.close_code: int | None = None  # what the other end closed with, once it has

    async def _next(self):
        while not self._events:
            data = await self._reader.read(65536)
            self._conn.receive_data(data or None)
            self._events = list(self._conn.events())
            if not data and not self._events:
                raise Failed("unreachable", True)
        return self._events.pop(0)

    async def accepted(self, seconds: float) -> WE.AcceptConnection:
        """The other end's yes to the handshake; Failed("refused") for any other answer."""
        event = await asyncio.wait_for(self._next(), seconds)
        if not isinstance(event, WE.AcceptConnection):
            raise Failed("refused", True)
        return event

    async def receive(self, limit: int) -> str | None:
        """The next text message, None when the host closed; Failed for anything else."""
        got = await self._message(limit, WE.TextMessage)
        return None if got is None else "".join(got)

    async def receive_bytes(self, limit: int) -> bytes | None:
        """The same for a binary message."""
        got = await self._message(limit, WE.BytesMessage)
        return None if got is None else b"".join(got)

    async def _message(self, limit: int, kind: type[WE.TextMessage] | type[WE.BytesMessage]) -> list | None:
        """The pieces of the next message of `kind`, at most `limit` long in all. Nothing more is read from the socket
        than the caller asks for, so a slow reader holds the sender back."""
        try:
            while True:
                event = await self._next()
                if isinstance(event, kind):
                    self._part.append(event.data)
                    self._size += len(event.data)
                    if self._size > limit:
                        raise Failed("size", True)
                    if event.message_finished:
                        got, self._part, self._size = self._part, [], 0
                        return got
                elif isinstance(event, WE.Ping):
                    self._write(self._conn.send(event.response()))
                elif isinstance(event, WE.CloseConnection):
                    self.close_code = int(event.code)
                    return None
                elif not isinstance(event, WE.Pong):
                    raise Failed("shape", True)
        except (OSError, wsproto.utilities.ProtocolError):
            raise Failed("unreachable", True) from None

    async def send(self, text: str) -> None:
        await self._send(WE.TextMessage(data=text))

    async def send_bytes(self, data: bytes) -> None:
        await self._send(WE.BytesMessage(data=data))

    async def _send(self, message: WE.Event) -> None:
        try:
            self._write(self._conn.send(message))
            await self._writer.drain()
        except (OSError, wsproto.utilities.ProtocolError):
            raise Failed("unreachable", True) from None

    def close(self) -> None:
        self._writer.transport.abort()


async def websocket(peer: Peer, target: str, *, user: str, version: str = VERSION, seconds: float = 10.0) -> Socket:
    """A websocket to `peer`, pinned as a request is. Failed("version") when it answers in another number, "refused"
    when it says no."""
    key, pin = credentials(peer)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    writer = None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(peer.host, peer.port, ssl=ctx), seconds)
        if writer.get_extra_info("ssl_object").getpeercert(binary_form=True) != pin:
            raise Failed("certificate")
        conn = wsproto.WSConnection(wsproto.ConnectionType.CLIENT)
        headers = [(KEY_HEADER.encode(), key.encode()), (VERSION_HEADER.encode(), version.encode()),
                   (USER_HEADER.encode(), user.encode())]
        writer.write(conn.send(WE.Request(host=f"{peer.host}:{peer.port}", target=target, extra_headers=headers)))
        sock = Socket(reader, writer, conn)
        event = await sock.accepted(seconds)
        got = {bytes(k).decode("latin-1").lower(): bytes(v).decode("latin-1") for k, v in event.extra_headers}
        if got.get(VERSION_HEADER) != version:
            raise Failed("version", True)
        writer = None
        return sock
    except (OSError, TimeoutError, ValueError, wsproto.utilities.ProtocolError):
        raise Failed("unreachable") from None
    finally:
        if writer is not None:
            writer.transport.abort()
