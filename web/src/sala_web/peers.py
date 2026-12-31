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
import threading
import time

from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import retired as RT
from . import sessionref as SR
from . import sessions as S
from . import transcript as TR
from .apphelpers import _cross_origin, _err
from .config import chat_session
from . import owner as OW
from .peer_guard import CHAT, SEND, is_peer, send_on, typed_refused
from . import vmhosts as VM
from .vmhosts import Failed, Peer
from .vmhosts import hosts as configured

log = logging.getLogger("sala_web.peers")

LIST_EVERY = 10.0  # an older list answer is read again, behind the request that found it
LIST_KEEP = 600.0  # how long the last good list stays up while the machine does not answer
LIST_SECONDS = 8.0
READ_SECONDS = 20.0
LIST_BYTES = 2 << 20
READ_BYTES = 8 << 20
SEND_BYTES = 16 << 10
MAX_ROWS = 200
MAX_MESSAGES = 200
NOT_OFFERED = "not offered"   # a machine that answered and does not serve a read (Collector.retired)
MAX_BLOCKS = 100
MAX_PID = 1 << 22
_LANE = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
_TIME = re.compile(r"[0-9TZ:.+ -]{0,40}")
_WHY = re.compile(r"[A-Za-z]{1,20}")
_STATUS = {"busy", "idle", "shell", "waiting", "sleeping"}
_ROLE = re.compile(r"[a-z][a-z0-9_-]{0,23}")
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,119}")
_EFFORT = re.compile(r"[A-Za-z]{1,12}")
_BOARD = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}(?:/[a-z0-9][a-z0-9_.-]{0,63}){0,3}")   # a page's key
_SOURCES = {"launch", "record", "reply", "default", "alias"}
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


def ask(peer: Peer, method: str, path: str, seconds: float, limit: int, body: bytes | None = None,
        user: str | None = None, seen: list[str] | None = None, version: str | None = None) -> tuple[int, dict]:
    """One request to `peer`: (status, the JSON object it answered). Blocking. Failed for anything else.

    With `seen` (the read of the session list, which no version guards) this side says no version, and a host that says
    another one is read too: its word is added to `seen`. Else `version` is said (VM.speak), and wanted back."""
    version = version or VM.VERSION
    key, pin = VM.credentials(peer)
    chat = peer.label in VM.chat_names()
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
                **({VM.VERSION_HEADER: version} if chat and seen is None else {}),
                **({VM.USER_HEADER: user} if chat and user else {}),
                "Accept-Encoding": "identity",
                "Connection": "close",
                **({"Content-Type": "application/json"} if body is not None else {}),
            },
        )
        r = conn.getresponse()
        if r.getheader("content-encoding") not in (None, "identity"):
            raise Failed("encoding")
        if chat and r.status != 401 and (theirs := r.getheader(VM.VERSION_HEADER)) != version:
            if seen is None or not theirs or not VM.VERSION_WORD.fullmatch(theirs):
                raise Failed("version")
            seen.append(theirs)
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


def _match(v: object, pattern: re.Pattern) -> str | None:
    return v if isinstance(v, str) and pattern.fullmatch(v) else None


def _source(v: object) -> str | None:
    return v if isinstance(v, str) and v in _SOURCES else None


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
    mode = x.get("permissionMode")
    return {
        "sessionId": sid,
        "name": name,
        "pid": pid,
        "status": status if isinstance(status, str) and status in _STATUS else "unknown",
        "lane": lane if isinstance(lane, str) and _LANE.fullmatch(lane) else None,
        "sleeping": slept if isinstance(slept, str) and _TIME.fullmatch(slept) else None,
        "role": _match(x.get("role"), _ROLE),
        "model": _match(x.get("model"), _MODEL),
        "effort": _match(x.get("effort"), _EFFORT),
        "modelSource": _source(x.get("modelSource")),
        "effortSource": _source(x.get("effortSource")),
        "board": _match(x.get("board"), _BOARD),
        "project": _match(x.get("project"), _PROJECT),
        "unread_count": _int(x.get("unread_count"), 0, TR.REPLY_COUNT_MAX) or 0,   # counted there (unread.py)
        "agentId": _match(x.get("agentId"), TR.UUID_RE),   # only an address is matched by it (routes_reads.moved_to)
        **({"permissionMode": mode} if isinstance(mode, str) and mode in TR.PERMISSION_MODES else {}),
    }


def _mode(r: dict) -> dict:
    """The permission mode of a checked row, where that machine says it."""
    return {"permissionMode": r["permissionMode"]} if "permissionMode" in r else {}


def _facts(r: dict) -> dict:
    """What a row of the Agents table says about a session, from its checked row: as that machine has it."""
    return {"role": r["role"], "model": r["model"], "effort": r["effort"], "modelSource": r["modelSource"],
            "effortSource": r["effortSource"], "modelAlias": None, "board": r["board"] or "none", **_mode(r)}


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
        ts = m.get("ts")
        if blocks:
            out.append(
                {"role": m["role"], "ts": ts if isinstance(ts, str) and _TIME.fullmatch(ts) else "", "blocks": blocks}
            )
    return out


def own_rows(doc: dict, label: str) -> dict:
    """`doc` without the rows that name another machine: an "@host" in a name or an id, or a host field not `label`."""
    def ours(x: object) -> bool:
        return isinstance(x, dict) and not any("@" in str(x.get(k) or "") for k in ("name", "sessionId", "agentId")) \
            and all(x.get(k) in (None, label) for k in ("host", "machine"))

    groups = doc.get("groups")
    if not isinstance(groups, list):
        return doc
    return {"groups": [{"sessions": [x for x in g["sessions"] if ours(x)]}
                       for g in groups if isinstance(g, dict) and isinstance(g.get("sessions"), list)]}


class ChatHome(NamedTuple):
    peer: Peer  # the VM the chat session lives in
    name: str  # the session's name, as this machine's registry has it
    refs: frozenset[str]  # every name and id it has had here
    id: str | None = None  # its registry id

    def holds(self, s: S.Session) -> bool:
        """`s` is the chat session: by its id, its conversation or the name it has now. A former name alone is not
        enough, since another session may bear it."""
        if s.agent_id:
            return s.agent_id == self.id or s.agent_id in self.refs
        return s.session_id in self.refs or SR.name_in(s.name, [self.name])


def chat_home(state_dir: Path, keep: bool = False) -> ChatHome | None:
    """Where the chat session is when it is not here: SALA_CHAT_SESSION is set and SALA_CHAT_HOST names a linked VM."""
    ref, peer = chat_session(), VM.chat_home(keep)
    if not ref or peer is None:
        return None
    row = SR.find(S.load_registry_rows(state_dir / "sessions.json"), ref) or {}
    name = str(row.get("name") or ref)
    talks = [t.get("id") for t in row.get("transcripts") or [] if isinstance(t, dict)]
    refs = (ref, name, row.get("id"), *(row.get("aliases") or []), *talks)
    own = row.get("id")
    return ChatHome(peer, name, frozenset(x for x in refs if isinstance(x, str) and x),
                    own if isinstance(own, str) else None)


class Local(NamedTuple):
    own: set[str] = set()  # this machine's session ids
    gone: dict = {}  # movedaway.gone
    awake: set[str] = set()  # the ids of the sessions awake here
    claims: dict[str, set[str]] = {}  # chat host -> the ids of this machine's it may claim


def _tag(peer: Peer) -> dict:
    return {"tag": peer.tag} if peer.tag else {}


def _reach(r: dict) -> dict:
    return {"unreachable": True} if r.get("unreachable") else {}


class Collector:
    def __init__(self, own=lambda: set(), moved=lambda label: set(), gone=lambda: {}, awake=lambda: set()):
        self._own = own  # the ids of this machine's sessions
        self._gone = gone  # movedaway.gone: the sleeping copies here whose session runs in a VM
        self._awake = awake  # the ids of the sessions awake here
        self._moved = moved  # of those, the ids the host `label` may claim: a session released or living there
        self._kept: dict[Peer, tuple[float, list[dict]]] = {}  # the last good list and when
        self._tried: dict[Peer, float] = {}
        self._failed: dict[Peer, str] = {}
        self._other: dict[Peer, str] = {}  # the version of a host that runs other code than this one
        self._tasks: dict[Peer, asyncio.Task] = {}
        self._reads = asyncio.Semaphore(4)

    async def _load(self, peer: Peer) -> None:
        began = time.monotonic()
        try:
            seen: list[str] = []
            status, doc = await run_in_threadpool(ask, peer, "GET", "/api/sessions", LIST_SECONDS, LIST_BYTES,
                                                  None, None, seen)
            if status != 200:
                raise Failed("off" if status == 401 else "refused")
            foreign = set()
            if peer.label in VM.chat_names():   # this machine's ids are read in a thread, the kept lists on the loop
                foreign = self.foreign(peer, await run_in_threadpool(self._unclaimable, peer.label))
            rows = clean_rows(doc)
            ours = own_rows(doc, peer.label) if foreign or peer.label in VM.chat_names() else doc
            kept = [r for r in clean_rows(ours) if r["sessionId"] not in foreign]
            if len(kept) < len(rows):
                log.warning("peer list peer=%s dropped %d rows with another machine's id",
                            peer.label, len(rows) - len(kept))
            self._kept[peer] = (time.monotonic(), kept)
            if seen:
                self._other[peer] = seen[0]
            else:
                self._other.pop(peer, None)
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

    def _rows_of(self, peer: Peer, own: set[str] | None = None, keep: float = LIST_KEEP,
                 claims: dict[str, set[str]] | None = None) -> list[dict]:
        """The kept list, less a chat host's row that has an id of this machine's now and is not its to claim. Asked
        at each use (`own`: this machine's ids, when the caller has just read them): a list read while a session was not
        here never stands in for it once it is."""
        at, rows = self._kept.get(peer, (0.0, []))
        if not rows or time.monotonic() - at >= keep:
            return []
        if peer.label in VM.chat_names():
            mine = {r["sessionId"] for r in rows} & (self._own() if own is None else own)
            if mine and (mine := mine - (self._moved(peer.label) if claims is None else claims.get(peer.label, set()))):
                rows = [r for r in rows if r["sessionId"] not in mine]
        return rows

    def local(self) -> Local:
        """What the rows are checked against, read from this machine's files. Blocking: a caller on the event loop reads
        it in a thread."""
        if not configured():
            return Local()
        return Local(self._own(), self._gone(), self._awake(),
                     {p.label: self._moved(p.label) for p in VM.chat_hosts()})

    def _shown(self, peer: Peer, local: Local) -> list[dict]:
        """The rows to list for `peer`. A list that is old stays. While the host does not answer each row of it says
        `unreachable`, and so does the one made for a session gone there that the list does not have."""
        own, gone, awake, claims = local
        rows = self._rows_of(peer, own, keep=float("inf"), claims=claims)
        if peer.label not in VM.chat_names():   # one row a conversation: one awake here, or gone to another VM, is not
            rows = [r for r in rows if r["sessionId"] not in awake      # listed from this one
                    and gone.get(r["sessionId"], (peer.label,))[0] == peer.label]
        if peer not in self._failed:
            return rows
        ids, names = {r["sessionId"] for r in rows} | awake, {r["name"].lower() for r in rows}
        rows = [{**r, "status": "unreachable", "unreachable": True} for r in rows]
        unknown = dict.fromkeys(("lane", "sleeping", "role", "model", "effort", "modelSource", "effortSource", "board",
                                 "project"))
        return rows + [{**unknown, "unread_count": 0, "sessionId": sid, "name": s.name, "pid": 0,
                        "status": "unreachable", "unreachable": True}
                       for sid, (label, s) in gone.items()
                       if label == peer.label and sid not in ids and s.name.lower() not in names]

    async def _first_reads(self, peers: list[Peer]) -> None:
        """A read of every list that is due; only a peer never read yet is waited for, and not for long."""
        first = [t for p in peers if (t := self._refresh(p)) and p not in self._kept and p not in self._failed]
        if first:
            await asyncio.wait(first, timeout=2.0)

    async def address_rows(self) -> list[tuple[str, dict]]:
        """(host, row) of every linked machine's kept list: what an address can be resolved to."""
        peers = configured()
        await self._first_reads(peers)
        local = await run_in_threadpool(self.local)
        return [(p.label, r) for p in peers for r in self._rows_of(p, local.own, claims=local.claims)]

    async def listing(self) -> dict:
        peers = configured()
        for gone in set(self._kept) - set(peers):
            del self._kept[gone]
        await self._first_reads(peers)
        rows = []
        local = await run_in_threadpool(self.local)
        for peer in [p for p in peers if p.label not in VM.chat_names()]:   # those are in the session list itself
            far = {r["sessionId"]: r for r in self._shown(peer, local)}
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
                row.update(_facts(far[row["sessionId"]]))
                row.update(machine=peer.label, key=f"peer:{peer.label}:{row['sessionId']}", **_tag(peer),
                           **_reach(far[row["sessionId"]]))
                rows.append(row)
        return {
            "on": bool(peers),
            "send": bool(peers) and send_on(),
            "peers": [{"name": p.label, "error": self._failed.get(p),
                       **({"chat": True} if p.label in VM.chat_names() else {})}
                      for p in peers],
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

    async def session_at(self, peer: Peer, pid: int) -> str | None:
        """The id of the live session the kept list has at `pid` there, the list read once if it has none."""
        def look() -> str | None:
            return next((r["sessionId"] for r in self._rows_of(peer)
                         if r["pid"] == pid and r["sleeping"] is None), None)

        if look() is None and (task := self._refresh(peer)):
            await asyncio.wait([task], timeout=5.0)
        return look()

    async def is_chat(self, home: ChatHome, ref: int | str) -> bool:
        """Whether the chat session of `home` is the one at pid `ref` there, or the one `ref` names or addresses. Wider
        than ChatHome.holds: any one name or id of the session, a former name or an id prefix too, makes it the chat."""
        if isinstance(ref, int):
            ref = await self.session_at(home.peer, ref) or ""
        named = {ref, *(x for r in self._rows_of(home.peer)
                        if ref in (r["name"], r["sessionId"]) or SR.names_id(r.get("agentId") or "", ref)
                        for x in (r["name"], r["sessionId"], r.get("agentId")))}
        return any(SR.name_in(x, home.refs) or SR.names_id(home.id or "", x)   # `x` is the chat's id or a prefix of it
                   or any(SR.names_id(x, chat) for chat in home.refs)          # the setting is a prefix of the id `x`
                   for x in named if x)

    def _unclaimable(self, label: str) -> set[str]:
        """This machine's session ids but those released to the host `label` or living there. Blocking."""
        return set(self._own()) - self._moved(label)

    def foreign(self, peer: Peer, mine: set[str] | None = None) -> set[str]:
        """The session ids that are not `peer`'s to claim: this machine's (but for a session released to it or living
        there), and another peer's."""
        others = {r["sessionId"] for p, (_, rows) in self._kept.items() if p != peer for r in rows}
        return (self._unclaimable(peer.label) if mine is None else mine) | others

    async def sleeps_at(self, peer: Peer, name: str) -> bool:
        """The kept list has a sleeping session of this name there, so its chat can be opened here."""
        def look() -> bool:
            return any(r["name"] == name and r["sleeping"] is not None for r in self._rows_of(peer))

        if not look() and (task := self._refresh(peer)):
            await asyncio.wait([task], timeout=5.0)
        return look()

    def _far(self, local: Local) -> list[tuple[Peer, dict]]:
        """Every host's kept rows, checked. Never waits: a list that is old or missing is read behind this answer."""
        peers, out = VM.chat_hosts(), []
        for peer in peers:
            self._refresh(peer)
            out += [(peer, r) for r in self._shown(peer, local)]
        return out

    @staticmethod
    def _session(r: dict) -> S.Session:
        return S.Session(pid=r["pid"], session_id=r["sessionId"], name=r["name"], cwd="", status=r["status"],
                         tmux="", lane=r["lane"], sleeping=r["sleeping"],
                         project=r["project"])

    def session_rows(self, local: Local) -> list[dict]:
        """Every host's kept sessions in the shape of this machine's own rows, each with `host`. No unread count while
        typing there is off: marking it read is a write, so it could never be cleared."""
        counts = send_on()
        return [{**self._session(r).to_json(), "role": r["role"], "unread_count": r["unread_count"] if counts else 0,
                 "unread": counts and r["unread_count"] > 0, "host": peer.label, **_tag(peer), **_reach(r), **_mode(r)}
                for peer, r in self._far(local)]

    def overview_rows(self, local: Local) -> list[dict]:
        """The kept sessions in the shape of the Agents table's rows (GET /api/overview), each with `host`."""
        return [{**got, **_facts(r), "host": peer.label, **_tag(peer), **_reach(r)}
                for peer, r in self._far(local) for got in S.overview_rows([self._session(r)], {})]

    def errors(self) -> dict[str, str]:
        """A word for each chat host that cannot be read ("files": the peers file has no usable entry of that name), or
        "older" for one that is listed but too far apart in exchange number (VM.speak), so takes no writes."""
        peers = {p.label: p for p in VM.chat_hosts()}
        out = {name: "files" for name in sorted(VM.chat_names() - set(peers))}
        for name, p in peers.items():
            if word := self._failed.get(p) or ("older" if VM.speak(self._other.get(p)) is None else None):
                out[name] = word
        return out

    def other_version(self, peer: Peer) -> str | None:
        """The word `peer` last answered with, when it is not this one's."""
        return self._other.get(peer)

    def heard(self, peer: Peer, word: str | None) -> None:
        """The word a forwarded answer carried: a host that restarted is spoken to as what runs there now, without
        waiting for its next list read."""
        if word == VM.VERSION:
            self._other.pop(peer, None)
        elif word and VM.VERSION_WORD.fullmatch(word):
            self._other[peer] = word

    def recheck(self, peer: Peer) -> None:
        """Read `peer`'s list again behind this answer, when the last read is old."""
        self._refresh(peer)

    def listed(self, peer: Peer) -> bool:
        """A list of `peer`'s has been read: an absent session is absent there, not merely unread."""
        return peer in self._kept

    async def read_version(self, peer: Peer) -> str:
        """The word to say to `peer` (VM.speak; a host too far apart gets its own back, for a read), its list read first
        if it never was."""
        task = self._refresh(peer)
        if task and peer not in self._kept and peer not in self._failed:
            await asyncio.wait([task], timeout=5.0)
        theirs = self._other.get(peer)
        return VM.speak(theirs) or theirs or VM.VERSION

    def may_ask(self, peer: Peer, asked: tuple[str, str]) -> bool:
        """The one check before a call on `peer` (`asked`: a key of CHAT): nothing that writes or types to a host too
        far off, and no call that needs a newer format than it has (Route.since). A host that is not a chat host is told
        no number and checks none, so it gets no call that needs one."""
        entry, theirs = CHAT[asked], self._other.get(peer)
        if (entry.write or entry.kind == "tty") and VM.speak(theirs) is None:
            return False
        if not entry.since:
            return True
        return peer.label in VM.chat_names() and (VM.number(theirs or VM.VERSION) or 0) >= entry.since

    async def transcript(self, key: str, before: int | None, user: str | None) -> dict:
        peer, row = await self.find(key)
        asleep = row["sleeping"] is not None
        route = "/api/sleeping/{name}/transcript" if asleep else "/api/s/{pid:int}/transcript"
        if not self.may_ask(peer, ("GET", route)):
            raise Failed("version")
        at = f"/api/sleeping/{row['sessionId']}" if asleep else f"/api/s/{row['pid']}"
        query =f"?n={MAX_MESSAGES}" + (f"&before={before}" if before is not None else "")
        async with self._reads:
            status, doc = await run_in_threadpool(ask, peer, "GET", f"{at}/transcript{query}", READ_SECONDS, READ_BYTES,
                                                  None, user, version=VM.speak(self.other_version(peer)))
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

    async def retired(
        self, ref: str, before: int | None, conv: int | str, machine: str | None, user: str | None
    ) -> dict:
        """The retired session `ref` as the machines have it (`machine`: that one alone, for its older pages and
        earlier conversations). "found": one of them has its row; of several, one with a conversation, then the one
        retired last. "unreached": the machines that did not answer, which is not "no chat". "unsupported": those that
        answered but do not serve this yet. Both by the name the page shows."""
        peers = [p for p in configured() if machine in (None, p.label)]
        got = await asyncio.gather(*(self._retired_at(p, ref, before, conv, user) for p in peers))
        found = [d for d in got if isinstance(d, dict) and d]
        best = max([d for d in found if d["chats"]] or found, key=lambda d: d["retired_at"] or "", default={})
        silent = [p.tag or p.label for p, d in zip(peers, got, strict=True) if d is None]
        older = [p.tag or p.label for p, d in zip(peers, got, strict=True) if d == NOT_OFFERED]
        return {**best, "found": bool(best), "unreached": silent, "unsupported": older}

    async def _retired_at(
        self, peer: Peer, ref: str, before: int | None, conv: int | str, user: str | None
    ) -> dict | str | None:
        """One machine's answer, checked: {} when it has no such retired session, None when it did not answer,
        NOT_OFFERED when it answered that it does not serve this (an older version refuses a route it does not know
        with 403)."""
        route = "/api/retired/{ref}/transcript"
        if not self.may_ask(peer, ("GET", route)):
            return NOT_OFFERED
        query = f"?n={MAX_MESSAGES}&conv={conv}" + (f"&before={before}" if before is not None else "")
        try:
            async with self._reads:
                status, doc = await run_in_threadpool(ask, peer, "GET", route.format(ref=quote(ref, safe="")) + query,
                                                      READ_SECONDS, READ_BYTES, None, user,
                                                      version=VM.speak(self.other_version(peer)))
        except Failed:
            return None
        if status == 404:
            return {}
        if status == 403:
            return NOT_OFFERED
        session, msgs = doc.get("session"), doc.get("messages")
        chats = _int(doc.get("chats"), 0, 1000)
        if status != 200 or not isinstance(session, dict) or not isinstance(msgs, list) or chats is None:
            return None
        # a conversation the page never shows, from a machine that still sends it
        if TR.hidden(_str(session.get("sessionId"), 80)):
            return {}
        cursor = _int(doc.get("before"), 0, 1 << 53)
        return {"machine": peer.label, **_tag(peer), "name": _str(session.get("name"), 80),
                "project": _str(session.get("project"), 200), "retired_at": _match(session.get("retired_at"), _TIME),
                "chats": chats, "conv": _int(doc.get("conv"), 0, 1000) or 0, "messages": clean_messages(msgs),
                "before": cursor, "start": doc.get("start") is not False or cursor is None}

    async def send(self, key: str, text: str, user: str | None) -> tuple[int, dict]:
        peer, row = await self.find(key)
        if row["sleeping"] is not None:
            return 409, {"ok": False, "why": "notLive"}
        if not self.may_ask(peer, SEND):
            return 409, {"ok": False, "why": "version"}   # under 500: nothing was sent, so a held message stays held
        body = json.dumps({"text": text, "sessionId": row["sessionId"]}).encode()
        status, doc = await run_in_threadpool(
            ask, peer, "POST", f"/api/s/{row['pid']}/send", READ_SECONDS, LIST_BYTES, body, user,
            version=VM.speak(self.other_version(peer)),
        )
        log.info("peer send peer=%s status=%d", peer.label, status)
        if status == 200 and doc.get("ok") is True:
            return 200, {"ok": True}
        why = doc.get("why")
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


def routes(collector: Collector, owners) -> list[Route]:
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
            got = await collector.transcript(request.path_params["key"], None if before is None else int(before),
                                             await run_in_threadpool(owners.email_of, request))
        except Failed as e:
            return _refusal(e)
        return JSONResponse(got, headers=_NO_STORE)

    async def get_retired(request: Request) -> Response:
        ref, machine = request.path_params["ref"], request.query_params.get("machine")
        before, conv = request.query_params.get("before"), request.query_params.get("conv", "0")

        def number(v: str) -> bool:
            return v.isascii() and v.isdigit() and len(v) <= 18

        one = bool(RT.CONVERSATION_ID.fullmatch(conv))   # a conversation's id, else its place in the list
        if len(ref) > 80 or not (before is None or number(before)) or not (one or number(conv)):
            return _err(400, "bad query")
        got = await collector.retired(ref, None if before is None else int(before), conv if one else int(conv),
                                      machine, await run_in_threadpool(owners.email_of, request))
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
        if why := typed_refused(text):
            return _err(400, why)
        try:
            status, got = await collector.send(request.path_params["key"], text,
                                               await run_in_threadpool(owners.email_of, request))
        except Failed as e:
            return _refusal(e)
        return JSONResponse(got, status_code=status, headers=_NO_STORE)

    return [
        Route("/api/peers", admin(get_peers)),
        Route("/api/peers/{key}/transcript", admin(get_transcript)),
        Route("/api/peers/retired/{ref}/transcript", admin(get_retired)),
        Route("/api/peers/{key}/send", admin(post_send), methods=["POST"]),
    ]
