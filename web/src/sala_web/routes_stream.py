"""GET /api/stream: the one server-sent event stream of an open page, in place of its timers (static/live.js).

  GET /api/stream?watch=rows,chat,...&page=<presence id>[&pid=<pid>&backlog=0[&all=1]][&name=<session>][&lane=<lane id>]

With `pid` it carries that session's events, the ones GET /api/s/{pid}/stream sends (routes_transcript.SessionFeed). For each watched
topic it sends `changed {"topic": ...}`, once at the open and again when the answer of the route the topic stands for differs; the page
then reads that route, so payloads and their guards stay the routes' own. The usage cards' topics and `gone` carry the route's answer
as `doc` in the `changed`, so the page asks nothing for them: a card's footer says when its figures were read, and that time moves
with each reading although no figure does. A topic keeps its route's guard, asked at the open and again
every GUARD_S: the sign-in for all, the owner check for the cards and the push state, the card's switch for a card.

`page` is the presence id of the page. The page posts no presence while idle, so when a notification is about to go and no page is known
to be visible (notify.Presence.ask), the owner's streams with a page id say `changed {"topic": "here"}` and the page answers with its
presence POST. An open stream holds no notification back by itself: a page that lost its network cannot answer. The page closes the
stream when it is hidden. A render through the view door (RENDER_HEADER) is never asked: its page cannot post presence there.

The server ends a stream at AGE_S with a `bye`, whose `id:` says what the page has been told: the browser connects again with it and
only what changed since is sent.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from . import livehub as LH
from . import lanes as LN
from . import outbox as OB
from . import panelstore as PS
from . import promises as PM
from . import routes_logincard
from . import routes_reads
from . import sessions as S
from . import signin_guard as SG
from . import tmuxio as T
from . import transcript as TR
from . import usagecard as UC
from .appconst import SSE_RETRY_MS
from .apphelpers import _err, ui_lang
from .config import card_on, chat_session, config_path, path_prefix
from .notify import mark_viewed
from .routes_transcript import SSE_HEADERS, SessionFeed, sse

AGE_S = 90.0          # a stream this old ends and the page connects again
PING_S = 15.0         # the page reopens a stream it has heard nothing from for 45 s
PRESENCE_S = 10.0     # how often an open stream says its page can be asked whether it is visible
GUARD_S = 2.0         # the guards of the watched topics are asked again this often
TICK = 0.75
RESUME_S = 30.0       # a resume token older than this is not read
RENDER_HEADER = "x-sala-view-door"     # set by lib/view-door.py: a headless render, which is no page anyone looks at
PAGE_ID_MAX = 64
NAME_MAX = 200

SLOW_S = 60.0   # how old the answer of a topic with no file to watch may get before it is read again
SESSION_TOPICS = ("dialog", "logincard", "usagecard")     # they need a pid
CARD_TOPICS = ("quota", "credit", "spend", "bedrock")
TOPICS = ("rows", "chat", "board", "config", "push", "gone", "outbox", "overview", "lane") + CARD_TOPICS + SESSION_TOPICS
OWNER_TOPICS = ("push", "gone", "lane", "logincard", "usagecard")
CARD_SWITCH = {"logincard": "SALA_LOGIN_CARD", "usagecard": "SALA_USAGE_CARD"}
BOOT = secrets.token_hex(4)     # a token of another run of the server says nothing


def _token(header: str | None, pid: int | None) -> tuple[dict, dict | None]:
    """What the stream before this one told the page (its `bye` id): the topics' fingerprints and the session feed's mark. ({}, None)
    for anything else."""
    try:
        doc = json.loads(header) if header and len(header) < 2000 else None
        if not isinstance(doc, dict) or doc.get("b") != BOOT or doc.get("p") != pid or not 0 <= time.time() - doc["at"] < RESUME_S:
            return {}, None
        topics = {k: v for k, v in doc["t"].items() if k in TOPICS and isinstance(v, str)}
        f = doc.get("f")
        if not (isinstance(f, dict) and isinstance(f.get("sid"), str) and isinstance(f.get("off"), int)
                and isinstance(f.get("status"), (str, type(None))) and isinstance(f.get("outbox"), (int, type(None)))):
            f = None
        return topics, f
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return {}, None


def _refreshing(doc: object) -> bool:
    """A read runs behind this answer (a card's, or one of its lanes'): ask it again soon."""
    return isinstance(doc, dict) and bool(doc.get("refreshing") or any(isinstance(x, dict) and x.get("refreshing") for x in doc.get("lanes") or []))


def routes(st, settings, owners, notifier, own_pane, page_versions, *, live_and_sleeping, chat_doc, config_doc, session_named,
           reads, lane_doc) -> list[Route]:
    hub = LH.Hub()
    state = settings.sala_state_dir
    presence = notifier.presence

    async def board_doc() -> object:
        live = await run_in_threadpool(live_and_sleeping)
        lang = await run_in_threadpool(ui_lang, st.prefs_path)
        return await st.board.get([x.name for x in live], lang)

    async def chat_read() -> object:
        name = chat_session()
        return await chat_doc(name) if name else {"configured": False}

    async def push_doc() -> object:
        return {"active": bool(await run_in_threadpool(notifier.store.subscriptions))}

    async def gone_doc() -> object:
        return {"gone": await run_in_threadpool(notifier.gone)}

    def rows_stamp() -> tuple:
        return (LH.dir_stamp(settings.sessions_dir, settings.sleep_dir, state / "side"),
                LH.file_stamp(state / "sessions.json", settings.pane_map, st.read_state.path))

    def card(name: str) -> LH.Topic:
        # the server's own cache decides how often anything is asked upstream; every field is one the card draws, the times of a reading and of a next try included
        return LH.Topic(reads[name], every=lambda d: 2.0 if _refreshing(d) else SLOW_S, push=True, volatile=frozenset())

    def lane_topic(lane: str) -> LH.Topic:
        async def read() -> object:
            return await lane_doc(lane)
        return LH.Topic(read, every=SLOW_S, owner=True)

    # `every` is the period of the page's timer that the topic replaces, so the server reads no more often than one tab made it
    shared = {
        # the stamp shows a change of the files the list is made of within seconds; `every` covers what only tmux and /proc know, and
        # `gap` keeps a session writing turn after turn at the one read in 10 s the page's timer made
        "rows": LH.Topic(lambda: routes_reads.rows_doc(st, settings, live_and_sleeping), every=10.0, gap=10.0,
                         stamp=rows_stamp),
        "overview": LH.Topic(reads["overview"], every=10.0, gap=10.0, stamp=rows_stamp),
        **{name: card(name) for name in CARD_TOPICS},
        "gone": LH.Topic(gone_doc, every=SLOW_S, stamp=lambda: LH.file_stamp(notifier.path), owner=True, push=True),
        "chat": LH.Topic(chat_read, every=25.0, gap=5.0,
                         stamp=lambda: (PS.stamp(state, chat_session()), LH.dir_stamp(PM._dir(state)))),
        "board": LH.Topic(board_doc, every=lambda d: 2.0 if d is not None and (d.get("refreshing") or d.get("pending")) else 60.0),
        "config": LH.Topic(config_doc, every=60.0, stamp=lambda: LH.file_stamp(config_path())),
        "push": LH.Topic(push_doc, every=60.0, stamp=lambda: LH.file_stamp(notifier.store.subs_path), owner=True),
    }

    def session_topic(name: str, s: S.Session) -> tuple[str, LH.Topic]:
        if name == "logincard":
            async def read() -> object:
                return await routes_logincard.card_doc(settings, s.name)
            return f"logincard:{s.session_id}", LH.Topic(read, every=lambda d: 3.0 if d and d.get("card") else 10.0, look=1.0,
                                                   stamp=lambda: LH.dir_stamp(state / "logincards"))
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)

        async def read_usage() -> object:
            return await run_in_threadpool(UC.card, path, time.time())
        return f"usagecard:{s.session_id}", LH.Topic(read_usage, every=10.0, look=1.0,
                                                     stamp=lambda: LH.file_stamp(path) if path else None)

    async def stream(request: Request) -> Response:
        q = request.query_params
        pid = None
        s0 = None
        if q.get("pid") is not None:
            try:
                pid = int(q["pid"])
            except ValueError:
                return _err(404, "no live session with that pid")
            s0 = await run_in_threadpool(S.find_session, settings, pid)
            if s0 is None:
                return _err(404, "no live session with that pid")
        watch = [t for t in TOPICS if t in set(q.get("watch", "").split(","))]
        watch = [t for t in watch if (pid is not None or t not in SESSION_TOPICS) and (pid is None or t != "outbox")]
        page = q.get("page", "")
        page = page if 0 < len(page) <= PAGE_ID_MAX and RENDER_HEADER not in request.headers else ""
        name = q.get("name", "")
        if not 0 < len(name) <= NAME_MAX:
            watch = [t for t in watch if t != "outbox"]
        lane = q.get("lane", "")
        if not LN.LANE_ID_RE.match(lane):
            watch = [t for t in watch if t != "lane"]
        sent, resume = _token(request.headers.get("last-event-id"), pid)

        def guards() -> tuple[bool, list[str]] | None:
            """(the owner's request, the watched topics it may hear now), None when it is signed in no more."""
            if SG.required() and owners.email_of(request) is None:
                return None
            owner = owners.is_owner(request)
            return owner, [t for t in watch if (owner or t not in OWNER_TOPICS) and (t not in CARD_SWITCH or card_on(CARD_SWITCH[t]))]

        async def gen():
            yield f"retry: {SSE_RETRY_MS}\n\n"
            shell, styles = page_versions()
            yield sse("version", {"version": shell, "styles": styles})
            feed = None
            if s0 is not None:
                feed = SessionFeed(st, settings, own_pane, s0, request, resume=resume)
                await feed.start()
            opened, seen_at = time.monotonic(), presence.now()
            hub_opened = hub.now()
            told: dict[str, float] = {}       # topic -> when it was last said to have changed (the open's own word apart)
            owner, topics = False, []
            guard_at = heard_at = key_at = float("-inf")
            asked = 0
            ping_at = opened
            looks = 0
            box_key = name
            while not st.shutting_down.is_set() and not await request.is_disconnected():
                now = time.monotonic()
                if now - guard_at >= GUARD_S:
                    guard_at = now
                    allowed = await run_in_threadpool(guards)
                    if allowed is None:
                        return
                    owner, topics = allowed
                if owner and page:
                    if now - heard_at >= PRESENCE_S:
                        heard_at = now
                        if presence.listening(page, seen_at):
                            mark_viewed(settings)   # a hidden page holds no stream (live.js), so an open one stands for the page's own beats
                    ask = presence.asking()
                    if ask and ask != asked:
                        asked = ask
                        yield sse("changed", {"topic": "here"})
                if feed is not None:
                    async for event, data in feed.step(now):
                        yield sse(event, data)
                    if feed.gone:
                        return
                for topic in topics:
                    gap, pushed = 0.0, None
                    if topic == "dialog":
                        if feed.looks == looks:
                            continue
                        looks = feed.looks
                        fp = LH.fingerprint(T.card(feed.screen) if feed.screen else None)
                    elif topic == "outbox":
                        if now - key_at >= 10.0:
                            key_at = now
                            s = await session_named(name)
                            box_key = OB.key_of(s) if s else name
                        fp = str(st.outbox.version(box_key))
                    elif topic in SESSION_TOPICS:
                        fp = hub.look(*session_topic(topic, feed.s))
                    else:
                        key = f"{topic}:{path_prefix()}"   # an answer can hold the door's prefix
                        t = lane_topic(lane) if topic == "lane" else shared[topic]
                        if topic == "lane":
                            key += f":{lane}"
                        # an answer this stream carries for the first time is read after it opened: the page's own request may be newer than one held
                        fp, gap = hub.look(key, t, since=hub_opened if t.push and topic not in sent else None), t.gap
                        pushed = key if t.push else None
                    if fp is None or sent.get(topic) == fp:
                        continue
                    if topic in sent:
                        if now - told.get(topic, float("-inf")) < gap:
                            continue
                        told[topic] = now
                    sent[topic] = fp
                    doc = hub.doc(pushed) if pushed else None
                    yield sse("changed", {"topic": topic} if doc is None else {"topic": topic, "doc": doc})
                if now - ping_at >= PING_S:
                    ping_at = now
                    yield sse("ping", {})
                if now - opened >= AGE_S:
                    token = {"b": BOOT, "p": pid, "at": int(time.time()), "t": sent, "f": feed.mark() if feed else None}
                    yield f"id: {json.dumps(token, separators=(',', ':'))}\nretry: 100\n" + sse("bye", {})
                    return
                await asyncio.sleep(TICK)

        return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)

    return [Route("/api/stream", stream)]
