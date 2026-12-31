"""The outbox routes, moved out of app.py's create_app: the list of a session's held messages, a message from a page, and its cancel and edit
(GET and POST /api/outbox/{name}, POST /api/outbox/{name}/{mid}/cancel and .../edit), with the helpers only these handlers use (the dialog pass, the
upload and text check, the take-back and its watch, the too-late and busy answers).

`routes(st, settings, upload_path, session_named, message_view, enqueue, readiness, release, track, box_kept, box_emptied, own_pane,
answer_dialog, log_cleared, take_back_wait, take_back_line_wait, take_back_line_poll, line_patience)` takes the shared state as
`st`. The helpers of create_app that the sender (outbox_loop, `release`, `track`) and the stop and chat routes also use stay there and
are passed in: `session_named` (`_session_named`), `message_view` (`_view`), `enqueue` (`_enqueue`), `readiness`
(`_readiness`), `release` (`_release`), `track` (`_track`), `box_kept` (`_box_kept`), `box_emptied` (`_box_emptied`), `own_pane` (`_own_pane`),
`answer_dialog` (`_answer_dialog`), `log_cleared` (`_log_cleared`) and `upload_path`. The four take-back
and line-patience timings are getters that return app.py's TAKE_BACK_WAIT, TAKE_BACK_LINE_WAIT, TAKE_BACK_LINE_POLL and LINE_PATIENCE at each use, so a
test that sets them on `app` still takes effect. The handlers moved as they were, except for the names these arguments change; the route order in
create_app is unchanged (app.py splats this list where the Route lines were).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import chatstore as CST
from . import clientkind as CK
from . import movedaway as MA
from . import moving as MV
from . import outbox as OB
from . import sessionref as SR
from . import sessions as S
from . import slashesc
from . import tmuxio as T
from . import transcript as TR
from . import tz as TZ
from .appconst import TAKE_BACK_STILL_THERE, TAKE_BACK_STRAY, TAKE_BACK_UNCONFIRMED, TAKE_BACK_UNREAD, TEXT_MAX
from .peer_guard import attached_refused, commands_ok, is_peer, typed_refused
from .apphelpers import _cross_origin, _err, log, logged
from .config import chat_session


def _renamed(body: dict, asked: str, s: S.Session | None) -> dict:
    """An answer says the session's permanent `id` (when it has one: the page addresses it by that from then on). A request that named the
    session by an old name also says the current one (`renamedTo`), so the page follows it; one that named it by its id never does."""
    if s is not None:
        if s.agent_id:
            body["id"] = s.agent_id
        if s.name != asked and not SR.names_id(s.agent_id or "", asked):
            body["renamedTo"] = s.name
    return body


async def list_doc(st, session_named, asked: str) -> dict:
    """GET /api/outbox/{name}'s answer; the page's stream carries the same (routes_stream.py)."""
    s = await session_named(asked)
    name = OB.key_of(s) if s else asked     # the list is kept under the session's id (outbox.key_of)
    return _renamed({"ok": True, "messages": OB.public(st.outbox.entries(name)), "version": st.outbox.version(name)}, asked, s)


def routes(st, settings, upload_path, session_named, message_view, enqueue, readiness, release, track, box_kept, box_emptied, own_pane,
           answer_dialog, log_cleared, take_back_wait, take_back_line_wait, take_back_line_poll, line_patience) -> list[Route]:
    def _outbox_name(request: Request) -> str | None:
        name = request.path_params.get("name", "")
        return name if isinstance(name, str) and 0 < len(name) <= 200 else None

    def _text_and_uploads(body: object, peer: bool, commands: bool,
                          s: S.Session) -> tuple[str, list[str], list[Path]] | Response:
        if not isinstance(body, dict):
            return _err(400, "body must be a JSON object")
        text = str(body.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
        names = body.get("uploads") or []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return _err(400, "bad upload names")
        paths = [upload_path(n) for n in names]
        if any(p is None for p in paths):
            return _err(400, "bad upload names")
        if any(not p.is_file() for p in paths):
            return _err(400, "an uploaded file is missing", why="fileMissing")
        if not text.strip() and not paths:
            return _err(400, "nothing to send")
        chat = SR.may_be_chat(s, chat_session())
        words = typed_refused(text, TEXT_MAX, commands, chat) if peer and text.strip() else None
        if peer and (refused := attached_refused(names) or words):
            return _err(400, refused)
        if chat:
            # every line of it is words (sendcore.py marks them as they are typed). An asking machine may have marked
            # it (front.py): what is held, stored and shown is the text without the marks
            text = slashesc.unescape(text)
        elif text.lstrip().startswith(T.SHELL):
            return JSONResponse({"ok": False, "bang": True, "error": "a ! command is never held; it goes to the pane now or not at all (api/s/<pid>/send)"}, status_code=400)
        return text, names, paths

    async def _dialog_pass(s: S.Session, text: str, paths: list[Path]) -> Response | None:
        """A lone option number or esc, while the pane shows a dialog that has it (or esc, a window that it closes):
        one key, at once, whatever is held ahead of it."""
        answer = text.strip()
        if paths or not s.pid or not s.pane_id or not ((len(answer) == 1 and answer.isdigit()) or answer.lower() == "esc"):
            return None
        pane = s.pane_id
        async with st.send_locks.setdefault(pane, asyncio.Lock()):
            try:
                if await own_pane(s) != pane:
                    return None
                captured = await T.capture(settings, pane)
                options, _t = T.dialog(captured)
                closes = answer.lower() == "esc" and T.window_card(captured) is not None
                if not closes and (not options or not (answer in options or answer.lower() == "esc")):
                    return None
                resp, _ = await answer_dialog(pane, captured, text, paths, None)
                return resp
            except T.TmuxError:
                return None

    def _client(request: Request) -> dict:
        """Where the owner's request came from (clientkind.py): the User-Agent and the web build the page sends."""
        return CK.client_from_user_agent(request.headers.get("user-agent"), request.headers.get("x-sala-build"))

    async def outbox_get(request: Request) -> Response:
        name = _outbox_name(request)
        if not name:
            return _err(404, "no such session")
        return JSONResponse(await list_doc(st, session_named, name), headers={"Cache-Control": "no-store"})

    cid_turns: dict[tuple[str, str], list] = {}     # (session, cid) -> [lock, holders]: posts that carry one cid take turns, so the second finds the first one's entry

    @contextlib.asynccontextmanager
    async def _one_at_a_time(name: str, cid: str | None):
        """A page that posts twice at once with one cid (a retry racing its first try) is one message: the second waits for the first to be stored and held,
        then finds its entry (outbox.add) and skips the store. Lock order: this turn, then the store's file lock inside CST.write_input; outbox.add holds only
        its own short lock. A post without a cid takes no turn."""
        if not cid:
            yield
            return
        slot = cid_turns.setdefault((name, cid), [asyncio.Lock(), 0])
        slot[1] += 1
        try:
            async with slot[0]:
                yield
        finally:
            slot[1] -= 1
            if slot[1] == 0:
                cid_turns.pop((name, cid), None)

    async def outbox_post(request: Request) -> Response:
        """A message from a page. 200 {ok, message, messages}: `message.state` says where it is (held with its reason, queued, delivered or failed);
        a lone option number or esc that answers a dialog open now is pressed at once and not kept ({ok, dialogAnswer}); a `!` command (for the chat session it is words) is refused
        here (400, bang: true) and goes through api/s/<pid>/send, which holds nothing. A body with `reply` (the answer to a stored line of an
        older page) is refused: there are no stored lines to answer."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        name = _outbox_name(request)
        s = await session_named(name) if name else None
        if not s:
            return _err(404, "no session with that name", why="notLive")
        asked, name = name, OB.key_of(s)     # the list is kept under the session's id; the chat store (chatstore.py) still by the session's name
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        got = _text_and_uploads(body, is_peer(request.scope), commands_ok(request.scope, s), s)
        if isinstance(got, Response):
            return got
        text, names, paths = got
        client = _client(request)
        cid = body.get("cid") if isinstance(body.get("cid"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", body["cid"]) else None
        if body.get("reply") is not None:
            return _err(400, "a reply to a line is no longer taken: the panel keeps no lines to answer; reload the page")
        if why := MV.why(settings.sala_state_dir, s.name):
            return _err(409, why, why="moving")
        if vm := await run_in_threadpool(MA.runs_in, settings, s):
            return _err(409, MA.said(s, vm), why="movedAway", machine=vm)
        try:
            passed = None if is_peer(request.scope) else await _dialog_pass(s, text, paths)
            if passed is not None:
                return passed
            # the chat store (chatstore.py): what the owner typed is a line of that session's store, whichever session it is; a failure is a log line and nothing else.
            # It goes in BEFORE enqueue: the session's prompt hook may fire while enqueue types the text in, and it claims a web line it finds instead of storing a second one
            # A page that asks again with the same cid gets the entry it already has (outbox.add), so it is not stored a second time
            # st.outbox.posting: until the entry holds the line's id, the thread does not draw that line (outbox.not_read)
            async with _one_at_a_time(name, cid):
                with st.outbox.posting(name) as noted:
                    retry = bool(cid) and any(e.get("cid") == cid for e in st.outbox.entries(name))
                    stored = await run_in_threadpool(CST.safely, CST.write_input, settings.sala_state_dir, s.name, text, "web", TZ.zone(), None,
                                                                            [(str(p), p.parent == settings.uploads_dir) for p in paths], noted=noted) if CST.enabled() and not retry else None
                    try:
                        view = await enqueue(name, s, CK.stamp(text, client, int(stored.rsplit(":", 1)[1]) if stored else None), names, cid, stored,
                                             plain=is_peer(request.scope))
                    except Exception:
                        if stored:     # the message did not go in: its line is voided, so it reads as refused and never as a typed line
                            await _void_line(s.name, stored)
                        raise
        except T.TmuxError as e:
            return _err(502, f"tmux failed: {e}", why="tmux")
        return JSONResponse(_renamed({"ok": True, "message": view, "messages": OB.public(st.outbox.entries(name))}, asked, s), headers={"Cache-Control": "no-store"})

    async def _void_line(session: str, line: str) -> None:
        await run_in_threadpool(CST.safely, CST.append, settings.sala_state_dir, session, frm="user", to=session, kind="void", ref=line, src="web", zone=TZ.zone())

    def _forget_sent(pane: str | None, sig: tuple) -> None:
        """A message taken back may be sent again at once: the pane's double-submit window forgets it."""
        if pane and (prev := st.last_sent.get(pane)) and prev[0] == sig:
            del st.last_sent[pane]

    def _too_late(name: str, e: dict) -> Response:
        said = {OB.DELIVERED: "the session already has that message",
                OB.QUEUED: "the session has already taken that message from its queue"}.get(
                    e["state"], "that message is already in the session's input, and sala can not take it back from there")
        return JSONResponse({"ok": False, "tooLate": True, "state": e["state"], "error": f"too late: {said}; nothing was changed",
                             "message": message_view(name, e["id"])}, status_code=409)

    def _busy(name: str, mid: str, why: str, changed: bool = False) -> Response:
        """A queued message that can not be taken back now: 409 busy, with why. nothing was changed unless `changed` says the Up went in."""
        e = st.outbox.get(name, mid)
        tail = "the message is kept as failed; check the terminal" if changed else "nothing was changed"
        return JSONResponse({"ok": False, "busy": True, "state": e["state"] if e else None, "error": f"busy: {why}; {tail}",
                             "message": message_view(name, mid)}, status_code=409)

    def _pane_busy_why(reason: str) -> str:
        return {"dialog": "a dialog is open in the pane", "draft": "the pane's input line holds text",
                "pane": "the session's pane is not there", "tmux": "tmux could not read the pane"}.get(
                    reason, "the session is not ready to take a message back")

    async def _watch_take_back(path: Path, pane: str, mark: int, wanted: list[tuple[str, str]]) -> tuple:
        """After an Up: read the transcript lines written since `mark` until they speak of every message of `wanted` and, for one popped, the
        input box shows text, or TAKE_BACK_WAIT s have passed. (popped, taken, left, extra, the lines read, the pane as captured: ""
        when tmux could not). Nothing is typed."""
        end = time.monotonic() + take_back_wait()
        while True:
            await asyncio.sleep(T.SETTLE_S)
            ops = await run_in_threadpool(OB.read_ops, path, 0, OB.TAKE_BACK_MAX_BYTES, mark)
            popped, taken, left, extra = OB.settle_take_back(wanted, ops)
            try:
                captured = await T.capture(settings, pane)
                if not left and not popped and T.input_box(captured)[0] != "text":
                    await asyncio.sleep(T.SETTLE_S)    # all taken first: an old prompt the Up recalled may not be drawn yet
                    captured = await T.capture(settings, pane)
            except T.TmuxError:
                captured = ""
            if (not left and (T.input_box(captured)[0] == "text" or not popped)) or time.monotonic() >= end:
                return popped, taken, left, extra, ops, captured

    def _same_run(s: S.Session, e: dict) -> bool:
        return e.get("pid") in (None, s.pid) and e.get("sessionId") in ("", None, s.session_id)

    def _typed_lately(name: str, s: S.Session) -> list[dict]:
        """What sala typed into this session's pane in the last LINE_PATIENCE s: outbox messages (a delivered one too, so that its line
        is not taken for a later one with the same words) and what api/s/<pid>/send typed."""
        since = int(time.time() * 1000) - int(line_patience() * 1000)
        typed = [e for e in st.outbox.entries(name) if e["state"] in (OB.QUEUED, OB.DELIVERED) and _same_run(s, e)]
        typed += [{**d, "id": f"direct-{i}", "state": None} for i, d in enumerate(st.typed_direct.get(s.pane_id, []))
                  if d["sessionId"] == s.session_id]
        return [e for e in typed if (e.get("sentAt") or 0) > since]

    async def _unshown(path: Path, s: S.Session, typed: list[dict]) -> list[dict]:
        """Of `typed`, those not marked delivered that no transcript line shows: no enqueue line (OB.unaccounted), and no user line or
        command record that has them (a message typed at an idle pane is never queued)."""
        if not typed:
            return []
        ops = await run_in_threadpool(OB.read_ops, path, min(e["sentAt"] for e in typed) - OB.SLACK_MS, OB.TAKE_BACK_MAX_BYTES)
        left = [e for e in OB.unaccounted(typed, ops) if e["state"] != OB.DELIVERED]
        if not left:
            return []
        msgs = await run_in_threadpool(OB.read_messages_since, path, s.session_id, min(e["sentAt"] for e in left) - OB.SLACK_MS)
        shown = set(OB.delivered_ids(left, OB.rows_from_messages(msgs)))
        commands = [(OB.ts_ms(m.get("ts")) or 0, OB.norm_text(b.get("text")).lstrip("! "))
                    for m in msgs for b in m.get("blocks") or [] if b.get("kind") == "command"]
        return [e for e in left if e["id"] not in shown
                and not any(t >= e["sentAt"] - OB.SLACK_MS and c == OB.norm_text(e["text"]).lstrip("! ") for t, c in commands)]

    async def _not_in_queue(name: str, s: S.Session, pane: str, e: dict) -> Response | None:
        """A queued message that no transcript line ever showed, long after it was typed (the pane's queue does not hold it, and it was not
        read): the Enter did not submit it, so it is at most plain text in the input line, never something an Up could take back. Waiting
        for the CLI would wait forever, so the message is let go: marked withdrawn and None returned (an Edit types it again), after the
        text that is still in the input line, if it is this very message, is cleared and kept in the cleared-text log. A dialog, or a
        line the keys cannot clear, is busy with nothing withdrawn. Called with the pane's locks held; presses no Up."""
        captured = await T.capture(settings, pane)
        if T.overlay(captured):
            return _busy(name, e["id"], _pane_busy_why("dialog"))
        state, box = T.input_box(captured)
        if state == "text" and T.retry_matches(box, e["text"], *T.box_hidden(captured)):
            log_cleared(s, T.shown_text(box))
            ok, why = await T.clear_box(settings, pane)
            if not ok:
                return _busy(name, e["id"], f"the message is in the pane's input line and it could not be cleared ({why})")
        st.outbox.update(name, e["id"], state=OB.WITHDRAWN, reason=None, detail="")      # as a take-back leaves it: the caller's withdraw finds it done
        log.info("outbox: %s: a queued message no transcript line shows is let go (it is not in the pane's queue)", name)
        return None

    async def _take_back(name: str, s: S.Session, mid: str) -> Response | None:
        """Take a queued message back out of the pane's queue, so that its owner can cancel or edit it. The CLI can not drop one queued
        message: one Up pulls its whole queue into the input box. So, with the pane's locks held from the first look to the last resend (no
        other send of sala-web's can come between): every message sala typed lately must show in the transcript (the CLI may hold one whose
        line it has not written, which the Up would pull too: waited for TAKE_BACK_LINE_WAIT s), the transcript's queue must hold the
        message and nothing sala did not send, no queued message may have an upload, and no dialog may be open; text in the input line is
        cleared first (and kept, as before any outbox send). The messages about to be pulled are marked `typing` before the key (a server
        that stops now leaves them failed with their text, never sent twice). After the Up the transcript's own lines say which came back
        (popAll) and which the session took first, and the input box says what is in it: the message is withdrawn, the others that came
        back are cleared out of the box and typed again, in their order, and one the session took stays its own. Text in the box that is
        none of these is kept as a failed message and in the cleared-text log. A box with a folded paste, or with rows out of view
        above, is read only when it holds the messages the popAll lines name, in their order, up to its end (OB.box_matches), and with
        rows out of view only when no message typed lately is unaccounted for; what it showed is then logged before it is cleared. Any
        other box that can not be read whole is left as it is, the messages it may hold are failed with their text, and a failed entry
        says that the message taken back may be in it too.

        Returns None when the message is withdrawn (or was never typed). Otherwise the refusal: 409 tooLate for a message the session has
        taken; 409 busy with nothing changed; or, after an Up no line accounts for, 409 busy with the unaccounted messages failed, their text
        kept and never sent again by sala."""
        pane = s.pane_id
        if not pane or s.sleeping or not s.pid:
            return _busy(name, mid, _pane_busy_why("pane"))
        async with st.pump_locks.setdefault(name, asyncio.Lock()), st.send_locks.setdefault(pane, asyncio.Lock()):
            deadline = time.monotonic() + take_back_line_wait()
            while True:
                await track(name, s)    # a message the transcript already shows is the session's
                e = st.outbox.get(name, mid)
                if e is None:
                    return _err(404, "no such message")
                if e["state"] in (OB.HELD, OB.FAILED, OB.WITHDRAWN):
                    return None      # not in the pane (any more): the caller withdraws it
                if e["state"] != OB.QUEUED:
                    return _too_late(name, e)
                queued = sorted((x for x in st.outbox.entries(name) if x["state"] == OB.QUEUED and _same_run(s, x)), key=lambda x: x.get("sentAt") or 0)
                if mid not in {x["id"] for x in queued}:
                    return _busy(name, mid, "the message went to an earlier run of this session")
                path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
                if path is None:
                    return _busy(name, mid, "the session's transcript can not be read to find its queue")
                uploaded = "a queued message has an upload, which can not be taken back"    # its queue line holds a file path too
                if not await _unshown(path, s, _typed_lately(name, s)):
                    break
                if time.monotonic() >= deadline:      # an Up now could pull a message nothing here knows to be in the queue
                    return _busy(name, mid, "a message just typed into the pane is not in the transcript yet; try again in a few seconds")
                await asyncio.sleep(take_back_line_poll())
            # the queue this process holds: every line since it started (else since the oldest queued message), and where the file ends now
            since = (s.started_at or min(x.get("sentAt") or 0 for x in queued)) - OB.SLACK_MS
            mark, ops = await run_in_threadpool(OB.snapshot_ops, path, since, OB.TAKE_BACK_MAX_BYTES)
            wanted, foreign = OB.match_queue(OB.queue_items(ops), queued)
            if e["uploads"] and (mid in {i for i, _t in wanted} or OB.upload_in_queue(OB.queue_items(ops), e)):      # waiting in the CLI's queue: its file's path can not be put back, no Up is pressed
                return _busy(name, mid, "the message has an upload, which can not be pulled back out of the queue while Claude has not read it "
                             "(no key was pressed and nothing was sent again); wait until Claude has read it")
            if mid not in {i for i, _t in wanted}:
                seen = [o for o in ops if o["text"] == OB.norm_text(e["text"]) and o["ts"] >= (e.get("sentAt") or 0) - OB.SLACK_MS]
                if any(o["op"] == "enqueue" for o in seen):
                    return _too_late(name, e)
                after = (e.get("sentAt") or 0) - OB.SLACK_MS
                want = OB.norm_text(e["text"])
                joined = [o for o in ops if o["op"] == "enqueue" and o["text"] is not None and want in o["text"]
                          and o["ts"] >= after]      # queued together with another: its line holds this text
                # a line with no text may be this message's: a session not at rest may still hold it
                if joined or (s.raw_status != "idle" and OB.blank_queued(ops, after)):
                    return _busy(name, mid, "the pane's queue does not show the message")
                return await _not_in_queue(name, s, pane, e)
            if foreign:
                return _busy(name, mid, uploaded if any(x["uploads"] for x in queued)
                             else "the pane's queue holds something sala can not take back and send again")
            pulled = [i for i, _t in wanted]
            if any(x["uploads"] for x in queued if x["id"] in pulled):
                return _busy(name, mid, uploaded)
            reason, detail = await readiness(s, pane)
            if reason is None:
                box_emptied(name, pane)
            elif reason == "draft" and box_kept(name, pane):
                return _busy(name, mid, "the pane's input line holds text an earlier take-back left there; check the terminal")
            if reason == "draft":      # text in the input line is not the owner's: kept in the log and cleared, as before a send
                log_cleared(s, detail)
                try:
                    await T.clear_box(settings, pane)
                except T.TmuxError:
                    pass
                reason, detail = await readiness(s, pane)
            if reason is not None:
                return _busy(name, mid, _pane_busy_why(reason))

            def settle(ids, state: str, **fields) -> None:
                for i in ids:
                    st.outbox.update(name, i, state=state, **fields)

            unsent = {"reason": None, "detail": "", "pasted": False, "sentAt": None, "pid": None, "procStart": None}
            try:
                settle(pulled, OB.TYPING)
                try:
                    # the last look, with nothing between it and the key: an Up into a box with text would not bring the queue back whole
                    if T.input_box(await T.capture(settings, pane))[0] != "empty":
                        settle(pulled, OB.QUEUED)
                        return _busy(name, mid, "the pane's input line was not empty just before the take-back")
                    await T.send_take_back_key(settings, pane, "Up")
                except T.TmuxError as ex:
                    settle(pulled, OB.QUEUED)
                    return _busy(name, mid, f"the key could not be sent ({str(ex)[:120]})")
                popped, taken, left, extra, ops, captured = await _watch_take_back(path, pane, mark, wanted)
                state, box = T.input_box(captured)
                if not popped and not taken and not extra and state != "text":
                    settle(pulled, OB.QUEUED)
                    if state != "empty":      # a box that can not be seen may hold them: the sender does not clear what it finds there
                        st.outbox.update(name, mid, keptBox=pane)
                    return _busy(name, mid, "the Up took nothing back")
                settle(taken, OB.QUEUED)       # the session's now: the transcript check marks them delivered
                if mid in popped:
                    settle([mid], OB.WITHDRAWN, reason=None, detail="")
                extras: list[str] = []
                for text in extra:      # queued but not in the look's queue: it came back too, so it is typed again
                    known = next((x["id"] for x in st.outbox.entries(name) if x["state"] == OB.QUEUED and x["id"] not in pulled + extras
                                  and OB.norm_text(x["text"]) == OB.norm_text(text)), None)
                    # a listed message whose enqueue line was written late is held in its own place; another joins at the end, as it was typed
                    extras.append(known or st.outbox.add(name, text, [])[0]["id"])
                # sala's other messages that no line speaks of: the Up may have pulled them too
                others = [x for x in await _unshown(path, s, queued) if x["id"] not in pulled + extras
                          and st.outbox.get(name, x["id"])["state"] == OB.QUEUED]
                back = [i for i in popped if i != mid] + extras      # list order is the order they were typed
                shown = T.shown_text(box) if state == "text" else ""
                above, below = T.box_hidden(captured) if state == "text" else (False, False)
                seen_all = state == "text" and not above and not below
                folded = bool(OB.PASTE_CHIP_RE.search(shown))
                # a box with a fold, or with rows out of view above, is read when it holds the messages the popAll lines name, in their
                # order, up to its end (OB.box_matches, on each text as sala-web pasted it)
                matched = False
                if state == "text" and (folded or above) and not below:
                    named = dict(wanted)
                    order = OB.pop_order(ops, [(i, named[i]) for i in popped] + [(i, OB.norm_text(t)) for i, t in zip(extras, extra)])
                    matched = order is not None and OB.box_matches(shown, [st.outbox.get(name, i)["text"] for i in order], above)
                    if matched and above:      # rows out of view: only when no message typed lately may be among them unnamed
                        unshown = await _unshown(path, s, _typed_lately(name, s))
                        matched = not left and not others and not [x for x in unshown if x["id"] not in extras]
                whole = state == "empty" or matched or (seen_all and not folded)
                if not whole:
                    if shown:
                        log_cleared(s, shown, "leaving")
                    lost = back + left + [x["id"] for x in others]
                    if not lost and mid not in popped and shown:      # nothing of sala's to hang it on: what can be seen is kept
                        lost = [st.outbox.add(name, shown, [])[0]["id"]]
                    settle(lost, OB.FAILED, why="takeBackUnread", error=TAKE_BACK_UNREAD, keptBox=pane, **unsent)
                    st.outbox.update(name, mid, keptBox=pane)      # on disk, so that no sender clears this line, even after a restart
                    if mid in popped:      # the answer says withdrawn, and the message is in that line too: told on the page, with its text
                        x, _new = st.outbox.add(name, st.outbox.get(name, mid)["text"], [])
                        st.outbox.update(name, x["id"], state=OB.FAILED, why="takeBackStillThere",
                                         error=TAKE_BACK_STILL_THERE, keptBox=pane)
                    log.warning("outbox: %s: the input box could not be read whole after a take-back; left as it is, %d messages failed, text kept",
                                name, len(lost))
                else:
                    cands = ([st.outbox.get(name, i)["text"] for i in popped] + extra + [st.outbox.get(name, i)["text"] for i in left]
                             + [x["text"] for x in others])
                    # a box that matched leaves nothing over, and nothing else of sala's can be in it
                    found, rest = ([False] * len(cands), []) if matched else OB.box_parts(shown, cands)
                    back += [x["id"] for x, here in zip(others, found[len(cands) - len(others):]) if here]
                    settle(left, OB.FAILED, why="takeBackUnconfirmed", error=TAKE_BACK_UNCONFIRMED, **unsent)
                    settle(back, OB.HELD, error="", resent=True, **unsent)
                    keep = bool(left)      # whether the box's text goes into the cleared-text log before it is cleared
                    # nothing was queued any more: the Up recalls an old prompt, which is no lost text when the session has it
                    if rest and not (popped or extra or left or any(found)):
                        had = {OB.norm_text(st.outbox.get(name, i)["text"]) for i in taken}
                        rest = [x for x in rest if OB.norm_text(x) not in had]
                        if rest:
                            keep = True
                            msgs, _cur, _end = await run_in_threadpool(TR.read_tail_page, path, s.session_id, 120)
                            had = {r[1] for r in OB.rows_from_messages(msgs)}
                            rest = [x for x in rest if OB.norm_text(x) not in had]
                    if shown and (keep or rest or above):      # rows out of view were never read: what could be seen is logged
                        log_cleared(s, shown)
                    for text in rest:
                        x, _new = st.outbox.add(name, text, [])
                        st.outbox.update(name, x["id"], state=OB.FAILED, why="takeBackStray", error=TAKE_BACK_STRAY)
                    if rest:
                        log.warning("outbox: %s: %d pieces of text in the input box after a take-back are no message taken back; kept as failed",
                                    name, len(rest))
                    # all the box holds is accounted for: typed again below, kept as failed, or the session's already
                    if state == "text":
                        try:
                            ok, why = await T.clear_box(settings, pane)
                        except T.TmuxError as ex:
                            ok, why = False, type(ex).__name__
                        if not ok:
                            log.warning("outbox: %s: the input box was not cleared after a take-back (%s); the sender clears it before it sends", name, why)
                if left:
                    log.warning("outbox: %s: a take-back could not be confirmed for %d messages; failed, text kept", name, len(left))
                await release(name, s, locked=True)
            finally:
                for i in pulled:      # nothing stays `typing`: that would stop the session's sender
                    x = st.outbox.get(name, i)
                    if x is not None and x["state"] == OB.TYPING:
                        st.outbox.update(name, i, state=OB.FAILED, why="unsure", **unsent,
                                         error="the take-back stopped half way; the message may or may not have been sent")
                st.outbox_kick.set()
            if mid in popped:
                return None
            if mid in taken:
                return _too_late(name, st.outbox.get(name, mid))
            return _busy(name, mid, "the result could not be confirmed", changed=True)

    async def outbox_cancel(request: Request) -> Response:
        """Cancel a held, failed or queued message: it is withdrawn and will not be sent. 200 {ok, message, messages} with the text and uploads,
        which is what an Edit puts back in the composer. A queued one is first taken back out of the pane's queue (_take_back: the other queued
        messages go back to the held list, in order); 409 busy when the pane can not take it back now, 409 tooLate for a message the session has
        already taken or is typing; 404 for an id the list does not hold."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        name = _outbox_name(request)
        if not name:
            return _err(404, "no such message")
        asked, named = name, await session_named(name)
        name = OB.key_of(named) if named else name
        mid = request.path_params["mid"]
        e = st.outbox.get(name, mid)
        if e is None:
            return _err(404, "no such message")
        pane = None
        sig = (e["text"].strip(), tuple(e["uploads"]))
        if e["state"] in (OB.QUEUED, OB.TYPING):
            s = await session_named(name)
            if s is None:
                return _busy(name, mid, "the session is not running")
            pane = s.pane_id
            try:
                refusal = await _take_back(name, s, mid)
            except T.TmuxError as ex:
                return _err(502, f"tmux failed: {ex}")
            if refusal is not None:
                return refusal
        try:
            e = st.outbox.withdraw(name, mid)
        except OB.NotFound:
            return _err(404, "no such message")
        except OB.TooLate as late:
            return _too_late(name, late.entry)
        if e.get("line"):     # Claude never read it: its chat-store line is voided, so the thread does not draw it as sent
            await _void_line(named.name if named else e["line"][len("r:"):].rsplit(":", 1)[0], e["line"])
        _forget_sent(pane, sig)
        return JSONResponse(_renamed({"ok": True, "message": message_view(name, e["id"]), "messages": OB.public(st.outbox.entries(name))}, asked, named),
                            headers={"Cache-Control": "no-store"})

    async def outbox_edit(request: Request) -> Response:
        """Edit a held, failed or queued message: the old one is withdrawn first (a queued one is taken back out of the pane's queue, _take_back),
        then the new text joins at the end of the list (a message that was ahead of others does not keep its place). 200 {ok, message (the new
        one), withdrawn (the old id)}; 409 busy or tooLate, nothing changed, when the old one can not be taken back now."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        name = _outbox_name(request)
        s = await session_named(name) if name else None
        if not s:
            return _err(404, "no session with that name", why="notLive")
        asked, name = name, OB.key_of(s)     # the list is kept under the session's id; the chat store (chatstore.py) still by the session's name
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        got = _text_and_uploads(body, is_peer(request.scope), commands_ok(request.scope, s), s)
        if isinstance(got, Response):
            return got
        text, names, _paths = got
        if why := MV.why(settings.sala_state_dir, s.name):     # before the old one is withdrawn
            return _err(409, why, why="moving")
        if vm := await run_in_threadpool(MA.runs_in, settings, s):
            return _err(409, MA.said(s, vm), why="movedAway", machine=vm)
        old = st.outbox.get(name, request.path_params["mid"])
        if old is None:
            return _err(404, "no such message")
        if old["state"] in (OB.QUEUED, OB.TYPING):
            try:
                refusal = await _take_back(name, s, old["id"])
            except T.TmuxError as ex:
                return _err(502, f"tmux failed: {ex}")
            if refusal is not None:
                return refusal
        try:
            st.outbox.withdraw(name, old["id"])
        except OB.TooLate as late:
            return _too_late(name, late.entry)
        if old.get("line"):     # as a cancel: the old words were never read, so their line is voided
            await _void_line(s.name, old["line"])
        try:
            view = await enqueue(name, s, CK.stamp(text, _client(request)), names, None,
                                 plain=is_peer(request.scope))
        except T.TmuxError as e:
            return _err(502, f"tmux failed: {e}", why="tmux")
        return JSONResponse(_renamed({"ok": True, "message": view, "withdrawn": old["id"], "messages": OB.public(st.outbox.entries(name))}, asked, s),
                            headers={"Cache-Control": "no-store"})

    return [
        Route("/api/outbox/{name}", outbox_get),
        Route("/api/outbox/{name}", logged("outbox", outbox_post), methods=["POST"]),
        Route("/api/outbox/{name}/{mid}/cancel", logged("outbox", outbox_cancel), methods=["POST"]),
        Route("/api/outbox/{name}/{mid}/edit", logged("outbox", outbox_edit), methods=["POST"]),
    ]
