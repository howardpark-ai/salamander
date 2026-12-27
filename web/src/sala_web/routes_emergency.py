"""The emergency page: what the link opens, and the button (web/docs/spec/emergency-link.md; emergency.py issues and keeps).

  GET  /app-signin/link    a page with one button. The link's code is after its "#", which a browser never sends, so no log on the way holds it and a fetch of
                           the address alone uses nothing up; the page's script moves it into the form. Where the button works (emergency_button.py), the owner's
                           page also holds a single-use ticket, so the address alone, with no code, has a button to press.
  POST /app-signin/link    form `code`: a live code is used up and answered with the session cookie and a redirect to the app. With no code, where the button
                           works, form `press` (the ticket): the button.

Both are open to a request with no identity (signin_guard.ALLOWED). Whatever login a proxy puts in front of every path stays in front of these.
"""

from __future__ import annotations

import logging
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import appgoogle, appsignin, emergency, emergency_button
from .config import path_prefix

log = logging.getLogger("sala_web")

HEADERS = {**appsignin.HEADERS, "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}
PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Sign in · sala</title>
<style>body{font:16px/1.5 system-ui,sans-serif;margin:3rem 1rem;text-align:center}button{font:inherit;width:100%;max-width:20rem;min-height:3.5rem}</style>
<form method="post"><input type="hidden" name="code" id="code"><input type="hidden" name="press" id="press" value="{press}"><button id="go">Sign in</button></form>
<p id="none" hidden>The link's code is missing from the address. Open the whole link again.</p>
<script>
const code = location.hash.slice(1);
document.getElementById("code").value = code;
history.replaceState(null, "", location.pathname);
if (!code && !document.getElementById("press").value) { document.getElementById("go").hidden = true; document.getElementById("none").hidden = false; }
</script>
"""


REFUSALS = {                              # what the owner is told when the button does not open
    "limit": (429, "Too many tries. Wait 10 minutes."),
    "ticket": (400, "This page is old. Open it again and press Sign in."),
    "no": (403, "The sign-in check last said no for this account, so this button stays shut."),
    "answers": (409, "The board server is answering: sign in the normal way."),
    "busy": (409, "Another browser is signed in this way. It ends within an hour."),
}


def _signed_in(session: str | None) -> Response:
    """To the app, with the session's cookie when there is a new one."""
    headers = {**HEADERS, "Location": path_prefix() + "/"}
    if session:
        headers["Set-Cookie"] = f"{emergency.COOKIE}={session}; Secure; HttpOnly; Path=/; SameSite=Lax; {appsignin.COOKIE_AGE_ATTR}={emergency.SESSION_S}"
    return Response(status_code=303, headers=headers)


def routes(store: emergency.Store, button: emergency_button.Button | None = None, clock=time.time) -> list[Route]:
    limit = appgoogle.Limiter(clock)      # 5 a minute for one client, 120 for the process, as the other open sign-in doors
    others = appgoogle.Limiter(clock)     # the same for presses of the button that are not the owner's; the owner's are counted in the store

    async def pressed(request: Request, ticket: str) -> Response:
        try:
            word, session = await run_in_threadpool(button.press, request, ticket, lambda: others.allow(appsignin.client_of(request)))
        except OSError as e:
            log.warning("emergency button: the store cannot be written (%s)", type(e).__name__)
            return PlainTextResponse(appsignin.FAILED, status_code=400, headers=HEADERS)
        if word in ("opened", "already"):
            return _signed_in(session)
        if word not in REFUSALS:              # not the owner, or sent by another site: told nothing
            return PlainTextResponse(appsignin.FAILED, status_code=403, headers=HEADERS)
        status, text = REFUSALS[word]
        return HTMLResponse(f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Sign in · sala</title>'
                            f'<p>{text}</p><p><a href="{path_prefix()}{emergency.ROUTE}">Open the button again</a></p>', status_code=status, headers=HEADERS)

    async def view(request: Request) -> Response:
        if request.method in ("GET", "HEAD"):
            ticket = await run_in_threadpool(button.page_ticket, request) if button and request.method == "GET" else ""
            return HTMLResponse(PAGE.replace("{press}", ticket), headers=HEADERS)
        if request.method != "POST":
            return PlainTextResponse("method not allowed", status_code=405, headers={**HEADERS, "Allow": "GET, POST"})
        form = await appsignin.form_of(request)
        if button and not form.get("code") and await run_in_threadpool(button.enabled):
            return await pressed(request, form.get("press", ""))
        if not limit.allow(appsignin.client_of(request)):
            log.info("emergency sign-in: refused: rate limit")
            return PlainTextResponse("too many attempts", status_code=429, headers=HEADERS)
        try:
            session = await run_in_threadpool(store.redeem, form.get("code", ""))
        except OSError as e:
            log.warning("emergency sign-in: the store cannot be written (%s)", type(e).__name__)
            return PlainTextResponse(appsignin.FAILED, status_code=400, headers=HEADERS)
        if not session:
            log.info("emergency sign-in: refused: no such live link")
            return PlainTextResponse(appsignin.FAILED, status_code=400, headers=HEADERS)
        log.warning("emergency sign-in: a link was used, one browser is signed in")
        if button:
            await run_in_threadpool(button.tick)      # the watcher knows the session before a sign-out can end it
        return _signed_in(session)

    return [Route(emergency.ROUTE, view, methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])]
