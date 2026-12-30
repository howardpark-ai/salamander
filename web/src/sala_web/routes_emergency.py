"""The emergency page: what the link opens, and the button (web/docs/spec/emergency-link.md; emergency.py issues and keeps).

  GET  /app-signin/link    a page with one button. The link's code is after its "#", which a browser never sends, so no log on the way holds it and a fetch of
                           the address alone uses nothing up; the page's script moves it into the form. Where the button works (emergency_button.py), the owner's
                           page also holds a single-use ticket, so the address alone, with no code, has a button to press.
  POST /app-signin/link    form `code`: a live code is used up and answered with the session cookie and a redirect to the app. With no code, where the button
                           works, form `press` (the ticket): the button.

  GET  /oauth2/callback    where Google sends the browser back when this server asked it who is there
                           (owner_signin.py). The ID token is after the "#"; the page's script posts it to the same
                           path.
  POST /oauth2/callback    form `id_token`: for the owner, the cookie __Host-sala_owner and a redirect to the button.

All are open to a request with no identity (signin_guard.ALLOWED). Whatever login a proxy puts in front of every path stays in front of these.
"""

from __future__ import annotations

import json
import logging
import time

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response
from starlette.routing import Route

from . import appgoogle, appsignin, emergency, emergency_button, owner, owner_signin
from . import pagetitle as PT
from .config import path_prefix

log = logging.getLogger("sala_web")

HEADERS = {**appsignin.HEADERS, "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}
PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">{head}
<style>body{font:16px/1.5 system-ui,sans-serif;margin:3rem 1rem;text-align:center}button{font:inherit;width:100%;max-width:20rem;min-height:3.5rem}</style>
<form method="post"><input type="hidden" name="code" id="code"><input type="hidden" name="press" id="press" value="{press}"><button id="go">Sign in</button></form>
<p id="none" hidden>The link's code is missing from the address. Open the whole link again.</p>
<script>
const code = location.hash.slice(1);
document.getElementById("code").value = code;
history.replaceState(null, "", location.pathname);
const signin = {signin};
if (!code && !document.getElementById("press").value) {
  document.getElementById("go").hidden = true;
  if (signin) location.replace(signin); else document.getElementById("none").hidden = false;
}
</script>
"""

CALLBACK = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\
{head}
<style>body{font:16px/1.5 system-ui,sans-serif;margin:3rem 1rem;text-align:center}</style>
<form method="post"><input type="hidden" name="id_token" id="token"></form>
<p id="none" hidden>Sign-in failed. <a href="{button}">Open the button again</a></p>
<script>
const token = new URLSearchParams(location.hash.slice(1)).get("id_token");
history.replaceState(null, "", location.pathname);
if (token) { document.getElementById("token").value = token; document.forms[0].submit(); }
else document.getElementById("none").hidden = false;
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
        return HTMLResponse(
            f'<!doctype html><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">{PT.head("Sign in")}'
                            f'<p>{text}</p><p><a href="{path_prefix()}{emergency.ROUTE}">Open the button again</a></p>', status_code=status, headers=HEADERS)

    async def view(request: Request) -> Response:
        if request.method in ("GET", "HEAD"):
            ticket = await run_in_threadpool(button.page_ticket, request) if button and request.method == "GET" else ""
            start = (await run_in_threadpool(button.sign_in, request)
                     if button and request.method == "GET" and not ticket else None)
            to = json.dumps(start[0] if start else "").replace("<", "\\u003c")
            headers = {**HEADERS, "Set-Cookie": start[1]} if start else HEADERS
            return HTMLResponse(PAGE.replace("{head}", PT.head("Sign in")).replace("{press}",
                ticket).replace("{signin}", to), headers=headers)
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

    async def callback(request: Request) -> Response:
        if request.method not in ("GET", "HEAD", "POST"):
            return PlainTextResponse("method not allowed", status_code=405, headers={**HEADERS, "Allow": "GET, POST"})
        if not (button and button.signin and button.signin.ready and await run_in_threadpool(button.enabled)):
            return PlainTextResponse("not found", status_code=404, headers=HEADERS)
        again = path_prefix() + emergency.ROUTE
        if request.method != "POST":
            return HTMLResponse(CALLBACK.replace("{head}", PT.head("Sign in")).replace("{button}", again),
                headers=HEADERS)

        def refused(why: str, status: int = 403) -> Response:
            log.warning("emergency sign-in with Google: refused: %s", why)
            return HTMLResponse(f'<!doctype html><meta charset="utf-8">'
                                f'<meta name="viewport" content="width=device-width, initial-scale=1">{PT.head(
                                    "Sign in")}'
                                f'<p>{appsignin.FAILED}</p><p><a href="{again}">Open the button again</a></p>',
                                status_code=status, headers=HEADERS)

        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
            return refused("sent by another site")
        form = await appsignin.form_of(request)
        email, why = await run_in_threadpool(button.signin.finish, request, form.get("id_token", ""))
        # only a refused post is counted, so strangers cannot shut the owner out
        if not email or email not in (owner.owners() or ()):
            if not others.allow(appsignin.client_of(request)):
                return refused("rate limit", 429)
            return refused(why or "not the owner's account")
        log.warning("emergency sign-in with Google: the owner, in one browser")
        resp = Response(status_code=303, headers={**HEADERS, "Location": again})
        resp.headers.append("set-cookie", owner_signin.set_cookie(
            owner_signin.COOKIE, button.signin.make_cookie(email), owner_signin.SESSION_S))
        resp.headers.append("set-cookie", owner_signin.set_cookie(owner_signin.TRY_COOKIE, "", 0))
        return resp

    methods = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    return [Route(emergency.ROUTE, view, methods=methods), Route(owner_signin.ROUTE, callback, methods=methods)]
