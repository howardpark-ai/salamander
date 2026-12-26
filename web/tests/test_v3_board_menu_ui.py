"""No board page drawn inside the shell has a bar of the shell's own above it, and the ways on that such a bar held are rows of the left menu's Board group
(static/v3-rail.js), in a headless Chromium (skipped when none is installed; GitHub CI runs it). The board is the tiny stand-in (helpers_board_stub.py).

Held, at 1280 and at 390 px (the rail and the drawer):
  - Closed, Projects, a project's page, Audits (the anchor cards are a section of it), Runners, Open items, Search, a canvas, an item and its brief: the board's
    page is all there is in its pane, with the board's name in the address and without it, under a path prefix and at the origin's root;
  - the Projects and Canvas rows are links to the board's lists, by the board's name where the bare address does not answer with that page, and greyed while the name is unknown;
  - the Audits row is there with Advanced on and for the board's admin alone."""

from __future__ import annotations

import json
import time

import pytest

import helpers_board_stub
from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

WIDE = (1280, 800)
PHONE = (390, 844)
SIZES = [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")]
BOARD_PAGES = ["/closed", "/projects", "/projects/alpha", "/audits", "/runners", "/open", "/search", "/canvas/7", "/items/a1", "/items/a1/brief"]
# what the board's pane holds besides the board's own page: nothing
EXTRA = "[...document.getElementById('board-fragment').children].filter((e) => !e.hasAttribute('data-ss-fragment') && e.getClientRects().length).map((e) => e.outerHTML.slice(0, 120))"
ROWS = """(() => [...document.querySelectorAll('#v3-board-group .v3-nav')].map((e) => [e.querySelector('.v3-lbl').textContent,
  e.getAttribute('href') === null ? null : e.getAttribute('href').replace(location.origin, '')]))()"""


def at(browser, served, monkeypatch, size, path="/chat", advanced=False, root=False) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + ("" if root else BASE))
    if root:
        monkeypatch.setattr(helpers_board_stub, "ROOT_LIST", True)
    rail_at(browser, served, monkeypatch, size, path=path, on=advanced, **({} if path == "/chat" else {"ready": "true"}))
    assert wait_for(browser, "!!document.getElementById('v3-board-open')", 20.0)


def move(browser, path: str) -> None:
    """The shell's own move to the board's page at `path` (under the board's address)."""
    browser.evaluate("history.pushState(null, '', location.pathname.replace(/\\/[^/]*$/, '') + " + json.dumps("/board?" + path) + "); dispatchEvent(new PopStateEvent('popstate')); ''")


def drawn(browser, path: str) -> None:
    """The board's page at `path` is on screen, as a fragment or in the frame."""
    want = json.dumps(path)
    assert wait_for(browser, "(() => { const b = document.body.classList; if (!b.contains('board-open')) return false; "
                    "const w = document.querySelector('#board-fragment [data-ss-fragment]'), f = String(document.getElementById('board-frame').contentWindow.location.href);"
                    f"return b.contains('board-fragment') ? !!w && w.dataset.url.endsWith({want}) : f.endsWith({want}); }})()", 20.0), (path, browser.evaluate("[document.body.className, location.href]"))


def bare_pane(browser, path: str) -> None:
    drawn(browser, path)
    time.sleep(0.6)   # a bar that asks the board something adds to itself after the page is drawn
    assert browser.evaluate(EXTRA) == [], (path, browser.evaluate(EXTRA))
    assert browser.evaluate("!document.querySelector('.board-ways')"), path


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", ["", "alpha"], ids=["unnamed", "named"])
def test_no_board_page_under_a_path_prefix_has_a_bar(served, browser, monkeypatch, size, name):
    """With a name the board answers under it: a page asked without the name is moved to it, and one asked by it is framed (the list names no such page)."""
    monkeypatch.setattr(helpers_board_stub, "NAMED", name)
    at(browser, served, monkeypatch, size)
    for page in BOARD_PAGES:
        move(browser, page)
        bare_pane(browser, page)
        if name:
            move(browser, f"/{name}{page}")
            bare_pane(browser, f"/{name}{page}")


@pytest.mark.parametrize("size", SIZES)
def test_no_board_page_at_the_origins_root_has_a_bar(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, root=True)
    for view, page in [("/team/closed", "/closed?board=team"), ("/closed", "/closed"), ("/closed?board=other", "/closed?board=other"), ("/team/audits", "/audits"),
                       ("/audits", "/audits"), ("/team/runners", "/runners"), ("/team/projects", "/projects?board=team"), ("/team/items/a1", "/team/items/a1"),
                       ("/team/items/a1/brief", "/team/items/a1/brief")]:
        move(browser, view)
        bare_pane(browser, page)


def rows(browser, size, want) -> None:
    if size == PHONE and not browser.evaluate("document.body.classList.contains('side-open')"):
        open_drawer(browser)
    assert wait_for(browser, f"JSON.stringify({ROWS}) === JSON.stringify({json.dumps(want)})", 10.0), browser.evaluate(ROWS)


def menu(prefix: str, projects: str | None, audits: bool, canvas: str | None = None) -> list:
    here = lambda p: f"/board?{p}"
    if projects is not None and canvas is None:
        canvas = projects.replace("/projects", "/canvas")
    out = [["Open items", here("/open")], ["Closed", here("/closed")], ["Projects", None if projects is None else here(projects)], ["Canvas", None if canvas is None else here(canvas)]]
    return out + ([["Audits", here("/audits")]] if audits else [])


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("advanced", [False, True], ids=["plain", "advanced"])
def test_the_menus_board_group_holds_projects_and_with_advanced_audits(served, browser, monkeypatch, size, advanced):
    at(browser, served, monkeypatch, size, advanced=advanced)
    rows(browser, size, menu(BASE, "/projects", advanced))
    for page, row in [("/projects", "v3-board-projects")] + ([("/audits", "v3-board-audits")] if advanced else []):
        press(browser, "#" + row)
        drawn(browser, page)
        assert wait_for(browser, f"document.getElementById('{row}').getAttribute('aria-current') === 'page'", 5.0), row
        assert browser.evaluate(EXTRA) == []


@pytest.mark.parametrize("size", SIZES)
def test_the_projects_row_at_the_origins_root_names_the_readers_own_board(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, root=True)
    rows(browser, size, menu("", "/projects?board=team", False))
    press(browser, "#v3-board-projects")
    drawn(browser, "/projects?board=team")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("root", [False, True], ids=["prefix", "root"])
def test_a_tap_on_canvas_opens_the_boards_canvas_list_in_the_shell(served, browser, monkeypatch, size, root):
    want = "/canvas?board=team" if root else "/canvas"
    at(browser, served, monkeypatch, size, root=root)
    if size == PHONE:
        open_drawer(browser)
    assert wait_for(browser, "document.getElementById('v3-board-canvas').hasAttribute('href')", 10.0), browser.evaluate(ROWS)
    press(browser, "#v3-board-canvas")
    drawn(browser, want)
    assert browser.evaluate("location.pathname.endsWith('/board') && location.search") == "?" + want
    assert wait_for(browser, "document.getElementById('v3-board-canvas').getAttribute('aria-current') === 'page'", 5.0)


def test_the_projects_and_canvas_rows_stay_greyed_while_the_boards_name_is_unknown(served, browser, monkeypatch):
    monkeypatch.setattr(helpers_board_stub, "OWN_NAME", "")   # the count feed names no board, and the bare /projects and /canvas go home
    at(browser, served, monkeypatch, WIDE, root=True)
    time.sleep(1.5)
    rows(browser, WIDE, menu("", None, False))
    for name in ("projects", "canvas"):   # no link: no tab stop, no hover look, and a click goes nowhere
        sel = f"document.getElementById('v3-board-{name}')"
        assert browser.evaluate(f"[{sel}.tagName, {sel}.getAttribute('aria-disabled'), {sel}.getAttribute('role'), {sel}.tabIndex]") == ["SPAN", "true", "link", -1]
        before = browser.evaluate("[location.href, history.length]")
        x, y = browser.evaluate(f"(() => {{ const r = {sel}.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
        browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        assert browser.evaluate(f"getComputedStyle({sel}).backgroundColor") in ("rgba(0, 0, 0, 0)", "transparent"), "no hover look"
        for kind in ("mousePressed", "mouseReleased"):
            browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})
        assert browser.evaluate("[location.href, history.length]") == before, "a click on a greyed row goes nowhere"
        assert browser.evaluate(f"getComputedStyle({sel}).cursor") == "default"
        assert float(browser.evaluate(f"getComputedStyle({sel}).opacity")) < 1, "greyed"


def test_a_reader_the_board_refuses_the_audit_status_has_no_audits_row(served, browser, monkeypatch):
    monkeypatch.setattr(helpers_board_stub, "AUDIT_STATUS", 403)
    at(browser, served, monkeypatch, WIDE, advanced=True)
    time.sleep(1.0)
    rows(browser, WIDE, menu(BASE, "/projects", False))


def test_the_advanced_switch_adds_and_takes_the_audits_row_with_no_reload(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE)
    rows(browser, WIDE, menu(BASE, "/projects", False))
    for on in (True, False):
        browser.evaluate("document.getElementById('v3-advanced').click(); ''")
        rows(browser, WIDE, menu(BASE, "/projects", on))


def test_the_audit_now_button_is_the_audit_pages_own_and_still_works(served, browser, monkeypatch):
    helpers_board_stub.AUDITS_ASKED.clear()
    at(browser, served, monkeypatch, WIDE, path="/board?/audits")
    drawn(browser, "/audits")
    assert browser.evaluate("[...document.querySelectorAll('button')].filter((b) => b.textContent === 'Audit now').map((b) => b.id)") == ["audit-now", "audit-now-page"]
    press(browser, "#audit-now-page")
    for _ in range(100):
        if helpers_board_stub.AUDITS_ASKED:
            break
        time.sleep(0.1)
    assert len(helpers_board_stub.AUDITS_ASKED) == 1
