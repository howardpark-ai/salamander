"""The new-session form and wake routes, moved out of app.py's create_app: GET /api/spawn/options, /suggest, /status, /item, /projects,
/project/job, POST /api/spawn/project, /project-list, /project-agent, POST /api/spawn and POST /api/wake.

`routes(st, settings, owners, owned, spawn_lanes, read_json_post)` takes the shared state as `st`. `spawn_lanes` (it reads the dormant lanes) and
`read_json_post` (the JSON POST reader with its origin, type and size guards, also used by the color combos) are helpers of create_app that other
groups use or that read its closure, so they stay there. The helpers only these handlers use (`lane_default`, `suggest_name`) moved with them. The
route order in create_app is unchanged: app.py splats this list where the eleven Route lines were.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import logging
from datetime import datetime
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import movedaway as MA
from . import moving as MV
from . import sessionref as SR
from . import itemref as IR
from . import lanes as LN
from . import projpick as PP
from . import sessions as S
from . import shelllink as SL
from . import spawn as SP
from . import vmhosts as VM
from .apphelpers import _cross_origin, _err
from .config import sala_setting
from .peer_guard import is_peer

start_log = logging.getLogger("sala_web.start")
# the VMs (names of SALA_PEERS_FILE, also in SALA_VM_CHAT_HOSTS) the New session form starts in INSTEAD of here
START_HOSTS_ENV = "SALA_START_HOSTS"


def start_hosts() -> list[dict] | None:
    """[{name, tag}] of the machines the form starts in; None when the setting is empty (the form starts here)."""
    names = {x.strip() for x in sala_setting(START_HOSTS_ENV).split(",") if x.strip()}
    return [{"name": p.label, "tag": p.tag or p.label} for p in VM.chat_hosts() if p.label in names] if names else None


def routes(st, settings, owners, owned, spawn_lanes, read_json_post) -> list[Route]:
    # THE NEW SESSION FORM (spawn.py has the shapes, the argv and the
    # parsing). The form is the one way this app makes a session, and it makes none itself: a submit is one `sala op
    # spawn …` run as an argv list, with the same origin and content-type guards as send and prefs, every field checked
    # here against the shapes lib/op.sh checks (so a bad one is a 400 here and never reaches sala), the mandate written to
    # a file under state_dir/mandates/ and only its path on the command line, and one spawn in flight at a time (a second
    # while one runs is refused with 409 busy: the page disables its button meanwhile, and the queue would refuse a second
    # spawn of the same name anyway). Nothing typed is logged.
    async def lane_default() -> str:
        """The lane a spawn with no --lane launches on (`sala lane --json`, its `default`); "" when sala cannot say."""
        try:   # a few seconds, not LN.TIMEOUT: a slow sala must not hold the form's options (the label then says "use default" alone)
            rc, out, _err = await SP.run([*SP.resolve_cmd(settings.sala_cmd), "lane", "--json"], SP.LANE_DEFAULT_TIMEOUT)
        except (OSError, TimeoutError):
            return ""
        return LN.default_of(out) if rc == 0 else ""

    async def choices() -> dict:
        """This machine's lanes, efforts and models, and what an empty one follows (the form says "use default (<value>)";
        "" = could not be read)."""
        lane, claude = await asyncio.gather(lane_default(), run_in_threadpool(SP.claude_defaults, settings.claude_dir))
        return {"lanes": spawn_lanes(), "efforts": list(SP.EFFORTS), "models": list(SP.MODELS), "defaults": {"lane": lane, **claude}}

    async def spawn_options(request: Request) -> Response:
        # the project list and the readings are asked together, so the slowest of them is the wait, not their sum
        projects, own = await asyncio.gather(st.pages.get(), choices())
        hosts = start_hosts()
        return JSONResponse({**({} if hosts is None else {"startHosts": hosts}),
                             "projects": projects, "dirs": settings.page_dirs, **own,
                             "nameMax": SP.NAME_MAX, "mandateMax": SP.MANDATE_MAX, "error": st.pages.error},
                            headers={"Cache-Control": "no-store"})

    async def suggest_name(args: list[str]) -> tuple[str | None, tuple[int, str] | None]:
        """`sala spawn --suggest-name <args>` -> (the name, None) or (None, (status, message))."""
        cmd = SP.resolve_cmd(settings.sala_cmd)
        try:
            rc, out, err = await SP.run([*cmd, "spawn", "--suggest-name", *args], SP.SUGGEST_TIMEOUT)
        except (OSError, TimeoutError) as e:
            return None, (502, f"could not run sala: {e}")
        name = out.strip().splitlines()[-1].strip() if out.strip() else ""
        if rc != 0 or not SP.name_ok(name):
            return None, (502, (err.strip() or out.strip() or f"sala exited {rc}")[-1000:])
        return name, None

    async def spawn_suggest(request: Request) -> Response:
        project = (request.query_params.get("project") or "").strip()
        role = (request.query_params.get("role") or "").strip()
        if request.query_params.get("side") == "1":   # a side conversation: the name of a fork of an agent, or of a start about a project's item
            fork_of = (request.query_params.get("fork_of") or "").strip()
            if fork_of:
                if not SP.name_ok(fork_of):
                    return _err(400, "fork_of must be a running agent's session name")
                args = ["--side", "--fork-of", fork_of]
            elif SP.page_key_ok(project, settings.page_dirs):
                args = ["--side", "--project", project]
            else:
                return _err(400, "a side conversation's name needs fork_of (an agent) or project (a page key)")
            name, bad = await suggest_name(args)
            return _err(*bad) if bad else JSONResponse({"name": name}, headers={"Cache-Control": "no-store"})
        if not SP.page_key_ok(project, settings.page_dirs):
            return _err(400, "project must be a page key (<dir>/<slug>)")
        if role not in SP.ROLES:
            return _err(400, "role must be back or none")
        args = ["--project", project, "--role", role]
        prefix = (request.query_params.get("prefix") or "").strip()   # the project's real agent-name prefix, when the page knows it
        if prefix:
            if not SP.prefix_ok(prefix):
                return _err(400, "prefix must be lowercase letters, digits and dashes, no dash at either end")
            args += ["--prefix", prefix]
        if request.query_params.get("new") == "1":   # the project has no page yet (the form's new project): -main is right though no record can know it
            args.append("--new")
        name, bad = await suggest_name(args)
        return _err(*bad) if bad else JSONResponse({"name": name}, headers={"Cache-Control": "no-store"})

    async def spawn_item(request: Request) -> Response:
        """?id=<the item as stackshot shows it> -> {"item", "project", "owner", "status"}: what the Discuss link (side?<id>) prefills the form with."""
        raw = (request.query_params.get("id") or "").strip()
        sid = SP.store_id(raw)
        ref = IR.parse(raw) if sid else None
        if not sid or ref is None:
            return _err(400, "id must be a board item id as stackshot shows it (<board name>#N such as ops#9023, board#N, board-tmp-box#N, sN)")
        # the item's own board (itemref.py): a listed board's name (`pier#7`, the older `pier#s7`) is asked of that board with its token, never of this one
        # under the same digits; a name that is no listed board is this board's (`<board>#7`, `ops#9023`), a bare id is this board's by its own store id
        route = IR.boards().route(ref) if ref.board else None
        if ref.board and route is None:
            return JSONResponse({"ok": False, "code": "not-found", "error": f"{raw} is on no board this machine reads"}, status_code=404, headers={"Cache-Control": "no-store"})
        other = route.board if route else None
        rep = await run_in_threadpool(st.stackshot.item_facts, sid, other)
        rows = rep.data.get("items") if rep.status == 200 and isinstance(rep.data, dict) else None
        if not isinstance(rows, dict):
            status, body = PP.failure(rep, "item")
            return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
        row = rows.get(sid)
        if not isinstance(row, dict):
            return JSONResponse({"ok": False, "code": "not-found", "error": f"stackshot does not know {raw}"}, status_code=404, headers={"Cache-Control": "no-store"})
        owner = str(row.get("owner") or "")
        return JSONResponse({"ok": True, "item": str(row.get("shown") or raw), "project": str(row.get("project") or ""),
                             "owner": owner if SP.name_ok(owner) else "", "status": str(row.get("status") or "")},
                            headers={"Cache-Control": "no-store"})

    async def refused_here() -> Response | None:
        """A server with no shell of its own (shelllink.no_local_shell) refuses: a session is a terminal in effect."""
        if await run_in_threadpool(SL.no_local_shell, settings):
            why = "this server has no shell of its own: no session is started or woken on it"
            return _err(403, why, code="noShell")
        return None

    async def spawn_post(request: Request) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if no := await refused_here():
            return no
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "spawn takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > SP.BODY_MAX:
                return _err(413, "body too large")
        try:
            body = json.loads(raw)
        except ValueError:
            return _err(400, "body must be JSON")
        req = SP.validate(body, settings.page_dirs, spawn_lanes())
        if isinstance(req, tuple):
            return _err(*req)
        if st.spawn_lock.locked():
            return JSONResponse({"ok": False, "code": "busy", "error": "a spawn is already in flight; wait for its answer"}, status_code=409)
        async with st.spawn_lock:
            cmd = SP.resolve_cmd(settings.sala_cmd)
            if req.side and not req.name:   # a blank name on a side conversation: sala suggests one (<prefix>-side-<word><nn>)
                name, bad = await suggest_name(["--side", "--fork-of", req.fork_of] if req.fork_of else ["--side", "--project", req.project])
                if bad:
                    return _err(*bad)
                req = dataclasses.replace(req, name=name)
            mandate_file: Path | None = None
            try:
                if req.mandate:
                    mandate_file = await run_in_threadpool(SP.write_mandate, settings.mandates_dir, req.name, req.mandate)
            except OSError as e:
                return _err(500, f"could not write the mandate file: {e.strerror or e}")
            argv = SP.argv_for(cmd, req, mandate_file, SP.side_words_for(req) if req.side else SP.words_for(req.role, req.name, req.project))
            try:
                rc, out, err = await SP.run(argv, SP.QUEUE_TIMEOUT)
            except (OSError, TimeoutError) as e:
                if mandate_file:
                    with contextlib.suppress(OSError):
                        mandate_file.unlink()
                return JSONResponse({"ok": False, "code": "error", "error": f"could not run sala: {e}"}, status_code=502)
            status, payload = SP.parse_result(rc, out, err, req)
            if status != 202 and mandate_file:  # a refused spawn leaves no file; a queued one's is the session's to read
                with contextlib.suppress(OSError):
                    mandate_file.unlink()
            return JSONResponse(payload, status_code=status)

    # A START ASKED BY ANOTHER MACHINE'S PAGE (peer_guard.CHAT forwards this route and no other that makes a session).
    # This machine checks all of it: the guard the owner, here the name, project and model. One log line per start
    async def known_project(key: str) -> bool:
        if any(p["key"] == key for p in await st.pages.get()):
            return True
        st.pages.invalidate()   # it may have been made a moment ago
        return any(p["key"] == key for p in await st.pages.get())

    async def start_post(request: Request) -> Response:
        if is_peer(request.scope):   # the guard took the request only with an owner's address in this header
            caller = request.headers.get(VM.USER_HEADER, "").strip().lower()
        else:
            caller = await run_in_threadpool(owners.email_of, request) or "-"
        lanes = spawn_lanes()
        shown = SP.start_shown({}, settings.page_dirs, lanes)

        def done(response: Response, outcome: str) -> Response:
            start_log.info("start time=%s caller=%s %s outcome=%s",
                           datetime.now().astimezone().isoformat(timespec="seconds"), caller,
                           " ".join(f"{k}={v}" for k, v in shown.items()), outcome)
            return response

        def no(status: int, error: str, code: str = "refused") -> Response:
            body = {"ok": False, "code": code, "why": code, "error": error}
            return done(JSONResponse(body, status_code=status), "refused")

        if _cross_origin(request):
            return no(403, "cross-origin request refused")
        if here := await refused_here():   # a start for a linked machine never gets here (front.py forwards it)
            return done(here, "refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return no(415, "a start takes application/json")
        raw = bytearray()
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > SP.START_BODY_MAX:
                return no(413, "body too large")
        try:
            body = json.loads(raw)
        except (ValueError, RecursionError):
            return no(400, "body must be JSON")
        shown = SP.start_shown(body, settings.page_dirs, lanes)
        req = SP.validate_start(body, settings.page_dirs, lanes)
        if isinstance(req, tuple):
            return no(*req)
        if not await known_project(req.project):
            return no(409, st.pages.error or f"no project {req.project} on this machine", "noPage")
        if st.spawn_lock.locked():
            return no(409, "a start is already in flight; wait for its answer", "busy")
        async with st.spawn_lock:
            words = SP.words_for(req.role, req.name, req.project)
            argv = SP.argv_for(SP.resolve_cmd(settings.sala_cmd), req, None, words)
            try:
                rc, out, err = await SP.run(argv, SP.QUEUE_TIMEOUT)
            except (OSError, TimeoutError) as e:
                failed = {"ok": False, "code": "error", "why": "error", "error": f"could not run sala: {e}"}
                return done(JSONResponse(failed, status_code=502), "error")
        status, payload = SP.parse_result(rc, out, err, req)
        if status != 202:
            return no(status, payload["error"])
        # 200, not the local form's 202: the forwarding side (front.STATUSES) reads a 202 as an answer it lost
        return done(JSONResponse({k: payload[k] for k in ("ok", "op", "name", "project", "role")}),
                    f"queued op={payload['op']}")

    async def start_route(request: Request) -> Response:
        if "host" in request.query_params:   # meant for another machine and not forwarded: it never starts on this one
            return _err(404, "unknown host")
        if request.method == "POST":
            return await start_post(request)
        if "op" not in request.query_params:   # what a start here may choose, for the other machine's form
            return JSONResponse(await choices(), headers={"Cache-Control": "no-store"})
        op = request.query_params["op"]
        rec = await run_in_threadpool(SP.op_state, settings.sala_state_dir, op) if SP.OP_ID_RE.fullmatch(op) else None
        if rec is None or rec.get("verb") != "spawn" or rec.get("from") != SP.FROM:   # only a start the page asked for
            return _err(404, "no such start")
        return JSONResponse({"op": op, "state": rec["state"], "result": rec["result"][:200]},
                            headers={"Cache-Control": "no-store"})

    async def wake_post(request: Request) -> Response:
        """Waking a sleeping session from the page: the same queued operation as `sala op wake --only NAME`, asked as the owner's own act (words: he
        sent it a message, pressed its Wake button, or `how` is not given and he opened it), for a name that is asleep now. 202 {op, name} when queued (the page follows api/spawn/status?op=), 200 `awake` when it is not asleep any more."""
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        if no := await refused_here():   # a wake for a linked machine never gets here (front.py forwards it)
            return no
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str) or not S.SLEEP_NAME_RE.match(name):
            return _err(400, "name must be the name of a sleeping session")
        sleepers = await run_in_threadpool(lambda: S.read_sleeping_sessions(settings, S.read_live_sessions(settings)))
        if name not in {s.name for s in sleepers}:
            return JSONResponse({"ok": True, "code": "awake", "name": name}, headers={"Cache-Control": "no-store"})
        # opening it, a message and the Wake button alike: a session slept for a move is woken here by `sala wake` alone
        sleeper = SR.pick(sleepers, name)
        if sleeper and (vm := MV.vm_of(settings.sleep_dir, sleeper.session_id)):
            return JSONResponse(
                {"ok": False, "code": "refused", "why": "movedAway", "machine": vm,
                 "error": f"'{name}' was put to sleep to move to {vm}: it is not woken here"},
                status_code=409, headers={"Cache-Control": "no-store"})
        if sleeper and (there := await run_in_threadpool(MA.runs_in, settings, sleeper)):
            return JSONResponse(
                {"ok": False, "code": "refused", "why": "movedAway", "machine": there,
                 "error": MA.said(sleeper, there)},
                status_code=409, headers={"Cache-Control": "no-store"})
        how = body.get("how") if isinstance(body.get("how"), str) else None   # why: "send" (a message wakes it) or "button"; none: opened
        argv = SP.wake_argv(SP.resolve_cmd(settings.sala_cmd), name, SP.wake_words(name, how=how))
        try:
            rc, out, err = await SP.run(argv, SP.QUEUE_TIMEOUT)
        except (OSError, TimeoutError) as e:
            return JSONResponse({"ok": False, "code": "error", "why": "runError", "error": f"could not run sala: {e}"},
                                status_code=502)
        status, payload = SP.parse_wake(rc, out, err, name)
        return JSONResponse(payload, status_code=status, headers={"Cache-Control": "no-store"})

    async def spawn_projects(request: Request) -> Response:
        v = PP.validate_query(dict(request.query_params))
        if isinstance(v[0], int):
            return _err(*v)
        rep = await run_in_threadpool(st.stackshot.projects, *v)
        data = PP.clean_projects(rep.data) if rep.status == 200 else None
        if data is None:
            if rep.status == 200:
                rep = PP.Reply(502, {"error": "stackshot sent an answer that is not the project list"})
            status, body = PP.failure(rep, "projects")
            return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})
        return JSONResponse({"ok": True, **data}, headers={"Cache-Control": "no-store"})

    def projects_changed() -> None:
        """A project or its agents were written from the page: the next read of either list waits for the new one."""
        st.pages.invalidate()
        st.roles.invalidate()

    async def spawn_project_new(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        req = PP.validate_new(body, settings.page_dirs)
        if isinstance(req, tuple):
            return _err(*req)
        if st.project_jobs.running():
            return JSONResponse({"ok": False, "code": "busy", "error": "a project is being made already; wait for its answer"}, status_code=409)

        def work() -> tuple[int, dict]:
            rep = st.stackshot.new_project(req)
            projects_changed()
            if rep.status == 200 and isinstance(rep.data, dict):
                return 200, PP.project_success(rep)
            return PP.failure(rep, "project")

        return JSONResponse({"ok": True, "job": st.project_jobs.start(work)}, status_code=202)

    async def spawn_project_job(request: Request) -> Response:
        job = st.project_jobs.get((request.query_params.get("id") or "").strip())
        if job is None:
            return _err(404, "no such job (the app restarted, or it is over an hour old); look for the project in the list")
        return JSONResponse(job, headers={"Cache-Control": "no-store"})

    async def spawn_project_list(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        req = PP.validate_list(body, settings.page_dirs)
        if isinstance(req, tuple):
            return _err(*req)
        rep = await run_in_threadpool(st.stackshot.list_project, req)
        projects_changed()
        if rep.status == 200 and isinstance(rep.data, dict):
            return JSONResponse(PP.project_success(rep))
        status, out = PP.failure(rep, "list")
        return JSONResponse(out, status_code=status)

    async def spawn_project_agent(request: Request) -> Response:
        body = await read_json_post(request)
        if isinstance(body, Response):
            return body
        req = PP.validate_agent(body, settings.page_dirs)
        if isinstance(req, tuple):
            return _err(*req)
        rep = await run_in_threadpool(st.stackshot.add_agent, req)
        projects_changed()
        if rep.status == 200 and isinstance(rep.data, dict):
            return JSONResponse(PP.project_success(rep))
        status, out = PP.failure(rep, "agent")
        return JSONResponse(out, status_code=status)

    async def spawn_status(request: Request) -> Response:
        op = (request.query_params.get("op") or "").strip()
        if not SP.OP_ID_RE.match(op):
            return _err(400, "op must be an operation id (<epoch>-<pid>)")
        rec = await run_in_threadpool(SP.op_status, settings.sala_state_dir, op)
        if rec is None:
            return _err(404, "no such operation")
        return JSONResponse(rec, headers={"Cache-Control": "no-store"})

    return [
        # the New session form: the options, the suggested name, the spawn through the queue, its state
        Route("/api/spawn/options", owned(spawn_options)),
        Route("/api/spawn/suggest", owned(spawn_suggest)),
        Route("/api/spawn/status", owned(spawn_status)),
        Route("/api/spawn/item", owned(spawn_item)),
        Route("/api/spawn/projects", owned(spawn_projects)),
        Route("/api/spawn/project", owned(spawn_project_new), methods=["POST"]),
        Route("/api/spawn/project/job", owned(spawn_project_job)),
        Route("/api/spawn/project-list", owned(spawn_project_list), methods=["POST"]),
        Route("/api/spawn/project-agent", owned(spawn_project_agent), methods=["POST"]),
        Route("/api/spawn", owned(spawn_post), methods=["POST"]),
        Route("/api/start", owned(start_route), methods=["GET", "POST"]),
        Route("/api/wake", wake_post, methods=["POST"]),
    ]
