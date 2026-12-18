"""The account avatar on the folded icon rail, and the version above the account row, in a browser (static/v3-menu.js, v3-menu.css, v3-rail.css, v3.css).

A headless Chromium (skipped where none is installed; GitHub CI runs it), at 1280 wide (the docked sidebar, open and folded) and at 390 and 320 wide (a phone: the
sidebar is the drawer, which is never the folded rail). Held:
  - folded: the account row is drawn as its avatar alone at the bottom of the icon column (a 44 px button inside the 60 px rail, a name for a screen reader, no label, no
    chevron, no version line); a press opens the same one popup (#v3-acc-pop, with its Theme line) to the right of the rail, inside the window; Escape shuts it and the
    focus goes back to the avatar; the avatar takes the keyboard's focus;
  - open: the version line sits above the account row, outside the popup, with the popup shut and open; the row keeps its name and chevron;
  - a phone: the drawer shows the row with its name (a saved fold choice does not turn the drawer into a rail), the version above it, and the popup opens upward inside
    the window.
"""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP
from helpers_v3_bar_ui import key
from helpers_v3_menu_ui import VERSION, click, menu_at

PHONE_390 = (390, 844)
PHONE_320 = (320, 640)
PHONES = [pytest.param(PHONE_390, id="phone-390"), pytest.param(PHONE_320, id="phone-320")]

BOX = "((e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right, w: b.width, h: b.height }; })"
OPEN = "(() => { const p = document.getElementById('v3-acc-pop'); return !!p && !p.hidden && p.getClientRects().length > 0; })()"
SHUT = "(() => { const p = document.getElementById('v3-acc-pop'); return !!p && (p.hidden || p.getClientRects().length === 0); })()"
# the version line is drawn and its box is above the account row's (read where it is waited for, so a layout still settling is not read)
VERSION_ABOVE_ROW = f"""(() => {{
  const v = document.getElementById('v3-version'), r = document.getElementById('v3-acc-row');
  if (!v || !r || !v.getClientRects().length || !r.getClientRects().length) return false;
  const box = {BOX}, vb = box(v), rb = box(r);
  return vb.b <= rb.t + 1 && vb.t >= 0;
}})()"""
FOLDED = "document.documentElement.getAttribute('data-v3-side') === 'folded'"
RAIL_AVATAR = f"""(() => {{
  const r = document.getElementById('v3-acc-row'), s = document.getElementById('sidebar');
  if (!r || !r.getClientRects().length) return false;
  const b = {BOX}(r), sb = {BOX}(s);
  return b.w >= 44 && b.h >= 44 && b.r <= sb.r && b.b <= innerHeight && b.b >= innerHeight - 24;
}})()"""


def fold_the_rail(browser) -> None:
    browser.evaluate("document.getElementById('v3-side-fold').click(); ''")
    assert wait_for(browser, FOLDED, 5.0)
    assert wait_for(browser, RAIL_AVATAR, 5.0), browser.evaluate("JSON.stringify(document.getElementById('v3-acc-row').getBoundingClientRect())")


def wait_version(browser) -> None:
    assert wait_for(browser, "!!document.getElementById('v3-version') && document.getElementById('v3-version').textContent.length > 0", 10.0)


def test_folded_rail_draws_the_account_avatar_alone_at_the_bottom(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, DESKTOP, "light", popup=False)
    wait_version(browser)
    fold_the_rail(browser)
    got = browser.evaluate(f"""(() => {{
      const r = document.getElementById('v3-acc-row'), box = {BOX}, vis = (e) => !!e && e.getClientRects().length > 0, side = document.getElementById('sidebar');
      return {{ row: box(r), side: box(side), dot: vis(r.querySelector('.v3-acc-dot')) && box(r.querySelector('.v3-acc-dot')).w >= 20, label: vis(r.querySelector('.v3-acc-row-l')),
        chev: vis(r.querySelector('.v3-acc-chev')), version: vis(document.getElementById('v3-version')), appVersion: vis(document.getElementById('v3-app-version')),
        name: r.getAttribute('aria-label') || r.textContent.trim(), tag: r.tagName, tab: r.tabIndex, disabled: r.disabled, rows: document.querySelectorAll('#v3-acc-row').length,
        pops: document.querySelectorAll('#v3-acc-pop').length, footKids: [...document.getElementById('v3-side-foot').children].filter(vis).map((e) => e.id) }};
    }})()""")
    assert got["rows"] == 1 and got["pops"] == 1, got
    assert got["tag"] == "BUTTON" and got["tab"] >= 0 and not got["disabled"], got   # reachable by keyboard
    assert got["row"]["w"] >= 44 and got["row"]["h"] >= 44 and got["row"]["r"] <= got["side"]["r"], got   # a 44 px target inside the rail
    assert got["dot"] and not got["label"] and not got["chev"], got   # the avatar circle alone
    assert not got["version"] and not got["appVersion"], got   # the rail shows no version
    assert got["footKids"] == ["v3-acc-row"], got
    assert got["name"], got
    browser.evaluate("document.getElementById('v3-acc-row').focus(); ''")
    assert browser.evaluate("document.activeElement && document.activeElement.id") == "v3-acc-row"


def test_a_press_on_the_folded_avatar_opens_the_one_popup_to_the_right_of_the_rail(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, DESKTOP, "dark", popup=False)
    wait_version(browser)
    fold_the_rail(browser)
    assert browser.evaluate(SHUT)
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    s = browser.evaluate(f"""(() => {{
      const box = {BOX}, pop = document.getElementById('v3-acc-pop'), row = document.getElementById('v3-acc-row'), theme = document.getElementById('v3-theme');
      return {{ pop: box(pop), row: box(row), w: innerWidth, h: innerHeight, expanded: row.getAttribute('aria-expanded'), pops: document.querySelectorAll('#v3-acc-pop').length,
        themeShown: !!theme && pop.contains(theme) && theme.getClientRects().length > 0, themeBox: theme ? box(theme) : null, popInSide: document.getElementById('sidebar').contains(pop) }};
    }})()""")
    assert s["pops"] == 1 and s["expanded"] == "true" and not s["popInSide"], s
    assert s["themeShown"], s   # the popup's Theme line is the same one the open row's popup has
    assert s["pop"]["l"] >= s["row"]["r"], s   # to the right of the rail
    assert s["pop"]["t"] >= 0 and s["pop"]["b"] <= s["h"] and s["pop"]["r"] <= s["w"], s   # on screen
    assert s["themeBox"]["t"] >= s["pop"]["t"] - 1 and s["themeBox"]["b"] <= s["pop"]["b"] + 1, s
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, SHUT, 5.0)
    assert browser.evaluate("document.activeElement && document.activeElement.id") == "v3-acc-row"
    assert browser.evaluate(f"({RAIL_AVATAR})")   # the rail is still the rail


def test_open_sidebar_has_the_version_above_the_account_row(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, DESKTOP, "light", popup=False)
    wait_version(browser)
    assert wait_for(browser, VERSION_ABOVE_ROW, 5.0), browser.evaluate("JSON.stringify([document.getElementById('v3-version').getBoundingClientRect(), document.getElementById('v3-acc-row').getBoundingClientRect()])")
    s = browser.evaluate(f"""(() => {{ const r = document.getElementById('v3-acc-row'), v = document.getElementById('v3-version'), vis = (e) => !!e && e.getClientRects().length > 0;
      return {{ text: v.textContent, inPop: document.getElementById('v3-acc-pop').contains(v), label: vis(r.querySelector('.v3-acc-row-l')), chev: vis(r.querySelector('.v3-acc-chev')),
        w: {BOX}(r).w, version: getComputedStyle(v).fontWeight }}; }})()""")
    assert s["text"] == VERSION and not s["inPop"] and s["label"] and s["chev"] and s["w"] > 100, s
    click(browser, "#v3-acc-row")   # with the popup open the version is still above the row
    assert wait_for(browser, OPEN, 5.0)
    assert wait_for(browser, VERSION_ABOVE_ROW, 5.0)


@pytest.mark.parametrize("size", PHONES)
def test_phone_drawer_keeps_the_row_with_its_name_the_version_above_it_and_the_popup_on_screen(served, browser, monkeypatch, size):
    menu_at(browser, served, monkeypatch, size, "dark", popup=False)
    wait_version(browser)
    browser.evaluate("document.documentElement.setAttribute('data-v3-side', 'folded'); ''")   # a saved fold choice must not turn the drawer into a rail
    assert wait_for(browser, VERSION_ABOVE_ROW, 5.0), browser.evaluate("JSON.stringify([document.getElementById('v3-version').getBoundingClientRect(), document.getElementById('v3-acc-row').getBoundingClientRect()])")
    s = browser.evaluate(f"""(() => {{ const r = document.getElementById('v3-acc-row'), vis = (e) => !!e && e.getClientRects().length > 0, b = {BOX}(r);
      return {{ label: vis(r.querySelector('.v3-acc-row-l')), w: b.w, h: b.h, inside: b.l >= 0 && b.r <= innerWidth }}; }})()""")
    assert s["label"] and s["w"] > 100 and s["h"] >= 44 and s["inside"], s
    click(browser, "#v3-acc-row")
    assert wait_for(browser, OPEN, 5.0)
    p = browser.evaluate(f"""(() => {{ const box = {BOX}, pop = document.getElementById('v3-acc-pop'), row = document.getElementById('v3-acc-row'), theme = document.getElementById('v3-theme');
      return {{ pop: box(pop), row: box(row), w: innerWidth, h: innerHeight, theme: !!theme && pop.contains(theme) && theme.getClientRects().length > 0 }}; }})()""")
    assert p["theme"], p
    assert p["pop"]["b"] <= p["row"]["t"] + 1 and p["pop"]["t"] >= 0 and p["pop"]["l"] >= 0 and p["pop"]["r"] <= p["w"], p
