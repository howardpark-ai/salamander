"""A tiny stand-in for the board, served at /board-stub by the test server (conftest `served`): the pages a board has under its address, each a short HTML page with a
heading that names its path, links to the others and the home page's four anchors, so a test can tell which page a frame shows. Never the real board."""

from __future__ import annotations

import re
import time

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

BASE = "/board-stub"
ANCHORS = ["your-move", "agents-at-work", "queued-release", "waiting-list"]


# what the board lists at /fragment-routes.json: the pages the stub draws as a fragment for a shell, and the ones a shell frames whole; any other page is a full page only
PAGES = ["/", "/items/{id}", "/projects/{page}", "/items/{id}/brief", "/runners", "/closed", "/projects", "/canvas", "/audits", "/search", "/open"]
BOXES = ["/canvas/{n}"]
ROUTES_STATUS = 200                 # a test sets another to have a list that cannot be read
BARE = "/items/bare/brief"          # listed, and answered with its article alone, no fragment
MOVED = "state=old"                 # /open asked with this query is redirected to /open?state=mine
AWAY = "state=away"                 # /open asked with this query is redirected to a fragment outside the board's address
LEAKY = "/items/leaky"              # a fragment whose style holds the page-level rules a board's own page has (html, body, :root, bare tags, @media)
LOCKED = "/items/locked"            # a bare 401 for a request that asks for the fragment, as a signed-out board answers it
TALL = ["/open", "/closed", "/projects/alpha"]   # list pages long enough to scroll
AUDIT_ENABLED = True                # a test sets False: no audit is configured
AUDIT_STATUS = 200                  # a test sets 403: the reader is no admin
AWAY_NOW = False                    # a test sets True: /open is redirected as if asked with AWAY
SLOW = "slow=1"                     # a fragment asked with this query takes a while
AUDIT_ANSWER = (202, "audit cued", "text/plain")   # what POST /audit/now answers: status, body, content type
ROOT_LIST = False                   # a test with the board at the origin's root sets True: the list and the audit answer there too
ROOT_BOARD = "team"                 # with ROOT_LIST, the board's name at the origin's root: its account and list pages answer as a board with the `/` shell does (root_page)
OWN_NAME = ROOT_BOARD               # the board's name the count feed reports at the origin's root; "" leaves it out, as a board from before the feed named it
STALE = False                       # a test sets True: the account pages' header says its updated time is old
NAMED = ""                          # a test sets a board's name: the board under BASE answers at /<name>/... too, and a shell asking without the name is redirected there
AUDITS_ASKED = []                   # one entry per POST to /audit/now


LEAKY_CSS = (
    "*{box-sizing:border-box}html{background:#123456;scrollbar-gutter:stable}"
    "body{margin:0;padding:0 16px 64px 16px;background:#123456;color:#abcdef;font:15px/1.5 serif}"
    "main{max-width:920px;margin:0 auto}h1{font-size:20px}a{color:#fedcba}"
    ":root{--bg:#123456;--text:#abcdef;--ss-test:7px;color-scheme:light}"
    ":root[data-theme=dark]{--bg:#654321;--ss-test:9px;color-scheme:dark}"
    "@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--ss-test:9px}}"
    "@media(max-width:600px){body{padding:0 16px}}"
    "@font-face{font-family:ss-test-face;src:local(serif)}@keyframes ss-test-spin{to{opacity:.5}}"
)
# the layout rules a board page has (a page-level container, a centred main, a grid of cards): they must size the content in the shell, whose own rules name ids too
BOARD_CSS = ("html{container:page/inline-size}body{margin:0;padding:0 16px}main{max-width:920px;margin:0 auto}"
             ".cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;max-width:calc(100cqw - 40px)}")


# a plain GET form as the board's search filters are one: a box, and a chip that is a submit button with a name of its own. Its page is one the frame draws.
FORM = (f'<form id="find" action="{BASE}/search" method="get"><input type="search" name="q"><button type="submit">find</button>'
        '<button type="submit" id="chip" name="w" value="week">week</button></form>')


def fragment(path: str) -> str:
    """The content-only form the board gives a shell (header X-Sala-Shell): one wrapper, the page's main, and a boot that defines SSI_init (here it only counts its calls and
    wires the one button that asks the shell to go to another item)."""
    anchors = "".join(f'<h2 id="{a}">{a}</h2><div style="height:900px"></div>' for a in ANCHORS) if path == "/" else ""
    anchors += '<div style="height:2400px"></div>' if path in TALL else ""
    boot = ("(function(){window.SSI_nav=function(h,r){var e=new CustomEvent('ssi:navigate',{cancelable:true,detail:{href:h,replace:!!r}});"
            "document.dispatchEvent(e);return e.defaultPrevented};"
            "window.SSI_init=function(root){window.__ssi=(window.__ssi||0)+1;var b=root.querySelector('#nav-btn');"
            "if(b)b.onclick=function(){SSI_nav('" + BASE + "/items/b2')};"
            "root.querySelectorAll('.audit-run').forEach(function(a){a.onclick=function(){fetch('" + BASE + "/audit/now',{method:'POST'})}})}})()")
    # as on the board's Audits fragment, its cards carry two Audit now buttons of their own, wired by its script
    runs = "".join(f'<button type="button" class="audit-run" id="{i}">Audit now</button>' for i in ("audit-now", "audit-now-page")) if path == "/audits" else ""
    # ids the board's own pages carry: every one has the connection notice, and the search page its filter form, box and "more" link
    ids = '<div id="conn" hidden></div>' + ('<form id="se-form"><input id="se-query" type="hidden"></form><a id="se-more"></a>' if path == "/search" else "")
    style = f"<style data-ss-style>{LEAKY_CSS if path == LEAKY else BOARD_CSS}</style>" + ("<i id=\"ss-probe\"></i>" if path == LEAKY else "")
    return (f'<div data-ss-fragment="1" data-title="stub board {path}" data-lang="en" style="display:contents">{style}<main id="top"><h1 id="where">{path}</h1><div class="cards"><a>one</a><a>two</a><a>three</a></div>'
            f'<p><a id="to-item" href="{BASE}/items/a1">item</a> <a id="to-closed" href="{BASE}/closed">closed</a> <a id="to-home" href="{BASE}/">home</a> '
            f'<a id="to-canvas" href="{BASE}/canvas/7">canvas</a> '
            f'<a id="bad-hash" href="#%E0%A4%A">bad anchor</a> '
            f'<button id="nav-btn" type="button">next item</button></p>{FORM}{anchors}{runs}</main>{ids}<script data-ss-boot>{boot}</script></div>')


# the header the board draws on an account page, as a fragment has it (its title taken out), with the board's own rules for it
def account_header() -> str:
    return ('<style data-ss-style>header.top{position:sticky;top:0;margin:0 -16px 32px;padding:14px 16px 8px;border-bottom:2px solid #888;box-shadow:0 6px 14px -8px #000}'
            'header.top .hbar{display:flex}header.top.bare .hbar:not(:has(#rendered.old)){display:none}</style>'
            f'<header class="top bare">\n<div class="hbar"><p class="rline"><span id="rendered"{" class=\"old\"" if STALE else ""}>1m ago</span></p></div>\n\n\n</header>')


def root_page(request: Request) -> Response:
    """The board at the origin's root: under `/<name>` a list or account view is redirected, to `?board=<name>` or, for the account's own, to the plain address; `/projects` and `/canvas` are drawn for the
    server's own board alone: another board's name is 404 and no name goes to the home. The old `/landed` is moved to `/closed`."""
    path = request.url.path
    named = path.startswith(f"/{ROOT_BOARD}/")
    view = path[len(ROOT_BOARD) + 1:] if named else path
    if not ROOT_LIST:
        return Response(status_code=404)
    if named and view in ("/audits", "/runners"):
        return RedirectResponse(view, status_code=302)
    if named and view in ("/closed", "/projects", "/canvas", "/open"):
        return RedirectResponse(f"{view}?board={ROOT_BOARD}", status_code=302)
    if path == "/landed":
        return RedirectResponse("/closed", status_code=301)
    if view in ("/projects", "/canvas") and request.query_params.get("board") != ROOT_BOARD:
        if request.query_params.get("board"):
            return Response("not found", status_code=404, media_type="text/plain")
        return RedirectResponse(f"/{ROOT_BOARD}", status_code=302)
    html = fragment(view)
    return HTMLResponse(html.replace('<main id="top">', '<main id="top">' + account_header()) if view in ("/audits", "/runners") else html)


def page(request: Request) -> Response:
    path = (request.url.path[len(BASE):] if request.url.path.startswith(BASE) else request.url.path) or "/"
    if not request.url.path.startswith(BASE) and not (ROOT_LIST or request.url.path == "/elsewhere/open"):
        return Response(status_code=404)
    named = bool(NAMED) and (path == f"/{NAMED}" or path.startswith(f"/{NAMED}/"))
    if named:
        path = path[len(NAMED) + 1:] or "/"
    if path == "/open-counts.json":
        own = {"board": OWN_NAME} if OWN_NAME and not request.url.path.startswith(BASE) else {}
        return JSONResponse({"mine": 0, "active": 0, "release": 0, "waiting": 0, "total": 0, **own})
    if path == "/audit/status":
        if AUDIT_STATUS != 200:
            return Response("refused", status_code=AUDIT_STATUS, media_type="text/plain")
        return JSONResponse({"enabled": AUDIT_ENABLED, "running": False})
    if path == "/audit/now" and request.method == "POST":
        AUDITS_ASKED.append(path)
        status, body, kind = AUDIT_ANSWER
        return Response(body, status_code=status, media_type=kind)
    if path == "/fragment-routes.json":
        body = {"pages": [{"route": r, "fragment_url": r, "title": r} for r in PAGES], "boxes": [{"route": r, "box_url": r, "title": r} for r in BOXES]}
        return JSONResponse(body, status_code=ROUTES_STATUS)
    listed = any(re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", r), path) for r in PAGES)
    if request.headers.get("x-sala-shell") == "1" and (listed or path.startswith("/items/") or path == "/elsewhere/open"):
        if NAMED and not named:
            return RedirectResponse(f"{BASE}/{NAMED}{path.rstrip('/')}", status_code=302)
        if path == BARE:
            return HTMLResponse('<article class="bitem">brief</article>')
        if path == "/open" and request.url.query == MOVED:
            return RedirectResponse(f"{BASE}/open?state=mine", status_code=302)
        if request.url.query == SLOW:
            time.sleep(1.5)
        if path == "/open" and (request.url.query == AWAY or AWAY_NOW):
            return RedirectResponse("/elsewhere/open", status_code=302)
        if path == LOCKED:
            return Response(status_code=401, headers={"Cache-Control": "no-store", "Vary": "X-Sala-Shell"})
        return HTMLResponse(fragment(path), headers={"Vary": "X-Sala-Shell"})
    anchors = "".join(f'<h2 id="{a}">{a}</h2><div style="height:900px"></div>' for a in ANCHORS) if path == "/" else ""
    html = (f'<!doctype html><meta charset="utf-8"><title>stub board {path}</title><body style="margin:0;font:16px sans-serif">'
            f'<h1 id="where">{path}</h1><p><a id="to-closed" href="{BASE}/closed">closed</a> <a id="to-projects" href="{BASE}/projects">projects</a> '
            f'<a id="to-home" href="{BASE}/">home</a></p>{anchors}</body>')
    return HTMLResponse(html)


def add_board_stub(app) -> None:
    """The stub's routes, in front of the app's own (a path of the stub is no page of the app)."""
    if not hasattr(app, "router"):   # a test that wraps the app (a proxy in front) serves no board
        return
    for at in ("/fragment-routes.json", "/infra/{key}", "/audit/status", "/open-counts.json", "/elsewhere/open"):   # outside the board's folder: 404 unless a test asks (page)
        app.router.routes.insert(0, Route(at, page))
    for at in (f"/{ROOT_BOARD}", f"/{ROOT_BOARD}/{{rest:path}}", "/projects", "/canvas", "/closed", "/landed", "/audits", "/runners"):
        app.router.routes.insert(0, Route(at, root_page))
    app.router.routes.insert(0, Route(BASE, page))
    app.router.routes.insert(0, Route(BASE + "/{rest:path}", page, methods=["GET", "POST"]))
