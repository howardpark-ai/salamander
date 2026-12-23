"""The transcript and stream routes, moved out of app.py's create_app: a session's conversation pages (GET /api/s/{pid}/transcript and the sleeping
session's /api/sleeping/{name}/transcript) and its live event stream (GET /api/s/{pid}/stream).

`routes(st, settings, _session, _own_pane, page_versions)` takes the shared state as `st`, the settings, and three helpers of create_app that
other groups use too, so they stay there: the session named by a request's pid, the own-pane check and the page build versions.
The stream's events are SessionFeed's, which the page's one stream (routes_stream.py) sends too. The route order in
create_app is unchanged: app.py splats this list where the three Route lines were.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from . import chatkeep as CK
from . import outbox as OB
from . import sessions as S
from . import tmuxio as T
from . import transcript as TR
from .appconst import LIVE_EVERY, LIVE_LOOK_EVERY, SSE_RETRY_MS, TAIL_N
from .apphelpers import _err
from .config import chat_session, owner_name
from . import sessionref as SR


SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def sse(name: str, data: object) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _is_chat(s: S.Session) -> bool:
    return SR.is_ref(s, chat_session())


def _last_model(msgs: list[dict]) -> list[dict]:
    """All a reset tells a page that asked for no backlog: the model and effort the header shows, those of the last reply that names one (app.js noteModel)."""
    m = next((m for m in reversed(msgs) if m.get("role") == "assistant" and m.get("model")), None)
    return [{"role": "assistant", "model": m["model"], "effort": m.get("effort", ""), "blocks": []}] if m else []


def _plain_view(request: Request) -> bool:
    """The page asks for every turn of the chat session (?all=1: the plain session view at /s/<name>): the turns its owner did not start are drawn, less the
    stubs and the replies a Stop hook refused (chatkeep.Keeper, plain)."""
    return request.query_params.get("all") == "1"


class SessionFeed:
    """One live session's events, as GET /api/s/{pid}/stream and the page's one stream (routes_stream.py) both send them: `start`,
    then `step` again and again, each giving the (event, data) pairs that are new; `gone` says the session is not there any more.
    `screen` is the pane as last captured (None: no pane) and `looks` counts the captures, for the caller that draws from it.

    `resume` is the `mark()` of a stream of this session that ended a moment ago: what it already told the page is not told again."""

    def __init__(self, st, settings, own_pane, s0: S.Session, request: Request, resume: dict | None = None):
        self.st, self.settings, self._own_pane = st, settings, own_pane
        self.pid, self.s = s0.pid, s0
        self.host = request.headers.get("host", "")   # a link to a mockup page "on this site" is read against it (the chat session's cards)
        self.plain = _plain_view(request)
        self.bare = request.query_params.get("backlog") == "0"   # the chat view's stream (chatlayer.js): it draws no message of this stream
        self.gone = False
        self.screen: str | None = None
        self.looks = 0
        self.path: Path | None = None
        self.off = 0
        self.status = None
        self.announced_empty = False
        self.last_check = 0.0
        # a running `!` command: Claude Code writes its output to the transcript when it ends, and in 2.1.312
        # nothing before, so the pane is what tells and shows it: a capture every LIVE_LOOK_EVERY s looks for one
        # (LIVE_EVERY s while one is shown). bang = the transcript's latest `!` record when it is a <bash-input> with no
        # output record yet (a fallback for a Claude Code that records it, kept up to date from the lines the stream
        # reads; it speeds up the first look and supplies the uuid); live_sent = the last "live" payload the page was
        # given (None: the page shows nothing); live_every = seconds between two captures (slow again after three looks
        # that find nothing though the record says a command runs, a stale record)
        self.bang: dict | None = None
        self.keeper: CK.Keeper | None = None   # the chat session's state (chatkeep.py): the turns its owner did not start are kept back (with ?all=1: drawn, less stubs and refused replies)
        self.pane: str | None = None
        self.live_sent: dict | None = None
        self.last_live = 0.0
        self.live_every = LIVE_LOOK_EVERY
        self.idle_looks = 0
        self.ob_key = ""
        self.ob_seen = None   # the outbox version the page was last given
        self.resume = resume
        if resume:
            self.status, self.ob_seen = resume.get("status"), resume.get("outbox")

    async def start(self) -> None:
        self.ob_key = await run_in_threadpool(self._outbox_key, self.s)

    def _outbox_key(self, s: S.Session) -> str:
        """The key the session's outbox list is kept under: its registry id (find_session gives none), else its name; the move of a list kept by name is left to the callers that hold the live rows (session_named, the pump)."""
        S.attach_agent_ids([s], S.load_agent_rows(self.settings.sala_state_dir / "sessions.json"))
        return self.st.outbox.adopt_for(s, ())

    def mark(self) -> dict:
        """What the page has been told: the conversation and how far into it, the status, the outbox list and whether a `!` block shows."""
        return {"sid": self.s.session_id, "off": self.off, "status": self.status, "outbox": self.ob_seen,
                "live": self.live_sent is not None, "empty": self.announced_empty}

    async def step(self, now: float):
        while True:
            if now - self.last_check >= 2 or self.path is None:
                self.last_check = now
                cur = await run_in_threadpool(S.find_session, self.settings, self.pid)
                if cur is None:
                    self.gone = True
                    yield "gone", {"pid": self.pid}
                    return
                if cur.status != self.status:
                    self.status = cur.status
                    yield "status", {"status": self.status}
                if self.path is None or cur.session_id != self.s.session_id:
                    async for event in self._open(cur):
                        yield event
            if self.path is not None:
                try:
                    size = self.path.stat().st_size
                except OSError:
                    size = -1
                if size < self.off:  # rewritten or gone: start over
                    self.path = None
                    continue
                if size > self.off:
                    before = self.off
                    if self.keeper is not None:
                        msgs, self.off = await run_in_threadpool(CK.read_from, self.path, self.keeper, self.off, self.status in ("busy", "waiting"))
                        if not self.plain:
                            await run_in_threadpool(CK.with_cards, msgs, self.host)
                    else:
                        msgs, self.off = await run_in_threadpool(TR.read_from, self.path, self.s.session_id, self.off)
                    if msgs:
                        yield "append", {"messages": OB.tap_view(msgs)}
                    if self.off > before:
                        self.bang = await run_in_threadpool(TR.bang_scan, self.path, before, self.off, self.bang)
                        self.live_every, self.idle_looks = LIVE_EVERY if self.bang else LIVE_LOOK_EVERY, 0
                elif self.keeper is not None and self.keeper.pending:
                    # the plain view held a reply of a turn its owner did not start, in case a Stop hook refuses it in the next line; none came in a look: it is drawn
                    yield "append", {"messages": OB.tap_view(self.keeper.flush())}
            break
        if now - self.last_live >= self.live_every:
            self.last_live = now
            async for event in self._live():
                yield event
        # the outbox: the page's own messages for this session and where each is (outbox.py); sent when the list changes, and once at the open
        ob_ver = self.st.outbox.version(self.ob_key)
        if ob_ver != self.ob_seen:
            self.ob_seen = ob_ver
            yield "outbox", {"messages": OB.public(self.st.outbox.entries(self.ob_key))}

    async def _open(self, cur: S.Session):
        """The conversation of `cur` from its end: a `reset`, unless the stream before this one left the page with exactly that."""
        changed = cur.session_id != self.s.session_id
        self.s = s = cur
        self.ob_key = await run_in_threadpool(self._outbox_key, s)
        self.path = TR.transcript_path(self.settings.projects_dir, s.cwd, s.session_id)
        resume, self.resume = self.resume, None
        if resume and resume.get("sid") != s.session_id:
            resume, changed = None, True
        if self.path is None:
            if resume and resume.get("empty"):
                self.announced_empty = True
            elif changed or not self.announced_empty:
                # a new session has no transcript until its first prompt: say so once
                self.announced_empty = True
                yield "reset", {"session": s.to_json(), "messages": [], "note": "no transcript yet"}
            return
        if _is_chat(s):
            msgs, cursor, self.off, self.keeper = await run_in_threadpool(
                CK.read_tail_page, self.path, s.session_id, owner_name(), TAIL_N, self.status in ("busy", "waiting"), self.plain)
            if not self.plain and not self.bare:
                await run_in_threadpool(CK.with_cards, msgs, self.host)
        else:
            self.keeper = None
            msgs, cursor, self.off = await run_in_threadpool(TR.read_tail_page, self.path, s.session_id, TAIL_N)
        if self.bare:
            msgs = _last_model(msgs)
        self.announced_empty = False
        # the reset replaced the chat, the live block with it: ask again from the transcript
        self.bang = await run_in_threadpool(TR.bang_running, self.path)
        self.pane, self.live_sent, self.last_live, self.idle_looks = None, None, 0.0, 0
        self.live_every = LIVE_EVERY if self.bang else LIVE_LOOK_EVERY
        if resume and resume.get("off") == self.off:
            self.live_sent = {} if resume.get("live") else None     # a block the page shows is taken down, or drawn again, by the next look
            return
        # before: the cursor for an older page (GET transcript?before=); start: there is none
        yield "reset", {"session": s.to_json(), "messages": OB.tap_view(msgs), "before": cursor, "start": cursor == 0}

    async def _live(self):
        self.pane = self.pane or await self._own_pane(self.s)
        captured = None
        if self.pane:
            try:
                captured = await T.capture(self.settings, self.pane)
            except T.TmuxError:
                pass
        self.screen, self.looks = captured, self.looks + 1
        got = T.bang_of(captured, self.bang) if captured is not None else None
        if got is None:
            self.idle_looks += 1
            if self.idle_looks >= 3 or self.bang is None:  # nothing running, or a stale record three looks running: look less often
                self.live_every = LIVE_LOOK_EVERY
            if self.live_sent is not None:  # the command ended (its output record landed, or the pane is back to its prompt): the page drops the block
                self.live_sent = None
                yield "live", {"running": False}
            return
        self.live_every, self.idle_looks = LIVE_EVERY, 0
        same = bool(self.bang) and self.bang.get("command") == got["command"]
        payload = {"running": True, "command": got["command"], "uuid": (self.bang.get("uuid") or "") if same else "", "text": got["text"]}
        if payload != self.live_sent:
            self.live_sent = payload
            yield "live", payload


def routes(st, settings, _session, _own_pane, page_versions) -> list[Route]:
    async def get_transcript(request: Request) -> Response:
        s = _session(request)
        if not s:
            return _err(404, "no live session with that pid")
        return await _transcript_reply(request, s)

    async def get_sleeper_transcript(request: Request) -> Response:
        """A sleeping session's conversation, read from its file on disk (the same JSON and the same ?n, ?before, ?around and ?after as the live
        route): the session has no process, so it is named, not numbered, and found the way the lists find it (the marker of its conversation id
        and the pane map's row for the directory). Read-only; 404 when no sleeping session has that name, and {"messages": [], "path": null}
        when the file cannot be found (the page then shows its note)."""
        name = request.path_params["name"]
        if not S.SLEEP_NAME_RE.match(name):
            return _err(404, "no sleeping session with that name")
        sleepers = await run_in_threadpool(lambda: S.read_sleeping_sessions(settings, S.read_live_sessions(settings)))
        s = next((x for x in sleepers if x.session_id == name), None) or next((x for x in sleepers if x.name == name), None)   # the conversation id first: it outlives a rename
        if s is None:
            return _err(404, "no sleeping session with that name")
        return await _transcript_reply(request, s)

    async def _transcript_reply(request: Request, s: S.Session) -> Response:
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        if not path:
            return JSONResponse({"session": s.to_json(), "messages": [], "offset": 0, "path": None})
        try:
            n = max(1, min(int(request.query_params.get("n", TAIL_N)), 2000))
        except ValueError:
            return _err(400, "n is not an integer")
        before = request.query_params.get("before")
        around = request.query_params.get("around")
        after = request.query_params.get("after")
        if sum(x is not None for x in (before, around, after)) > 1:
            return _err(400, "give one of before, around and after")
        if _is_chat(s):   # the chat session: its chat view keeps back the turns its owner did not start, its plain view (?all=1) draws them less the stubs and refused replies (chatkeep.py)
            return await _chat_transcript_reply(s, path, n, before, around, after, request.headers.get("host", ""), _plain_view(request))
        # a page around a line (a Search result's pos) or after a cursor a page gave: a byte offset into this session's own
        # transcript, checked as `before` is; `after` is the cursor for the next newer page, `end` that the live end is in
        if around is not None:
            try:
                d = await run_in_threadpool(TR.read_around, path, s.session_id, around, n)
            except TR.BadCursor as e:
                return _err(400, str(e))
            d["messages"] = OB.tap_view(d["messages"])
            return JSONResponse({"session": s.to_json(), **d})
        if after is not None:
            try:
                msgs, cursor, at_end = await run_in_threadpool(TR.read_after, path, s.session_id, after, n)
            except TR.BadCursor as e:
                return _err(400, str(e))
            return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "after": cursor, "end": at_end})
        if before is None:
            msgs, cursor, off = await run_in_threadpool(TR.read_tail_page, path, s.session_id, n)
            return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "offset": off, "path": str(path),
                                 "before": cursor, "start": cursor == 0})
        # an older page: the messages that end before the cursor a page gave (a byte offset into this session's own
        # transcript; the path is the server's, never the client's)
        try:
            msgs, cursor, at_start = await run_in_threadpool(TR.read_before, path, s.session_id, before, n)
        except TR.BadCursor as e:
            return _err(400, str(e))
        return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "before": cursor, "start": at_start})

    async def _chat_transcript_reply(s: S.Session, path: Path, n: int, before, around, after, host: str = "", plain: bool = False) -> Response:
        """_transcript_reply for the chat session: the same JSON, from chatkeep (whole turns per page, a hidden turn one "kept" message), a reply that links a
        mockup page of this site or a claude.ai artifact carrying its `cards` (chatkeep.with_cards). `plain`: the plain view's read (no kept line, no cards)."""
        owner, strict = owner_name(), s.status in ("busy", "waiting")
        cards = (lambda msgs: None) if plain else (lambda msgs: CK.with_cards(msgs, host))
        try:
            if around is not None:
                d = await run_in_threadpool(CK.read_around, path, s.session_id, owner, around, n, strict, plain)
                await run_in_threadpool(cards, d["messages"])
                d["messages"] = OB.tap_view(d["messages"])
                return JSONResponse({"session": s.to_json(), **d})
            if after is not None:
                msgs, cursor, at_end = await run_in_threadpool(CK.read_after, path, s.session_id, owner, after, n, strict, plain)
                await run_in_threadpool(cards, msgs)
                return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "after": cursor, "end": at_end})
            if before is None:
                msgs, cursor, off, _kp = await run_in_threadpool(CK.read_tail_page, path, s.session_id, owner, n, strict, plain)
                await run_in_threadpool(cards, msgs)
                return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "offset": off, "path": str(path),
                                     "before": cursor, "start": cursor == 0})
            msgs, cursor, at_start = await run_in_threadpool(CK.read_before, path, s.session_id, owner, before, n, strict, plain)
            await run_in_threadpool(cards, msgs)
        except TR.BadCursor as e:
            return _err(400, str(e))
        return JSONResponse({"session": s.to_json(), "messages": OB.tap_view(msgs), "before": cursor, "start": at_start})

    async def stream(request: Request) -> Response:
        s0 = _session(request)
        if not s0:
            return _err(404, "no live session with that pid")

        async def gen():
            # reconnect quickly after the stream drops; then tell the page which build it is talking to
            yield f"retry: {SSE_RETRY_MS}\n\n"
            page, styles = page_versions()
            yield sse("version", {"version": page, "styles": styles})
            feed = SessionFeed(st, settings, _own_pane, s0, request)
            await feed.start()
            last_ping = time.monotonic()
            while True:
                if st.shutting_down.is_set() or await request.is_disconnected():
                    return
                now = time.monotonic()
                async for name, data in feed.step(now):
                    yield sse(name, data)
                if feed.gone:
                    return
                if now - last_ping >= 15:
                    last_ping = now
                    yield ": ping\n\n"
                await asyncio.sleep(0.75)

        return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)

    return [
        Route("/api/s/{pid:int}/transcript", get_transcript),
        Route("/api/sleeping/{name}/transcript", get_sleeper_transcript),
        Route("/api/s/{pid:int}/stream", stream),
    ]
