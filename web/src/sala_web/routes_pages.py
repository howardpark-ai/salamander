"""The page routes, moved out of app.py's create_app: the root and each view's path, the redirects from /v3 and /old (addresses of before), the chat view's
address /chat and the full-size terminal page (GET /, /overview ... /harness, /list, /s/{name}, the /old and /v3 redirects, /terminal, /chat).

`routes(settings, owners, owned, _page)` takes the settings, the owner check, the owner-only wrapper and `_page`, the function that fills a page of
static/ in and answers it, which stays in create_app because it reads `STATIC` and the page versions at each request (tests patch `app.STATIC`
after the app is built). The route order in create_app is unchanged: app.py splats this list where the eleven Route lines were (18 routes, one of them written as a generator).
"""

from __future__ import annotations

from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from . import sessionref as SR
from . import sessions as S
from . import wheresight as WS
from .apphelpers import _read_prefs
from .config import chat_session, prefix_or
from .prefix_header import chat_root_prefix


def routes(settings, owners, owned, _page, prefs_path) -> list[Route]:
    async def index(request: Request, ui: str = "") -> Response:
        # ui "v3" (every view of the page): the page's <html data-ui> and its v3 script and style sheet
        # /?arg=<tmux session> was ttyd's own URL before sala-web took the host: keep those links working
        if "arg" in request.query_params:
            return RedirectResponse(prefix_or(settings.path_prefix) + "/terminal?" + request.scope["query_string"].decode("latin-1"), status_code=302)   # as sent: request.url is rebuilt from the decoded path, where a "?" or "#" of a name would cut the query off
        WS.note(request, settings)   # `sala where`: the box this visit came from (wheresight.py); background, throttled, never fails the page
        # every view's address serves this page. s/<name> and lane/<id> are a folder below the app's root, so the page's <base> climbs back up;
        # counted on the path as sent, where a %2F inside a name is no step
        sent = request.scope.get("raw_path") or request.url.path.encode()
        owner = await run_in_threadpool(owners.is_owner, request)   # owner.py: a page for any other account has no Advanced switch (data-owner="0")
        # a trusted proxy that serves /chat and /s/<name> at its own root sends X-Forwarded-Prefix and X-Forwarded-Chat-Root: 1: the assets and fetches stay under the prefix (base), and
        # the page's own addresses are the root's for those two paths (static/address.js, data-pages)
        pfx = chat_root_prefix(request)
        base = pfx + "/" if pfx else "../" * (sent.split(b"?")[0].count(b"/") - 1) or "./"
        return _page("index.html", base=base, ui=ui, owner=owner, pages=pfx or "")

    async def session_page(request: Request, ui: str = "") -> Response:
        # the route takes any rest, since a name may hold "/" (sent as %2F, decoded before routing)
        if not request.path_params["name"]:
            return Response("Not Found", status_code=404, media_type="text/plain")
        return await index(request, ui=ui)

    async def index_v3(request: Request) -> Response:
        return await index(request, ui="v3")

    def name_target(name: str) -> str | None:
        """Where a /s/<ref> goes with Advanced off, or None when it is the page: a session's name is never an address there (a name is renamed and reused).
        The chat session, by its name or an old one, is /chat; another session is /s/<its id>; a name the registry does not know is /chat. An id (the whole
        id, or a unique hex prefix) is the page itself."""
        rows = S.load_registry_rows(settings.sala_state_dir / "sessions.json")
        row = SR.find(rows, name)
        if row is None:
            return "chat"
        if SR.names_id(row["id"], name):
            return None
        mine = SR.find(rows, chat_session()) if chat_session() else None
        return "chat" if mine is not None and mine["id"] == row["id"] else "s/" + quote(row["id"], safe="")

    def redirect_to(request: Request, to: str, query: str = "") -> RedirectResponse:
        """A 302 to `to` ("chat", "s/<id>", "./"): relative to where the page was asked, or, from a trusted prefix, root-absolute for the two root pages
        and under the prefix for the rest."""
        pfx = chat_root_prefix(request)
        if pfx:
            to = "/" + to if to in ("chat",) or to.startswith("s/") else pfx + "/" if to == "./" else pfx + "/" + to
        else:
            sent = (request.scope.get("raw_path") or request.url.path.encode()).split(b"?")[0]   # as sent: a %2F inside a name is no step
            to = "../" * (sent.count(b"/") - 1) + to if to != "./" else to
        return RedirectResponse(to + ("?" + query if query else ""), status_code=302)

    async def session_page_v3(request: Request) -> Response:
        name = request.path_params["name"]
        if name and not await advanced_on(request):
            to = await run_in_threadpool(name_target, name)
            if to is not None:
                return redirect_to(request, to, request.scope["query_string"].decode("latin-1"))
        return await session_page(request, ui="v3")

    async def advanced_on(request: Request) -> bool:
        # the saved setting is the owner's (routes_prefs.py): any other account reads it as off
        if not await run_in_threadpool(owners.is_owner, request):
            return False
        return (await run_in_threadpool(_read_prefs, prefs_path))["v3Advanced"] is True

    async def to_root(request: Request) -> Response:
        # /v3 and /v3/<path> (the addresses the page had before it was served at the root) and /old and /old/<path> (an earlier page, since removed) are a 302
        # to the same path without the prefix, the query kept. Relative, like /chat below: the app may sit under a path prefix
        sent = (request.scope.get("raw_path") or request.url.path.encode()).split(b"?")[0]   # as sent: a %2F inside a name is no step
        up = "../" * (sent.count(b"/") - 1) or "./"
        rest = sent[1:].decode("latin-1").partition("/")[2]   # what follows the first segment, "v3" or "old"
        query = request.scope["query_string"].decode("latin-1")
        return RedirectResponse(up + rest + ("?" + query if query else ""), status_code=302)

    async def to_agents(request: Request) -> Response:
        # /list was the Session list; the Agents tab of the Overview has it all now. Relative, the query kept, like to_root
        query = request.scope["query_string"].decode("latin-1")
        return RedirectResponse("overview" + ("?" + query if query else ""), status_code=302)

    async def chat_page(request: Request) -> Response:
        # /chat is the chat session's chat view (the page reads the address "#chat", static/address.js); /s/<name> is the same session as a plain session view.
        # With no chat session set there is no chat view: the root (relative, so a path prefix is kept)
        if not chat_session():
            return redirect_to(request, "./")
        return await index(request, ui="v3")

    async def terminal_page(request: Request) -> Response:
        # the full-size terminal (the Shell drawer's "Open full size", and the /?arg= links of before): ttyd's page in a frame that fills the
        # window, so that the clipboard code (static/termclip.js) is on it; bare /tty/ in a tab has none. Under the same login as
        # "/" (the proxy sends only /tty to ttyd, everything else here), and ?arg=<tmux session> is read by the page, not here.
        WS.note(request, settings)
        return _page("terminal.html")

    return [
        Route("/", index_v3),
        *(Route(path, index_v3) for path in ("/overview", "/schedules", "/machines", "/usage", "/lane/{id}", "/new", "/side", "/search", "/harness")),
        Route("/list", to_agents),
        Route("/s/{name:path}", session_page_v3),
        # the addresses of before, /v3 and /old, an earlier page since removed: the same path without the prefix
        Route("/old", to_root),
        Route("/old/{rest:path}", to_root),
        Route("/v3", to_root),
        Route("/v3/{rest:path}", to_root),
        Route("/terminal", owned(terminal_page)),
        Route("/chat", chat_page),
    ]
