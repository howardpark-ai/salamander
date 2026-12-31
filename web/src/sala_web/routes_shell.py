"""The Shell drawer's three POST routes (/api/shell/open, /api/shell/keys, /api/shell/keylog), moved out of app.py's create_app.

`routes(st, settings, owned)` takes the shared state as `st` (the key log is `st.keylog`), the Settings, and `owned`, create_app's owner-only
wrapper (other groups use it too, so it stays there). The route order in create_app is unchanged: app.py splats this list where the three
Route lines were.
"""

from __future__ import annotations

import asyncio
import json

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import keylog as KL
from . import shelllink as SL
from . import tmuxio as T
from .apphelpers import _cross_origin, _err
from .config import SHELL_SESSION


def routes(st, settings, owned) -> list[Route]:
    async def shell_open(request: Request) -> Response:
        """Make sure the Shell drawer's tmux session (SALA_SHELL_SESSION) exists; the drawer calls it each time it opens,
        before it loads (or reloads) the ttyd iframe, because ttyd-tmux-attach attaches only to a session that is there.
        Creates a plain login bash in the home directory when missing, touches an existing one not at all. `created` tells
        the page the old terminal is gone (the shell had ended), so it reloads the iframe."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "shell/open takes application/json")
        try:
            created = await T.ensure_shell_session(settings)
        except (T.TmuxError, OSError, asyncio.TimeoutError) as e:
            return _err(502, f"could not start the shell: {e}")
        return JSONResponse({"ok": True, "session": SHELL_SESSION, "created": created})

    async def shell_keys(request: Request) -> Response:
        """One key of the Shell drawer's key row (the phone's Esc, Tab, Ctrl+letter, arrows, Ctrl+C) into the shell session
: {"key": "<tmux key name>"}, from the fixed list T.SHELL_KEYS only, never text; 400 for anything else.
        Same guards as the other POSTs: the origin check and JSON."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "shell/keys takes application/json")
        try:
            body = await request.json()
        except ValueError:
            return _err(400, "body must be JSON")
        key = body.get("key") if isinstance(body, dict) else None
        if not isinstance(key, str) or key not in T.SHELL_KEYS:
            return _err(400, "key must be one of: " + ", ".join(sorted(T.SHELL_KEYS)))
        try:
            await T.send_shell_key(settings, key)
        except (T.TmuxError, OSError, asyncio.TimeoutError) as e:
            return _err(502, f"tmux failed: {e}")
        return JSONResponse({"ok": True, "sent": key})

    async def shell_keylog(request: Request) -> Response:
        """The Shell terminal's key log (keylog.py): what the keyboard sends to the frame, to find why the Hangul/English key does nothing.
        A JSON list of at most KL.MAX_EVENTS events in at most KL.MAX_BODY bytes; each is checked and rebuilt by KL.clean, one that
        fails is dropped (a typed character most of all). Same guards as the other POSTs: the origin check and JSON."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "shell/keylog takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > KL.MAX_BODY:
                return _err(400, f"body over {KL.MAX_BODY} bytes")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return _err(400, "body must be JSON")
        if not isinstance(body, list) or len(body) > KL.MAX_EVENTS:
            return _err(400, f"body must be a JSON list of at most {KL.MAX_EVENTS} events")
        try:
            n = await run_in_threadpool(st.keylog.append, KL.clean_all(body))
        except OSError as e:
            return _err(500, f"could not write the key log: {e.strerror or e}")
        return JSONResponse({"ok": True, "n": n})


    def local(endpoint):
        """For the owner, and only on a server that has a shell of its own (shelllink.no_local_shell)."""
        async def guarded(request: Request) -> Response:
            if await run_in_threadpool(SL.no_local_shell, settings):
                return _err(403, "this server has no shell of its own", code="noShell")
            return await endpoint(request)
        return owned(guarded)

    return [
        Route("/api/shell/open", local(shell_open), methods=["POST"]),
        Route("/api/shell/keys", local(shell_keys), methods=["POST"]),
        Route("/api/shell/keylog", local(shell_keylog), methods=["POST"]),
    ]
