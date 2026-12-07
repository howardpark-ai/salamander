"""The page routes, moved out of app.py's create_app: the root and each view's path (v3), the old page under /old/, the redirects from /v3 and
/old, the chat view's address /chat and the full-size terminal page (GET /, /overview ... /list, /s/{name}, /old..., /v3..., /terminal, /chat).

`routes(settings, owners, owned, _page)` takes the settings, the owner check, the owner-only wrapper and `_page`, the function that fills a page of
static/ in and answers it, which stays in create_app because it reads `STATIC` and the page versions at each request (tests patch `app.STATIC`
after the app is built). The route order in create_app is unchanged: app.py splats this list where the eleven Route lines were (28 routes, two of them written as generators).
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from . import wheresight as WS
from .config import chat_session


def routes(settings, owners, owned, _page) -> list[Route]:
    async def index(request: Request, ui: str = "") -> Response:
        # ui "v3" or "old": the same page at /v3 and /v3/<view>, and at /old/ and /old/<view> (<html data-ui>; static/address.js puts the prefix in front of
        # every view's path; "v3" adds the v3 script and style sheet)
        # /?arg=<tmux session> was ttyd's own URL before sala-web took the host: keep those links working
        if "arg" in request.query_params:
            return RedirectResponse("/terminal?" + request.scope["query_string"].decode("latin-1"), status_code=302)   # as sent: request.url is rebuilt from the decoded path, where a "?" or "#" of a name would cut the query off
        WS.note(request, settings)   # `sala where`: the box this visit came from (wheresight.py); background, throttled, never fails the page
        # every view's address serves this page. s/<name> and lane/<id> are a folder below the app's root, so the page's <base> climbs back up;
        # counted on the path as sent, where a %2F inside a name is no step
        sent = request.scope.get("raw_path") or request.url.path.encode()
        owner = await run_in_threadpool(owners.is_owner, request)   # owner.py: a page for any other account has no Advanced switch (data-owner="0")
        return _page("index.html", base="../" * (sent.split(b"?")[0].count(b"/") - 1) or "./", ui=ui, owner=owner)

    async def session_page(request: Request, ui: str = "") -> Response:
        # the route takes any rest, since a name may hold "/" (sent as %2F, decoded before routing)
        if not request.path_params["name"]:
            return Response("Not Found", status_code=404, media_type="text/plain")
        return await index(request, ui=ui)

    async def index_v3(request: Request) -> Response:
        return await index(request, ui="v3")

    async def session_page_v3(request: Request) -> Response:
        return await session_page(request, ui="v3")

    async def index_old(request: Request) -> Response:
        return await index(request, ui="old")

    async def session_page_old(request: Request) -> Response:
        return await session_page(request, ui="old")

    async def old_root(request: Request) -> Response:
        # the old page's views are /old/<view>, so its root is the address with the slash (relative: the app may sit under a path prefix)
        return RedirectResponse("old/", status_code=302)

    async def to_root(request: Request) -> Response:
        # /v3 and /v3/<path> (the addresses the v3 page had before it was served at the root) are a 302 to the same path without the prefix, the query kept.
        # Relative, like /chat below: the app may sit under a path prefix
        sent = (request.scope.get("raw_path") or request.url.path.encode()).split(b"?")[0]   # as sent: a %2F inside a name is no step
        up = "../" * (sent.count(b"/") - 1) or "./"
        rest = sent[1:].decode("latin-1").removeprefix("v3").removeprefix("/")
        query = request.scope["query_string"].decode("latin-1")
        return RedirectResponse(up + rest + ("?" + query if query else ""), status_code=302)

    async def chat_page(request: Request) -> Response:
        # /chat is the chat session's chat view (the page reads the address "#chat", static/address.js); /s/<name> is the same session as a plain session view.
        # With no chat session set there is no chat view: the root (relative, so a path prefix is kept)
        if not chat_session():
            return RedirectResponse("./", status_code=302)
        return await index(request, ui="v3")

    async def terminal_page(request: Request) -> Response:
        # the full-size terminal (the Shell drawer's "Open full size", the old /?arg= links): ttyd's page in a frame that fills the
        # window, so that the clipboard code (static/termclip.js) is on it; bare /tty/ in a tab has none. Under the same login as
        # "/" (the proxy sends only /tty to ttyd, everything else here), and ?arg=<tmux session> is read by the page, not here.
        WS.note(request, settings)
        return _page("terminal.html")

    return [
        Route("/", index_v3),
        *(Route(path, index_v3) for path in ("/overview", "/schedules", "/machines", "/usage", "/lane/{id}", "/new", "/side", "/search", "/harness", "/list")),
        Route("/s/{name:path}", session_page_v3),
        # the old page: the same views under /old/ (static/address.js reads <html data-ui="old"> and puts "old/" in front of every view's path)
        Route("/old", old_root),
        Route("/old/", owned(index_old)),
        *(Route("/old" + path, owned(index_old)) for path in ("/overview", "/schedules", "/machines", "/usage", "/lane/{id}", "/new", "/side", "/search", "/harness")),
        Route("/old/s/{name:path}", owned(session_page_old)),
        # the same views under /v3 (static/address.js reads <html data-ui> and puts "v3/" in front of every view's path)
        # the bare /v3 is this same page for every launch; the page opens its default view (static/address.js fallback: the chat view when a chat
        # session is set, else the Overview) by rewriting the address in place, so a saved view (the phone's last one) can still win. No redirect here.
        Route("/v3", to_root),
        Route("/v3/{rest:path}", to_root),
        Route("/terminal", owned(terminal_page)),
        Route("/chat", chat_page),
    ]
