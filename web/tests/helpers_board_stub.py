"""A tiny stand-in for the board, served at /board-stub by the test server (conftest `served`): the pages a board has under its address, each a short HTML page with a
heading that names its path, links to the others and the home page's four anchors, so a test can tell which page a frame shows. Never the real board."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import Route

BASE = "/board-stub"
ANCHORS = ["your-move", "agents-at-work", "queued-release", "waiting-list"]


def page(request: Request) -> HTMLResponse:
    path = request.url.path[len(BASE):] or "/"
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
