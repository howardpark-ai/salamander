"""GET /api/jobs, POST /api/jobs/<job>/switch and /run: the recurring jobs of both machines, their on/off switch and run-now (jobs.py).

All are the owner's (app.py's `owned`: the sign-in guard of every route, then the owner list). GET /api/schedules is unchanged beside them.
A switch or a run is the verb itself, `sala job on|off|run NAME --by <the signed-in owner>`, so the page and the command line share one code
path, one state file and one log. A copy on the other machine gets the same verb there over ssh (jobs.py `peer_act`); a second user's copy
gets it through that user's own job command (job_door.py) when SALA_JOBS_STATUS_USER names them; a Windows machine's rows have no write.
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import jobs as JB
from . import jobrecords as JR
from . import jobsources as JS
from . import schedules as SCH
from . import viewsmoving as VMV
from .apphelpers import _err

HEAD = {"Cache-Control": "no-store"}


class _NoPeer(JB.PeerCache):
    """In place of jobs.PeerCache while the other machines' lists are not here (SALA_VIEWS_MOVING `jobs`): no ssh."""

    def get(self, fresh: bool = False) -> dict:
        return {"machine": "", "state": "ok", "jobs": []}


def routes(st, settings, owned, owners, read_json_post) -> list[Route]:
    peers = JB.PeerCache()
    peer_runs = JB.PeerRuns()
    sources = JS.Sources()
    records = JR.Records()

    async def get_jobs(request: Request) -> Response:
        # this machine from the last reading of systemd (schedules.py's, served at once) with the switch state read now; the other machine
        # over ssh, read only, kept 30 s; ?fresh=1 asks both again. Windows tasks and a second user's jobs (jobsources.py) are read behind the answer
        if "schedules" in settings.moving:   # this server's own timers are not the jobs: none is read or listed
            return JSONResponse({"machines": [], "jobs": [], "groups": []}, headers=HEAD)
        fresh = request.query_params.get("fresh") == "1"
        reading = st.schedules.get(fresh=fresh)
        away = "jobs" in settings.moving   # the other machines' lists are not here: none is asked
        theirs, more = (_NoPeer(), None) if away else (peers, sources)
        out = await run_in_threadpool(JB.board, reading, settings.sala_state_dir, theirs, fresh, more)
        # one row a job name, each with its board; the page shows the boards of the signed-in user (jobs.py `boards_of`), whatever machine runs a job
        table = SCH.job_boards()
        who = await run_in_threadpool(owners.email_of, request) or ""
        allowed = JB.boards_of(who, table)
        rows = JB.arrange(out, table, allowed)
        # the view and tab of each row come from the job records on the board server, read behind the answer (jobrecords.py)
        got = records.get(fresh)
        placed = await run_in_threadpool(JR.place, rows, got, table, allowed, reading, settings.sala_state_dir)
        return JSONResponse(VMV.only_here(placed, JB.machine_name()) if away else placed, headers=HEAD)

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

    async def do(request: Request, name: str, action: str, machine: str | None) -> Response:
        """One action on the copy of `name` on `machine` (None: this machine's)."""
        who = await run_in_threadpool(owners.email_of, request) or "owner"
        machine = JB.machine_name() if machine is None else machine
        away = machine != JB.machine_name()
        if "schedules" in settings.moving or (away and "jobs" in settings.moving):   # nothing acts on data that is not here
            return _err(409, await run_in_threadpool(VMV.sentence, st.prefs_path), code="moving")
        if not away:
            rc, words = await run_in_threadpool(JB.switch, settings.sala_cmd, name, action, who)
        elif door := await run_in_threadpool(sources.door, machine, name):
            state, rc, words = await run_in_threadpool(JB.peer_act, door[0], action, name, who, None, door[1])
            if state == "unreachable":
                return _err(502, "the other machine did not answer: the change may or may not have been made, reload to see", code="unreachable")
            if state != "ok":
                return _err(502, "the second user's job command did not answer (it may not be installed): nothing is confirmed", code="door")
            if rc == 0 and action != "run":
                sources.acted(machine, name, action)
        else:
            theirs = await run_in_threadpool(peers.get)
            if theirs["state"] == "ok" or theirs.get("kept"):
                if machine != theirs["machine"]:
                    return _err(404, "no copy of this job on that machine can be switched from this page")
            elif theirs["state"] == "off":
                return _err(404, "no other machine is set (SALA_JOBS_PEER)")
            else:   # never heard from: its name is not known, so nothing is sent to it
                return _err(502, "the other machine did not answer: nothing was changed", code="unreachable" if theirs["state"] == "unreachable" else "older")
            state, rc, words = await run_in_threadpool(peers.act, action, name, who)
            if state == "unreachable":
                return _err(502, "the other machine did not answer: the change may or may not have been made, reload to see", code="unreachable")
            if state != "ok":
                return _err(502, "the other machine did not confirm it (it may run an older version); reload to see", code="older")
        if rc == 0:
            return JSONResponse({"ok": True, "job": name, "machine": machine, "state": action, "message": words}, headers=HEAD)
        if rc == 1:
            return _err(404 if " no job " in f" {words} " else 409, words)
        return _err(502, "the switch did not run" if action != "run" else "the job was not started")

    async def posted(request: Request, allowed: set[str]):
        """(job name, body) of a POST, or the refusal."""
        name = request.path_params["job"]
        if not JB.NAME_RE.match(name):
            return _err(404, "no such job")
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        if not isinstance(body, dict) or not set(body) <= allowed or not isinstance(body.get("machine", ""), str):
            return _err(400, "body may hold only " + ", ".join(sorted(allowed)))
        return name, body

    async def switch_job(request: Request) -> Response:
        got = await posted(request, {"state", "machine", "confirm"})
        if isinstance(got, Response):
            return got
        name, body = got
        to = body.get("state")
        if to not in ("on", "off"):
            return _err(400, 'body must be {"state": "on"} or {"state": "off"}')
        kind = SCH.safety_of(name, SCH.job_safety()) if to == "off" else None
        if kind and body.get("confirm") is not True:
            return _err(409, f"this is a safety job ({kind}): switching it off needs confirm", confirm=kind)
        return await do(request, name, to, body.get("machine"))

    async def run_job(request: Request) -> Response:
        got = await posted(request, {"machine"})
        if isinstance(got, Response):
            return got
        name, body = got
        return await do(request, name, "run", body.get("machine"))

    return [
        Route("/api/jobs", owned(get_jobs)),
        Route("/api/jobs/{job}/runs", owned(get_runs)),
        Route("/api/jobs/{job}/switch", owned(switch_job), methods=["POST"]),
        Route("/api/jobs/{job}/run", owned(run_job), methods=["POST"]),
    ]
