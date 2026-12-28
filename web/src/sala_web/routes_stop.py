"""The stop and send-now routes, moved out of app.py's create_app: POST /api/s/{pid:int}/stop (Escape, then Ctrl-C, for a running `!` command)
and POST /api/s/{pid:int}/send-now (the "send the waiting messages now" chord).

`routes(st, settings, session, own_pane, bang_screen, readiness, stop_wait, send_now_window)` takes the shared state as `st`. `session` (`_session`),
`own_pane` (`_own_pane`), `bang_screen` (`_bang_screen`) and `readiness` (`_readiness`) are helpers of create_app that stay there, because other
route groups use them too. `stop_wait` and `send_now_window` are getters that return app.py's STOP_WAIT and SEND_NOW_WINDOW at each request, so a
test that sets `app.STOP_WAIT` or `app.SEND_NOW_WINDOW` still takes effect. The handlers moved as they were, except for the names these arguments
change; the route order in create_app is unchanged (app.py splats this list where the two Route lines were).
"""

from __future__ import annotations

import asyncio
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import sendnow as SN
from . import tmuxio as T
from . import transcript as TR
from .apphelpers import _cross_origin, _err, logged


def routes(st, settings, session, own_pane, bang_screen, readiness, stop_wait, send_now_window) -> list[Route]:
    async def stop_bang(request: Request) -> Response:
        """Stop the `!` command running in the session's pane: Escape, and, if the command still runs STOP_WAIT
        seconds later, Ctrl-C. Only while one runs (the pane shows it: T.bang_pane; a transcript record that says one runs
        and a pane without an input box count too); otherwise 409 and nothing is sent. The keys go to that session's own
        pane, under the pane's send lock."""
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "stop takes application/json")
        s = session(request)
        if not s:
            return _err(404, "no live session with that pid", code="notLive")
        pane = s.pane_id
        if not pane:
            return _err(409, "session has no tmux pane on record", code="noPane")
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)

        async def running() -> bool:
            if await bang_screen(pane) is not None:
                return True
            bang = await run_in_threadpool(TR.bang_running, path) if path else None
            return bool(bang) and await bang_screen(pane, bang) is not None

        async with st.send_locks.setdefault(pane, asyncio.Lock()):
            try:
                if await own_pane(s) != pane:
                    return _err(409, f"pane {pane} does not belong to session {s.name}; nothing sent", code="paneMoved")
                if not await running():
                    return _err(409, "no ! command is running in this session; nothing sent", code="notRunning")
                await T.send_key(settings, pane, "Escape")
                sent = ["Escape"]
                await asyncio.sleep(stop_wait())
                if await running():
                    await T.send_key(settings, pane, T.STOP_KEY)
                    sent.append(T.STOP_KEY)
            except T.TmuxError as e:
                return _err(502, f"tmux failed: {e}", code="tmux")
        return JSONResponse({"ok": True, "sent": sent})

    async def send_now(request: Request) -> Response:
        """Press "send the waiting messages now" in the session's pane, only where it loses nothing (sendnow.py): the outbox's
        readiness check (own pane, no dialog, an empty input line), then the screen, then, last and next to the key, the transcript.
        A pane that had the chord less than SEND_NOW_WINDOW ago is refused first: its screen may not show the first press yet.
        Every refusal carries its code (SN.CODES), by which the page words it in its own language."""
        def no(status: int, why: str) -> Response:
            return _err(status, why, code=SN.CODES[why])

        if _cross_origin(request):
            return no(403, SN.CROSS_ORIGIN)
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return no(415, SN.NOT_JSON)
        s = session(request)
        if not s:
            return no(404, SN.NOT_LIVE)
        pane = s.pane_id
        if not pane:
            return no(409, SN.NO_PANE)
        async with st.send_locks.setdefault(pane, asyncio.Lock()):
            if time.monotonic() - st.sent_now.get(pane, float("-inf")) < send_now_window():
                return no(409, SN.JUST_PRESSED)
            try:
                reason, _detail = await readiness(s, pane)
                if reason:
                    return no(409, SN.NOT_READY.get(reason, SN.UNREADABLE))
                why = SN.screen_refusal(await T.capture(settings, pane))
                if why is None:
                    path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
                    why = await run_in_threadpool(SN.transcript_refusal, path)
                if why:
                    return no(409, why)
                st.sent_now[pane] = time.monotonic()   # before the keys: a press that failed or was cut off may still have reached the pane
                await T.send_now_chord(settings, pane)
            except T.TmuxError as e:
                return _err(502, SN.TMUX_FAILED.format(detail=e), code=SN.CODES[SN.TMUX_FAILED], detail=str(e))
        return JSONResponse({"ok": True})

    return [
        Route("/api/s/{pid:int}/stop", stop_bang, methods=["POST"]),
        Route("/api/s/{pid:int}/send-now", logged("send-now", send_now), methods=["POST"]),
    ]
