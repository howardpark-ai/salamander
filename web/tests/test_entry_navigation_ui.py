"""Every way into a page keeps the navigation (the rail, or on a phone the drawer button and the tab bar), in a headless Chromium (skipped when none is installed).
The board is the stub of helpers_board_stub.py. The routes:

  - a tap on a Your move notice (the Android app builds its address from the message's `board`/`item`, else takes `url`; the service worker takes `url`), which must
    not fetch the chat's thread;
  - every GET route of the app that answers a page, read from the app itself, so a new page route is opened here without being listed (SIGNED_OUT apart: a sign-in step
    has nowhere to navigate to);
  - a press on a link to a board page from inside the page (a reply's link, the chat's answer link, a search row, the item sheet's or a strip row's board link);
  - the item sheet a strip row opens over the chat."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from urllib.parse import urljoin

import pytest
from starlette.routing import Route

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_item_ui import wait_open
from helpers_v3_rail_ui import SHOWN, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web import app as A
from sala_web import emergency as EM
from sala_web import notify as NT

WIDE = (1280, 800)
PHONE = (390, 844)
SIZES = [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")]
NAME = BASE.strip("/")   # the stub's board sits in a folder named as its home board, so the board's item path is under the board's address
SIGNED_OUT = {EM.ROUTE}   # pages of a sign-in step, opened by a browser with no session: the emergency link's (routes_emergency.py)

SEEN = lambda i: f"{SHOWN}(document.getElementById('{i}'))"
NAV = {True: f"(({SEEN('v3-rail-open')} && {SEEN('v3-tabs')}) || {SEEN('term-rail')} || {SEEN('term-home')} || !!document.querySelector('.term-bar a'))",
       False: f"(({SEEN('sidebar')} && {SEEN('v3-go-chat')}) || {SEEN('term-rail')})"}
FRAGMENT = "(document.body.classList.contains('board-open') && document.body.classList.contains('board-fragment') && (document.querySelector('#board-fragment #where') || {}).textContent)"
FRAME = ("(() => { try { const f = document.getElementById('board-frame'), w = f.contentWindow; return document.body.classList.contains('board-open') && w.document.readyState === 'complete'"
         " ? w.location.pathname : ''; } catch { return ''; } })()")
THREAD = "performance.getEntriesByType('resource').some((e) => e.name.includes('api/chat/thread'))"


def start(browser, served, monkeypatch, size) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, size, path="/chat", on=False)
    assert wait_for(browser, "!!document.getElementById('v3-board-done')", 20.0)


def load(browser, url: str) -> None:
    """A document load of `url`, as a launch, a notice tap, a reload or a sign-in's return makes it."""
    browser.send("Page.navigate", {"url": "about:blank"})
    assert wait_for(browser, "location.href === 'about:blank'", 10.0)
    browser.send("Page.navigate", {"url": url})
    assert wait_for(browser, "location.href !== 'about:blank' && document.readyState === 'complete'", 20.0)


def state(browser):
    return browser.evaluate("[location.href, document.body.className, document.body.innerText.slice(0, 120)]")


def notice_urls(served) -> dict:
    """The address each receiver of one Your move message opens."""
    root = served["url"] + "/"
    event = {"kind": "yourmove", "key": f"{NAME}#7", "tag": "sala-item:x", "url": f"{served['url']}{BASE}/{NAME}/items/7", "who": "", "line": "a subject",
             **NT.Notifier._item_address(f"{NAME}#7", {})}
    message = NT.render([event], "line", "en")
    app = f"{served['url']}{BASE}/?item={message['board']}/{message['item']}" if message.get("board") and message.get("item") else urljoin(root, message["url"])
    return {"app": app, "web": urljoin(root, message["url"])}


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("receiver", ["app", "web"])
def test_a_notice_tap_opens_the_item_with_the_navigation_and_without_the_chats_thread(served, browser, monkeypatch, receiver, size):
    start(browser, served, monkeypatch, size)
    load(browser, notice_urls(served)[receiver])
    assert wait_for(browser, f"{NAV[size == PHONE]} && {FRAGMENT} === '/items/7'", 20.0), state(browser)
    assert not browser.evaluate(THREAD), "the chat's thread was fetched for a notice tap"


def page_paths(served) -> list[str]:
    """The paths of the app's GET routes that answer a page (a redirect followed), SIGNED_OUT apart."""
    paths = []
    for route in A.create_app(served["settings"]).router.routes:
        if not isinstance(route, Route) or "GET" not in (route.methods or ()) or re.match(r"/(api|static)(/|$)", route.path) or route.path.startswith(BASE) or route.path in SIGNED_OUT:
            continue
        path = re.sub(r"\{[^}]*\}", "x", route.path)
        try:
            with urllib.request.urlopen(served["url"] + path, timeout=10) as r:
                if r.headers.get_content_type() == "text/html":
                    paths.append(path)
        except urllib.error.HTTPError:
            pass
    return paths


@pytest.mark.parametrize("size", SIZES)
def test_every_page_route_of_the_app_draws_the_navigation(served, browser, monkeypatch, size):
    start(browser, served, monkeypatch, size)
    paths = page_paths(served)
    assert {"/", "/chat", "/board", "/overview", "/search", "/terminal"} <= set(paths), paths
    bare = []
    for path in paths:
        load(browser, served["url"] + path)
        if not wait_for(browser, NAV[size == PHONE], 15.0):
            bare.append((path, state(browser)))
    assert not bare, bare


# (id, the link as written, its target, what the shell then shows: the fragment's heading or the frame's path)
LINKS = [
    ("item", f"/{NAME}/items/7", "_blank", ("fragment", "/items/7")),
    ("item-same-window", f"/{NAME}/items/7", "", ("fragment", "/items/7")),
    ("item-query", f"/?item={NAME}/7", "_blank", ("fragment", "/items/7")),
    ("brief", f"/{NAME}/items/7/brief", "_blank", ("fragment", "/items/7/brief")),
    ("canvas", f"/{NAME}/canvas/3", "_blank", ("frame", f"{BASE}/canvas/3")),
    ("canvas-query", f"/?board={NAME}&canvas=3&v=2", "", ("frame", f"{BASE}/canvas/3/versions/2")),
    ("project", "/projects/demo", "", ("fragment", "/projects/demo")),
    *((p, f"/{NAME}/{p}", "_blank", ("fragment", f"/{p}")) for p in ("search", "open", "runners")),
    ("audits", f"/{NAME}/audits", "_blank", ("frame", f"{BASE}/audits")),   # its fragment has no script for Audit now
    ("infra", f"/{NAME}/infra/demo", "_blank", ("frame", f"{BASE}/infra/demo")),   # a page the board's list does not name
    ("home", f"/{NAME}/", "_blank", ("fragment", "/")),
    ("temporary-item", f"/{NAME}/items/board-tmp-box-3", "_blank", ("fragment", "/items/board-tmp-box-3")),
    ("raw-canvas", f"/{NAME}/canvas/3/raw", "_blank", ("frame", f"{BASE}/canvas/3")),
]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("href, target, shown", [x[1:] for x in LINKS], ids=[x[0] for x in LINKS])
def test_a_press_on_a_board_link_opens_it_inside_the_navigation(served, browser, monkeypatch, href, target, shown, size):
    start(browser, served, monkeypatch, size)
    kind, want = shown
    url = served["url"] + (href if href.startswith(BASE) else BASE + href)
    browser.evaluate(f"(() => {{ const a = document.createElement('a'); a.href = {json.dumps(url)}; a.target = {json.dumps(target)}; a.textContent = 'link';"
                     " document.body.append(a); a.click(); })(); ''")
    assert wait_for(browser, f"{NAV[size == PHONE]} && {FRAGMENT if kind == 'fragment' else FRAME} === {want!r}", 15.0), state(browser)


@pytest.mark.parametrize("size", SIZES)
def test_the_item_sheet_leaves_the_navigation_in_reach(served, browser, monkeypatch, size):
    start(browser, served, monkeypatch, size)
    browser.evaluate("document.dispatchEvent(new CustomEvent('v3:open-item', { detail: { key: '5', id: '5', url: '', title: 'a subject' } })); ''")   # what a strip row raises
    wait_open(browser)
    browser.evaluate("document.getAnimations().forEach((a) => a.finish()); ''")
    ids = ["v3-tabs"] if size == PHONE else ["sidebar"]
    for i in ids:   # the navigation is shown and nothing covers it
        assert browser.evaluate(f"(() => {{ const e = document.getElementById('{i}'), r = e.getBoundingClientRect(); return {SEEN(i)} && e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); }})()"), i
    entry = "#v3-tabs a" if size == PHONE else "#v3-go-chat"
    browser.evaluate(f"document.querySelector('{entry}').click(); ''")   # an entry of the navigation, pressed with the sheet open
    wait_open(browser, False)


@pytest.mark.parametrize("size", SIZES)
def test_the_boards_view_has_no_logo_and_has_the_navigation(served, browser, monkeypatch, size):
    start(browser, served, monkeypatch, size)
    load(browser, served["url"] + "/board?/closed")
    assert wait_for(browser, f"document.body.classList.contains('board-open') && {NAV[size == PHONE]}", 20.0), "the board's view without the navigation"
    assert not browser.evaluate(SEEN("v3-home"))


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", ["/search", "/open", "/runners", "/audits", "/projects/demo", f"/{NAME}/"])
def test_loading_the_boards_view_of_a_page_has_the_navigation(served, browser, monkeypatch, path, size):
    start(browser, served, monkeypatch, size)
    load(browser, served["url"] + "/board?" + path)
    shown, want = (FRAME, BASE + path) if path in ("/audits", f"/{NAME}/") else (FRAGMENT, path)   # the Audits page is framed; the stub's folder written twice is no listed page
    assert wait_for(browser, f"{NAV[size == PHONE]} && {shown} === {want!r}", 20.0), state(browser)


@pytest.mark.parametrize("path, heading", [(BASE, "/"), (BASE + "/", "/"), (BASE + "/items/7", "/items/7")], ids=["home", "home-slash", "item"])
def test_a_board_at_the_root_draws_its_home_under_its_name_as_a_fragment(served, browser, monkeypatch, path, heading):
    """The board's address is the origin's root, and "/<board>" is a board's own address there: it must not be framed as a whole page, with its title and icon link."""
    monkeypatch.setenv("SALA_BOARD_URL", served["url"])
    rail_at(browser, served, monkeypatch, WIDE, path="/chat", on=False)
    assert wait_for(browser, "!!document.getElementById('v3-board-done')", 20.0)
    load(browser, served["url"] + "/board?" + path)
    assert wait_for(browser, f"{NAV[False]} && {FRAGMENT} === {heading!r}", 20.0), state(browser)


@pytest.mark.parametrize("path, shown", [("/items/7", FRAGMENT), ("/canvas/3", FRAME)], ids=["item", "canvas"])
@pytest.mark.parametrize("from_sheet", [False, True], ids=["reply", "sheet"])
def test_back_after_a_board_link_on_a_phone_returns_to_the_chat(served, browser, monkeypatch, from_sheet, path, shown):
    start(browser, served, monkeypatch, PHONE)
    chat = "location.pathname === '/chat' && !document.body.classList.contains('board-open')"
    if from_sheet:
        browser.evaluate("document.dispatchEvent(new CustomEvent('v3:open-item', { detail: { key: '5', id: '5', url: '', title: 'a subject' } })); ''")
        wait_open(browser)
    url = served["url"] + BASE + path
    browser.evaluate(f"(() => {{ const a = document.createElement('a'); a.href = {json.dumps(url)}; a.textContent = 'link';"
                     f" (document.getElementById('v3-item') && {json.dumps(from_sheet)} ? document.getElementById('v3-item') : document.body).append(a); a.click(); }})(); ''")
    want = "/items/7" if shown == FRAGMENT else BASE + path
    assert wait_for(browser, f"{shown} === {want!r}", 15.0), state(browser)
    browser.evaluate("setTimeout(() => history.back(), 0); ''")
    assert wait_for(browser, chat, 10.0), state(browser)


@pytest.mark.parametrize("folded", [False, True], ids=["open", "folded"])
def test_the_item_sheet_starts_where_the_rail_ends(served, browser, monkeypatch, folded):
    start(browser, served, monkeypatch, WIDE)
    if folded:
        browser.evaluate("document.documentElement.setAttribute('data-v3-side', 'folded'); ''")
    browser.evaluate("document.dispatchEvent(new CustomEvent('v3:open-item', { detail: { key: '5', id: '5', url: '', title: 'a subject' } })); ''")
    wait_open(browser)
    browser.evaluate("document.getAnimations().forEach((a) => a.finish()); ''")
    rail, sheet = browser.evaluate("[document.getElementById('sidebar').getBoundingClientRect().right, document.getElementById('v3-item').getBoundingClientRect().left]")
    assert sheet == rail, (rail, sheet)
