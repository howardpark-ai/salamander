"""The left menu's two groups in a headless Chromium (skipped when none is installed; GitHub CI runs it). The address is invented. The files and the sheet are
test_v3_tabs.py and test_v3_rail.py.

Held, with a board address given (SALA_BOARD_URL), at 1280 x 800 unless said, in the light and the dark scheme:
  - the menu has two groups, Board on top (Your move, Working, Awaiting deploy, Waiting, Done, Projects, Canvas) and Sessions under it (Overview, Chat, Usage; Schedules
    and Machines with Advanced on), each under a small heading, and the search box under both;
  - a tap on a Board row follows the row's address, under the board's own address; Canvas, which has no list of its own, opens the board's address;
  - the folded rail shows icons only; a pointer tap on one shows its name in a tip, a second tap on it closes the tip, so does Esc, and so does a tap outside;
    nothing opens on hover alone;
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
SESSION_ROWS = ["v3-go-overview", "v3-go-chat", "v3-go-schedules", "v3-go-machines", "v3-go-usage"]
# a pointer tap: a click with a detail, as a finger or a mouse gives (a script's .click() and a key press have none)
TAP = "((s) => { document.querySelector(s).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })); return true; })"
TIP = "(() => { const t = document.getElementById('v3-rail-tip'); return !!t && !t.hidden && t.getClientRects().length > 0 ? t.textContent : null; })()"
GROUPS = """(() => ({
  ids: [...document.querySelectorAll('#v3-side-scroll > nav')].filter((n) => n.getClientRects().length).map((n) => n.id),
  heads: [...document.querySelectorAll('#v3-side-scroll > nav > .v3-gh')].filter((h) => h.getClientRects().length).map((h) => h.textContent),
  board: [...document.querySelectorAll('#v3-board-group a.v3-nav')].map((a) => [a.id, a.querySelector('.v3-lbl').textContent, a.href]),
  sessions: [...document.querySelectorAll('#v3-screens a.v3-nav')].map((a) => a.id),
  search: document.getElementById('v3-sec-search').getBoundingClientRect().top - document.getElementById('v3-screens').getBoundingClientRect().bottom,
}))()"""


def menu_at(browser, served, monkeypatch, size=DESKTOP, scheme="dark", board=True, on=True):
    if board:
        monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    else:
        monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    rail_at(browser, served, monkeypatch, size, scheme, on=on)
    assert wait_for(browser, "!!document.getElementById('v3-screens')", 20.0)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_menu_has_the_board_group_on_top_and_the_sessions_group_under_it(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, DESKTOP, scheme)
    got = browser.evaluate(GROUPS)
    assert got["ids"] == ["v3-board-group", "v3-screens"], got
    assert got["heads"] == ["Board", "Sessions"], got
    assert [r[1] for r in got["board"]] == [r[1] for r in BOARD_ROWS], got
    assert got["sessions"] == SESSION_ROWS + ["v3-nav-search"], got
    top = browser.evaluate("[...document.querySelectorAll('#v3-board-group, #v3-screens, #v3-sec-search')].map((e) => e.getBoundingClientRect().top)")
    assert top == sorted(top) and len(set(top)) == 3, top   # Board, then Sessions, then the search box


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


def test_the_folded_rail_shows_icons_only_and_a_tap_shows_the_name_and_a_second_tap_closes_it(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch)
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)
    assert browser.evaluate("[...document.querySelectorAll('#sidebar .v3-lbl')].filter((e) => e.getClientRects().length).length") == 0, "icons only"
    assert browser.evaluate("document.querySelector('#v3-board-group .v3-gh').getClientRects().length") == 0, "no heading on the rail"
    assert browser.evaluate(TIP) is None
    browser.evaluate(f"{TAP}('#v3-board-done')")
    assert browser.evaluate(TIP) == "Done"
    browser.evaluate(f"{TAP}('#v3-board-done')")
    assert browser.evaluate(TIP) is None, "the second tap closes it"
    browser.evaluate(f"{TAP}('#v3-go-chat')")
    assert (browser.evaluate(TIP) or "").startswith("Chat")
    browser.evaluate(f"{TAP}('#v3-board-wait')")
    assert browser.evaluate(TIP) == "Waiting", "a tap on another icon moves the tip"


def test_the_tip_closes_on_escape_and_on_a_tap_outside_and_hover_alone_opens_nothing(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch)
    press(browser, "#v3-side-fold")
    assert wait_for(browser, "document.documentElement.getAttribute('data-v3-side') === 'folded'", 5.0)
    box = browser.evaluate("(() => { const r = document.getElementById('v3-board-projects').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": box[0], "y": box[1]})
    assert browser.evaluate(TIP) is None, "no tip on hover"
    browser.evaluate(f"{TAP}('#v3-board-projects')")
    assert browser.evaluate(TIP) == "Projects"
    browser.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); ''")
    assert browser.evaluate(TIP) is None, "Esc closes it"
    browser.evaluate(f"{TAP}('#v3-board-projects')")
    assert browser.evaluate(TIP) == "Projects"
    browser.evaluate("document.getElementById('main').dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })); ''")
    assert browser.evaluate(TIP) is None, "a tap outside closes it"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_at_390_the_menu_button_opens_the_drawer_with_both_groups(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    assert not browser.evaluate(SHOWN + "(document.getElementById('sidebar'))"), "shut at first"
    assert browser.evaluate("[...document.querySelectorAll('#v3-tabs .v3-tab')].map((a) => a.id)") == ["v3-tab-chat", "v3-tab-overview", "v3-tab-board"], "the bar keeps its tabs"
    open_drawer(browser)
    got = browser.evaluate(GROUPS)
    assert got["ids"] == ["v3-board-group", "v3-screens"] and got["heads"] == ["Board", "Sessions"], got
    shown = browser.evaluate("[...document.querySelectorAll('#v3-board-group a.v3-nav, #v3-screens a.v3-nav')].filter((e) => e.getClientRects().length).map((e) => e.id)")
    assert shown == ["v3-board-" + k for k, _, _ in BOARD_ROWS] + SESSION_ROWS, shown
    assert browser.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


def test_with_no_board_address_the_board_group_is_not_drawn(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, DESKTOP, "light", board=False)
    got = browser.evaluate(GROUPS)
    assert got["ids"] == ["v3-screens"] and got["heads"] == [] and got["board"] == [], got
    assert browser.evaluate("!document.getElementById('v3-board-group') && !document.querySelector('[id^=v3-board-]')")
    assert got["sessions"][:2] == ["v3-go-overview", "v3-go-chat"], got
