"""The chats of other machines' sessions, served by this one. A request under /api/ that carries `?host=<name>` is about
that host's session: it is answered here by forwarding it (vmhosts.py), and never reaches a handler of this machine.
Without `host` nothing changes, but for the chat view's own routes (peer_guard.CHAT_VIEW) while the chat session lives
in a VM (SALA_CHAT_HOST): those are about that VM, with or without `host`.

Forwarded: only the routes of peer_guard.CHAT, which the other machine enforces too; only for an admin signed in here
(peers.may_see); a write only while SALA_PEER_SEND is on, sent once. What comes back is not trusted: the status, the
content type and every response header are chosen here, and no HTML or script is passed on."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path
from typing import cast
from urllib.parse import parse_qsl, quote, urlencode

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Match
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import chatpage as CP
from . import farterm as FT
from . import peers as PR
from . import schedules as SCH
from . import search as SRC
from . import transcript as TR
from . import slashesc
from . import vmhosts as VM
from .appconst import BOX_MAX, IMAGE_HEADERS, IMAGE_TYPES, PAGE_CSP, PEER_FILE_MAX, TEXT_MAX, UPLOAD_PART_MAX
from .apphelpers import _cross_origin, _err, image_type_of, valid_file_ref
from .peer_guard import CHAT, CHAT_VIEW, WS_POLICY_CLOSE, attached_refused, is_peer, send_on
from .request_log import plain_session

log = logging.getLogger("sala_web.front")

ANSWER_BYTES = 8 << 20
BODY_BYTES = 256 << 10
# the routes that carry a message's words, and their body's limit: a character is at most 12 bytes of JSON
TEXT_ROUTES = {"/api/s/{pid:int}/send", "/api/outbox/{name}", "/api/outbox/{name}/{mid}/edit"}
TEXT_BODY_BYTES = 12 * TEXT_MAX + BODY_BYTES
FILE_SECONDS = 120.0
TTY_BYTES = 1 << 20
SCREEN_EVERY_S = 0.1
_SID = re.compile(r"[A-Za-z0-9-]{1,64}")
GUARD_S = 5.0
STATUSES = {200, 400, 403, 404, 409, 413, 415, 429, 500, 502, 503}
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": PAGE_CSP}
_WHY = re.compile(r"[A-Za-z]{1,20}")
SSE_BYTES, SSE_SECONDS = 64 << 20, 900.0        # a live stream past either ends, and the page connects again
DOWNLOAD_BYTES, DOWNLOAD_SECONDS = 1 << 30, 900.0
_IMAGE = re.compile(r"api/(?:image|file-image|md-image|upload-image|upload)/[A-Za-z0-9._/-]+")
_ID_KEYS = ("id", "renamedTo", "sessionId", "agentId", "session")
_SSE_EVENT = re.compile(r"(?:event|id): ?[A-Za-z0-9_.:-]{0,128}|retry: ?[0-9]{1,9}")
CARD_TEXT_MAX = 32000   # of a reply's words read for links, so one reply costs the event loop a bounded time
CARD_ANSWER_MAX = 96000   # and of one answer's replies together: many shaped replies cannot add up to a long stall
_CHAT_READS = {"/api/s/{pid:int}/transcript", "/api/s/{pid:int}/stream"}   # carry cards for the chat session alone


def _words(raw: bytes) -> str:
    """The message's words in a body the page sent, or "" when it holds none that can be read."""
    try:
        text = json.loads(raw).get("text")
    except (ValueError, RecursionError, AttributeError):
        return ""
    return text if isinstance(text, str) else ""


def _image(url: object) -> bool:
    return isinstance(url, str) and _IMAGE.fullmatch(url) is not None and ".." not in url


def names_another(key: str, v: object, label: str, foreign: set[str]) -> bool:
    """A value by which the machine `label` names another one: the page adds the machine itself, from who answered."""
    if key in ("host", "machine"):
        return v != label
    return key in _ID_KEYS and isinstance(v, str) and ("@" in v or v in foreign)


def clean_answer(x: object, label: str, foreign: set[str], dropped: list[str]) -> object:
    """Another machine's JSON with what the page must not take from it left out: an image address that is not one of
    this app's image routes, a link card, an attachment name no upload makes, an id that is another machine's."""
    if isinstance(x, list):
        kept = (v for v in x if not (isinstance(v, dict) and "url" in v and not _image(v["url"])))
        return [clean_answer(v, label, foreign, dropped) for v in kept]
    if not isinstance(x, dict):
        return x
    out = {}
    for k, v in x.items():
        if k == "cards" or (k == "url" and not _image(v)):
            continue
        if names_another(k, v, label, foreign):
            dropped.append(k)
            continue
        if k in ("images", "uploads") and isinstance(v, list):
            good = _image if k == "images" else (lambda n: isinstance(n, str) and attached_refused([n]) is None)
            v = [n for n in v if good(n)]
        if k == "ref" and x.get("kind") == "upload" and not (isinstance(v, str) and valid_file_ref(v)):
            v = ""
        if k == "session" and isinstance(v, dict) and "@" in str(v.get("name", "")):
            dropped.append("name")
            v = {a: b for a, b in v.items() if a != "name"}
        out[k] = clean_answer(v, label, foreign, dropped)
    return out


def carded(doc: dict, host: str) -> dict:
    """The chat session's messages with their link cards, made here from their words and this page's address: the
    other machine's own cards are never taken (clean_answer)."""
    msgs = doc.get("messages")
    if not isinstance(msgs, list):
        return doc
    out, left = list(msgs), CARD_ANSWER_MAX
    for i in range(len(msgs) - 1, -1, -1):      # newest first: the budget goes to what is read now
        m = msgs[i]
        if not (isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("blocks"), list)):
            continue
        words = "\n".join(b["text"] for b in m["blocks"]
                          if isinstance(b, dict) and b.get("kind") == "text"
                          and isinstance(b.get("text"), str))[:CARD_TEXT_MAX]
        # a card comes from a mockup path or a claude.ai address only: other replies cost nothing
        if ("/mockup/" not in words and "claude.ai" not in words) or len(words) > left:
            continue
        left -= len(words)
        if found := CP.cards(words, host):
            out[i] = {**m, "cards": found}
    return {**doc, "messages": out}


SEARCH_ROUTE = "/api/search"
SEARCH_PARAMS = frozenset(("q", "hours", "from", "to", "scope", "archive", *SRC.AGENT_CATS, *SRC.KINDS))
SEARCH_SECONDS = 30.0   # past search.py's own deadline there
SEARCH_ROWS = 200
_WORD = re.compile(r"[A-Za-z0-9_.:-]{0,128}")


def clean_search(doc: dict, label: str, foreign: set[str], now: float) -> dict:
    """Another machine's search answer, built anew: only the fields the page reads, each checked, each result marked as
    that machine's. A result claiming a session of this machine or of a third one is left out."""
    def count(v: object) -> int:
        return PR._int(v, 0, 10 ** 9) or 0

    def word(v: object) -> str:
        return v if isinstance(v, str) and _WORD.fullmatch(v) else ""

    def row(h: object) -> dict | None:
        if not isinstance(h, dict):
            return None
        name, kind, role = PR._str(h.get("name"), 80).strip(), h.get("kind"), h.get("role")
        sid, ts = word(h.get("session")), PR._int(h.get("ts"), 0, 4 * 10 ** 12)
        if (not name or "@" in name or "\n" in name or kind not in SRC.KINDS or ts is None or sid in foreign
                or TR.hidden(sid)):
            return None
        snip = h.get("snippet")
        parts = snip if isinstance(snip, list) else []
        when = SCH.zone_time(ts / 1000, now)
        return {"host": label, "agent": word(h.get("agent")), "name": name,
                "role": role if role in ("front", "back") else "unknown", "sub": h.get("sub") is True, "kind": kind,
                "tool": word(h.get("tool")), "session": sid, "uuid": word(h.get("uuid")),
                "target": word(h.get("target")), "pos": PR._int(h.get("pos"), 0, 10 ** 12), "ts": ts,
                "when": when["when"] if when else "", "at": when["text"] if when else "",
                **({"retired": True} if h.get("retired") is True else {}),
                "snippet": [[PR._str(p[0], 500), 1 if p[1] == 1 else 0] for p in parts[:2 * SRC.MAX_MARKS + 3]
                            if isinstance(p, list) and len(p) == 2]}

    got = doc.get("results")
    results = [r for h in (got if isinstance(got, list) else [])[:SEARCH_ROWS] if (r := row(h))]
    sent = doc.get("counts")
    counts: dict = sent if isinstance(sent, dict) else {}

    def group(key: str, names: tuple) -> dict:
        have = counts.get(key)
        return {n: count(have.get(n) if isinstance(have, dict) else 0) for n in names}

    return {"matches": count(doc.get("matches")), "capped": doc.get("capped") is True,
            "timedOut": doc.get("timedOut") is True,
            **{k: True for k in ("archive", "archived") if doc.get(k) is True},
            "counts": {"agents": group("agents", SRC.AGENT_CATS), "content": group("content", SRC.KINDS)},
            "results": results}


VERSION_ERROR = "the other machine runs a different version of sala, too far from this one; update the older one"
NOT_ANSWERING = "the other machine does not answer; nothing was done"


def _fail(status: int, error: str, why: str) -> Response:
    return JSONResponse({"ok": False, "error": error, "why": why}, status_code=status, headers=_HEADERS)


def _unknown_outcome() -> Response:
    return _fail(502, "the answer was lost: it may or may not have happened. Look before doing it again.", "unknown")


class RefusedWrites:
    """A write for another machine's session that the sign-in gates in front of Front refuse is logged here, outside
    them, with the session and the action."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        query = dict(parse_qsl(scope.get("query_string", b"").decode("latin-1")))
        theirs = (scope["type"] == "http" and scope["method"] != "GET" and path.startswith("/api/") and "host" in query
                  and bool(VM.chat_names()))
        if not theirs:
            await self.app(scope, receive, send)
            return

        async def watched(message) -> None:
            if message["type"] == "http.response.start" and message["status"] >= 400 and "sala.front" not in scope:
                parts = path.split("/")   # /api/s/<pid>/<action>, /api/outbox/<name>/..., /api/<action>
                session = parts[3] if len(parts) > 3 else plain_session(query.get("session"))
                named = VM.chat_host(query["host"])
                log.info("forward time=%s host=%r session=%r route=%s %r status=%s refused",
                         datetime.now().astimezone().isoformat(timespec="seconds"), named.label if named else "?",
                         session[:80], scope["method"], path[:100], message["status"])
            await send(message)

        await self.app(scope, receive, watched)


class Front:
    def __init__(self, app: ASGIApp, routes: list, owners, collector, state_dir: Path):
        self.app, self.routes, self.owners, self.collector = app, routes, owners, collector
        self.state_dir = state_dir

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope["type"]
        if kind not in ("http", "websocket") or not scope.get("path", "").startswith("/api/"):
            await self.app(scope, receive, send)
            return
        query = parse_qsl(scope.get("query_string", b"").decode("latin-1"), keep_blank_values=True)
        names = [v for k, v in query if k == "host"]
        if (not names and kind == "http" and scope["path"].startswith("/api/chat") and not is_peer(scope)
                and (scope["method"], self._route(scope)[0]) in CHAT_VIEW
                and (home := await run_in_threadpool(PR.chat_home, self.state_dir))):
            names = [home.peer.label]
        if not names or not VM.chat_names():     # switched off: as if this were not here
            await self.app(scope, receive, send)
            return
        if kind == "websocket":
            await self.terminal(WebSocket(scope, receive, send), names, [(k, v) for k, v in query if k != "host"])
            return
        scope["sala.front"] = True   # from here on forward() does the logging
        request = Request(scope, receive)
        response = await self.forward(request, names, [(k, v) for k, v in query if k != "host"])
        await response(scope, receive, send)

    def _route(self, scope: Scope) -> tuple[str, dict]:
        for route in self.routes:
            match, child = route.matches(scope)
            if match is Match.FULL:
                return getattr(route, "path", ""), child.get("path_params", {})
        return "", {}

    async def forward(self, request: Request, names: list[str], query: list[tuple[str, str]]) -> Response:
        peer = VM.chat_host(names[0]) if len(names) == 1 else None
        route, params = self._route(request.scope)
        session = str(params.get("pid", params.get("name", "")) or plain_session(dict(query).get("session")))

        if route == SEARCH_ROUTE:
            session = "-"   # no session is named, and nothing of the query goes into a log
            query = [(k, v) for k, v in query if k in SEARCH_PARAMS]

        view = CHAT_VIEW.get((request.method, route))
        if view is not None:     # no parameter selects a session, and only the chat session's VM is asked
            session = "-"
            query = [(k, v) for k, v in query if k in view]

        def note(status: object) -> None:  # never the words
            log.info("forward time=%s host=%s session=%r route=%s %s status=%s",
                     datetime.now().astimezone().isoformat(timespec="seconds"), peer.label if peer else "?",
                     session[:80], request.method, route or "?", status)

        def no(status: int, error: str) -> Response:
            if request.method != "GET" or route == SEARCH_ROUTE:
                note(f"{status} refused")
            return _err(status, error)

        if peer is None:
            return no(404, "unknown host")
        entry = CHAT.get((request.method, route))
        if view is not None:
            home = await run_in_threadpool(PR.chat_home, self.state_dir)
            entry = entry if home is not None and home.peer == peer else None
        if entry is None:
            return no(403, "not available for a session on another machine")
        if is_peer(request.scope) or not await run_in_threadpool(PR.may_see, self.owners, request):
            return no(403, "owner only")
        user = await run_in_threadpool(self.owners.email_of, request)
        if not user:
            return no(403, "sign in to reach another machine")
        if entry.write:
            if not send_on():
                return no(403, "typing into another machine's session is off")
            if _cross_origin(request):
                return no(403, "cross-origin request refused")
        if not peer.loopback:
            note("notLoopback")
            return _fail(502, "a host is reached through a forwarded port on this machine only", "notLoopback")

        body, content_type = None, None
        if route.startswith("/api/upload/chunked"):   # its pieces are bytes; opening and closing carry none
            kept = {"POST": ("name", "size"), "PUT": ("offset",)}.get(request.method, ())
            query = [(k, v) for k, v in query if k in kept]
            if request.method == "PUT":
                content_type, got = "application/octet-stream", bytearray()
                async for piece in request.stream():
                    got += piece
                    if len(got) > UPLOAD_PART_MAX:
                        declared = request.headers.get("content-length", "")
                        note(f"413 refused size={max(len(got), int(declared) if declared.isdigit() else 0)}")
                        return _err(413, "piece too large", code="pieceTooBig", limit=UPLOAD_PART_MAX)
                body = bytes(got)
        elif request.method != "GET":
            content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
            upload, limit = route == "/api/upload", TEXT_BODY_BYTES if route in TEXT_ROUTES else BODY_BYTES
            if upload:   # an image as itself; anything else as bytes with its name
                limit = PEER_FILE_MAX
                if content_type in IMAGE_TYPES:
                    query = []
                else:
                    content_type = "application/octet-stream"
                    query = [(k, v) for k, v in query if k == "name"][:1]
            elif content_type != "application/json":
                return no(415, "this takes application/json")
            got = bytearray()
            async for piece in request.stream():
                got += piece
                if len(got) > limit:
                    return no(413, "body too large")
            body = bytes(got)
            if route in ("/api/wake", "/api/read"):
                try:
                    name = json.loads(body).get("name")
                except (ValueError, RecursionError, AttributeError):
                    name = None
                session = name if isinstance(name, str) else "-"
                if route == "/api/wake" and not await self.collector.sleeps_at(peer, session):
                    if not self.collector.listed(peer):
                        note("unread")
                        return _fail(502, NOT_ANSWERING, "unreachable")
                    note("notAsleep")
                    return _fail(409, "that session is not asleep in the other machine's list", "notLive")
            if route in TEXT_ROUTES:
                body = await self._as_words(peer, params["pid"] if "pid" in params else params["name"], body)
            if route == "/api/s/{pid:int}/send":
                body = await self._send_body(peer, params["pid"], body)
                if body is None:
                    if not self.collector.listed(peer):   # it restarts, say: the page asks again, nothing was sent
                        note("unread")
                        return _fail(502, NOT_ANSWERING, "unreachable")
                    note("notLive")
                    return _fail(409, "that session is not in the other machine's list; nothing sent", "notLive")
        if route == "/api/stream":   # one session's question, and no other topic of that machine
            session = next((v for k, v in query if k == "pid"), "")
            if not (session.isascii() and session.isdigit()):
                return _err(404, "no live session with that pid")
            query = [("pid", session), ("watch", "dialog")]
        path = quote(request.scope["path"], safe="/-._~")
        target = path + (f"?{urlencode(query)}" if query else "")
        # The two may be a release apart (vmhosts.speak). A host further off is still read (its own word said back to
        # it, its guard's owner checks unchanged); what it may not be asked is may_ask's.
        version = await self.collector.read_version(peer)
        if not self.collector.may_ask(peer, (request.method, route)):
            self.collector.recheck(peer)
            note("502 refused version")
            return _fail(502, VERSION_ERROR, "version")
        try:
            answer = await VM.request(peer, request.method, target, user=user, body=body, content_type=content_type,
                                      version=version,
                                      seconds=SEARCH_SECONDS if route == SEARCH_ROUTE else
                                      (FILE_SECONDS if entry.kind == "file" or route.startswith("/api/upload")
                                               else 20.0))
        except VM.Failed as e:
            note(str(e))
            if entry.write and e.sent:
                return _unknown_outcome()
            return _fail(502, NOT_ANSWERING, "unreachable")
        note(answer.status)
        streaming = False
        cards_for = None   # this page's host where the answer is the chat session's messages
        if view is not None:
            cards_for = request.headers.get("host", "")
        elif route in _CHAT_READS:
            home = await run_in_threadpool(PR.chat_home, self.state_dir)
            if home is not None and home.peer == peer and await self.collector.is_chat(home, params["pid"]):
                cards_for = request.headers.get("host", "")
        try:
            if (said := answer.headers.get(VM.VERSION_HEADER)) != version:   # it restarted into another release
                self.collector.heard(peer, said)
                # why "version" tells the page nothing ran, which holds for a read and for the guard's bare refusal
                if entry.write and not (answer.status in (401, 403, 409) and "content-type" not in answer.headers):
                    return _unknown_outcome()
                return _fail(502, VERSION_ERROR, "version")
            kind = (answer.headers.get("content-type") or "").split(";")[0].strip().lower()
            if answer.headers.get("content-encoding", "identity") != "identity" or answer.status not in STATUSES:
                raise VM.Failed("shape", True)
            if answer.status == 200 and entry.kind == "sse":
                if kind != "text/event-stream":
                    raise VM.Failed("shape", True)
                streaming = True
                return StreamingResponse(self._events(request, answer, peer, cards_for), media_type="text/event-stream",
                                         headers={**_HEADERS, "X-Accel-Buffering": "no"})
            if answer.status == 200 and entry.kind == "file":   # whatever it is, a download that runs nothing
                streaming = True
                name = quote(str(params.get("name", "file")), safe="")
                pieces = self._pieces(request, answer, DOWNLOAD_SECONDS, DOWNLOAD_BYTES)
                return StreamingResponse(pieces, media_type="application/octet-stream", headers={
                    **_HEADERS, "Content-Security-Policy": "default-src 'none'; sandbox",
                    "Content-Disposition": f"attachment; filename*=UTF-8''{name}"})
            if answer.status == 200 and entry.kind == "image":
                raw = await answer.read(ANSWER_BYTES * 4)
                if not (found := image_type_of(raw[:16])):
                    raise VM.Failed("shape", True)
                return Response(raw, media_type=found, headers={**_HEADERS, **IMAGE_HEADERS})
            raw = await answer.read(ANSWER_BYTES)
            if answer.status != 200 and not raw:  # the guard's bare refusal
                kind, raw = "application/json", b"{}"
            if kind != "application/json":
                raise VM.Failed("shape", True)
            doc = json.loads(raw)
            if not isinstance(doc, dict):
                raise VM.Failed("shape", True)
            if answer.status != 200:  # their refusal: two fields of it, as plain text
                why, error = doc.get("why"), doc.get("error")
                steer = {k: doc[k] for k in ("held", "size", "limit") if type(doc.get(k)) is int}
                if isinstance(code := doc.get("code"), str) and _WHY.fullmatch(code):
                    steer["code"] = code
                if route == "/api/s/{pid:int}/send":      # what the page needs to offer Replace, or to drop a copy
                    flags = ("duplicate", "boxChanged", "boxHidden")
                    steer.update({k: doc[k] for k in flags if type(doc.get(k)) is bool})
                    if isinstance(box := doc.get("boxText"), str) and len(box) <= BOX_MAX:
                        steer["boxText"] = box
                if route == "/api/s/{pid:int}/dialog":     # the card says it changed, or which option it stuck at
                    if doc.get("changed") is True:
                        steer["changed"] = True
                    if isinstance(option := doc.get("option"), str) and option.isdigit() and len(option) == 1:
                        steer["option"] = option
                doc = {
                    **steer,
                    "ok": False,
                    "why": why if isinstance(why, str) and _WHY.fullmatch(why) else "refused",
                    "error": PR._str(error, 200) or "the other machine refused",
                }
            elif route == SEARCH_ROUTE:
                doc = clean_search(doc, peer.label, self.collector.foreign(peer), time.time())
            else:
                dropped: list[str] = []
                cleaned = clean_answer(doc, peer.label, self.collector.foreign(peer), dropped)
                assert isinstance(cleaned, dict)   # it was one
                if route != "/api/upload" and "@" in str(cleaned.get("name", "")):
                    dropped.append("name")
                    del cleaned["name"]
                doc = cleaned
                self._dropped(peer, dropped)
                if view is not None:
                    if doc.get("configured") is False:
                        why = "the other machine has no chat session set (SALA_CHAT_SESSION)"
                        return _fail(409, why, "noChat")
                    doc = await self._as_here(request, route, peer, doc)
                if cards_for is not None:
                    doc = carded(doc, cards_for)
                    if route == "/api/chat/thread":
                        msgs = doc.get("messages")
                        doc["cards"] = {m["uuid"]: m["cards"] for m in (msgs if isinstance(msgs, list) else [])
                                        if isinstance(m, dict) and "cards" in m and isinstance(m.get("uuid"), str)}
            return JSONResponse(doc, status_code=answer.status, headers=_HEADERS)
        except (VM.Failed, ValueError, RecursionError):
            if entry.write:
                return _unknown_outcome()
            return _fail(502, "the other machine does not answer", "unreachable")
        finally:
            if not streaming:
                answer.close()

    async def _own(self, request: Request) -> dict:
        """This machine's own answer to a GET of the chat view; {} when it gave none."""
        got, status = bytearray(), 0

        async def keep(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                got.extend(message.get("body", b""))

        await self.app(dict(request.scope), request.receive, keep)
        doc = json.loads(got) if status == 200 else {}
        return doc if isinstance(doc, dict) else {}

    async def _as_here(self, request: Request, route: str, peer: VM.Peer, doc: dict) -> dict:
        """The VM's chat answer as this page takes it: the session is "name@host", as the page knows a session of
        another machine (static/address.js), and what is this machine's own stays its own."""
        if route == "/api/chat/session":   # the chat session's row from there, and the other rows asked about from here
            got = doc.get("sessions")
            far = [r for r in got if isinstance(r, dict) and r.get("chat") is True and isinstance(r.get("name"), str)
                   and "@" not in r["name"]] if isinstance(got, list) else []
            ours: tuple[str, ...] = ("opensIn", "movedTo")   # where a row opens is this machine's to say
            if not send_on():   # no count: the page could not mark it read (POST api/read is a write)
                ours += ("unread_count", "unread")
            rows = [{**{k: v for k, v in r.items() if k not in ours},
                     "host": peer.label, "tag": peer.tag or peer.label, "chatHere": True} for r in far[:1]]
            if "also" in request.query_params:
                rows += [r for r in (await self._own(request)).get("sessions", []) if not r.get("chat")]
            return {"sessions": rows}
        if route not in ("/api/chat", "/api/chat/thread"):
            return doc
        name = doc.get("session")
        if not isinstance(name, str) or not name:
            raise VM.Failed("shape", True)
        doc = {**doc, "session": f"{name}@{peer.label}"}
        if route == "/api/chat":   # the owner's moves and the label he chose are read here, wherever the chat runs
            mine = await self._own(request)
            doc.pop("notReached", None)
            doc.update({k: mine[k] for k in ("name", "waiting", "group", "notReached") if k in mine})
        return doc

    async def terminal(self, ws: WebSocket, names: list[str], query: list[tuple[str, str]]) -> None:
        """A session's terminal there (farterm.py), relayed: text frames of two shapes and nothing else."""
        peer = VM.chat_host(names[0]) if len(names) == 1 else None
        route, params = self._route(ws.scope)

        async def refuse(why: str) -> None:
            log.info("forward host=%s route=WS %s refused=%s", peer.label if peer else "-", route or "-", why)
            await ws.close(WS_POLICY_CLOSE, why)

        sid = query[0][1] if len(query) == 1 and query[0][0] == "sid" else ""
        if peer is None or ("WS", route) not in CHAT or not _SID.fullmatch(sid):
            return await refuse("not available")
        asking = cast(Request, ws)      # the sign-in rules read headers and cookies alone
        if is_peer(ws.scope) or not await run_in_threadpool(PR.may_see, self.owners, asking):
            return await refuse("owner only")
        user = await run_in_threadpool(self.owners.email_of, asking)
        # a browser always names where a websocket comes from, and nothing else stops another site's page opening one
        if not user or not ws.headers.get("origin") or _cross_origin(asking):
            return await refuse("cross-origin request refused")
        if not peer.loopback:
            return await refuse("notLoopback")
        try:
            version = await self.collector.read_version(peer)
            if not self.collector.may_ask(peer, ("WS", route)):
                return await refuse(VERSION_ERROR)
            far = await VM.websocket(peer, quote(ws.scope["path"], safe="/-._~") + f"?sid={sid}", user=user,
                                     version=version)
        except VM.Failed as e:
            return await refuse(VERSION_ERROR if str(e) == "version" else "the other machine does not answer")
        session, pid = plain_session(sid), params.get("pid")
        await ws.accept()
        log.info("forward time=%s host=%s session=%s pid=%s route=WS %s status=open",
            FT.now(), peer.label, session, pid, route)

        async def down() -> None:
            while (text := await far.receive(TTY_BYTES)) is not None:
                doc = json.loads(text)
                screen = doc.get("screen") if isinstance(doc, dict) else None
                if not isinstance(screen, str) or len(screen) > FT.SCREEN_MAX:
                    return
                await ws.send_text(json.dumps({"screen": screen, "input": doc.get("input") is True}))
                await asyncio.sleep(SCREEN_EVERY_S)      # unread frames wait at the other machine

        async def up() -> None:
            messages, octets = FT.rates()
            while True:
                text = await ws.receive_text()
                if len(text) > FT.MESSAGE_MAX:
                    return
                doc = json.loads(text)
                keys = doc.get("keys") if isinstance(doc, dict) else None
                if not isinstance(keys, str) or not 0 < len(keys) <= FT.KEYS_MAX:
                    return
                if not (messages.take() and octets.take(len(keys.encode("utf-8", "replace")))):
                    return
                if send_on():
                    await far.send(json.dumps({"keys": keys}))

        async def guard() -> None:
            while True:
                await asyncio.sleep(GUARD_S)
                if not await run_in_threadpool(PR.may_see, self.owners, asking):
                    return

        tasks = [asyncio.create_task(t()) for t in (down, up, guard)]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            log.info("forward time=%s host=%s session=%s pid=%s route=WS %s status=closed",
                FT.now(), peer.label, session, pid, route)
            far.close()      # first: a cancelled wait below must not leave it open
            await FT.stop(tasks)
            try:
                await ws.close()
            except (RuntimeError, WebSocketDisconnect):
                pass

    async def _as_words(self, peer: VM.Peer, ref: int | str, raw: bytes) -> bytes:
        """A message for the chat session, its sign lines marked before it leaves (slashesc.py): the other machine's
        guard takes them as words, and nothing runs whether or not that machine knows the session is the chat. A
        message for any other session, or with no such line, goes as it is."""
        words = _words(raw)
        if (typed := slashesc.escape(words)) == words:
            return raw
        home = await run_in_threadpool(PR.chat_home, self.state_dir)
        if home is None or home.peer != peer or not await self.collector.is_chat(home, ref):
            return raw
        return json.dumps({**json.loads(raw), "text": typed}).encode()

    async def _send_body(self, peer: VM.Peer, pid: int, raw: bytes) -> bytes | None:
        """The page's send, as the other machine takes it: the words and the session they were written for."""
        session_id = await self.collector.session_at(peer, pid)
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return None
        if session_id is None or not isinstance(body, dict):
            return None
        out = {"text": body.get("text"), "sessionId": session_id}
        if body.get("uploads"):
            out["uploads"] = body["uploads"]
        out.update({k: body[k] for k in ("retry", "replace", "sendId") if body.get(k) is not None})
        return json.dumps(out).encode()

    def _dropped(self, peer: VM.Peer, keys: list[str]) -> None:
        if keys:
            log.warning("forward host=%s dropped an id of another machine in %s", peer.label, sorted(set(keys)))

    async def _pieces(self, request: Request, answer: VM.Answer, seconds: float, cap: int):
        try:
            async for piece in answer.body(seconds, cap):
                if not await run_in_threadpool(PR.may_see, self.owners, request):
                    return
                yield piece
        except VM.Failed:
            return
        finally:
            answer.close()

    async def _events(self, request: Request, answer: VM.Answer, peer: VM.Peer, cards_for: str | None = None):
        """The other machine's stream, rewritten line by line: only event, id, retry, comment and cleaned JSON data."""
        foreign, got = self.collector.foreign(peer), b""
        async for piece in self._pieces(request, answer, SSE_SECONDS, SSE_BYTES):
            got += piece
            held = b"\r" if got.endswith(b"\r") else b""   # half of a CR LF
            *events, got = got[:len(got) - len(held)].replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n\n")
            got += held
            if len(got) > ANSWER_BYTES:
                return
            for event in events:
                lines: list[str] = []
                data: list[str] = []
                dropped: list[str] = []
                for line in event.decode("utf-8", "replace").split("\n"):
                    if line.startswith("data:"):
                        data.append(line[5:].removeprefix(" "))
                    elif line.startswith(":"):
                        lines.append(":")
                    elif _SSE_EVENT.fullmatch(line):
                        lines.append(line)
                if data:
                    try:
                        doc = clean_answer(json.loads("\n".join(data)), peer.label, foreign, dropped)
                    except (ValueError, RecursionError):
                        continue
                    if cards_for is not None and isinstance(doc, dict):
                        doc = carded(doc, cards_for)
                    lines.append("data: " + json.dumps(doc))
                self._dropped(peer, dropped)
                if lines:
                    yield ("\n".join(lines) + "\n\n").encode()
