"""The login card's routes: GET /api/s/{pid:int}/logincard and POST .../logincard/open, .../code, .../rearm (docs/stuck-question-recovery.md, *A login card*).

`routes(st, settings, session, own_pane, owned)` takes the shared state as `st`; `session` and `own_pane` are create_app's helpers, `owned` its owner-only
wrapper (a request that is not the signed-in owner's gets 403 and the handler does not run). The state, the one-use link and the typing into the pane
are contrib/login-card.py's: each route runs it as a short subprocess and returns its answer. The page gets the link once, from `open`, in the response
body of that one request; no route lists it, no log line holds it (`logged` writes the path, the status and the error word, never a body), and the code
the owner pastes goes to the script on its stdin, is typed into the pane once and is not kept. Off unless SALA_LOGIN_CARD is on (sala's config or environment).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .apphelpers import _cross_origin, _err, logged
from .config import card_on, sala_setting

TIMEOUT = 25
WORDS = {"off": 404, "none": 404, "used": 409, "expired": 410, "stale": 409, "notopened": 409, "gone": 409, "badcode": 400}


def _script() -> Path | None:
    for p in (Path(__file__).resolve().parents[3] / "contrib" / "login-card.py", Path.home() / "salamander" / "contrib" / "login-card.py"):
        if p.is_file():
            return p
    return None


def _env(settings) -> dict[str, str]:
    env = dict(os.environ)
    env["SALA_LOGIN_CARD"] = sala_setting("SALA_LOGIN_CARD", "off")
    for name in ("SALA_LOGIN_TTL", "SALA_LOGIN_RESUME_TEXT"):
        v = sala_setting(name)
        if v:
            env[name] = v
    try:
        env["SALA_STATE_DIR"] = str(settings.sala_state_dir)
    except Exception:
        pass
    if settings.tmux_socket_name:
        env["SALA_WEB_TMUX_SOCKET"] = settings.tmux_socket_name
    return env


async def _run(settings, *args: str, stdin: bytes | None = None) -> tuple[int, str]:
    script = _script()
    if script is None:
        return 3, "off"
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-S", str(script), *args, env=_env(settings), stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(stdin), timeout=TIMEOUT)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 3, "gone"
    return proc.returncode or 0, out.decode(errors="replace").strip()


async def card_doc(settings, name: str) -> dict:
    """GET .../logincard's answer for the session `name`, the card being on."""
    code, out = await _run(settings, "show", name)
    try:
        body = json.loads(out) if code == 0 else {"card": None}
    except ValueError:
        body = {"card": None}
    return body if isinstance(body, dict) else {"card": None}


def routes(st, settings, session, own_pane, owned) -> list[Route]:
    async def target(request: Request):
        """(session name, pane) of the session the request names, or an error response."""
        s = session(request)
        if not s:
            return None, None, _err(404, "no live session with that pid")
        pane = await own_pane(s)
        if not pane:
            return None, None, _err(404, "the session has no pane of its own")
        return s.name, pane, None

    async def get_card(request: Request) -> Response:
        s = session(request)
        if not s:
            return _err(404, "no live session with that pid")
        if not card_on("SALA_LOGIN_CARD"):
            return JSONResponse({"card": None}, headers={"Cache-Control": "no-store"})   # off: no process is started for it
        return JSONResponse(await card_doc(settings, s.name), headers={"Cache-Control": "no-store"})

    async def post_verb(request: Request, verb: str) -> Response:
        if _cross_origin(request):
            return _err(403, "cross-origin request refused")
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return _err(415, "the login card takes application/json")
        name, pane, bad = await target(request)
        if bad is not None:
            return bad
        stdin = None
        if verb == "code":
            try:
                body = await request.json()
            except ValueError:
                return _err(400, "body must be JSON")
            code = body.get("code") if isinstance(body, dict) else None
            if not isinstance(code, str):
                return _err(400, "code must be the text the sign-in page showed")
            stdin = code.encode()
        rc, out = await _run(settings, verb, name, pane, stdin=stdin)
        word = out.splitlines()[0] if out else ""
        if rc == 0:
            # `open` prints the link; it goes to this one response and nowhere else. The other verbs print a status word.
            return JSONResponse({"ok": True, "url": word} if verb == "open" else {"ok": True, "state": word}, headers={"Cache-Control": "no-store"})
        word = word if word in WORDS else "gone"
        return _err(WORDS[word], word, reason=word)

    async def open_link(request: Request) -> Response:
        return await post_verb(request, "open")

    async def send_code(request: Request) -> Response:
        return await post_verb(request, "code")

    async def rearm(request: Request) -> Response:
        return await post_verb(request, "rearm")

    base = "/api/s/{pid:int}/logincard"
    return [
        Route(base, owned(get_card), methods=["GET"]),
        Route(base + "/open", logged("logincard", owned(open_link)), methods=["POST"]),
        Route(base + "/code", logged("logincard", owned(send_code)), methods=["POST"]),
        Route(base + "/rearm", logged("logincard", owned(rearm)), methods=["POST"]),
    ]
