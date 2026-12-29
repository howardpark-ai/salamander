"""Other machines' sessions (web/docs/spec/peers.md): their rows and conversations, read over HTTPS with each one's peer
key (peer_guard.py).

SALA_PEERS_FILE names a JSON file, read at each request, so unsetting it (or emptying the file) switches all of it off:

    {"peers": [{"name": "vm-a", "url": "https://127.0.0.1:18443", "key_file": "/path/vm-a.key", "cert_file":
    "/path/vm-a.crt"}]}

The url is the other machine's listener, or the local end of a forward to it (contrib/peer-forward.py). The certificate
is pinned: the one in cert_file and
no other, compared before the key is sent.

What another machine answers is not trusted. An answer is size and time limited, is read as JSON only, and only the
fields below are copied out of it, each
checked: no address, no picture, no file and no HTML of theirs reaches the page, which draws their words as plain text.
Every route here is admin-level
(access.ADMIN): the owner, and where a board server is named only its admin."""

from __future__ import annotations

import asyncio
import http.client
import json
import logging
import re
import socket
import ssl
import tempfile
import threading
import time
from pathlib import Path
from typing import IO, NamedTuple
from urllib.parse import quote, urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import sessions as S
from . import transcript as TR
from .appconst import IMAGE_TYPES, PEER_FILE_MAX, UPLOAD_RE
from .apphelpers import _cross_origin, _err, image_type_of, safe_upload_name, valid_file_ref
from .config import sala_setting
from . import owner as OW
from .peer_guard import attached_refused, is_peer, send_on, typed_refused

log = logging.getLogger("sala_web.peers")

FILE_ENV = "SALA_PEERS_FILE"
LIST_EVERY = 10.0  # an older list answer is read again, behind the request that found it
LIST_KEEP = 600.0  # how long the last good list stays up while the machine does not answer
LIST_SECONDS = 8.0
READ_SECONDS = 20.0
UPLOAD_SECONDS = 60.0
FILE_SECONDS = 600.0  # a file of PEER_FILE_MAX at about 1 Mbit/s
LIST_BYTES = 2 << 20
READ_BYTES = 8 << 20
SEND_BYTES = 16 << 10
MAX_PEERS = 8
MAX_ROWS = 200
MAX_MESSAGES = 200
MAX_BLOCKS = 100
MAX_PID = 1 << 22
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_LANE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_TIME = re.compile(r"[0-9TZ:.+ -]{0,40}")
_ID = re.compile(r"[0-9A-Za-z-]{1,64}")
_WHY = re.compile(r"[A-Za-z]{1,20}")
_STATUS = {"busy", "idle", "shell", "waiting", "sleeping"}
_NO_STORE = {"Cache-Control": "no-store"}
# a block's kind -> its text fields and how long each may be; every other kind (a picture, a file) and field is left
# behind
_BLOCKS: dict[str, dict[str, int]] = {
    "text": {"text": 20000},
    "thinking": {"text": 20000},
    "command": {"text": 8000},
    "notice": {"label": 160, "text": 8000},
    "bang_output": {"label": 160, "text": 8000},
    "tool_use": {"name": 80, "summary": 200, "input": 8000},
    "tool_result": {"text": 8000},
}


class Peer(NamedTuple):
    label: str  # the peers file's "name"
    host: str
    port: int
    key_file: str
    cert_file: str


class Failed(Exception):
    """A read that gave nothing usable; the argument is a fixed word, never the other side's text."""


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
    return Peer(name, at.hostname, port, key, cert)


def configured() -> list[Peer]:
    """The peers of SALA_PEERS_FILE, read now; [] when it is unset, unreadable or not of the shape above."""
    path = sala_setting(FILE_ENV).strip()
    if not path:
        return []
    try:
        got = json.loads(Path(path).expanduser().read_text())["peers"]
        found = [p for p in map(_peer, got[:MAX_PEERS]) if p]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        log.warning("%s cannot be read as a list of peers", FILE_ENV)
        return []
    return list({p.label: p for p in found}.values())


def ask(peer: Peer, method: str, path: str, seconds: float, limit: int, body: bytes | IO[bytes] | None = None,
        content_type: str = "application/json", length: int | None = None) -> tuple[int, dict]:
    """One request to `peer`: (status, the JSON object it answered). Blocking. Failed for anything else."""
    try:
        key = Path(peer.key_file).expanduser().read_text().strip()
        pin = ssl.PEM_cert_to_DER_cert(Path(peer.cert_file).expanduser().read_text().strip())
    except (OSError, ValueError):
        raise Failed("files") from None
    if not key:
        raise Failed("off")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # the pin below is the check: the one certificate, before a byte of the request
    conn = http.client.HTTPSConnection(peer.host, peer.port, context=ctx, timeout=seconds)
    timer = None
    try:
        conn.connect()
        sock = conn.sock
        if sock.getpeercert(binary_form=True) != pin:
            raise Failed("certificate")
        timer = threading.Timer(
            seconds, socket.socket.shutdown, (sock, socket.SHUT_RDWR)
        )  # a whole deadline, under TLS: a trickle ends too
        timer.daemon = True
        timer.start()
        conn.request(
            method,
            path,
            body,
            {
                "X-Sala-Peer-Key": key,
                "Accept-Encoding": "identity",
                "Connection": "close",
                **({"Content-Type": content_type} if body is not None else {}),
                **({"Content-Length": str(length)} if length is not None else {}),   # a file's, or it goes chunked
            },
        )
        r = conn.getresponse()
        if r.getheader("content-encoding") not in (None, "identity"):
            raise Failed("encoding")
        raw = bytearray()
        while chunk := r.read(65536):
            raw += chunk
            if len(raw) > limit:
                raise Failed("size")
        got = json.loads(raw) if raw else {}
        if not isinstance(got, dict):
            raise Failed("shape")
        return r.status, got
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise Failed("unreachable") from None
    finally:
        if timer is not None:
            timer.cancel()
        conn.close()


def _str(v: object, limit: int) -> str:
    """`v` cut to `limit` when it is text, without the characters that are no text (NUL, lone surrogates and the rest,
    tab and newline kept)."""
    if not isinstance(v, str):
        return ""
    return "".join(c for c in v[:limit] if c.isprintable() or c in "\n\t")


def _int(v: object, low: int, high: int) -> int | None:
    return v if type(v) is int and low <= v <= high else None


def clean_row(x: object) -> dict | None:
    """One row of another machine's session list, its fields checked; None for one that is not a session."""
    if not isinstance(x, dict):
        return None
    sid, name, pid = x.get("sessionId"), _str(x.get("name"), 80).strip(), _int(x.get("pid"), 0, MAX_PID)
    if not (
        isinstance(sid, str)
        and TR.UUID_RE.fullmatch(sid)
        and name
        and "\n" not in name
        and "\t" not in name
        and pid is not None
    ):
        return None
    status, lane, slept = x.get("status"), x.get("lane"), x.get("sleeping")
    return {
        "sessionId": sid,
        "name": name,
        "pid": pid,
        "status": status if isinstance(status, str) and status in _STATUS else "unknown",
        "lane": lane if isinstance(lane, str) and _LANE.fullmatch(lane) else None,
        "sleeping": slept if isinstance(slept, str) and _TIME.fullmatch(slept) else None,
    }


def clean_rows(doc: dict) -> list[dict]:
    groups = doc.get("groups")
    if not isinstance(groups, list):
        raise Failed("shape")
    rows: dict[str, dict] = {}
    for g in groups:
        inside = g.get("sessions") if isinstance(g, dict) else None
        for x in inside if isinstance(inside, list) else []:
            row = clean_row(x)
            if row and len(rows) < MAX_ROWS:
                rows.setdefault(row["sessionId"], row)
    return list(rows.values())


def _block(b: object) -> dict | None:
    if not isinstance(b, dict):
        return None
    kind = b.get("kind")
    if not isinstance(kind, str) or kind not in _BLOCKS:
        return None
    out: dict = {"kind": kind, **{k: _str(b.get(k), n) for k, n in _BLOCKS[kind].items()}}
    out["truncated"] = b.get("truncated") is True or any(
        isinstance(b.get(k), str) and len(b[k]) > n for k, n in _BLOCKS[kind].items()
    )
    if kind == "tool_result":
        out["isError"] = b.get("isError") is True
    return out


def clean_messages(msgs: list) -> list[dict]:
    out = []
    for m in msgs[-MAX_MESSAGES:]:
        if not (isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("blocks"), list)):
            continue
        blocks = [c for c in map(_block, m["blocks"][:MAX_BLOCKS]) if c]
        ts, uuid = m.get("ts"), m.get("uuid")
        # a prompt that was pictures alone would be left out whole: the word stands for them, never their address
        if m["role"] == "user" and not any(c["kind"] == "text" for c in blocks):
            if any(isinstance(b, dict) and b.get("kind") == "image" for b in m["blocks"][:MAX_BLOCKS]):
                blocks.append({"kind": "text", "text": "[Image]", "truncated": False})
        if blocks:
            out.append(
                {
                    "role": m["role"],
                    "uuid": uuid if isinstance(uuid, str) and _ID.fullmatch(uuid) else "",  # tells two messages apart
                    "ts": ts if isinstance(ts, str) and _TIME.fullmatch(ts) else "",
                    "blocks": blocks,
                }
            )
    return out


class Collector:
    def __init__(self):
        self._kept: dict[Peer, tuple[float, list[dict]]] = {}  # the last good list and when
        self._tried: dict[Peer, float] = {}
        self._failed: dict[Peer, str] = {}
        self._tasks: dict[Peer, asyncio.Task] = {}
        self._reads = asyncio.Semaphore(4)

    async def _load(self, peer: Peer) -> None:
        began = time.monotonic()
        try:
            status, doc = await run_in_threadpool(ask, peer, "GET", "/api/sessions", LIST_SECONDS, LIST_BYTES)
            if status != 200:
                raise Failed("off" if status == 401 else "refused")
            self._kept[peer] = (time.monotonic(), clean_rows(doc))
            self._failed.pop(peer, None)
        except Failed as e:
            word = str(e)
            self._failed[peer] = word
            if word == "off":  # the other side switched this key off: nothing of it stays up
                self._kept.pop(peer, None)
            log.info("peer list peer=%s outcome=%s ms=%d", peer.label, word, (time.monotonic() - began) * 1000)

    def _refresh(self, peer: Peer) -> asyncio.Task | None:
        """The read of the list that is out, started when the last one is old; None when nothing is due."""
        task = self._tasks.get(peer)
        if task and not task.done():
            return task
        if peer in self._tried and time.monotonic() - self._tried[peer] < LIST_EVERY:
            return None
        self._tried[peer] = time.monotonic()
        task = self._tasks[peer] = asyncio.create_task(self._load(peer))
        return task

    def _rows_of(self, peer: Peer) -> list[dict]:
        at, rows = self._kept.get(peer, (0.0, []))
        return rows if rows and time.monotonic() - at < LIST_KEEP else []

    async def listing(self) -> dict:
        peers = configured()
        for gone in set(self._kept) - set(peers):
            del self._kept[gone]
        first = [t for p in peers if (t := self._refresh(p)) and p not in self._kept and p not in self._failed]
        if first:  # only a peer never read yet is waited for, and not for long
            await asyncio.wait(first, timeout=2.0)
        rows = []
        for peer in peers:
            far = {r["sessionId"]: r for r in self._rows_of(peer)}
            sessions = [
                S.Session(
                    pid=0,
                    session_id=r["sessionId"],
                    name=r["name"],
                    cwd="",
                    status=r["status"],
                    tmux="",
                    lane=r["lane"],
                    sleeping=r["sleeping"],
                )
                for r in far.values()
            ]
            # no roles map and no pages: both go by name, and a session there may bear the name of an agent here
            for row in S.overview_rows(sessions, {}):
                for k in ("cwd", "tmuxSession", "startedAt"):
                    row.pop(k)
                row.update(S.running_model({}, None, {}, None))
                row.update(machine=peer.label, key=f"peer:{peer.label}:{row['sessionId']}")
                rows.append(row)
        return {
            "on": bool(peers),
            "send": bool(peers) and send_on(),
            "peers": [{"name": p.label, "error": self._failed.get(p)} for p in peers],
            "rows": rows,
        }

    async def find(self, key: str) -> tuple[Peer, dict]:
        """The peer and its checked row for "<peer>:<session id>"; Failed when there is none."""
        name, _, sid = key.partition(":")
        peer = next((p for p in configured() if p.label == name), None)
        if peer is None or not TR.UUID_RE.fullmatch(sid):
            raise Failed("unknown")
        row = next((r for r in self._rows_of(peer) if r["sessionId"] == sid), None)
        if row is None:  # a page opened on its own address, or a session newer than the kept list
            task = self._refresh(peer)
            if task:
                await asyncio.shield(task)
            row = next((r for r in self._rows_of(peer) if r["sessionId"] == sid), None)
        if row is None:
            raise Failed("unreachable" if peer in self._failed else "unknown")
        return peer, row

    async def transcript(self, key: str, before: int | None) -> dict:
        peer, row = await self.find(key)
        at = f"/api/sleeping/{row['sessionId']}" if row["sleeping"] is not None else f"/api/s/{row['pid']}"
        query = f"?n={MAX_MESSAGES}" + (f"&before={before}" if before is not None else "")
        async with self._reads:
            status, doc = await run_in_threadpool(ask, peer, "GET", f"{at}/transcript{query}", READ_SECONDS, READ_BYTES)
        session, msgs = doc.get("session"), doc.get("messages")
        # the id too: a process number can have passed to another session since the list was read
        if (
            status != 200
            or not isinstance(session, dict)
            or session.get("sessionId") != row["sessionId"]
            or not isinstance(msgs, list)
        ):
            raise Failed("unreachable")
        cursor = _int(doc.get("before"), 0, 1 << 53)
        return {
            "session": {"name": row["name"], "machine": peer.label, "sleeping": row["sleeping"] is not None},
            "messages": clean_messages(msgs),
            "before": cursor,
            "start": doc.get("start") is not False or cursor is None,
        }

    async def upload(self, key: str, data: bytes | IO[bytes], ctype: str, filename: str | None = None,
                     size: int | None = None) -> tuple[int, dict]:
        """An image (`data` its bytes), or a file called `filename` (`data` a file at its start, `size` its length)."""
        peer, row = await self.find(key)
        if row["sleeping"] is not None:
            return 409, {"ok": False, "why": "notLive"}
        path = "/api/upload" if filename is None else "/api/upload?name=" + quote(filename, safe="")
        seconds = UPLOAD_SECONDS if filename is None else FILE_SECONDS
        status, doc = await run_in_threadpool(ask, peer, "POST", path, seconds, LIST_BYTES, data, ctype, size)
        log.info("peer upload peer=%s status=%d", peer.label, status)
        name = doc.get("name")
        # their name goes back to them in the send, so it is one the upload route makes or nothing
        made = UPLOAD_RE.fullmatch if filename is None else valid_file_ref
        if status == 200 and isinstance(name, str) and made(name):
            return 200, {"ok": True, "name": name}
        return status if status in (413, 415, 507) else 502 if status >= 500 else 409, {"ok": False, "why": "refused"}

    async def send(self, key: str, text: str, uploads: list[str]) -> tuple[int, dict]:
        peer, row = await self.find(key)
        if row["sleeping"] is not None:
            return 409, {"ok": False, "why": "notLive"}
        said = {"text": text, "sessionId": row["sessionId"], **({"uploads": uploads} if uploads else {})}
        body = json.dumps(said).encode()
        status, doc = await run_in_threadpool(
            ask, peer, "POST", f"/api/s/{row['pid']}/send", READ_SECONDS, LIST_BYTES, body
        )
        log.info("peer send peer=%s status=%d", peer.label, status)
        if status == 200 and doc.get("ok") is True:
            return 200, {"ok": True}
        why = "duplicate" if doc.get("duplicate") is True else doc.get("why")
        return 502 if status >= 500 else 409, {
            "ok": False,
            "why": why if isinstance(why, str) and _WHY.fullmatch(why) else "refused",
        }


def _refusal(e: Failed) -> Response:
    return _err(
        404 if str(e) == "unknown" else 502,
        "no such session" if str(e) == "unknown" else "the other machine does not answer",
    )


def may_see(owners, request: Request) -> bool:
    """An admin of a machine that says who that is. With no owner list and no board server deciding, everyone who
    reaches it counts as the owner, which is that machine's own affair and reaches into no other's sessions."""
    return (owners.gated() or OW.owners() is not None) and owners.is_admin(request)


def routes(collector: Collector, owners, max_image: int, max_file: int) -> list[Route]:
    max_file = min(max_file, PEER_FILE_MAX)

    def admin(handler):
        """access.ADMIN again, here: the gate in front passes everyone while no list is set, and a peer's own key must
        never reach another peer."""

        async def view(request: Request) -> Response:
            if is_peer(request.scope) or not await run_in_threadpool(may_see, owners, request):
                return _err(403, "owner only")
            return await handler(request)

        return view

    async def get_peers(request: Request) -> Response:
        return JSONResponse(await collector.listing(), headers=_NO_STORE)

    async def get_transcript(request: Request) -> Response:
        before = request.query_params.get("before")
        if before is not None and not (before.isascii() and before.isdigit() and len(before) <= 18):
            return _err(400, "bad cursor")
        try:
            got = await collector.transcript(request.path_params["key"], None if before is None else int(before))
        except Failed as e:
            return _refusal(e)
        return JSONResponse(got, headers=_NO_STORE)

    async def post_send(request: Request) -> Response:
        if not send_on():
            return _err(403, "typing into another machine's session is off")
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "send takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > SEND_BYTES:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return _err(400, "body must be JSON")
        text = body.get("text") if isinstance(body, dict) else None
        if not isinstance(text, str):
            return _err(400, "text is a string")
        uploads = body.get("uploads", [])
        if why := attached_refused(uploads):
            return _err(400, why)
        if uploads and not text.strip():
            text = ""
        elif why := typed_refused(text):
            return _err(400, why)
        try:
            status, got = await collector.send(request.path_params["key"], text, uploads)
        except Failed as e:
            return _refusal(e)
        return JSONResponse(got, status_code=status, headers=_NO_STORE)

    async def post_upload(request: Request) -> Response:
        """One picture or file for that machine's session: a picture under the local upload's types and size limit, any
        other file as ?name= and octet-stream, up to PEER_FILE_MAX."""
        if not send_on():
            return _err(403, "typing into another machine's session is off")
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        query = [k for k, _ in request.query_params.multi_items()]
        if ctype == "application/octet-stream" and query == ["name"]:
            return await post_file(request, safe_upload_name(request.query_params["name"]))
        if ctype not in IMAGE_TYPES or query:
            return _err(415, "another machine takes a png, jpeg, gif or webp image, or a file with ?name=",
                        code="imageType", type=ctype)
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > max_image:
                return _err(413, "that image is over the limit for one image", code="imageTooBig", limit=max_image)
        if not raw:
            return _err(400, "that image came through empty", code="empty")
        if image_type_of(bytes(raw[:16])) != ctype:
            return _err(415, f"the bytes are not a {ctype} image", code="imageType", type=ctype)
        try:
            status, got = await collector.upload(request.path_params["key"], bytes(raw), ctype)
        except Failed as e:
            return _refusal(e)
        return JSONResponse(got, status_code=status, headers=_NO_STORE)

    async def post_file(request: Request, filename: str) -> Response:
        """The file waits in a temporary file, gone when this returns, and is never held whole in memory."""
        with tempfile.SpooledTemporaryFile(max_size=1 << 20) as spool:
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > max_file:
                    return _err(413, "that file is over the limit for another machine", code="fileTooBig",
                                limit=max_file)
                spool.write(chunk)
            if not size:
                return _err(400, "empty file", code="empty")
            spool.seek(0)
            try:
                status, got = await collector.upload(
                    request.path_params["key"], spool, "application/octet-stream", filename, size)
            except Failed as e:
                return _refusal(e)
        return JSONResponse(got, status_code=status, headers=_NO_STORE)

    return [
        Route("/api/peers", admin(get_peers)),
        Route("/api/peers/{key}/transcript", admin(get_transcript)),
        Route("/api/peers/{key}/send", admin(post_send), methods=["POST"]),
        Route("/api/peers/{key}/upload", admin(post_upload), methods=["POST"]),
    ]
