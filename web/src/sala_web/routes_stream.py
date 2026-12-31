"""GET /api/stream: the one server-sent event stream of an open page, in place of its timers (static/live.js).

  GET /api/stream?watch=rows,chat,...&page=<presence id>[&pid=<pid>&backlog=0[&all=1]][&name=<session>][&lane=<lane id>][&z=1]

With `pid` it carries that session's events, the ones GET /api/s/{pid}/stream sends (routes_transcript.SessionFeed). For each watched
topic it sends `changed {"topic": ..., "doc": ...}`, once at the open and again when the answer of the route the topic stands for differs:
`doc` is that route's answer, so the page asks nothing (server-sent events carrying state). `thread` (with the chat session's `pid`) is
the newest page of its thread. With `z=1` a large `doc` comes as `z`, its JSON gzipped and in base64. A `changed` with no `doc` (the
source could not be read) makes the page read the route. `version` names in `carries` the topics of this stream that bring their answer.

A `doc` leaves under its route's guard: the sign-in for all, the owner check where the route has one, the card's switch for a card,
asked when the stream opens, every GUARD_S and again before each `doc`; through the key door, the proxy key too. A render through the
view door (RENDER_HEADER) is given no `doc` at all: it reads each route through the door, which allows fewer of them.

`page` is the presence id of the page. The page posts no presence while idle, so when a notification is about to go and no page is known
to be visible (notify.Presence.ask), the owner's streams with a page id say `changed {"topic": "here"}` and the page answers with its
presence POST. An open stream holds no notification back by itself: a page that lost its network cannot answer. The page closes the
stream when it is hidden. A render through the view door (RENDER_HEADER) is never asked: its page cannot post presence there.

The stream stays open while the page is shown; the pings keep a proxy from dropping it.
"""

from __future__ import annotations

import asyncio
import base64
import gzip
import json
import logging
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from .peer_guard import is_peer
from . import peers as PR
from . import access as ACS
from . import chatactive as CA
from . import chatrendered as RN
from . import chatsuperseded as CSUP
from . import livehub as LH
from . import lanes as LN
from . import modbox as MB
from . import outbox as OB
from . import panelstore as PS
from . import promises as PM
from . import refusal_log
from . import routes_chat
from . import routes_logincard
from . import routes_outbox
from . import routes_reads
from . import sessionref as SR
from . import sessions as S
from . import shelllink as SL
from . import signin_guard as SG
from . import tmuxio as T
from . import transcript as TR
from . import usagecard as UC
from .appconst import SSE_RETRY_MS
from .apphelpers import _err, ui_lang
from .config import card_on, chat_session, config_path, path_prefix
from .door import is_key_door
from .notify import mark_viewed
from .owner import proxy_key_matches
from .routes_transcript import SSE_HEADERS, SessionFeed, sse

log = logging.getLogger("sala_web")

PING_S = 15.0         # the page reopens a stream it has heard nothing from for 45 s
PRESENCE_S = 10.0     # how often an open stream says its page can be asked whether it is visible
GUARD_S = 2.0         # the guards of the watched topics are asked again this often
TICK = 0.75
AWAY_CHAT_S = 10.0    # a chat that lives in a VM (SALA_CHAT_HOST): how often the page is told to read it again
THREAD_N = 40         # messages the pushed thread holds: what the page's own live read asks for (chatlayer.js LIVE_N)
ZIP_MIN = 4096        # a doc shorter than this goes as it is
RENDER_HEADER = "x-sala-view-door"     # set by lib/view-door.py: a headless render, which is no page anyone looks at
PAGE_ID_MAX = 64
NAME_MAX = 200

SLOW_S = 60.0   # how old the answer of a topic with no file to watch may get before it is read again
SESSION_TOPICS = ("dialog", "logincard", "usagecard", "thread")     # they need a pid
CARD_TOPICS = ("quota", "credit", "spend", "bedrock")
TOPICS = ("rows", "chat", "board", "config", "push", "gone", "outbox", "overview", "lane") + CARD_TOPICS + SESSION_TOPICS
OWNER_TOPICS = ("push", "gone", "logincard", "usagecard")
ADMIN_TOPICS = CARD_TOPICS + ("lane",)     # the lane cards, API spend and a lane's page: access.ADMIN's answers
CARD_SWITCH = {"logincard": "SALA_LOGIN_CARD", "usagecard": "SALA_USAGE_CARD"}


def _carried(topic: str, doc: object, zipped: bool) -> dict:
    """The data of a `changed` that brings the answer."""
    if zipped:
        raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        if len(raw) >= ZIP_MIN:
            return {"topic": topic, "z": base64.b64encode(gzip.compress(raw, 5, mtime=0)).decode("ascii")}
    return {"topic": topic, "doc": doc}


def _refreshing(doc: object) -> bool:
    """A read runs behind this answer (a card's, or one of its lanes'): ask it again soon."""
    return isinstance(doc, dict) and bool(doc.get("refreshing") or any(isinstance(x, dict) and x.get("refreshing") for x in doc.get("lanes") or []))


def admitted(owners, request: Request) -> bool:
    """Whether an open stream may go on, this one or the per-session one (routes_transcript.py): what was asked at the open, asked again. Blocking."""
    if is_peer(request.scope):                # the guard checked the key, the owner and the route at the open
        return True
    if owners.gated():                        # the board server's answer can change under an open stream (signin_gate.py)
        if not owners.holds(request):
            return False
    elif SG.stands(request.headers) and not owners.signed_in(request):
        refusal_log.refused(refusal_log.NO_IDENTITY, refusal_log.route_of(request.scope.get("path", "")))
        return False
    if is_key_door(request.headers) and not proxy_key_matches(request.headers):   # asked at the open (key_door_guard.py); the key can change under an open stream
        return False
    if not ACS.may_see(owners, request):      # asked at the open (access.py); the list can change under an open stream
        refusal_log.refused(refusal_log.NOT_OWNER, refusal_log.route_of(request.scope.get("path", "")))
        return False
    return True


def routes(st, settings, owners, notifier, own_pane, page_versions, *, live_and_sleeping, chat_doc, config_doc, session_named,
           reads, lane_doc, remote_rows) -> list[Route]:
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
        return LH.Topic(read, every=SLOW_S, owner=True, push=True)

    def thread_topic(host: str) -> LH.Topic:
        async def read() -> object:
            name = chat_session()
            if not name:
                return None
            sess = SR.pick(await run_in_threadpool(live_and_sleeping), name)
            try:
                return await routes_chat.thread_doc(st, settings, sess.name if sess else name, sess, host, n=THREAD_N, rest=True)
            except Exception as e:      # noqa: BLE001 - no doc: the page reads the route, which says what is wrong
                log.warning("stream: could not read the thread: %s", type(e).__name__)
                return None
        # `later`: the seconds until a reply that waits for its hooks is drawn; nothing else says when they are over
        return LH.Topic(read, every=lambda d: max(d["later"], 0.5) if d and isinstance(d.get("later"), (int, float)) else 30.0,
                        # a compaction starts and ends with no line in the thread, and a sent message is stored before the transcript says anything of it
                        stamp=lambda: (MB.compact_stamp(settings), PS.stamp(state, chat_session())),
                        look=0.7, push=True, volatile=LH.VOLATILE | {"later", "offset"})

    # `every` is the period of the page's timer that the topic replaces, so the server reads no more often than one tab made it
    shared = {
        # the stamp shows a change of the files the list is made of within seconds; `every` covers what only tmux and /proc know, and
        # `gap` keeps a session writing turn after turn at the one read in 10 s the page's timer made
        "rows": LH.Topic(lambda: routes_reads.rows_doc(st, settings, live_and_sleeping), every=10.0, gap=10.0,
                         stamp=rows_stamp, push=True),
        "overview": LH.Topic(reads["overview"], every=10.0, gap=10.0, stamp=rows_stamp, push=True),
        **{name: card(name) for name in CARD_TOPICS},
        "gone": LH.Topic(gone_doc, every=SLOW_S, stamp=lambda: LH.file_stamp(notifier.path), owner=True, push=True),
        "chat": LH.Topic(chat_read, every=25.0, look=1.0, gap=1.0, push=True,
                         # the supersede log: a tap on one device turns the row to "Writing..." on the others
                         stamp=lambda: (PS.stamp(state, chat_session()), LH.dir_stamp(PM._dir(state)),
                                        LH.file_stamp(state / RN.LOG_NAME, state / CSUP.FILE))),
        "board": LH.Topic(board_doc, every=lambda d: 2.0 if d is not None and (d.get("refreshing") or d.get("pending")) else 60.0, push=True),
        "config": LH.Topic(config_doc, every=60.0, stamp=lambda: LH.file_stamp(config_path()), push=True),
        "push": LH.Topic(push_doc, every=60.0, stamp=lambda: LH.file_stamp(notifier.store.subs_path), owner=True),
    }

    def session_topic(name: str, s: S.Session) -> tuple[str, LH.Topic]:
        if name == "logincard":
            async def read() -> object:
                return await routes_logincard.card_doc(settings, s.name)
            return f"logincard:{s.session_id}", LH.Topic(read, every=lambda d: 3.0 if d and d.get("card") else 10.0, look=1.0,
                                                   stamp=lambda: LH.dir_stamp(state / "logincards"), push=True)
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)

        async def read_usage() -> object:
            return await run_in_threadpool(UC.card, path, time.time())
        return f"usagecard:{s.session_id}", LH.Topic(read_usage, every=10.0, look=1.0, push=True,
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
        if is_peer(request.scope):   # another machine's page: this session's question and nothing of the rest
            if pid is None:
                return _err(404, "no live session with that pid")
            watch = [t for t in watch if t == "dialog"]
        page = q.get("page", "")
        page = page if 0 < len(page) <= PAGE_ID_MAX and RENDER_HEADER not in request.headers else ""
        name = q.get("name", "")
        if not 0 < len(name) <= NAME_MAX:
            watch = [t for t in watch if t != "outbox"]
        lane = q.get("lane", "")
        if not LN.LANE_ID_RE.match(lane):
            watch = [t for t in watch if t != "lane"]
        of_chat = s0 is not None and bool(chat_session()) and SR.is_ref(s0, chat_session())   # this stream's open session is the chat session
        if not of_chat:
            watch = [t for t in watch if t != "thread"]

        def chat_away() -> bool:
            """The chat session lives in a VM: this stream brings nothing of this machine's own chat."""
            return not is_peer(request.scope) and PR.chat_home(state) is not None
        host = request.headers.get("host", "")
        render = RENDER_HEADER in request.headers
        zipped = q.get("z") == "1"

        def guards() -> tuple[bool, list[str]] | None:
            """(the owner's request, the watched topics it may hear now), None when it is signed in no more."""
            if is_peer(request.scope):   # the guard checked the key, the owner and the route
                return False, watch
            if not admitted(owners, request):
                return None
            owner = owners.is_owner(request)
            admin = any(t in ADMIN_TOPICS for t in watch) and owners.is_admin(request)
            return owner, [t for t in watch if (owner or t not in OWNER_TOPICS) and (admin or t not in ADMIN_TOPICS)
                           and (t not in CARD_SWITCH or card_on(CARD_SWITCH[t]))]

        async def gen():
            yield f"retry: {SSE_RETRY_MS}\n\n"
            allowed = await run_in_threadpool(guards)
            if allowed is None:
                return
            owner, topics = allowed
            away = await run_in_threadpool(chat_away)
            shell, styles = page_versions()
            # `carries`: the topics whose answer this stream brings this reader; the page reads nothing else's for them
            unsaid = {"push", "chat", "rows", "thread"} if away else {"push"}   # the page reads these itself
            carries = [] if render else [t for t in topics if t not in unsaid]
            yield sse("version", {"version": shell, "styles": styles, "carries": carries})
            feed = None
            if s0 is not None:
                feed = SessionFeed(st, settings, own_pane, s0, request)
                await feed.start()
            opened, seen_at = time.monotonic(), presence.now()
            hub_opened = hub.now()
            sent: dict[str, str] = {}         # topic -> the fingerprint of what this stream last said
            told: dict[str, float] = {}       # topic -> when it was last said to have changed (the open's own word apart)
            guard_at = opened
            heard_at = key_at = float("-inf")
            asked = 0
            ping_at = opened
            looks = 0
            box_key = name
            far: dict[str, tuple[float, list, dict]] = {}   # topic -> when other machines' rows were last taken, and they
            while not st.shutting_down.is_set() and not await request.is_disconnected():
                now = time.monotonic()
                if now - guard_at >= GUARD_S:
                    guard_at = now
                    allowed = await run_in_threadpool(guards)
                    if allowed is None:
                        return
                    owner, topics = allowed
                    away = await run_in_threadpool(chat_away)     # the setting can change under an open stream
                if owner and page:
                    if now - heard_at >= PRESENCE_S:
                        heard_at = now
                        if presence.listening(page, seen_at):
                            mark_viewed(settings)   # a hidden page holds no stream (live.js), so an open one stands for the page's own beats
                            if of_chat:
                                CA.mark_on_screen(settings.sala_state_dir)
                    ask = presence.asking()
                    if ask and ask != asked:
                        asked = ask
                        yield sse("changed", {"topic": "here"})
                if feed is not None:
                    async for event, data in feed.step(now):
                        if of_chat and event in ("append", "status", "outbox"):   # the thread and the strip say it: read them again
                            if "thread" in topics:
                                hub.poke(f"thread:{path_prefix()}:{host}")
                            if "chat" in topics:    # the strip's counts come from the transcript, which its stamp does not cover
                                hub.poke(f"chat:{path_prefix()}")
                        yield sse(event, data)
                    if feed.gone:
                        return
                for topic in topics:
                    gap, key, doc = 0.0, None, None
                    if topic == "dialog":
                        if feed.looks == looks:
                            continue
                        looks = feed.looks
                        card = T.card(feed.screen, is_peer(request.scope)) if feed.screen else None
                        fp = LH.fingerprint(card)
                        doc = None if feed.screen is None else {"card": card}     # no screen: the page's own read says why
                    elif topic == "outbox":
                        if now - key_at >= 10.0:
                            key_at = now
                            s = await session_named(name)
                            box_key = OB.key_of(s) if s else name
                        fp = str(st.outbox.version(box_key))
                    elif away and topic == "thread":
                        continue
                    # no doc and nothing here to watch: the page asks, and that is forwarded
                    elif away and topic == "chat":
                        fp = str(int(now // AWAY_CHAT_S))
                    else:
                        if topic == "thread":
                            key, t = f"thread:{path_prefix()}:{host}", thread_topic(host)     # the reply's link cards are read against the host
                        elif topic in SESSION_TOPICS:
                            key, t = session_topic(topic, feed.s)
                        elif topic == "lane":
                            key, t = f"lane:{path_prefix()}:{lane}", lane_topic(lane)
                        else:
                            key, t = f"{topic}:{path_prefix()}", shared[topic]   # an answer can hold the door's prefix
                        # an answer this stream carries for the first time is read after it opened: the page's own request may be newer than one held
                        fp, gap = hub.look(key, t, since=hub_opened if t.push and not render and topic not in sent else None), t.gap
                    rows, errors = [], {}
                    if topic in ("rows", "overview") and fp is not None:   # an admin's list holds other machines' rows
                        if now - far.get(topic, (float("-inf"), [], {}))[0] >= 5.0:
                            far[topic] = (now, *await remote_rows(request, topic))
                        _at, rows, errors = far[topic]
                        if rows or errors:
                            fp = f"{fp}:{LH.fingerprint([rows, errors])}"
                    if fp is None or sent.get(topic) == fp:
                        continue
                    if topic in sent and now - told.get(topic, float("-inf")) < gap:
                        continue
                    if key is not None:
                        doc = hub.doc(key)
                    elif topic == "outbox" and not render:
                        doc = await routes_outbox.list_doc(st, session_named, name)
                    if isinstance(doc, dict) and (rows or errors):
                        doc = (routes_reads.with_remote(doc, rows, errors) if topic == "rows"
                               else routes_reads.with_remote_overview(doc, rows, errors))
                    word = {"topic": topic}
                    # its chat row is read from the VM
                    if doc is not None and not render and not (away and topic == "rows"):
                        allowed = await run_in_threadpool(guards)     # asked again: nothing leaves a sign-in that has ended
                        if allowed is None:
                            return
                        if topic not in allowed[1]:
                            continue        # nothing was said, so nothing is recorded: it is said when the topic is allowed again
                        if topic == "config":      # one answer for every stream; what it says of linked terminals is not for all
                            doc = await run_in_threadpool(SL.for_reader, doc, owners, request)
                        word = _carried(topic, doc, zipped)
                    if topic in sent:
                        told[topic] = now
                    sent[topic] = fp
                    yield sse("changed", word)
                if now - ping_at >= PING_S:
                    ping_at = now
                    yield sse("ping", {})
                await asyncio.sleep(TICK)

        return StreamingResponse(gen(), media_type="text/event-stream", headers=SSE_HEADERS)

    return [Route("/api/stream", stream)]
