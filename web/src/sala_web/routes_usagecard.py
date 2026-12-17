"""The usage card's route: GET /api/s/{pid:int}/usagecard (docs/stuck-question-recovery.md, *A usage card*).

`routes(settings, session, owned)`: `session` is create_app's helper, `owned` its owner-only wrapper (a request that is not the signed-in owner's gets 403).
Read-only: the answer comes from the tail of the session's own transcript (usagecard.py), nothing is written and nothing is typed into a pane.
Off unless SALA_USAGE_CARD is on (sala's config or environment): the answer is then no card and no file is read.
"""

from __future__ import annotations

import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import transcript as TR
from . import usagecard as UC
from .apphelpers import _err
from .config import sala_setting

NO_STORE = {"Cache-Control": "no-store"}


def routes(settings, session, owned) -> list[Route]:
    async def get_card(request: Request) -> Response:
        s = session(request)
        if not s:
            return _err(404, "no live session with that pid")
        if sala_setting("SALA_USAGE_CARD", "off").lower() not in ("1", "on", "yes", "true"):
            return JSONResponse({"card": None}, headers=NO_STORE)
        path = TR.transcript_path(settings.projects_dir, s.cwd, s.session_id)
        body = await run_in_threadpool(UC.card, path, time.time())
        return JSONResponse(body, headers=NO_STORE)

    return [Route("/api/s/{pid:int}/usagecard", owned(get_card), methods=["GET"])]
