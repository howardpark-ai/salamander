"""The send route, moved out of app.py's create_app: POST /api/s/{pid:int}/send, the chat message a page sends to a session (the pane's input box).

`routes(st, session, upload_path, duplicate, send_locked, line_patience)` takes the shared state as `st`. `session` (`_session`), `upload_path`,
`duplicate` (`_duplicate`) and `send_locked` (`_send_locked`) are helpers of create_app that stay there, because the outbox group (still in app.py, its own
stage) uses them too, `_send_locked` with the helpers under it. `line_patience` is a getter that returns app.py's LINE_PATIENCE at each request, so a test
that sets `app.LINE_PATIENCE` still takes effect. The handler moved as it was, except for the names these arguments change; the route order in create_app
is unchanged (app.py splats this list where the Route line was).
"""

from __future__ import annotations

import asyncio
import logging
import time

from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from . import tmuxio as T
from .appconst import DUP_WINDOW
from .apphelpers import _cross_origin, _err, logged
from .peer_guard import attached_refused, is_peer, typed_refused

log = logging.getLogger("sala_web.routes_send")


def _peer_stopped(s, session_id: str) -> Response | None:
    """Why a peer's words may not go to what now runs at that pid, or None."""
    if not s or s.session_id != session_id:
        return _err(409, "that process is another session now; nothing sent", why="notLive")
    if s.status == "waiting":
        return _err(409, "the session is waiting on an answer; nothing typed", why="dialog")
    return None


def routes(st, session, upload_path, duplicate, send_locked, line_patience) -> list[Route]:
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
        # another machine's typing (peer_guard.SEND): words and attachments to this very session, at its empty prompt
        peer = is_peer(request.scope)
        if peer:
            if not (isinstance(body, dict) and {"text", "sessionId"} <= set(body) <= {"text", "sessionId", "uploads"}
                    and isinstance(body["text"], str)):
                return _err(400, "send takes text, sessionId and uploads")
            attached = body.get("uploads", [])
            if refused := attached_refused(attached):
                return _err(400, refused)
            if attached and not body["text"].strip():
                body["text"] = ""      # attachments alone: nothing else is typed
            elif refused := typed_refused(body["text"]):
                return _err(400, refused)
            if stopped := _peer_stopped(s, body["sessionId"]):
                return stopped
        text = str(body.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
        names = body.get("uploads") or []
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return _err(400, "bad upload names")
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
            try:
                resp, answered = await send_locked(s, pane, text, paths, prev[2] if repeat else None,
                                                  body.get("retry") is True, replace,
                                                  **({"plain_only": True} if peer else {}))
                if resp.status_code == 200:
                    if peer:      # who, where and how long, never the words
                        log.info("peer send accepted: by the peer key, pid %d, session %s, %d characters%s",
                                 s.pid, s.session_id, len(text), f", {len(names)} attachments" if names else "")
                    st.last_sent[pane] = (sig, time.monotonic(), answered)
                    if answered is None:      # typed, not a dialog's key
                        now = int(time.time() * 1000)
                        st.typed_direct[pane] = [d for d in st.typed_direct.get(pane, []) if now - d["sentAt"] < line_patience() * 1000]
                        st.typed_direct[pane].append({"text": text, "uploads": names, "sentAt": now, "sessionId": s.session_id})
                return resp
            except T.TmuxError as e:
                return _err(502, f"tmux failed: {e}", why="tmux")

    return [
        Route("/api/s/{pid:int}/send", logged("send", send), methods=["POST"]),
    ]
