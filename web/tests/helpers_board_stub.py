"""A tiny stand-in for the board, served at /board-stub by the test server (conftest `served`): the pages a board has under its address, each a short HTML page with a
heading that names its path, links to the others and the home page's four anchors, so a test can tell which page a frame shows. Never the real board."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

BASE = "/board-stub"
ANCHORS = ["your-move", "agents-at-work", "queued-release", "waiting-list"]


FRAGMENT_PATHS = ("/", "/items/")   # the pages the stub draws as a fragment for a shell (the home and an item page); the others are full pages only
LOCKED = "/items/locked"            # a bare 401 for a request that asks for the fragment, as a signed-out board answers it


def fragment(path: str) -> str:
    """The content-only form the board gives a shell (header X-Sala-Shell): one wrapper, the page's main, and a boot that defines SSI_init (here it only counts its calls and
    wires the one button that asks the shell to go to another item)."""
    anchors = "".join(f'<h2 id="{a}">{a}</h2><div style="height:900px"></div>' for a in ANCHORS) if path == "/" else ""
    boot = ("(function(){window.SSI_nav=function(h,r){var e=new CustomEvent('ssi:navigate',{cancelable:true,detail:{href:h,replace:!!r}});"
            "document.dispatchEvent(e);return e.defaultPrevented};"
            "window.SSI_init=function(root){window.__ssi=(window.__ssi||0)+1;var b=root.querySelector('#nav-btn');"
            "if(b)b.onclick=function(){SSI_nav('" + BASE + "/items/b2')}}})()")
    return (f'<div data-ss-fragment="1" data-title="stub board {path}" data-lang="en" style="display:contents"><main><h1 id="where">{path}</h1>'
            f'<p><a id="to-item" href="{BASE}/items/a1">item</a> <a id="to-closed" href="{BASE}/closed">closed</a> <a id="to-home" href="{BASE}/">home</a> '
            f'<a id="bad-hash" href="#%E0%A4%A">bad anchor</a> '
            f'<button id="nav-btn" type="button">next item</button></p>{anchors}</main><script data-ss-boot>{boot}</script></div>')


def page(request: Request) -> Response:
    path = request.url.path[len(BASE):] or "/"
    if request.headers.get("x-sala-shell") == "1" and (path == "/" or path.startswith(FRAGMENT_PATHS[1])):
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
    app.router.routes.insert(0, Route(BASE, page))
    app.router.routes.insert(0, Route(BASE + "/{rest:path}", page))
