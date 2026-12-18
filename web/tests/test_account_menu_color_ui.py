"""The colour picker in the sidebar's account popup, in a browser (static/v3-menu.js, v3-menu.css; the picker itself is static/colortool.js).

The popup holds one line for the colour picker like its other lines (an icon, the label, the picker's round button on the right). A press on the button opens the
picker's panel; a preset in it changes the page's colours and is kept under the picker's own key (localStorage `sala-colortry`). The picker is for the dark theme only
(colortool.js draws nothing in the light one), so in the light theme the popup has no empty line for it.

A headless Chromium at 320, 360, 390 and 1280 px wide, dark (skipped where none is installed; GitHub CI runs it). Held, at each width:
  - the popup has the colour line, in the popup, with the round button in it, drawn at least 44 px high and inside the popup, the popup inside the window;
  - the button opens the panel inside the window, the popup stays open, a preset changes the stored look and the page's accent, and the page does not scroll sideways;
  - Escape closes the panel first and the popup second;
and in the light theme the popup has no colour line.
"""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_bar_ui import key
from helpers_v3_menu_ui import click, menu_at

WIDTHS = [pytest.param((320, 844), id="320"), pytest.param((360, 844), id="360"), pytest.param((390, 844), id="390"), pytest.param((1280, 800), id="1280")]
POP_OPEN = "(() => { const p = document.getElementById('v3-acc-pop'); return !!p && !p.hidden && p.getClientRects().length > 0; })()"
PANEL_OPEN = "(() => { const p = document.getElementById('ct-pop'); return !!p && !p.hidden && p.getClientRects().length > 0; })()"
KEY = "sala-colortry"

SHAPE = r"""(() => {
  const pop = document.getElementById('v3-acc-pop'), btn = pop && pop.querySelector('#ct-btn');
  const box = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right, w: b.width, h: b.height }; };
  const row = btn && (btn.closest('.v3-row') || btn.parentElement);
  return { hasBtn: !!btn, btn: btn && box(btn), row: row && box(row), pop: box(pop), w: innerWidth, h: innerHeight,
           label: row ? row.textContent.trim() : '', scrollW: document.documentElement.scrollWidth };
})()"""

PANEL = r"""(() => { const p = document.getElementById('ct-pop'), b = p.getBoundingClientRect();
  return { t: b.top, b: b.bottom, l: b.left, r: b.right, w: innerWidth, h: innerHeight, scrollW: document.documentElement.scrollWidth }; })()"""

LOOK = "(() => { const s = localStorage.getItem(%s); return s ? JSON.parse(s) : null; })()" % json.dumps(KEY)
ACCENT = "getComputedStyle(document.documentElement).getPropertyValue('--accent-solid').trim()"


def popup_at(browser, served, monkeypatch, size, scheme):
    menu_at(browser, served, monkeypatch, size, scheme, popup=False)
    assert wait_for(browser, "!!document.getElementById('v3-acc-row') && document.getElementById('v3-acc-row').getClientRects().length > 0", 10.0)
    click(browser, "#v3-acc-row")
    assert wait_for(browser, POP_OPEN, 5.0)


REACHABLE = """(() => { const e = document.querySelector(%s); e.scrollIntoView({ block: 'center' }); const b = e.getBoundingClientRect();
  const at = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!at && e.contains(at); })()"""


def press_when_reachable(browser, selector):
    """The panel scrolls where the window is short, and it places itself again after a scroll: scroll to the entry until the point a hand would press is on it, then press."""
    for _ in range(10):
        if browser.evaluate(REACHABLE % json.dumps(selector)):
            time.sleep(0.2)
            if browser.evaluate(REACHABLE % json.dumps(selector)):
                break
        time.sleep(0.2)
    click(browser, selector)


@pytest.mark.parametrize("size", WIDTHS)
def test_the_popup_has_a_colour_line_that_fits(served, browser, monkeypatch, size):
    popup_at(browser, served, monkeypatch, size, "dark")
    assert wait_for(browser, "!!document.querySelector('#v3-acc-pop #ct-btn') && document.querySelector('#v3-acc-pop #ct-btn').getClientRects().length > 0", 10.0), \
        "the account popup has no colour picker button"
    s = browser.evaluate(SHAPE)
    assert s["row"]["h"] >= 44 and s["btn"]["h"] >= 44 and s["btn"]["w"] >= 44, s
    assert s["label"], s   # the line says what it is
    p = s["pop"]
    assert p["l"] >= 0 and p["r"] <= s["w"] and p["t"] >= 0 and p["b"] <= s["h"], s
    assert s["btn"]["l"] >= p["l"] and s["btn"]["r"] <= p["r"] and s["row"]["l"] >= p["l"] - 1 and s["row"]["r"] <= p["r"] + 1, s
    assert s["scrollW"] <= s["w"], s


@pytest.mark.parametrize("size", WIDTHS)
def test_a_preset_changes_the_stored_look_and_the_page(served, browser, monkeypatch, size):
    popup_at(browser, served, monkeypatch, size, "dark")
    assert wait_for(browser, "!!document.querySelector('#v3-acc-pop #ct-btn') && document.querySelector('#v3-acc-pop #ct-btn').getClientRects().length > 0", 10.0), \
        "the account popup has no colour picker button"
    assert browser.evaluate(LOOK) is None
    before = browser.evaluate(ACCENT)
    click(browser, "#v3-acc-pop #ct-btn")
    assert wait_for(browser, PANEL_OPEN, 5.0)
    s = browser.evaluate(PANEL)
    assert s["l"] >= 0 and s["r"] <= s["w"] and s["t"] >= 0 and s["b"] <= s["h"] and s["scrollW"] <= s["w"], s
    assert browser.evaluate(POP_OPEN), "the popup shut when the picker opened"
    press_when_reachable(browser, ".ct-preset[data-p=sky]")
    assert wait_for(browser, f"{ACCENT} === '#2a6fd0'", 5.0), (before, browser.evaluate(ACCENT))
    assert before != "#2a6fd0"
    look = browser.evaluate(LOOK)
    assert look and look.get("link") == "#7cb7ff" and look.get("solid") == "#2a6fd0", look
    assert browser.evaluate(POP_OPEN), "the popup shut when a preset was pressed"
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("size", [pytest.param((390, 844), id="390")])
def test_escape_closes_the_panel_then_the_popup(served, browser, monkeypatch, size):
    popup_at(browser, served, monkeypatch, size, "dark")
    assert wait_for(browser, "!!document.querySelector('#v3-acc-pop #ct-btn')", 10.0), "the account popup has no colour picker button"
    click(browser, "#v3-acc-pop #ct-btn")
    assert wait_for(browser, PANEL_OPEN, 5.0)
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, f"!({PANEL_OPEN})", 5.0)
    assert browser.evaluate(POP_OPEN)
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, f"!({POP_OPEN})", 5.0)


def test_the_light_theme_has_no_colour_line(served, browser, monkeypatch):
    popup_at(browser, served, monkeypatch, (390, 844), "light")
    assert browser.evaluate("!document.querySelector('#v3-acc-pop .ct-btn') || document.querySelector('#v3-acc-pop .ct-btn').getClientRects().length === 0")
    assert browser.evaluate("[...document.querySelectorAll('#v3-acc-pop .v3-row')].every((r) => r.getClientRects().length === 0 || r.offsetHeight >= 44)")
    assert browser.evaluate("![...document.querySelectorAll('#v3-acc-pop #v3-color-pick')].some((r) => r.getClientRects().length > 0)")
