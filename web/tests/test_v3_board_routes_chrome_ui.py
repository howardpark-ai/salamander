"""Every board route the shell mounts keeps the SHELL's chrome, and a trip Chat to Board and back keeps one shell instance, in a headless Chromium (skipped when none is
installed; GitHub CI runs it). The board is the tiny local stand-in (helpers_board_stub.py). Beside test_v3_board_frame_ui.py (each rail link, one at a time) and
test_v3_board_fragment_ui.py (the fragment's moves), this file holds what they leave open:

  - a board address opened cold (the home, an item page, a list page, a canvas in the frame) shows the shell's chrome ONCE, at 1280 and at 390 px: one left rail on a wide window with
    no tab bar and no drawer button, one drawer (left edge) with its button and one tab bar at the foot on a phone; none of it comes from the board's page, whether that is the
    fragment inside the shell or the page in the frame;
  - from Chat to a board route and back, then to the board again, the shell is ONE page: a marker on window survives and the rail, the drawer's button and the tab bar are each
    still a single element."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import SHOWN, open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

WIDE = (1280, 800)
PHONE = (390, 844)
SIZES = [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")]
# the routes the shell mounts: (id, address, the page that shows it: the board's fragment or the frame, the view it shows)
ROUTES = [
    ("home", "/board?/", "fragment", "/"),
    ("item", "/board?/items/a1", "fragment", "/items/a1"),
    ("closed", "/board?/closed", "fragment", "/closed"),
    ("projects", "/board?/projects", "fragment", "/projects"),
    ("canvas", "/board?/canvas/7", "frame", BASE + "/canvas/7|"),
]
FRAME_AT = "((f) => { try { const l = f.contentWindow.location; return l.pathname + '|' + l.hash; } catch { return ''; } })(document.getElementById('board-frame'))"
WHERE = "(document.querySelector('#board-fragment #where') || {}).textContent"
# how many of each piece of the shell's chrome the page holds (a second copy would be a second shell, or the board's own)
COUNTS = """(() => { const n = (s) => document.querySelectorAll(s).length;
  return { sidebar: n('#sidebar'), tabs: n('#v3-tabs'), open: n('#v3-rail-open'), chat: n('#v3-go-chat'), canvas: n('#v3-board-canvas'),
           inFragment: n('#board-fragment #sidebar, #board-fragment #v3-tabs, #board-fragment #v3-rail-open, #board-fragment aside, #board-fragment nav') }; })()"""
ONE = {"sidebar": 1, "tabs": 1, "open": 1, "chat": 1, "canvas": 1, "inFragment": 0}


def at(browser, served, monkeypatch, size, path="/chat") -> None:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, size, path=path, on=False, **({} if path == "/chat" else {"ready": "true"}))
    assert wait_for(browser, "!!document.getElementById('v3-board-canvas')", 20.0)


def shows(browser, kind: str, want: str) -> None:
    if kind == "fragment":
        cond = f"document.body.classList.contains('board-fragment') && {WHERE} === {want!r}"
    else:
        cond = f"!document.body.classList.contains('board-fragment') && {FRAME_AT} === {want!r}"
    assert wait_for(browser, f"document.body.classList.contains('board-open') && {cond}", 20.0), browser.evaluate(f"[document.body.className, location.href, {FRAME_AT}]")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name, address, kind, want", ROUTES, ids=[r[0] for r in ROUTES])
def test_a_board_route_opened_cold_shows_the_shells_chrome_once_and_never_the_boards(served, browser, monkeypatch, size, name, address, kind, want):
    phone = size == PHONE
    at(browser, served, monkeypatch, size, path=address)
    shows(browser, kind, want)
    assert browser.evaluate(COUNTS) == ONE, "the shell's chrome is one copy, none of it inside the board's page"
    m = browser.evaluate("""(() => { const r = (id) => { const b = document.getElementById(id).getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom }; };
      const p = document.getElementById(%s).getBoundingClientRect();
      return { page: { l: p.left, t: p.top, r: p.right, b: p.bottom }, side: r('sidebar'), tabs: r('v3-tabs'), win: [innerWidth, innerHeight] }; })()""" % json.dumps("board-fragment" if kind == "fragment" else "board-frame"))
    assert m["page"]["r"] - m["page"]["l"] > 200 and m["page"]["b"] - m["page"]["t"] > 200, m
    if phone:
        assert browser.evaluate(SHOWN + "(document.getElementById('v3-rail-open'))") and browser.evaluate(SHOWN + "(document.getElementById('v3-tabs'))"), m
        assert m["tabs"]["b"] >= m["win"][1] - 2 and m["page"]["b"] <= m["tabs"]["t"] + 1, ("the tab bar is at the foot, under the page", m)
        open_drawer(browser)   # waits for the drawer's left edge to reach 0
        assert browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().left") == 0
        assert browser.evaluate(SHOWN + "(document.getElementById('v3-board-canvas'))"), "the drawer holds the board's links"
    else:
        assert browser.evaluate(SHOWN + "(document.getElementById('sidebar'))") and browser.evaluate(SHOWN + "(document.getElementById('v3-go-chat'))"), m
        assert not browser.evaluate(SHOWN + "(document.getElementById('v3-tabs'))"), "a wide window has no tab bar"
        assert not browser.evaluate(SHOWN + "(document.getElementById('v3-rail-open'))"), "a wide window has no drawer button"
        assert m["side"]["l"] >= 0 and m["side"]["r"] <= m["page"]["l"] + 1, ("the rail is at the page's left", m)


@pytest.mark.parametrize("size", SIZES)
def test_chat_to_a_board_route_and_back_keeps_one_shell_instance(served, browser, monkeypatch, size):
    phone = size == PHONE
    at(browser, served, monkeypatch, size)
    browser.evaluate("window.__marker = 'same page'; ''")
    for _ in range(2):   # the Closed route, then the Open items route (Canvas is greyed; Projects is held by test_v3_board_menu_ui.py), each from Chat and back to Chat
        for link, kind, want in (("done", "fragment", "/closed"), ("open", "fragment", "/open")):
            if phone:
                open_drawer(browser)
            press(browser, f"#v3-board-{link}")
            shows(browser, kind, want)
            assert browser.evaluate("window.__marker") == "same page", f"the board's {link} route reloaded the shell"
            assert browser.evaluate(COUNTS) == ONE, f"the {link} route drew a second rail or tab bar"
            press(browser, "#v3-tab-chat" if phone else "#v3-go-chat")
            assert wait_for(browser, "!document.body.classList.contains('board-open')", 15.0)
            assert browser.evaluate("window.__marker") == "same page", "back to Chat reloaded the shell"
            assert browser.evaluate(COUNTS) == ONE, "Chat drew a second rail or tab bar"
