"""The send route, moved out of app.py's create_app: POST /api/s/{pid:int}/send, the chat message a page sends to a session (the pane's input box).

`routes(st, session, upload_path, duplicate, send_locked, line_patience)` takes the shared state as `st`. `session` (`_session`), `upload_path`,
`duplicate` (`_duplicate`) and `send_locked` (`_send_locked`) are helpers of create_app that stay there, because the outbox group (still in app.py, its own
stage) uses them too, `_send_locked` with the helpers under it. `line_patience` is a getter that returns app.py's LINE_PATIENCE at each request, so a test
that sets `app.LINE_PATIENCE` still takes effect. The handler moved as it was, except for the names these arguments change; the route order in create_app
is unchanged (app.py splats this list where the Route line was).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from . import chatstore as CS
from . import tmuxio as T
from . import tz as TZ
from .appconst import BOX_MAX, DUP_WINDOW
from .apphelpers import _cross_origin, _err, logged
from .peer_guard import attached_refused, chat_on, is_peer, typed_refused

log = logging.getLogger("sala_web.routes_send")

PEER_SENDS = "peer-sends.json"      # another machine's send ids: "typing" (it may be in the pane) or "sent"
PEER_SENDS_MAX = 1000
_SEND_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_PEER_KEYS = {"text", "sessionId", "uploads", "retry", "replace", "sendId", "test"}


def _peer_again_refused(body: dict) -> str | None:
    """Why the fields of a second try are not right, or None: Retry and Replace only with the send's id."""
    if "sendId" in body and not (isinstance(body["sendId"], str) and _SEND_ID.fullmatch(body["sendId"])):
        return "bad send id"
    if body.get("retry", True) is not True:
        return "retry is true or absent"
    if "replace" in body and not (isinstance(body["replace"], str) and len(body["replace"]) <= BOX_MAX):
        return "replace must be the text the page saw in the input box"
    if ("retry" in body or "replace" in body) and "sendId" not in body:
        return "retry and replace take the send's id"
    return None


def _mark_send(path: Path, send_id: str, state: str | None) -> None:
    """Write what became of `send_id` (None: nothing typed, forget it). On disk: a restart does not type it again."""
    sent = _sends(path)
    sent.pop(send_id, None)
    if state:
        sent[send_id] = state
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(list(sent.items())[-PEER_SENDS_MAX:])))
    os.replace(tmp, path)


def _sends(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def _peer_stopped(s, session_id: str) -> Response | None:
    """Why a peer's words may not go to what now runs at that pid, or None."""
    if not s or s.session_id != session_id:
        return _err(409, "that process is another session now; nothing sent", why="notLive")
    if s.status == "waiting":
        return _err(409, "the session is waiting on an answer; nothing typed", why="dialog")
    return None


def routes(st, state_dir, chat_root, uploads_dir, session, upload_path, duplicate, send_locked,
           line_patience) -> list[Route]:
    sends = state_dir / PEER_SENDS

    def void(name: str, line: str) -> None:
        CS.safely(CS.append, chat_root, name, frm="user", to=name, kind="void", ref=line, src="web", zone=TZ.zone())

    async def send(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "send takes application/json")
        s = session(request)
        if not s:
            return _err(404, "no live session with that pid", why="notLive")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        # another machine's typing (peer_guard.SEND): words to this very session, at its empty prompt, and no more
        peer = is_peer(request.scope)
        if peer and not chat_on():
            if not (isinstance(body, dict) and set(body) == {"text", "sessionId"} and isinstance(body["text"], str)):
                return _err(400, "send takes text and sessionId")
        if peer:
            if not (isinstance(body, dict) and {"text", "sessionId"} <= set(body) <= _PEER_KEYS
                    and isinstance(body["text"], str)):
                return _err(400, "send takes text, sessionId and uploads")
            if refused := _peer_again_refused(body):
                return _err(400, refused)
            attached = body.get("uploads", [])
            if refused := attached_refused(attached):
                return _err(400, refused)
            if attached and not body["text"].strip():
                body["text"] = ""      # attachments alone: nothing else is typed
            elif refused := typed_refused(body["text"]):
                return _err(400, refused)
            # a send id already seen is answered from its record below, whatever the session does now: the first try's
            # own words may be what opened the dialog, and "nothing typed" would be false
            seen = "sendId" in body and body["sendId"] in _sends(sends)
            if not seen and (stopped := _peer_stopped(s, body["sessionId"])):
                return stopped
        text = str(body.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
        names = body.get("uploads") or []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return _err(400, "bad upload names")
        test = body.get("test", False)      # a test's line: stored marked before it is typed (chatstore.py)
        if not isinstance(test, bool):
            return _err(400, "test is true, false or absent")
        replace = body.get("replace")
        if replace is not None and not isinstance(replace, str):
            return _err(400, "replace must be the text the page saw in the input box")
        paths = [upload_path(n) for n in names]
        if any(p is None for p in paths):
            return _err(400, "bad upload names")
        if any(not p.is_file() for p in paths):
            return _err(400, "an uploaded file is missing", why="fileMissing")
        if not text.strip() and not paths:
            return _err(400, "nothing to send")
        pane = s.pane_id
        if not pane:
            return _err(409, "session has no tmux pane on record", why="noPane")
        lock = st.send_locks.setdefault(pane, asyncio.Lock())
        async with lock:
            send_id = body.get("sendId") if peer else None
            if send_id and (known := _sends(sends).get(send_id)):
                if known == "sent":
                    return duplicate()
                return _err(409, "it may already have been typed there; look before sending it again", why="unknown")
            if peer:      # read again: a send queued here may have waited through a /clear or a new dialog
                s = session(request)
                if stopped := _peer_stopped(s, body["sessionId"]):
                    return stopped
            # the same message to the same pane within DUP_WINDOW seconds is a double submit: refuse the copy. A
            # dialog answer is a copy only while the same dialog is still open or the input box is back ("1" twice
            # to two dialogs in a row is two answers), so that check waits for the capture in _send_locked.
            sig = (text.strip(), tuple(names))
            prev = st.last_sent.get(pane)
            repeat = bool(prev and prev[0] == sig and time.monotonic() - prev[1] < DUP_WINDOW and not body.get("force"))
            if repeat and prev[2] is None:
                return duplicate()
            marked = None
            if test:
                files = [(str(p), p.parent == uploads_dir) for p in paths]
                marked = CS.enabled() and CS.safely(CS.write_input, chat_root, s.name, text, "web", TZ.zone(), None,
                                                    files, test=True)
                if not marked:      # never typed unmarked
                    return _err(503, "the chat store could not mark the test line; nothing sent", why="unmarked")
            try:
                if send_id:
                    _mark_send(sends, send_id, "typing")   # before any key: a failure from here on is unknown
                resp, answered = await send_locked(s, pane, text, paths, prev[2] if repeat else None,
                                                  body.get("retry") is True, replace,
                                                  **({"plain_only": True} if peer else {}))
                if marked and resp.status_code != 200:      # it did not go in: its line reads as refused
                    void(s.name, marked)
                if send_id:
                    _mark_send(sends, send_id, "sent" if resp.status_code == 200 else None)
                if resp.status_code == 200:
                    if peer:      # who, where and how long, never the words
                        action = "replace" if replace is not None else "retry" if body.get("retry") else "send"
                        what = f"{action}, " if chat_on() else ""   # switched off, the line is as it was
                        log.info("peer send accepted: by the peer key, %spid %d, session %s, %d characters",
                                 what, s.pid, s.session_id, len(text))
                    st.last_sent[pane] = (sig, time.monotonic(), answered)
                    if answered is None:      # typed, not a dialog's key
                        now = int(time.time() * 1000)
                        st.typed_direct[pane] = [d for d in st.typed_direct.get(pane, []) if now - d["sentAt"] < line_patience() * 1000]
                        st.typed_direct[pane].append({"text": text, "uploads": names, "sentAt": now, "sessionId": s.session_id})
                return resp
            except T.TmuxError as e:
                if marked:
                    void(s.name, marked)
                return _err(502, f"tmux failed: {e}", why="tmux")

    return [
        Route("/api/s/{pid:int}/send", logged("send", send), methods=["POST"]),
    ]
