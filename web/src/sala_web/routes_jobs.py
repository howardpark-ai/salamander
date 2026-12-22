"""GET /api/jobs and POST /api/jobs/<job>/switch: the recurring jobs of both machines and their on/off switch (jobs.py).

Both are the owner's (app.py's `owned`: the sign-in guard of every route, then the owner list). GET /api/schedules is unchanged beside them.
The switch runs the verb itself, `sala job on|off NAME --by <the signed-in owner>`, so the page and the command line share one code path, one
state file and one log. It reaches only this machine's own jobs: the other machine is read over ssh and never written.
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import jobs as JB
from . import jobsources as JS
from . import schedules as SCH
from .apphelpers import _err

HEAD = {"Cache-Control": "no-store"}


def routes(st, settings, owned, owners, read_json_post) -> list[Route]:
    peers = JB.PeerCache()
    peer_runs = JB.PeerRuns()
    sources = JS.Sources()

    async def get_jobs(request: Request) -> Response:
        # this machine from the last reading of systemd (schedules.py's, served at once) with the switch state read now; the other machine
        # over ssh, read only, kept 30 s; ?fresh=1 asks both again. Windows tasks and a second user's jobs (jobsources.py) are read behind the answer
        fresh = request.query_params.get("fresh") == "1"
        reading = st.schedules.get(fresh=fresh)
        out = await run_in_threadpool(JB.board, reading, settings.sala_state_dir, peers, fresh, sources)
        # one row a job name, each with its board; the page shows the boards of the signed-in user (jobs.py `boards_of`), whatever machine runs a job
        table = SCH.job_boards()
        who = await run_in_threadpool(owners.email_of, request) or ""
        return JSONResponse(JB.arrange(out, table, JB.boards_of(who, table)), headers=HEAD)

    async def get_runs(request: Request) -> Response:
        # one job's runs as the other machine reads them (jobs.py PeerRuns: ssh, read only, kept 30 s); this machine's own are api/schedules/<job>/runs
        name = request.path_params["job"]
        if not JB.NAME_RE.match(name):
            return _err(404, "no such job")
        table = SCH.job_boards()   # the list's own board check: a job the viewer's list would not hold is not read
        who = await run_in_threadpool(owners.email_of, request) or ""
        if table.get(name, "") not in JB.boards_of(who, table):
            return _err(404, "no such job")
        out = await run_in_threadpool(peer_runs.get, name, request.query_params.get("fresh") == "1")
        return JSONResponse(out, headers=HEAD)

    async def switch_job(request: Request) -> Response:
        name = request.path_params["job"]
        if not JB.NAME_RE.match(name):
            return _err(404, "no such job")
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        to = body.get("state") if isinstance(body, dict) and set(body) == {"state"} else None
        if to not in ("on", "off"):
            return _err(400, 'body must be {"state": "on"} or {"state": "off"}')
        who = await run_in_threadpool(owners.email_of, request) or "owner"
        rc, words = await run_in_threadpool(JB.switch, settings.sala_cmd, name, to, who)
        if rc == 0:
            return JSONResponse({"ok": True, "job": name, "state": to, "message": words}, headers=HEAD)
        if rc == 1:
            return _err(404 if " no job " in f" {words} " else 409, words)
        return _err(502, "the switch did not run")

    return [
        Route("/api/jobs", owned(get_jobs)),
        Route("/api/jobs/{job}/runs", owned(get_runs)),
        Route("/api/jobs/{job}/switch", owned(switch_job), methods=["POST"]),
    ]
