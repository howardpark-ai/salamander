"""The page routes, moved out of app.py's create_app: the root and each view's path, the redirects from /v3 and /old (addresses of before), the chat view's
address /chat and the full-size terminal page (GET /, /overview ... /harness, /list, /s/{name}, the /old and /v3 redirects, /terminal, /chat).

`routes(settings, owners, owned, _page, ...)` takes the settings, the owner check, the owner-only wrapper and `_page`, the function that fills a page of
static/ in and answers it, which stays in create_app because it reads `STATIC` and the page versions at each request (tests patch `app.STATIC`
after the app is built). The route order in create_app is unchanged: app.py splats this list where the eleven Route lines were (18 routes, one of them written as a generator).
"""

from __future__ import annotations

import hashlib
import re
from html import escape
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection, Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Match, Route

from . import applinks as AL
from . import first_rows
from . import pagetitle as PT
from . import peers as PR
from . import sessionref as SR
from . import sessions as S
from . import wheresight as WS
from .apphelpers import _read_prefs
from .config import chat_session, on_stackshot, prefix_or
from .prefix_header import chat_root_prefix, shell_prefix

# The pages at the root of the address (prefix_header.chat_root_prefix): the first segment of each page's address there. "find" is the search page,
# /search being the board's at the root; _NEW_NAMES is what an older name of a page under the app's root moved to.
_AT_ROOT = frozenset(("chat", "s", "agents", "overview", "machines", "usage", "lane", "jobs", "new", "side", "find", "harness", "board"))
_NEW_NAMES = {"search": "find", "list": "agents", "schedules": "jobs"}
_LINK = re.compile(r'(<a\b[^>]*?\shref=")([^"#?:]+)"')


_LATE = re.compile(r'<script src="([^"]+)" data-late(?:="(en|ko)")?></script>')


def late_scripts(html: str, late: bool, lang: str) -> str:
    """The page's data-late scripts: as they are written everywhere else, and on a page drawn before them (`late`) as text/late, which the browser neither
    fetches nor runs until app.js asks (SalaLate). data-late="en" is late on an English page only, data-late="ko" on a Korean one."""
    def tag(m: re.Match) -> str:
        if late and m[2] in (None, lang):
            return f'<script type="text/late" data-src="{m[1]}"></script>'
        return f'<script src="{m[1]}"></script>'
    return _LATE.sub(tag, html)


def who_mark(email: str) -> str:
    """A hash of the signed-in address alone, on the page and on every api/ answer, so a tab can tell the sign-in
    changed under it."""
    return hashlib.sha256(f"sala-who|{email.lower()}".encode()).hexdigest()[:24]


class NameWho:
    """ASGI middleware: an api/ answer to a request that names an account carries x-sala-who (static/lastview.js)."""

    def __init__(self, app, email_of):
        self.app = app
        self.email_of = email_of

    async def __call__(self, scope, receive, send):
        email = None
        if scope["type"] == "http" and "/api/" in scope["path"]:
            email = await run_in_threadpool(self.email_of, HTTPConnection(scope))
        if not email:
            await self.app(scope, receive, send)
            return

        async def named(message):
            if message["type"] == "http.response.start":
                mark = (b"x-sala-who", who_mark(email).encode())
                message = {**message, "headers": [*message.get("headers", []), mark]}
            await send(message)

        await self.app(scope, receive, named)


def viewer_attr(email: str | None, owner: bool, admin: bool) -> str:
    """The mark of whose page this is, for what the browser keeps of it (static/lastview.js): a hash of the signed-in
    address and what it may see. None where the request names no account, and then the page keeps nothing."""
    if not email:
        return ""
    seen = hashlib.sha256(f"sala-view|{email.lower()}|{owner:d}{admin:d}".encode()).hexdigest()[:24]
    return f' data-viewer="{seen}" data-who="{who_mark(email)}"'


def root_address(rest: str) -> str | None:
    """The address at the root for `rest`, a path under the app's root: "" is the chat, or the Overview with no chat session. None for what is no page,
    or stays under the prefix (the terminal)."""
    if not rest:
        return "/chat" if chat_session() else "/overview"
    head, slash, tail = rest.partition("/")
    head = _NEW_NAMES.get(head, head)
    return "/" + head + slash + tail if head in _AT_ROOT else None


def links_at_root(html: str) -> str:
    """The served page's links to its own pages, as addresses at the root: the page's <base> stays the app's root, where "overview" would land."""
    def moved_link(m: re.Match) -> str:
        to = root_address(m[2])
        return m[0] if to is None else m[1] + to + '"'
    return _LINK.sub(moved_link, html)


def moved(request: Request, rest: str) -> Response | None:
    """With the pages at the root: the permanent redirect from `rest` under the app's root to the page's address there; None when nothing moves.
    Not stored by the browser, so the front server's switch can go back."""
    to = root_address(rest) if chat_root_prefix(request) else None
    if to is None:
        return None
    query = request.scope["query_string"].decode("latin-1")   # as sent
    return RedirectResponse(to + ("?" + query if query else ""), status_code=301, headers={"Cache-Control": "no-store"})


def shell_address(query: str) -> str:
    """The terminal page's address beside the site's other pages, for the query as sent. `arg` is always in it: without
    one `/shell` is the front server's own."""
    if not any(p == "arg" or p.startswith("arg=") for p in query.split("&")):
        query = "arg=" + ("&" + query if query else "")
    return "/shell?" + query


class _RootOnly(Route):
    """A page address that is one only with the pages at the root: for any other request there is no such route."""
    served = staticmethod(chat_root_prefix)
    def matches(self, scope):
        match, child = super().matches(scope)
        if match is not Match.NONE and not self.served(HTTPConnection(scope)):
            return Match.NONE, {}
        return match, child


class _ShellOnly(_RootOnly):
    """`/shell`: a page only where the front server says it routes that address here."""
    served = staticmethod(shell_prefix)


def routes(settings, owners, owned, _page, prefs_path, lane_names, static) -> list[Route]:
    registry = settings.sala_state_dir / "sessions.json"

    def page_name(request: Request, owner: bool) -> PT.Name:
        path, root = request.scope["path"], request.scope.get("root_path", "")
        advanced = owner and _read_prefs(prefs_path)["v3Advanced"] is True
        return PT.page(path.removeprefix(root), request.scope["query_string"].decode("latin-1"), owner=owner, advanced=advanced, registry=registry, lanes=lane_names.known())

    async def index(request: Request, ui: str = "") -> Response:
        # ui "v3" (every view of the page): the page's <html data-ui> and its v3 script and style sheet
        # /?arg=<tmux session> was ttyd's own URL before sala-web took the host: keep those links working
        if "arg" in request.query_params and request.scope["path"].removeprefix(request.scope.get("root_path",
            "")) != "/shell":
            # as sent: request.url is rebuilt from the decoded path, where a "?" or "#" of a name would cut the query
            # off
            query = request.scope["query_string"].decode("latin-1")
            return RedirectResponse(shell_address(query) if shell_prefix(request) else prefix_or(
                settings.path_prefix) + "/terminal?" + query, status_code=302)
        WS.note(request, settings)   # `sala where`: the box this visit came from (wheresight.py); background, throttled, never fails the page
        # every view's address serves this page. s/<name> and lane/<id> are a folder below the app's root, so the page's <base> climbs back up;
        # counted on the path as sent, where a %2F inside a name is no step
        sent = request.scope.get("raw_path") or request.url.path.encode()
        owner = await run_in_threadpool(owners.is_owner, request)   # owner.py: a page for any other account has no Advanced switch (data-owner="0")
        admin = await run_in_threadpool(owners.is_admin, request)   # data-admin="0": no Machines, Usage or Runners entry (access.ADMIN is the refusal)
        attrs = AL.boards_attr(request.headers.get("user-agent", ""), settings.home_board, settings.stackshot_web) if owner else ""
        # peers.js asks for other machines' rows only on a page that says there are some and this account may see them
        if await run_in_threadpool(lambda: bool(PR.configured()) and PR.may_see(owners, request)):
            attrs += ' data-peers="1"'
        attrs += viewer_attr(await run_in_threadpool(owners.email_of, request), owner, admin)
        pfx = chat_root_prefix(request)
        if shell_prefix(request):   # app.js shows the terminal page as a view of this page, at /shell?arg=
            attrs += ' data-shell="1"'
        # the Overview and Jobs views are drawn without the composer and the markdown libraries (late_scripts)
        view = request.scope["path"].removeprefix(request.scope.get("root_path", "")).strip("/")
        late = view.split("/")[0] in ("overview", "agents", "jobs")
        title = await run_in_threadpool(page_name, request, owner)
        home = settings.home_board if owner else ""
        title, board = await run_in_threadpool(PT.of_board, title, view,
            request.scope["query_string"].decode("latin-1"), home)
        if home and await run_in_threadpool(on_stackshot):   # app.js names a board page's board with it
            attrs += f' data-home-board="{escape(home)}"'
        if pfx:   # the page is at the root of the address, outside the app's root: <base> names the root itself, so assets and the API stay under it
            page = _page("index.html", base=pfx + "/", ui=ui, owner=owner, pages=True, attrs=attrs, title=title,
                late=late, admin=admin, title_board=board)
        else:
            page = _page("index.html", base="../" * (sent.split(b"?")[0].count(b"/") - 1) or "./", ui=ui, owner=owner,
                attrs=attrs, title=title, late=late, admin=admin, title_board=board)
        # the two list views draw their first rows before the other scripts (first_rows.py); with Advanced off the Overview has no table of rows
        if owner and view in ("agents", "jobs"):
            advanced = (await run_in_threadpool(_read_prefs, prefs_path))["v3Advanced"] is True
            if advanced or view == "jobs":   # "overview" names the pane the Agents rows are drawn in
                return await run_in_threadpool(first_rows.response, static(), page, "overview" if view == "agents" else view, advanced, request.headers)
        return page

    async def session_page(request: Request, ui: str = "") -> Response:
        # the route takes any rest, since a name may hold "/" (sent as %2F, decoded before routing)
        if not request.path_params["name"]:
            return Response("Not Found", status_code=404, media_type="text/plain")
        return await index(request, ui=ui)

    async def index_v3(request: Request) -> Response:
        return await index(request, ui="v3")

    async def root_page(request: Request) -> Response:
        # the app's root: with the pages at the root of the address it is the chat's address now (the ?arg= links keep their own redirect)
        return (None if "arg" in request.query_params else moved(request, "")) or await index_v3(request)

    async def search_page(request: Request) -> Response:
        return moved(request, "search") or await index_v3(request)

    def name_target(name: str) -> str | None:
        """Where a /s/<ref> goes with Advanced off, or None when it is the page: a session's name is never an address there (a name is renamed and reused).
        The chat session, by its name or an old one, is /chat; another session is /s/<its id>; a name the registry does not know is /chat. An id (the whole
        id, or a unique hex prefix) is the page itself."""
        # another machine's session (peers.py): its key is the address, there is no id here to send it to
        if name.startswith("peer:"):
            return None
        rows = S.load_registry_rows(settings.sala_state_dir / "sessions.json")
        row = SR.find(rows, name)
        if row is None:
            return "chat"
        if SR.names_id(row["id"], name):
            return None
        mine = SR.find(rows, chat_session()) if chat_session() else None
        return "chat" if mine is not None and mine["id"] == row["id"] else "s/" + quote(row["id"], safe="")

    async def session_page_v3(request: Request) -> Response:
        name = request.path_params["name"]
        if name and not await advanced_on(request):
            to = await run_in_threadpool(name_target, name)
            if to is not None:
                sent = (request.scope.get("raw_path") or request.url.path.encode()).split(b"?")[0]   # as sent: a %2F inside a name is no step
                query = request.scope["query_string"].decode("latin-1")
                return RedirectResponse("../" * (sent.count(b"/") - 1) + to + ("?" + query if query else ""), status_code=302)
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
        return moved(request, rest) or RedirectResponse(up + rest + ("?" + query if query else ""), status_code=302)

    async def to_agents(request: Request) -> Response:
        # /list was the Session list; the Agents page has it all now. Relative, the query kept, like to_root
        query = request.scope["query_string"].decode("latin-1")
        return moved(request, "list") or RedirectResponse("agents" + ("?" + query if query else ""), status_code=302)

    async def to_jobs(request: Request) -> Response:
        # /schedules was the Overview's Schedules tab; the Jobs page lists those jobs now. Relative, the query kept, like to_agents
        query = request.scope["query_string"].decode("latin-1")
        return moved(request, "schedules") or RedirectResponse("jobs" + ("?" + query if query else ""), status_code=302)

    async def chat_page(request: Request) -> Response:
        # /chat is the chat session's chat view (the page reads the address "#chat", static/address.js); /s/<name> is the same session as a plain session view.
        # With no chat session set there is no chat view: the root (relative, so a path prefix is kept). A front server that serves the pages at the
        # root of its address and answers its own "/" with the chat sends this answer somewhere else
        if not chat_session():
            return RedirectResponse("./", status_code=302)
        return await index(request, ui="v3")

    async def terminal_page(request: Request) -> Response:
        # the full-size terminal (the Shell drawer's "Open full size", and the /?arg= links of before): ttyd's page in a frame that fills the
        # window, so that the clipboard code (static/termclip.js) is on it; bare /tty/ in a tab has none. Under the same login as
        # "/" (the proxy sends only /tty to ttyd, everything else here), and ?arg=<tmux session> is read by the page, not here.
        # `framed=1`: the frame of the /shell view (app.js showTermPage), which has the menu and the top around it, so
        # the page draws neither
        framed = request.query_params.get("framed") == "1"
        # the page's address is /shell now; not stored by the browser, like `moved`
        if not framed and shell_prefix(request):
            return RedirectResponse(shell_address(request.scope["query_string"].decode("latin-1")), status_code=301,
                headers={"Cache-Control": "no-store"})
        WS.note(request, settings)
        name = request.query_params.get("arg") or ("ui.hdr.terminal", {})   # the owner's route: the session it names is his to see
        admin = await run_in_threadpool(owners.is_admin, request)   # its fixed rail has the Machines and Usage links
        # the frame stays under the app's root; its links to the pages move
        return _page("terminal.html", pages=bool(chat_root_prefix(request)), title=name, admin=admin,
            attrs=' data-framed="1"' if framed else "")

    return [
        Route("/", root_page),
        *(Route(path, index_v3) for path in ("/agents", "/overview", "/machines", "/usage", "/lane/{id}", "/jobs/{name}", "/jobs/{name}/on/{machine}", "/new", "/side", "/harness", "/board", "/jobs")),
        Route("/search", search_page),
        _RootOnly("/find", index_v3),
        Route("/list", to_agents),
        Route("/schedules", to_jobs),
        Route("/s/{name:path}", session_page_v3),
        # the addresses of before, /v3 and /old, an earlier page since removed: the same path without the prefix
        Route("/old", to_root),
        Route("/old/{rest:path}", to_root),
        Route("/v3", to_root),
        Route("/v3/{rest:path}", to_root),
        Route("/terminal", owned(terminal_page)),
        _ShellOnly("/shell", owned(index_v3)),
        Route("/chat", chat_page),
    ]
