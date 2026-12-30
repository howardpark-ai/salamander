"""The chat routes, moved out of app.py's create_app: GET /api/chat, GET /api/chat/session, GET /api/chat/thread, POST /api/chat/rendered, POST /api/chat/open and GET /api/chat/ready.

`routes(st, settings, live_and_sleeping, chat_doc, enqueue)` takes the shared state as `st`. `live_and_sleeping`, `chat_doc` and `enqueue` (the outbox helper the typed
prompt route uses) are helpers of create_app that stay there. The handlers moved word for word; the route order in create_app is unchanged (app.py splats this list where the three Route lines were).
"""

from __future__ import annotations

import json
import re
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import chatcausal as CC
from . import chatopen as CO
from . import chatrecord as CREC
from . import chatsuperseded as CS
from . import deliveryqueue as DQ
from . import chatrendered as RN
from . import chatstore
from . import chatthread as CTH
from . import chatview as CV
from . import itemref as IR
from . import modbox as MB
from . import moving as MV
from . import outbox as OB
from . import promises as PM
from . import promisewatch as PWA
from . import sessions as S
from . import spawn as SP
from . import stripsource as SS
from . import transcript as TR
from . import tmuxio as T
from . import tz as TZ
from .appconst import TAIL_N
from .apphelpers import _cross_origin, _err
from .apphelpers import log
from .config import chat_session, owner_name
from . import sessionref as SR


REPLY_IDS_MAX = 60
_MESSAGE_ID = re.compile(r"m-[0-9a-f]{8}")
ALSO_MAX = 20   # the sessions /api/chat/session answers besides the chat's own, at most


def _drop_not_read(doc: dict, ids: set[str]) -> None:
    """Take out of the thread `doc` the owner's messages it built from the chat store's lines `ids`. A message drawn from the transcript has the transcript's
    uuid and stays: Claude has read it."""
    doc["messages"] = [m for m in doc.get("messages", []) if not (m.get("role") == "user" and m.get("uuid") in ids)]


async def thread_doc(st, settings, name: str, sess, host: str, *, n: int = TAIL_N, before=None, around=None, after=None, rest: bool = False) -> dict:
    """GET /api/chat/thread's answer for the chat session `name` (`sess`: its row, or None); the page's stream carries the same (routes_stream.py).
    TR.BadCursor for a cursor that is none."""
    if around is not None or CV.from_transcript():   # the old path (chatthread.py): SALA_CHAT_FROM=transcript, and `around`, whose cursor is a transcript position
        doc = await run_in_threadpool(lambda: CTH.answer(
            name=name, sess=sess, projects_dir=settings.projects_dir, owner=owner_name(), n=n, before=before, around=around, after=after,
            host=host, cache=st.thread_cache, rest=rest, state_dir=settings.sala_state_dir))
    else:      # the store's lines, and the transcript's mid-turn lines (chatview.py)
        webs = {k: b.web for k, b in IR.other_boards().items() if b.web}
        if settings.home_board and settings.stackshot_web:
            webs.setdefault(settings.home_board, settings.stackshot_web)
        doc = await run_in_threadpool(lambda: CV.answer(
            name=name, sess=sess, projects_dir=settings.projects_dir, owner=owner_name(), n=n, before=before, after=after,
            host=host, cache=st.thread_cache, rest=rest, state_dir=settings.sala_state_dir, webs=webs))
    # the newest page names the session's model, so the page draws its model line together with the thread
    if sess is not None and before is around is after is None:
        path = TR.transcript_path(settings.projects_dir, sess.cwd, sess.session_id)
        got = await run_in_threadpool(st.models.get, path) if path is not None else {}
        if "model" in got:
            doc["model"] = {"model": got["model"], "effort": got.get("effort", "")}
    if before is around is after is None and await run_in_threadpool(MB.compacting, settings, sess):
        doc["compacting"] = True      # the page's working mark says so (chatlayer.js)
    # after the store's lines were read: a message Claude has not read is its waiting bubble alone (outbox.not_read)
    _drop_not_read(doc, st.outbox.not_read(OB.key_of(sess) if sess else name))
    return doc


def routes(st, settings, live_and_sleeping, chat_doc, enqueue, remote_rows) -> list[Route]:
    async def api_chat(request: Request) -> Response:
        # what the chat session's entry and strip show, in one answer (chatpage.assemble): read-only. The session is the one SALA_CHAT_SESSION names, found by name
        # among the live and sleeping sessions; the strip's list is stackshot's whole Your move read (yourmove.py, cached, read in the background), else the shared board cache's feed (the same read as /api/board/items), never a second round
        name = chat_session()
        if not name:
            return JSONResponse({"configured": False}, headers={"Cache-Control": "no-store"})
        return JSONResponse(await chat_doc(name), headers={"Cache-Control": "no-store"})

    async def api_chat_session(request: Request) -> Response:
        # the rows the chat view reads, so it asks for no session list: the chat session's, and those `also` names (the sessions a message held by the page waits
        # for), each as GET /api/sessions gives a row, its unread count included
        refs = request.query_params.getlist("also")[:ALSO_MAX]
        rows = await run_in_threadpool(live_and_sleeping)
        name = chat_session()
        chat = SR.pick(rows, name) if name else None
        picked = [chat, *(SR.pick(rows, ref) for ref in refs)]
        wanted = [s for s in rows if any(s is p for p in picked)]
        side = await run_in_threadpool(S.side_records, settings.sala_state_dir / "side")
        ended = await run_in_threadpool(SP.ops_ended, settings.sala_state_dir)   # the role and project lists as the list route reads them
        roles = await st.roles.listed(ended)
        registry = await run_in_threadpool(S.load_registry_rows, settings.sala_state_dir / "sessions.json")
        S.keep_board_pair(wanted, roles, registry)
        scopes = S.group_sessions(wanted, roles, side, await st.pages.listed_types(ended))
        await run_in_threadpool(st.read_state.annotate, scopes)
        # a VM's row too, asked by the bare name the page holds: its own, or the one it had here before it moved
        far, _ = await remote_rows(request) if refs else ([], {})
        there = [r for r in far if SR.name_in(r["name"], refs) or set(r.get("movedFrom") or ()) & set(refs)]
        here = [r for sc in scopes for g in sc["groups"] for r in g["sessions"]]
        return JSONResponse({"sessions": here + there}, headers={"Cache-Control": "no-store"})

    async def api_chat_rendered(request: Request) -> Response:
        # the page's report of messages it put on a visible screen (chatrendered.py): same guards as the other POSTs (the origin check, JSON), then the
        # sign-in in front of every route. The session is the configured one, never named by the body.
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "chat/rendered takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > RN.MAX_BODY:
                return _err(413, "body too large")
        try:
            items = RN.parse(json.loads(raw))
        except (ValueError, TypeError, RecursionError):   # not JSON, or nested past what the parser takes (a body of a few thousand "[" fits in the cap)
            return _err(400, "body must be JSON")
        if isinstance(items, str):
            return _err(413 if items.startswith("at most") else 400, items)
        name = chat_session()
        if not name:
            return _err(404, "no chat session is set")
        if not st.rendered_rate.take():
            return _err(429, "too many reports; try again in a minute")
        try:
            n = await run_in_threadpool(lambda: RN.record(settings.sala_state_dir, name, items, TZ.zone()))
        except OSError:
            return _err(500, "the log could not be written")
        drawn = [i["id"] for i in items if i["kind"] == "assistant"]
        if drawn:
            try:     # a reply drawn in the chat closes the promise record its `kept` mark names (promisewatch.py; its tick reads the log again, so a miss here is closed later)
                await run_in_threadpool(lambda: PWA.chat_reconcile(st, settings, live_and_sleeping, int(time.time() * 1000)))
            except Exception as ex:      # noqa: BLE001
                log.warning("promise: close failed: %s", type(ex).__name__)
        return JSONResponse({"ok": True, "written": n})

    peer_cache: dict = {}      # the strip's read of the open route's own (stripsource.held): a tap is rare, so a cold read of it is no cost to the polls

    async def api_chat_open(request: Request) -> Response:
        # a click on a "Reply ready" row (chatopen.py): the chat session is asked to write the answer fresh. With a live
        # session one prompt is typed through the outbox (the typed-prompt route's helper). A held send or peer reply is
        # a stored draft: the prompt carries it, and it is superseded only when the fresh message is stored
        # (chatstore.write_send). Any other held reply is written from the chat record and superseded at the tap (the
        # cid is fixed: one turn for one reply). With a sleeping, dead or missing session nothing is sent or superseded
        # and the answer is the ready route's body, for the page to draw. Same guards as the report.
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "chat/open takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return _err(400, "body must be JSON")
        uuid = body.get("uuid") if isinstance(body, dict) else None
        if not isinstance(uuid, str) or not RN.ID_RE.fullmatch(uuid):
            return _err(400, "uuid is the id of the held reply")
        name = chat_session()
        if not name:
            return _err(404, "no chat session is set")
        if not st.open_rate.take():
            return _err(429, "too many opens; try again in a minute")
        rows = await run_in_threadpool(live_and_sleeping)
        sess = SR.pick(rows, chat_session())
        live = sess is not None and not sess.sleeping and bool(sess.pid)      # a sleeping session counts as none: the outbox would hold the prompt "asleep" for hours
        path = TR.transcript_path(settings.projects_dir, sess.cwd, sess.session_id) if sess is not None else None
        owner = owner_name()
        state_dir = settings.sala_state_dir

        def check() -> tuple[int, dict] | dict:
            if uuid in CS.uuids(state_dir) or uuid in CS.released(state_dir):
                return 200, {"ok": True, "again": True, "opened": uuid}      # opened already: no new turn
            if sess is not None:      # a held reply of a turn another session started (the chat's hold, chatview.holds): the tap releases it, and the chat draws it
                held = SS.held(sess, settings.projects_dir, state_dir, time.time(), peer_cache, CC._FACTS, CC._LOCK, owner)
                got = PWA.draft_ids(state_dir, name, held, uuid)
                # a stored draft: the session writes it afresh, and the draft itself is never drawn
                if got is not None:
                    drafts, ids = got
                    if not live:      # nobody to write it: nothing is sent, and the row stays
                        return 200, {"uuid": uuid, "items": [], "no_addresses": True, "session": False, "draft": True}
                    now = time.time()
                    if drafts[-1] in chatstore.writing(state_dir, name, path, now):
                        return 200, {"ok": True, "again": True, "opened": uuid}
                    lines = [d for d in chatstore.lines(state_dir, name) if d.get("id") in drafts]
                    kept = {k for d in lines for k in (d["id"], *(d.get("kept") or []))}
                    promises = [(r["id"], (r.get("asked") or {}).get("title") or r.get("text") or "")
                                for _, r in PM.open_of(state_dir, name) if r["id"] in kept]
                    # the cid: one turn for two presses at once, a new one for a retry
                    taps = sum(1 for t in CS.taps(state_dir) if drafts[-1] in t[1])
                    text = CO.build_drafts(uuid, lines, promises, int(now * 1000), TZ.zone())
                    return {"cid": f"open-{uuid}-{taps}", "text": text, "drafts": drafts, "ids": ids, "at": now}
            first = frozenset()
            if sess is not None:      # a session that is not listed at all has no transcript to read the queue from: the original is still given back
                queue = CC.held(path, owner, state_dir)
                first = DQ.head(queue)
                if not any(uuid in g for g in queue):
                    return 404, {"ok": False, "error": "that reply is not held (it was drawn, or it never was)"}
                if uuid not in first:
                    return 409, {"ok": False, "error": "an older reply is held first", "oldest": sorted(first)[0]}
            items = CREC.ready_items(state_dir, uuid, int(time.time() * 1000), zone=TZ.zone())
            if items is None:
                return 404, {"ok": False, "error": "no such reply"}
            if not live or not items:      # no live session, or nothing the reply answered: the original is given back, nothing is sent and nothing superseded
                return 200, {"uuid": uuid, "items": items, "no_addresses": not items, "session": live}
            return {"first": sorted(first), "items": items}

        try:
            got = await run_in_threadpool(check)
        except OSError:
            return _err(500, "the chat record could not be read")
        if isinstance(got, tuple):
            return JSONResponse(got[1], status_code=got[0], headers={"Cache-Control": "no-store"})
        if why := MV.why(state_dir, sess.name if sess is not None else name):
            return _err(409, why)
        try:
            text = got.get("text") or CO.build(uuid, got["items"], int(time.time() * 1000), TZ.zone())
            cid = got.get("cid") or "open-" + uuid
            view = await enqueue(sess.name if sess is not None else name, sess, text, [], cid)
        except T.TmuxError as e:
            return _err(502, f"tmux failed: {e}")
        try:
            await run_in_threadpool(lambda: CS.add_tap(state_dir, got["drafts"], got["ids"], CO.tag(uuid), now=got["at"]) if "drafts" in got
                                    else CS.add(state_dir, got["first"]))
        except OSError:
            return _err(500, "the click could not be written")
        message = {"state": view.get("state"), "id": view.get("id")} if isinstance(view, dict) else None
        return JSONResponse({"ok": True, "again": False, "opened": uuid, "message": message}, headers={"Cache-Control": "no-store"})

    async def api_chat_ready(request: Request) -> Response:
        # what a "Reply ready" row's reply answered, read from the chat record (chatrecord.ready_items): read-only, nothing is sent and nothing is written. The
        # record's text is returned as data (the page sets it as text). The session is the configured one; `session` says whether it exists now (a sleeping or
        # dead one counts, as in the open route).
        uuid = request.query_params.get("uuid")
        if not isinstance(uuid, str) or not RN.ID_RE.fullmatch(uuid):
            return _err(400, "uuid is the id of the reply")
        name = chat_session()
        if not name:
            return _err(404, "no chat session is set")

        def work() -> "dict | None":
            items = CREC.ready_items(settings.sala_state_dir, uuid, int(time.time() * 1000), zone=TZ.zone())
            return None if items is None else {"uuid": uuid, "items": items, "no_addresses": not items}

        doc = await run_in_threadpool(work)
        if doc is None:
            return _err(404, "no such reply")
        rows = await run_in_threadpool(live_and_sleeping)
        doc["session"] = any(SR.is_ref(x, chat_session()) for x in rows)
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def api_chat_thread(request: Request) -> Response:
        # the chat session's own thread (chatview.py; chatthread.py behind SALA_CHAT_FROM=transcript): read-only. The session is the one SALA_CHAT_SESSION names and no other (nothing of the request names a
        # session), found as GET /api/chat finds it, among the live and sleeping ones; with none set, that route's empty answer
        name = chat_session()
        if not name:
            return JSONResponse({"configured": False}, headers={"Cache-Control": "no-store"})
        try:
            n = max(1, min(int(request.query_params.get("n", TAIL_N)), 2000))
        except ValueError:
            return _err(400, "n is not an integer")
        before, around, after, entry = (request.query_params.get(k) for k in ("before", "around", "after", "entry"))
        if sum(x is not None for x in (before, around, after, entry)) > 1:
            return _err(400, "give one of before, around, after and entry")
        rest = request.query_params.get("replies") == "1"   # the images, questions, API errors and interrupts of the replies too
        host = request.headers.get("host", "")   # a link to a mockup page "on this site" is read against it (the reply's cards)
        rows = await run_in_threadpool(live_and_sleeping)
        sess = SR.pick(rows, name)
        name = sess.name if sess else name      # the setting holds the session's name or its id; the thread is read under its name
        if entry is not None:   # one message a Search result names, kept back or not (chatthread.entry_answer)
            try:
                doc = await run_in_threadpool(lambda: CTH.entry_answer(
                    name=name, sess=sess, projects_dir=settings.projects_dir, at=entry, session=request.query_params.get("session"), host=host,
                    state_dir=settings.sala_state_dir))
            except TR.BadCursor as e:
                return _err(400, str(e))
            return JSONResponse(doc, headers={"Cache-Control": "no-store"})
        try:
            doc = await thread_doc(st, settings, name, sess, host, n=n, before=before, around=around, after=after, rest=rest)
        except TR.BadCursor as e:
            return _err(400, str(e))
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def api_chat_replies(request: Request) -> Response:
        # read-only: per hand-off message id, whether the reply to it was written and whether the chat drew it, and when (stripproject.reply_status)
        name = chat_session()
        if not name:
            return JSONResponse({"configured": False}, headers={"Cache-Control": "no-store"})
        raw = request.query_params.get("ids", "")
        ids = list(dict.fromkeys(x for x in raw.split(",") if x))
        if not ids or len(ids) > REPLY_IDS_MAX or not all(_MESSAGE_ID.fullmatch(x) for x in ids):
            return _err(400, f"ids is a list of 1 to {REPLY_IDS_MAX} message ids (m-, then 8 hex digits), comma-separated")
        rows = await run_in_threadpool(live_and_sleeping)
        sess = SR.pick(rows, name)
        got = await run_in_threadpool(lambda: SS.replies(
            sess, settings.projects_dir, settings.sala_state_dir, time.time(), st.chat_cache.setdefault("strip", {}), CC._FACTS, CC._LOCK))
        known = got or {}
        out = {}
        for i in ids:
            s = known.get(i)
            out[i] = ({"replied": True, **s} if s else {"replied": False, "replied_at": None, "drawn": False, "drawn_at": None})
        return JSONResponse({"replies": out}, headers={"Cache-Control": "no-store"})

    return [
        Route("/api/chat/replies", api_chat_replies),
        Route("/api/chat", api_chat),
        Route("/api/chat/session", api_chat_session),
        Route("/api/chat/thread", api_chat_thread),
        Route("/api/chat/rendered", api_chat_rendered, methods=["POST"]),
        Route("/api/chat/open", api_chat_open, methods=["POST"]),
        Route("/api/chat/ready", api_chat_ready, methods=["GET"]),
    ]
