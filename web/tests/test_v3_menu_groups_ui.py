"""The left menu's two groups in a headless Chromium (skipped when none is installed; GitHub CI runs it). The address is invented. The files and the sheet are
test_v3_tabs.py and test_v3_rail.py.

Held, with a board address given (SALA_BOARD_URL), at 1280 x 800 unless said, in the light and the dark scheme:
  - the menu, top to bottom: Search, Chat, the Board group (Your move, Working, Awaiting deploy, Waiting, Done, Projects, Canvas), then the Sessions group (Overview,
    Schedules and Machines with Advanced on, Usage), the two groups each under a small heading; the same order open, folded and in the 390 px drawer;
  - a click on a Board row follows the row's address, under the board's own address; Canvas, which has no list of its own, opens the board's address;
  - the folded rail shows icons only, each with its name as aria-label and no native title; a pointer click on a row follows its link (no tip), and nothing opens on hover;
  - at 390 px the menu button opens the drawer and the drawer holds both groups;
  - with no board address the Board group is not drawn, and nor is a heading over the one group left.
Not held here: the board itself (another page, with its own sign-in)."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import SHOWN, open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
BOARD_ROWS = [("move", "Your move", "/#your-move"), ("work", "Working", "/#agents-at-work"), ("deploy", "Awaiting deploy", "/#queued-release"),
              ("wait", "Waiting", "/#waiting-list"), ("done", "Done", "/closed"), ("projects", "Projects", "/projects"), ("canvas", "Canvas", "/")]
SESSION_ROWS = ["v3-go-overview", "v3-go-jobs", "v3-go-schedules", "v3-go-machines", "v3-go-usage"]
# a pointer tap: a click with a detail, as a finger or a mouse gives (a script's .click() and a key press have none)
TAP = "((s) => { document.querySelector(s).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })); return true; })"
# what the menu shows, top to bottom: the search box (open) or icon (folded), then every row in the order the page draws them
ORDER = """(() => [...document.querySelectorAll('#v3-sec-search, #v3-nav-search, #v3-side-scroll a.v3-nav')]
  .filter((e) => e.getClientRects().length).sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top).map((e) => e.id))()"""
GROUPS = """(() => ({
  ids: [...document.querySelectorAll('#v3-side-scroll > nav:not(#v3-waits)')].filter((n) => n.getClientRects().length).map((n) => n.id),
  heads: [...document.querySelectorAll('#v3-side-scroll > nav > .v3-gh')].filter((h) => h.getClientRects().length).map((h) => h.textContent),
  board: [...document.querySelectorAll('#v3-board-group a.v3-nav')].map((a) => [a.id, a.querySelector('.v3-lbl').textContent, a.href]),
  sessions: [...document.querySelectorAll('#v3-screens a.v3-nav')].map((a) => a.id),
}))()"""


def menu_at(browser, served, monkeypatch, size=DESKTOP, scheme="dark", board=True, on=True):
    if board:
        monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    else:
        monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    rail_at(browser, served, monkeypatch, size, scheme, on=on)
    assert wait_for(browser, "!!document.getElementById('v3-screens')", 20.0)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_menu_has_search_and_chat_on_top_then_the_board_group_and_the_sessions_group_under_it(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, DESKTOP, scheme)
    got = browser.evaluate(GROUPS)
    assert got["ids"] == ["v3-screens-top", "v3-board-group", "v3-screens"], got
    assert got["heads"] == ["Board", "Sessions"], got
    assert [r[1] for r in got["board"]] == [r[1] for r in BOARD_ROWS], got
    assert got["sessions"] == SESSION_ROWS, got
    top = browser.evaluate("[...document.querySelectorAll('#v3-sec-search, #v3-screens-top, #v3-board-group, #v3-screens')].map((e) => e.getBoundingClientRect().top)")
    assert top == sorted(top) and len(set(top)) == 4, top   # the search box, Chat, Board, then Sessions


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_order_is_search_chat_the_board_group_overview_then_the_other_rows_open_folded_and_in_the_drawer(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, DESKTOP, scheme)
    want = ["v3-go-chat"] + ["v3-board-" + k for k, _, _ in BOARD_ROWS] + SESSION_ROWS
    assert browser.evaluate(ORDER) == ["v3-sec-search"] + want, "desktop, open"
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)
    assert browser.evaluate(ORDER) == ["v3-nav-search"] + want, "desktop, folded"
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    open_drawer(browser)
    assert browser.evaluate(ORDER) == ["v3-sec-search"] + want, "the 390 px drawer"


def test_a_tap_on_a_board_row_follows_its_address_under_the_board(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch)
    got = browser.evaluate(GROUPS)["board"]
    assert [(r[0], r[2]) for r in got] == [("v3-board-" + k, BOARD + p) for k, _, p in BOARD_ROWS], got
    # the tap is let through (not cancelled by the page): the page's own handler must leave the navigation to the browser; the test cancels it last, so the window stays here
    seen = browser.evaluate("""(() => { const out = []; document.addEventListener('click', (e) => { const a = e.target.closest && e.target.closest('#v3-board-group a'); if (a) { out.push([a.id, e.defaultPrevented]); e.preventDefault(); } }); window.__taps = out; return true; })()""")
    assert seen
    for k, _, _ in BOARD_ROWS:
        browser.evaluate(f"{TAP}({json.dumps('#v3-board-' + k)})")
    assert browser.evaluate("window.__taps") == [["v3-board-" + k, False] for k, _, _ in BOARD_ROWS]


def test_the_folded_rail_shows_icons_only_with_the_name_as_aria_label_and_no_title_or_tip(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch)
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)
    assert browser.evaluate("[...document.querySelectorAll('#sidebar .v3-lbl')].filter((e) => e.getClientRects().length).length") == 0, "icons only"
    assert browser.evaluate("document.querySelector('#v3-board-group .v3-gh').getClientRects().length") == 0, "no heading on the rail"
    assert browser.evaluate("document.getElementById('v3-board-done').getAttribute('aria-label')") == "Done", "the name is the aria-label"
    assert browser.evaluate("document.getElementById('v3-go-chat').getAttribute('aria-label')") == "Chat"
    assert browser.evaluate("[...document.querySelectorAll('#sidebar a.v3-nav')].filter((a) => a.hasAttribute('title')).length") == 0, "no native title: it opens on a hover"
    assert browser.evaluate("!document.getElementById('v3-rail-tip')"), "there is no tip element"


def test_a_click_on_a_folded_row_follows_its_link_and_hover_alone_opens_nothing(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch)
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)
    center = "((s) => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })"
    for sel in ("#v3-go-overview", "#v3-go-usage", "#v3-go-machines"):
        want = browser.evaluate(f"(() => {{ const u = new URL(document.querySelector({json.dumps(sel)}).href); return u.pathname + u.search + u.hash; }})()")
        assert want != browser.evaluate("location.pathname + location.search + location.hash"), sel
        x, y = browser.evaluate(f"{center}({json.dumps(sel)})")
        browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        assert browser.evaluate("!document.getElementById('v3-rail-tip')"), "no tip on hover"
        for kind in ("mousePressed", "mouseReleased"):
            browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})
        assert wait_for(browser, f"location.pathname + location.search + location.hash === {json.dumps(want)}", 5.0), (sel, want, browser.evaluate("location.href"))
        assert browser.evaluate("!document.getElementById('v3-rail-tip')"), "no tip after the click"
    assert browser.evaluate("document.documentElement.getAttribute('data-v3-side')") == "folded", "the rail stays folded"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_at_390_the_menu_button_opens_the_drawer_with_all_the_groups(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    assert not browser.evaluate(SHOWN + "(document.getElementById('sidebar'))"), "shut at first"
    assert browser.evaluate("[...document.querySelectorAll('#v3-tabs .v3-tab')].map((a) => a.id)") == ["v3-tab-chat", "v3-tab-overview", "v3-tab-board"], "the bar keeps its tabs"
    open_drawer(browser)
    got = browser.evaluate(GROUPS)
    assert got["ids"] == ["v3-screens-top", "v3-board-group", "v3-screens"] and got["heads"] == ["Board", "Sessions"], got
    shown = browser.evaluate("[...document.querySelectorAll('#v3-screens-top a.v3-nav, #v3-board-group a.v3-nav, #v3-screens a.v3-nav')].filter((e) => e.getClientRects().length).map((e) => e.id)")
    assert shown == ["v3-go-chat"] + ["v3-board-" + k for k, _, _ in BOARD_ROWS] + SESSION_ROWS, shown
    assert browser.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


def test_with_no_board_address_the_board_group_is_not_drawn(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, DESKTOP, "light", board=False)
    got = browser.evaluate(GROUPS)
    assert got["ids"] == ["v3-screens-top", "v3-screens"] and got["heads"] == [] and got["board"] == [], got
    assert browser.evaluate("!document.getElementById('v3-board-group') && !document.querySelector('[id^=v3-board-]')")
    assert got["sessions"][:1] == ["v3-go-overview"], got


LINKS = """(() => [...document.querySelectorAll('#sidebar a[href], #v3-tabs a[href], #v3-bar a[href]')].map((a) => [a.id, new URL(a.href, location.href).origin, location.origin]))()"""
BOARD_IDS = {"v3-board-move", "v3-board-work", "v3-board-deploy", "v3-board-wait", "v3-board-done", "v3-board-projects", "v3-board-canvas", "v3-board", "v3-tab-board"}


@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="desktop"), pytest.param(PHONE, id="phone")])
def test_on_an_origin_the_board_is_served_on_every_link_of_the_menu_stays_on_the_pages_own_origin(served, browser, monkeypatch, size):
    """The app is opened on an address where the board's sign-in at its own address is not held: a link that carries the board's host there is a sign-in prompt."""
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    menu_at(browser, served, monkeypatch, size)
    got = browser.evaluate(LINKS)
    assert BOARD_IDS - {"v3-tab-board"} <= {g[0] for g in got}, got
    assert all(origin == page for _, origin, page in got), [g for g in got if g[1] != g[2]]
    if size == DESKTOP:
        # the board's pages are on the page's own origin, so each row is the shell's own address of the page: /board?<path under the board>, a "#" written %23; the board's
        # home, "/", is /board with no query. Still on the page's own origin.
        shell = lambda p: "/board" + ("?" + p.replace("#", "%23") if p != "/" else "")
        assert [r[2] for r in browser.evaluate(GROUPS)["board"]] == [served["url"] + shell(p) for _, _, p in BOARD_ROWS]


def test_on_any_other_origin_the_boards_links_keep_the_configured_address(served, browser, monkeypatch):
    """This app's own address: a path there would be a page of this app, so the board rows still go to the board's address."""
    monkeypatch.delenv("SALA_BOARD_ORIGINS", raising=False)
    menu_at(browser, served, monkeypatch)
    got = browser.evaluate(LINKS)
    assert {g[0] for g in got if g[1] == BOARD} == BOARD_IDS, got
