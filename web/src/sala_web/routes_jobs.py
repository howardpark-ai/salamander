"""GET /api/jobs, POST /api/jobs/<job>/switch and /run: the recurring jobs of both machines, their on/off switch and run-now (jobs.py).

All are the owner's (app.py's `owned`: the sign-in guard of every route, then the owner list). GET /api/schedules is unchanged beside them.
Another machine's page may ask three of these of this one for this one's own jobs, while SALA_PEER_JOBS is on
(peer_guard.py JOBS): the run list, the switch and run-now. A row that such a machine sends (cardfeed.py) is pressed
that way, once, over HTTPS with its peer key and the signed-in owner's address, and with no ssh.

A switch or a run is the verb itself, `sala job on|off|run NAME --by <the signed-in owner>`, so the page and the command line share one code
path, one state file and one log. A copy on the other machine gets the same verb there over ssh (jobs.py `peer_act`); a second user's copy
gets it through that user's own job command (job_door.py) when SALA_JOBS_STATUS_USER names them; a Windows machine's rows have no write.
"""

from __future__ import annotations

import json
import logging
import math

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import cardfeed as CFD
from . import cardfields as CF
from . import jobs as JB
from . import jobrecords as JR
from . import jobsources as JS
from . import peers as PR
from . import schedules as SCH
from . import viewsmoving as VMV
from . import vmhosts as VM
from .apphelpers import _err
from .peer_guard import is_peer


class NotSent(VM.Failed):
    """A press or a read that never left: the peer is no forwarded port of this machine."""


log = logging.getLogger("sala_web.routes_jobs")
HEAD = {"Cache-Control": "no-store"}
PEER_BODY = 1024            # the most a peer's switch or run-now may send
RUNS_MAX = 100              # the runs one job's list crosses with
ANSWER_BYTES = 64 << 10     # of the other machine's answer to a press
RUNS_BYTES = 2 << 20
RUNS_SECONDS = 20.0
ROUTE = {"runs": "/api/jobs/{job}/runs", "switch": "/api/jobs/{job}/switch", "run": "/api/jobs/{job}/run"}
NO_ANSWER = "the other machine did not answer: the change may or may not have been made, reload to see"


def clean_runs(runs: list) -> list[dict]:
    """Another machine's runs, checked: nothing of theirs but a result word, numbers and two plain lines."""
    out = []
    for r in runs[:RUNS_MAX]:
        if not isinstance(r, dict):
            continue
        start, seconds = r.get("start"), r.get("seconds")
        ran = CFD.read_time(start.get("epoch")) if isinstance(start, dict) else None
        timed = (isinstance(seconds, (int, float)) and not isinstance(seconds, bool)
                 and math.isfinite(seconds) and 0 <= seconds < 1e9)
        result = r.get("result")
        out.append({"result": result if isinstance(result, str) and result in CF.RESULTS else "unknown",
                    "start": SCH.zone_time(ran), "seconds": seconds if timed else None,
                    "summary": PR._str(r.get("summary"), 500), "reason": PR._str(r.get("reason"), 500),
                    "source": "logs" if r.get("source") == "logs" else "record"})
    return out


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
        fed = st.feed.jobs()   # SALA_CARD_PEERS jobs=: those peers' rows, and no ssh to a second machine
        # the feed wins over SALA_VIEWS_MOVING: the fed rows are data this server does hold
        if "schedules" in settings.moving and not fed:   # this server's own timers are not the jobs: none is read or listed
            return JSONResponse({"machines": [], "jobs": [], "groups": []}, headers=HEAD)
        fresh = request.query_params.get("fresh") == "1"
        reading = st.schedules.get(fresh=fresh)
        away = "jobs" in settings.moving and not fed   # the other machines' lists are not here: none is asked
        theirs, more = (_NoPeer(), None) if away else (peers, sources)
        out = await run_in_threadpool(JB.board, reading, settings.sala_state_dir, theirs, fresh, more, fed)
        # one row a job name, each with its board; the page shows the boards of the signed-in user (jobs.py `boards_of`), whatever machine runs a job
        table = SCH.job_boards()
        who = await run_in_threadpool(owners.email_of, request) or ""
        allowed = JB.boards_of(who, table)
        rows = JB.arrange(out, table, allowed)
        # the view and tab of each row come from the job records on the board server, read behind the answer (jobrecords.py)
        got = records.get(fresh)
        placed = await run_in_threadpool(JR.place, rows, got, table, allowed, reading, settings.sala_state_dir)
        if fed:   # a peer's row is under the view and tab its own machine gave it: this one has no job records of it
            placed["jobs"] = [{**{k: v for k, v in r.items() if k not in ("fed", "peer", "there")}, **r.get("fed", {})}
                              for r in placed["jobs"]]
        return JSONResponse(VMV.only_here(placed, JB.machine_name()) if away else placed, headers=HEAD)

    async def get_cards(request: Request) -> Response:
        # this machine's card numbers for another one (cardfeed.py, cardfields.py): this one address, a bare GET
        length = request.headers.get("content-length", "0")
        if request.method != "GET":
            return _err(405, "GET only")
        if request.scope.get("raw_path", b"/api/cards").split(b"?")[0] != b"/api/cards":   # an encoded spelling
            return _err(404, "not found")
        if request.scope.get("query_string") or length != "0" or "transfer-encoding" in request.headers:
            return _err(400, "this address takes no parameter and no body")
        return JSONResponse(await st.feed.answer(st, settings, sources, records), headers=HEAD)

    async def get_runs(request: Request) -> Response:
        # one job's runs as the other machine reads them (jobs.py PeerRuns: ssh, read only, kept 30 s); this machine's own are api/schedules/<job>/runs
        if is_peer(request.scope):
            return await from_peer(request, "runs")
        name = request.path_params["job"]
        if not JB.NAME_RE.match(name):
            return _err(404, "no such job")
        table = SCH.job_boards()   # the list's own board check: a job the viewer's list would not hold is not read
        who = await run_in_threadpool(owners.email_of, request) or ""
        if table.get(name, "") not in JB.boards_of(who, table):
            return _err(404, "no such job")
        if st.feed.jobs():
            if target := st.feed.taker(name, request.query_params.get("machine")):
                return await far_runs(request, name, *target)
            none = {"state": "off", "runs": [], "reason": "no run list comes from a fed machine"}
            return JSONResponse(none, headers=HEAD)
        out = await run_in_threadpool(peer_runs.get, name, request.query_params.get("fresh") == "1")
        return JSONResponse(out, headers=HEAD)

    def answered(rc: int, words: str, name: str, machine: str, action: str) -> Response:
        """What the page gets for `sala job`'s own status and words."""
        if rc == 0:
            return JSONResponse({"ok": True, "job": name, "machine": machine, "state": action, "message": words}, headers=HEAD)
        if rc == 1:
            return _err(404 if " no job " in f" {words} " else 409, words)
        return _err(502, "the switch did not run" if action != "run" else "the job was not started")

    # ── this machine's own jobs, asked by another one's page (peer_guard.py JOBS let the request in) ──
    def own_row(reading: dict, name: str) -> dict | None:
        rows = JB.job_rows(reading, settings.sala_state_dir, JB.machine_name())
        return next((r for r in rows if r["name"] == name), None)

    async def peer_body(request: Request, allowed: set[str]) -> dict | Response:
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "this takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > PEER_BODY:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return _err(400, "body must be JSON")
        if not isinstance(body, dict) or not set(body) <= allowed or not isinstance(body.get("machine", ""), str):
            return _err(400, "body may hold only " + ", ".join(sorted(allowed)))
        return body

    async def peer_press(request: Request, name: str, who: str, what: str) -> Response:
        """A switch or a run of one job of this machine's own list; never passed on to another machine."""
        body = await peer_body(request, {"machine", "state", "confirm"} if what == "switch" else {"machine"})
        if isinstance(body, Response):
            return body
        action = body.get("state") if what == "switch" else "run"
        if action not in JB.ACTIONS or (what == "switch" and action == "run"):
            return _err(400, 'body must be {"state": "on"} or {"state": "off"}')
        here = JB.machine_name()
        if body.get("machine", here) != here:
            return _err(409, "this machine changes its own jobs only")
        reading = st.schedules.get()
        if reading.get("pending"):
            return _err(409, "this machine has not read its jobs yet: nothing was changed")
        row = await run_in_threadpool(own_row, reading, name)
        if row is None:
            return _err(404, "no such job")
        if not CFD.switches(row):
            return _err(409, "this job takes no switch from another machine")
        kind = SCH.safety_of(name, SCH.job_safety()) if action == "off" else None
        if kind and body.get("confirm") is not True:
            return _err(409, f"this is a safety job ({kind}): switching it off needs confirm", confirm=kind)
        rc, words = await run_in_threadpool(JB.switch, settings.sala_cmd, name, action,
                                            who if JB.WHO_RE.fullmatch(who) else "owner")
        return answered(rc, words, name, here, action)

    async def peer_job_runs(name: str) -> Response:
        reading = st.schedules.get()
        row = await run_in_threadpool(own_row, reading, name) if not reading.get("pending") else None
        if row is None or row["kind"] == "cron":
            return _err(404, "no such job")
        out = await run_in_threadpool(JB.runs_answer, name, reading, settings.sala_state_dir)
        if out is None:     # a timer whose name the record files do not take
            return _err(404, "no such job")
        return JSONResponse({**out, "runs": out["runs"][:RUNS_MAX]}, headers=HEAD)

    async def from_peer(request: Request, what: str) -> Response:
        """One call of another machine's page, logged whatever came of it. The guard has checked the owner's address."""
        name = request.path_params["job"]
        who = (request.headers.get(VM.USER_HEADER) or "").strip().lower()
        outcome = "failed"
        try:
            response: Response
            if not JB.NAME_RE.fullmatch(name):
                response = _err(404, "no such job")
            elif what == "runs":
                response = await peer_job_runs(name)
            else:
                response = await peer_press(request, name, who, what)
            said = json.loads(bytes(response.body)).get("error")
            outcome = f"{response.status_code} {said}" if said else str(response.status_code)
            return response
        finally:
            log.info("peer job %s %s job=%r who=%r outcome=%r", request.method, ROUTE[what], name[:80], who[:100],
                     outcome[:200])

    # ── a fed row of a machine that takes a press: the call goes to that machine alone, once ──
    async def signed_in(request: Request) -> str | Response:
        """The owner's address to pass on, or the refusal."""
        if not await run_in_threadpool(PR.may_see, owners, request):
            return _err(403, "owner only")
        return await run_in_threadpool(owners.email_of, request) or _err(403, "sign in to reach another machine")

    async def ask(peer_name: str, method: str, path: str, user: str, body: dict | None, seconds: float,
                  limit: int) -> tuple[int, dict]:
        """(status, JSON object; {} for the guard's bare refusal) of one request to the peer; VM.Failed or ValueError
        for no usable answer."""
        peer = CFD.forwarded(peer_name)
        if peer is None:
            raise NotSent("unreachable")
        answer = await VM.request(peer, method, path, user=user, seconds=seconds,
                                  body=None if body is None else json.dumps(body).encode(),
                                  content_type=None if body is None else "application/json")
        try:
            raw = await answer.read(limit)
        finally:
            answer.close()
        doc = json.loads(raw) if raw else {}
        if not isinstance(doc, dict):
            raise ValueError("not an object")
        return answer.status, doc

    async def far_press(request: Request, peer_name: str, there: str, name: str, machine: str, action: str,
                        confirm: bool) -> Response:
        user = await signed_in(request)
        if isinstance(user, Response):
            return user
        what = "run" if action == "run" else "switch"
        body = {"machine": there, **({"state": action} if what == "switch" else {}),
                **({"confirm": True} if confirm else {})}
        try:
            status, doc = await ask(peer_name, "POST", f"/api/jobs/{name}/{what}", user, body,
                                    JB.SWITCH_TIMEOUT + JB.PEER_TIMEOUT, ANSWER_BYTES)
        except NotSent:   # its code is none of jobs.js ERRORS, so the page shows these words
            return _err(502, "that machine cannot be reached from this page: nothing was changed", code="unsent")
        except (VM.Failed, ValueError, RecursionError):
            return _err(502, NO_ANSWER, code="unreachable")
        if status == 200 and doc.get("ok") is True:
            st.feed.acted(peer_name, name, action)
            return JSONResponse({"ok": True, "job": name, "machine": machine, "state": action,
                                 "message": PR._str(doc.get("message"), 500)}, headers=HEAD)
        said = PR._str(doc.get("error"), 500)
        if status == 409 and doc.get("confirm") in (*SCH.SAFETY_KINDS, "unknown"):
            return _err(409, said, confirm=doc["confirm"])
        if status in (401, 403) and not said:
            return _err(502, "the other machine refused it: nothing was changed", code="refused")
        if status in (400, 404, 409, 413, 415):
            if said:
                return _err(status, said)
            return _err(502, "the other machine did not confirm it (it may run another version)", code="older")
        return _err(502, NO_ANSWER, code="unreachable")

    async def far_runs(request: Request, name: str, peer_name: str, there: str) -> Response:
        user = await signed_in(request)
        if isinstance(user, Response):
            return user
        try:
            status, doc = await ask(peer_name, "GET", f"/api/jobs/{name}/runs", user, None, RUNS_SECONDS, RUNS_BYTES)
        except (VM.Failed, ValueError, RecursionError):
            out: dict = {"state": "unreachable", "runs": [], "reason": "that machine does not answer"}
        else:
            if status == 200 and isinstance(doc.get("runs"), list):
                out = {"state": "ok", "runs": clean_runs(doc["runs"])}
            else:
                out = {"state": "unreadable", "runs": [], "reason": "that machine gave no run list"}
        return JSONResponse(out, headers=HEAD)

    async def do(request: Request, name: str, action: str, machine: str | None, confirm: bool = False) -> Response:
        """One action on the copy of `name` on `machine` (None: this machine's)."""
        who = await run_in_threadpool(owners.email_of, request) or "owner"
        machine = JB.machine_name() if machine is None else machine
        away = machine != JB.machine_name()
        moving = "schedules" in settings.moving or (away and "jobs" in settings.moving)
        if moving and not st.feed.jobs():   # nothing acts on data that is not here; a fed row is here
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
        elif st.feed.jobs():
            if target := st.feed.taker(name, machine):
                peer_name, there = target
                return await far_press(request, peer_name, there, name, machine, action, confirm)
            return _err(409, CFD.read_only_words(machine), code="readonly")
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
        return answered(rc, words, name, machine, action)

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
        if is_peer(request.scope):
            return await from_peer(request, "switch")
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
        return await do(request, name, to, body.get("machine"), body.get("confirm") is True)

    async def run_job(request: Request) -> Response:
        if is_peer(request.scope):
            return await from_peer(request, "run")
        got = await posted(request, {"machine"})
        if isinstance(got, Response):
            return got
        name, body = got
        return await do(request, name, "run", body.get("machine"))

    return [
        Route("/api/cards", owned(get_cards)),
        Route("/api/jobs", owned(get_jobs)),
        Route("/api/jobs/{job}/runs", owned(get_runs)),
        Route("/api/jobs/{job}/switch", owned(switch_job), methods=["POST"]),
        Route("/api/jobs/{job}/run", owned(run_job), methods=["POST"]),
    ]
