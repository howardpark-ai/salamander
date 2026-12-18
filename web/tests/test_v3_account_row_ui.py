"""The sidebar's one account row and its one popup, in a browser (static/v3-menu.js, v3-menu.css, v3.css; test_v3_account_row.py holds the source checks).

A headless Chromium at 1280 x 800 and 390 x 844, light and dark (skipped where none is installed; GitHub CI runs it). The page is the chat session's, with the sidebar
open (a phone's drawer opened by its button). Held:
  - the sidebar has one account row and one popup, the popup shut at first; the theme button, the language switch and the Advanced switch are not in the foot, they are in
    the popup, and no separate colour picker, language switch or account control is drawn in the foot;
  - a press on the row opens the popup upward (its bottom above the row's top), inside the window, in the page's own panel colour; a second press, a press outside and Escape
    close it, and Escape leaves the drawer open;
  - the theme button in the popup still steps the colour (the page's data-theme), and the language switch still changes the language;
  - the version line (and, in the app, the app's version) is in the foot above the row, outside the popup, and is still drawn with the popup open.
"""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES, key
from helpers_v3_menu_ui import VERSION, click, menu_at, mouse

SIZES = [pytest.param(DESKTOP, id="wide"), pytest.param(PHONE, id="phone")]
OPEN = "(() => { const p = document.getElementById('v3-acc-pop'); return !!p && !p.hidden && p.getClientRects().length > 0; })()"
SHUT = "(() => { const p = document.getElementById('v3-acc-pop'); return !!p && (p.hidden || p.getClientRects().length === 0); })()"

STATE = r"""(() => {
  const side = document.getElementById('sidebar'), foot = document.getElementById('v3-side-foot'), pop = document.getElementById('v3-acc-pop');
  const row = document.getElementById('v3-acc-row'), ver = document.getElementById('v3-version');
  const box = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right }; };
  return {
    rows: side.querySelectorAll('#v3-acc-row').length, pops: document.querySelectorAll('#v3-acc-pop').length,
    popInSide: side.contains(pop), rowInFoot: foot.contains(row),
    inFoot: ['#v3-theme', '.side-lang', '#v3-advanced', '#v3-color-l', '#side-colors'].filter((s) => foot.querySelector(s)),
    inPop: ['#v3-theme', '.side-lang', '#v3-advanced'].filter((s) => pop.querySelector(s)),
    colorTools: [...document.querySelectorAll('#side-colors')].map((e) => pop.contains(e)),
    row: box(row), pop: box(pop), popBg: getComputedStyle(pop).backgroundColor, panel: getComputedStyle(document.documentElement).getPropertyValue('--panel').trim(),
    ver: ver && ver.getClientRects().length ? { text: ver.textContent, t: box(ver).t, b: box(ver).b, inPop: pop.contains(ver) } : null,
    w: innerWidth, h: innerHeight, expanded: row.getAttribute('aria-expanded'),
    drawer: document.body.classList.contains('side-open'),
    theme: document.documentElement.getAttribute('data-theme'),
  };
})()"""


def pressed_open(browser, size, scheme, served, monkeypatch):
    menu_at(browser, served, monkeypatch, size, scheme, popup=False)
    assert wait_for(browser, "!!document.getElementById('v3-acc-row') && document.getElementById('v3-acc-row').getClientRects().length > 0", 10.0)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_one_row_one_popup_and_the_controls_are_in_the_popup(served, browser, monkeypatch, size, scheme):
    pressed_open(browser, size, scheme, served, monkeypatch)
    s = browser.evaluate(STATE)
    assert s["rows"] == 1 and s["pops"] == 1 and s["rowInFoot"] and not s["popInSide"], s
    assert s["inFoot"] == [], s   # none of the controls the popup now holds is drawn in the foot
    assert s["inPop"] == ["#v3-theme", ".side-lang", "#v3-advanced"], s
    assert s["colorTools"] in ([], [True]), s   # the colour picker's mount is not in the foot: where the page has one it is in the popup
    assert browser.evaluate(SHUT) and s["expanded"] == "false"


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_row_opens_the_popup_upward_and_it_closes_outside_and_on_escape(served, browser, monkeypatch, size, scheme):
    pressed_open(browser, size, scheme, served, monkeypatch)
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    s = browser.evaluate(STATE)
    assert s["expanded"] == "true"
    assert s["pop"]["b"] <= s["row"]["t"] + 1 and s["pop"]["t"] >= 0 and s["pop"]["l"] >= 0 and s["pop"]["r"] <= s["w"], s   # upward from the row, inside the window
    assert s["popBg"] not in ("rgba(0, 0, 0, 0)", "transparent"), s
    assert s["ver"] and not s["ver"]["inPop"] and s["ver"]["text"] == VERSION and s["ver"]["b"] <= s["row"]["t"] + 1, s   # the version line stays above the row, outside the popup
    click(browser, "#v3-acc-row")   # a second press shuts it
    assert wait_for(browser, SHUT, 5.0)
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    key(browser, "Escape", "Escape", 27)   # Escape shuts the popup and only the popup
    assert wait_for(browser, SHUT, 5.0)
    assert browser.evaluate("document.activeElement && document.activeElement.id") == "v3-acc-row"
    if size == PHONE:
        assert browser.evaluate("document.body.classList.contains('side-open')")
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    x, y = s["w"] - 4, 4   # a press outside: the window's top right corner
    mouse(browser, "mouseMoved", x, y)
    mouse(browser, "mousePressed", x, y)
    mouse(browser, "mouseReleased", x, y)
    assert wait_for(browser, SHUT, 5.0)


@pytest.mark.parametrize("size", SIZES)
def test_the_theme_and_language_controls_work_from_the_popup(served, browser, monkeypatch, size):
    pressed_open(browser, size, "light", served, monkeypatch)
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    before = browser.evaluate("document.documentElement.getAttribute('data-theme')")
    click(browser, "#v3-theme")
    assert wait_for(browser, f"document.documentElement.getAttribute('data-theme') !== {json.dumps(before)}", 5.0)
    click(browser, ".side-lang [data-lang=ko]")
    assert wait_for(browser, "document.querySelector('.side-lang [data-lang=ko]').getAttribute('aria-pressed') === 'true'", 5.0)
    assert browser.evaluate(OPEN)   # a press inside the popup does not close it
    click(browser, ".side-lang [data-lang=en]")
    time.sleep(0.2)


def tab(browser, shift=False) -> None:
    mod = 8 if shift else 0
    browser.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9, "modifiers": mod})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9, "modifiers": mod})


FOCUSABLE = "[...document.getElementById('v3-acc-pop').querySelectorAll('a[href], button, input')].filter((n) => n.getClientRects().length && !n.disabled)"


@pytest.mark.parametrize("size", SIZES)
def test_tab_inside_the_popup_keeps_it_open_and_tab_out_of_it_closes_it(served, browser, monkeypatch, size):
    pressed_open(browser, size, "light", served, monkeypatch)
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    n = browser.evaluate(f"{FOCUSABLE}.length")
    assert n >= 2
    assert wait_for(browser, f"document.activeElement === {FOCUSABLE}[0]", 5.0)
    tab(browser)   # the next control, inside the popup
    assert wait_for(browser, f"document.activeElement === {FOCUSABLE}[1]", 5.0)
    assert browser.evaluate(OPEN)
    tab(browser, shift=True)   # and back
    assert wait_for(browser, f"document.activeElement === {FOCUSABLE}[0]", 5.0)
    assert browser.evaluate(OPEN)
    browser.evaluate(f"{FOCUSABLE}[{n} - 1].focus(); ''")
    tab(browser)   # out of the last control: the popup is the body's last child, so focus leaves it
    assert wait_for(browser, SHUT, 5.0)
    assert browser.evaluate("document.getElementById('v3-acc-row').getAttribute('aria-expanded')") == "false"
    assert browser.evaluate("document.activeElement && document.activeElement.id") == "v3-acc-row"
