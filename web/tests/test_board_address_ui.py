"""A board page open in the shell has its own path as the address (static/address.js, app.js, board-fragment.js), in a headless Chromium.

The front of test_chat_at_root_ui.py, with the board's pages added the way the board server answers them: a board page asked for as the whole tab (Sec-Fetch-Dest:
document) is a 302 to the shell's /board?<path>; the same path asked for by a frame, by the page's own fetch or by a client that sends no such header is the
board's own page, so the shell is never loaded inside its frame."""

from __future__ import annotations

import re

import pytest

import conftest
from conftest import NAME
from helpers_board_items_ui import wait_for
from test_app_links_ui import APP
from test_chat_at_root_ui import AT, CHAT_VIEW, FRAME, fronted  # noqa: F401 (a fixture)

PAGE_PATH = re.compile(r"/(?:quay/)?(?:items/\d+|canvas/\d+|closed|projects/.+)|/quay/")
ITEM, CANVAS, CLOSED, PROJECT = "/quay/items/5", "/quay/canvas/3", "/quay/closed", "/quay/projects/harbor"
TITLES = {ITEM: "quay#5 \u00b7 Ship the ferry", CANVAS: "Harbor plan", CLOSED: "Closed \u00b7 quay", PROJECT: "harbor \u00b7 quay", "/quay/": "quay"}
FRAGMENTS = (ITEM,)   # the board draws an item's page as a content-only fragment for a shell; the rest stay in the frame


def links() -> str:
    return "".join(f'<a id="to-{name}" href="{path}">{name}</a> ' for name, path in (("item", ITEM), ("canvas", CANVAS), ("closed", CLOSED), ("project", PROJECT)))


def whole(path: str) -> bytes:
    home = ' id="board-home"' if path == "/" else ""
    return (f'<!doctype html><meta charset="utf-8"><title>{TITLES.get(path, "quay board")}</title><h1 id="where"{home}>{path}</h1>{links()}').encode()


def fragment(path: str) -> bytes:
    return (f'<div data-ss-fragment="1" data-title="{TITLES[path]}" data-lang="en" style="display:contents"><main><h1 id="where">{path}</h1>{links()}</main>'
            "<script data-ss-boot>window.SSI_init=function(){}</script></div>").encode()


@pytest.fixture
def boarded(fronted, monkeypatch):  # noqa: F811
    """The board's pages in front of that front. Lists every request for one as (path, Sec-Fetch-Dest, what it got: "redirect", "page" or "fragment")."""
    asked: list[tuple[str, str, str]] = []
    real = conftest.create_app

    def create(settings):
        inner = real(settings)

        async def board(scope, receive, send):
            path = scope.get("path", "")
            query = scope.get("query_string", b"").decode()
            if scope["type"] != "http" or not (PAGE_PATH.fullmatch(path) or (path == "/" and query)):
                return await inner(scope, receive, send)
            headers = {k.decode(): v.decode() for k, v in scope["headers"]}
            dest = headers.get("sec-fetch-dest", "")
            if dest == "document" and path != "/":
                to = "/board?" + (path + ("?" + query if query else "")).replace("%", "%25")
                status, extra, body, got = 302, [(b"location", to.encode())], b"", "redirect"
            else:
                got = "fragment" if headers.get("x-sala-shell") == "1" and path in FRAGMENTS else "page"
                status, extra, body = 200, [(b"content-type", b"text/html; charset=utf-8")], (fragment if got == "fragment" else whole)(path)
            asked.append((path, dest, got))
            await send({"type": "http.response.start", "status": status, "headers": [(b"cache-control", b"no-store"), *extra]})
            await send({"type": "http.response.body", "body": body})
        return board

    monkeypatch.setattr(conftest, "create_app", create)
    return asked


@pytest.fixture
def page(boarded, served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/")
    browser.send("Page.enable")
    browser.open(f"{served['url']}/chat")
    browser.wait_ready(CHAT_VIEW)
    return browser


def shown(path: str) -> str:
    """JS: the shell is up (its sidebar, the board view) and the main area holds that board page, as the fragment or in the frame."""
    frame = f"{FRAME}.contentDocument.getElementById('where')?.textContent === '{path}' && !{FRAME}.contentDocument.getElementById('sidebar')"
    part = f"document.querySelector('#board-fragment #where')?.textContent === '{path}'"
    return (f"!!document.getElementById('sidebar') && document.body.classList.contains('board-open') && "
            f"(document.body.classList.contains('board-fragment') ? {part} : {frame})")


def press(page, path: str) -> None:
    """A link in the shell's own page (as a reply in the chat draws one), pressed."""
    page.evaluate(f"(() => {{ const a = document.createElement('a'); a.href = '{path}'; a.textContent = 'x'; document.body.append(a); a.click(); a.remove(); }})()")


def at(page, path: str, title: str) -> None:
    assert wait_for(page, shown(path.split("?")[0].split("#")[0])), page.evaluate(AT)
    assert wait_for(page, f"document.title === {title!r}"), page.evaluate("document.title")
    assert page.evaluate(AT + " + location.hash") == path


@pytest.mark.parametrize("path", [ITEM, CANVAS, CLOSED, PROJECT, "/quay/"])
def test_a_board_page_opens_at_its_own_address_and_names_the_tab_and_a_reload_or_a_new_tab_keeps_it(page, served, boarded, path):
    press(page, path)
    at(page, path, TITLES[path])
    page.reload("document.body.classList.contains('board-open')")
    at(page, path, TITLES[path])
    assert (path, "document", "redirect") in boarded, "the reload asked for the page's own address"

    page.send("Page.navigate", {"url": served["url"] + "/overview"})
    page.wait_ready("document.body.classList.contains('overview-open')")
    page.send("Page.navigate", {"url": served["url"] + path})   # pasted into a tab
    page.wait_ready("document.body.classList.contains('board-open')")
    at(page, path, TITLES[path])
    assert page.evaluate("!!document.querySelector('#v3-screens-top') && !!document.querySelector('#v3-board-group')")

    inside = [(dest, got) for p, dest, got in boarded if p == path and dest != "document"]
    assert inside and set(inside) <= {("iframe", "page"), ("empty", "fragment"), ("empty", "page")}, boarded


def test_a_link_inside_the_frame_takes_the_address_and_the_title_along(page):
    page.evaluate("go('#board='); ''")
    assert wait_for(page, shown("/"))
    assert page.evaluate(AT) == "/board" and page.evaluate("document.title") == "Board"
    for name, path in (("canvas", CANVAS), ("closed", CLOSED), ("project", PROJECT)):
        page.evaluate(f"{FRAME}.contentDocument.getElementById('to-{name}').click(); ''")
        at(page, path, TITLES[path])


def test_back_walks_the_board_pages_and_their_titles_also_after_a_reload(page):
    press(page, ITEM)
    at(page, ITEM, TITLES[ITEM])
    press(page, CLOSED)
    at(page, CLOSED, TITLES[CLOSED])
    page.evaluate("history.back(); ''")
    at(page, ITEM, TITLES[ITEM])
    page.evaluate("history.back(); ''")
    assert wait_for(page, f"location.pathname === '/chat' && {CHAT_VIEW}"), page.evaluate(AT)
    assert not page.evaluate("document.title").startswith("quay")
    page.evaluate("history.forward(); ''")
    at(page, ITEM, TITLES[ITEM])

    press(page, CANVAS)
    at(page, CANVAS, TITLES[CANVAS])
    page.reload("document.body.classList.contains('board-open')")
    at(page, CANVAS, TITLES[CANVAS])
    page.evaluate("history.back(); ''")
    page.wait_ready("document.body.classList.contains('board-open')")
    at(page, ITEM, TITLES[ITEM])


@pytest.mark.parametrize("old", ["/board?" + ITEM, "/sessions/board?" + ITEM, "/board?" + CLOSED])
def test_an_old_board_address_becomes_the_page_s_own_in_place(page, served, old):
    path = old.partition("?")[2]
    page.send("Page.navigate", {"url": served["url"] + "/overview"})
    page.wait_ready("document.body.classList.contains('overview-open')")
    before = page.evaluate("history.length")
    page.send("Page.navigate", {"url": served["url"] + old})
    page.wait_ready("document.body.classList.contains('board-open')")
    at(page, path, TITLES[path])
    assert page.evaluate("history.length") == before + 1, "rewritten in place: no entry of its own"


def test_a_page_s_query_and_anchor_stay_in_its_address(page, served):
    for address, path in ((ITEM + "?lang=en#notes", ITEM), (CLOSED + "?who=a%20b", CLOSED)):
        page.send("Page.navigate", {"url": served["url"] + "/board?" + address.replace("%", "%25").replace("#", "%23")})
        page.wait_ready("document.body.classList.contains('board-open')")
        at(page, address, TITLES[path])
        page.reload("document.body.classList.contains('board-open')")
        assert wait_for(page, shown(path))
        # an anchor does not reach the server, so the reload's 302 leaves it to the browser
        assert wait_for(page, f"{AT} + location.hash === {address!r}"), page.evaluate(AT + " + location.hash")


@pytest.mark.parametrize("address, settled", [("/board", "/board"), ("/board??owner=x", "/board?/?owner=x")])
def test_the_board_s_home_and_its_filters_keep_their_address(page, served, address, settled):
    page.send("Page.navigate", {"url": served["url"] + address})
    page.wait_ready("document.body.classList.contains('board-open')")
    for _ in ("loaded", "reloaded"):
        assert wait_for(page, shown("/") + f" && {AT} === '{settled}'"), page.evaluate(AT)
        assert page.evaluate("document.title") == "Board"
        assert page.evaluate(f"{FRAME}.src") == served["url"] + ("/?owner=x" if "owner" in address else "/?view=board")
        page.reload("document.body.classList.contains('board-open')")


def test_the_android_app_keeps_the_address_it_opened(page, served):
    page.send("Emulation.setUserAgentOverride", {"userAgent": APP})
    page.send("Page.navigate", {"url": served["url"] + "/board?" + ITEM})
    page.wait_ready("document.body.classList.contains('board-open')")
    assert wait_for(page, shown(ITEM))
    assert wait_for(page, f"document.title === {TITLES[ITEM]!r}")
    assert page.evaluate(AT) == "/board?" + ITEM
