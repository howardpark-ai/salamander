"""The page the emergency link opens (web/readme/218-the-emergency-link.md; emergency.py issues and keeps).

  GET  /app-signin/link    a page with one button. The link's code is after its "#", which a browser never sends, so no log on the way holds it and a fetch of
                           the address alone uses nothing up; the page's script moves it into the form.
  POST /app-signin/link    form `code`: a live code is used up and answered with the session cookie and a redirect to the app.

Both are open to a request with no identity (signin_guard.ALLOWED). Whatever login a proxy puts in front of every path stays in front of these.
"""

from __future__ import annotations

import logging
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import appgoogle, appsignin, emergency
from .config import path_prefix

log = logging.getLogger("sala_web")

HEADERS = {**appsignin.HEADERS, "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}
PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Sign in · sala</title>
<form method="post"><input type="hidden" name="code" id="code"><button id="go">Sign in</button></form>
<p id="none" hidden>The link's code is missing from the address. Open the whole link again.</p>
<script>
const code = location.hash.slice(1);
document.getElementById("code").value = code;
history.replaceState(null, "", location.pathname);
if (!code) { document.getElementById("go").hidden = true; document.getElementById("none").hidden = false; }
</script>
"""


def routes(store: emergency.Store, clock=time.time) -> list[Route]:
    limit = appgoogle.Limiter(clock)      # 5 a minute for one client, 120 for the process, as the other open sign-in doors

    async def view(request: Request) -> Response:
        if request.method in ("GET", "HEAD"):
            return HTMLResponse(PAGE, headers=HEADERS)
        if request.method != "POST":
            return PlainTextResponse("method not allowed", status_code=405, headers={**HEADERS, "Allow": "GET, POST"})
        if not limit.allow(appsignin.client_of(request)):
            log.info("emergency sign-in: refused: rate limit")
            return PlainTextResponse("too many attempts", status_code=429, headers=HEADERS)
        form = await appsignin.form_of(request)
        try:
            session = await run_in_threadpool(store.redeem, form.get("code", ""))
        except OSError as e:
            log.warning("emergency sign-in: the store cannot be written (%s)", type(e).__name__)
            return PlainTextResponse(appsignin.FAILED, status_code=400, headers=HEADERS)
        if not session:
            log.info("emergency sign-in: refused: no such live link")
            return PlainTextResponse(appsignin.FAILED, status_code=400, headers=HEADERS)
        log.warning("emergency sign-in: a link was used, one browser is signed in")
        return Response(status_code=303, headers={**HEADERS, "Location": path_prefix() + "/", "Set-Cookie":
                        f"{emergency.COOKIE}={session}; Secure; HttpOnly; Path=/; SameSite=Lax; {appsignin.COOKIE_AGE_ATTR}={emergency.SESSION_S}"})

    return [Route(emergency.ROUTE, view, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])]
