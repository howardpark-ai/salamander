"""The two lists of the /v3 chat view (the "Your move" sheet under the bar and the waiting band above the input) and their cards use the page's whole width on a phone, in a headless Chromium (skipped when
none is installed; GitHub CI runs it). All names are invented.

The rule: the sheet is as wide as the page's bar (the buttons at the bar's right end are in the row of tabs only, not over the sheet), and its cards fill the sheet
less its own side padding, at 390 px and at any width up to 640 px; on a wide screen the sheet keeps its 920 px column.
Also held: with a sheet open, the tabs and the Shell, Reload and menu buttons are still what a press at their centre reaches (the strip is not over them). The cause was the layout: the strip was a
flex item beside the buttons, so its sheets could be no wider than the space the buttons left (about two thirds of a 390 px phone). Held here:
  - 390, 360 and 640 px, each list ("Your move" sheet: the viewport's width less 8 px a side; the waiting band, whose list holds a "Reply ready" row too: the viewport's width less 12 px a side) is that wide (within 1 px) and
    every card is the sheet's inner width (its width less its side padding, within 1 px);
  - 1000, 1040 and 1280 px: the sheet and its cards are not wider than 920 px (in the tabs' column, as before: its left edge is the tab row's);
  - Advanced on and off at 320, 360, 390, 399, 400, 401, 412, 480 and 640 px, the face as it is and 10% wider, the label short ("helper") and long
    ("backend-reviewer-lane-3-b"), the sheet shut and open: up to 760 px the strip holds only the drawer's button, the session's label and the buttons that remain (the Your move
    tab, Reload and Shell are not drawn there: test_v3_strip_cleared_ui.py); every button drawn is at least 32 x 32 px and a press at its centre reaches it, with Advanced on
    the label is drawn between the drawer's button and the menu button, ellipsizes and ends inside the bar, and the shut bar is one row (at most 92 px high);
  - at each of these there is no sideways scroll: the page, the bar and the sheet are no wider than their own box;
  - in light and in dark.

What a wrong answer costs: a third of a phone's screen left empty beside every row of a list the owner reads to decide what to do next. The rest of the strip is
test_chat_onit_ui.py and test_v3_strip_ui.py."""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, click, waiting
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import open_at, steady

SHEETS = [("move", MOVE_TAB, "chat-strip-wait-panel"), ("onit", None, "chat-strip-onit-panel")]   # the second list is the band above the input: always open, no tab to press
PHONES = [pytest.param((390, 844), id="390"), pytest.param((360, 740), id="360"), pytest.param((640, 900), id="640")]

MEASURE = """(() => {
  const sheet = document.getElementById(%r), bar = document.querySelector('#v3-bar'), cs = getComputedStyle(sheet);
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, w: b.width }; };
  const inner = parseFloat(cs.width) - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);   // the phone's card has a 1 px border
  const ids = ['chat-strip-tab-move', 'shell-btn', 'menu-reload', 'top-menu-btn'], hit = {}, btn = {};
  for (const id of ids) { const e = document.getElementById(id), b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    if (!b.width) continue;   // not drawn: the menu button with Advanced off (its menu is empty)
    hit[id] = e === n || e.contains(n); btn[id] = { w: b.width, h: b.height }; }
  return { hit, btn, tabs_l: document.querySelector('#chat-strip-wait .wait-bar').getBoundingClientRect().left, shown: sheet.getClientRects().length > 0, sheet: box(sheet), bar: box(bar), composer: box(document.getElementById('composer')), band: box(document.getElementById('chat-wait-band')), view: document.documentElement.clientWidth, inner,
    cards: [...sheet.querySelectorAll('.wait-row')].map((r) => box(r)),
    scroll: { page: [document.documentElement.scrollWidth, document.documentElement.clientWidth], bar: [bar.scrollWidth, bar.clientWidth], sheet: [sheet.scrollWidth, sheet.clientWidth] } };
})()"""


def lines() -> list[dict]:
    """The second list: an open line, and a line the session marked ready ("Reply ready"), both with a long title."""
    now = int(time.time())
    title = "a line whose title keeps going and going until a phone cannot hold it "
    return [{"text": "Open line " + title, "at": now - 600}, {"text": "Ready line " + title, "at": now - 900, "ready": now - 100}]


def sheet_at(browser, served, monkeypatch, size, scheme, tab, panel, advanced=False) -> dict:
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=api_chat(waiting=waiting(3), motion=lines()), advanced=advanced)
    assert wait_for(browser, "!document.querySelector('#chat-strip-wait').hidden && document.querySelectorAll('#chat-strip-wait .wait-tab').length === 1 && document.querySelectorAll('#chat-wait-band .wait-row').length > 0", 15.0)
    if tab:   # the Your move list is a sheet the tab opens; the band's list is open already
        click(browser, tab)
    assert wait_for(browser, f"document.getElementById('{panel}').getClientRects().length > 0", 10.0)
    steady(browser, "#" + panel)
    got = browser.evaluate(MEASURE % panel)
    assert got["shown"] and got["cards"], got
    return got


def no_sideways_scroll(got: dict) -> None:
    for name, (scroll, client) in got["scroll"].items():
        assert scroll <= client + 1, (name, got["scroll"])


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", PHONES)
@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
def test_on_a_phone_the_sheet_and_its_cards_use_the_whole_width(served, browser, monkeypatch, size, scheme, name, tab, panel):
    got = sheet_at(browser, served, monkeypatch, size, scheme, tab, panel)
    if name == "move":
        # a phone's list is a card 8 px in from each side (the controls float over the screen, the bar is no row): the page's width less those margins
        assert abs(got["sheet"]["l"] - got["bar"]["l"] - 8) <= 1 and abs(got["sheet"]["w"] - (got["view"] - 16)) <= 1, got
    else:
        # the band above the input is 12 px in from each side of the composer, which is the page's width; its list fills it less the band's 1 px border
        band = got["band"]
        assert abs(band["l"] - got["composer"]["l"] - 12) <= 1 and abs(band["w"] - (got["view"] - 24)) <= 1, got
        assert abs(got["sheet"]["w"] - (band["w"] - 2)) <= 1, got
    for card in got["cards"]:
        assert abs(card["w"] - got["inner"]) <= 1, (card, got)
    if name == "onit":
        assert len(got["cards"]) == 2, "the Reply ready row is in the same list"
    no_sideways_scroll(got)


@pytest.mark.parametrize("size", [pytest.param((1000, 800), id="1000"), pytest.param((1040, 800), id="1040"), pytest.param((1280, 800), id="1280")])
@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
def test_on_a_wide_screen_the_sheet_and_its_cards_stay_within_920_px(served, browser, monkeypatch, size, name, tab, panel):
    """At 1000 and 1040 px the tabs' column is narrower than 920 px, so the sheet fills it from the tab row's left edge (it is not centred 40 px in from it)."""
    got = sheet_at(browser, served, monkeypatch, size, "dark", tab, panel)
    assert got["sheet"]["w"] <= 920 + 1, got
    assert all(card["w"] <= 920 for card in got["cards"]), got
    if name == "move":
        assert abs(got["sheet"]["l"] - got["tabs_l"]) <= 2, "the column sits under the tabs, in the tabs' column, as it did"
    else:   # the band keeps its column inside the composer: no wider than 920 px, 12 px in from the composer's edges where that is narrower
        assert got["band"]["w"] <= 920 + 1 and got["band"]["l"] >= got["composer"]["l"] + 12 - 1 and got["band"]["r"] <= got["composer"]["r"] - 12 + 1, got
    no_sideways_scroll(got)


@pytest.mark.parametrize("size", [pytest.param((390, 844), id="390"), pytest.param((1280, 800), id="1280")])
@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
def test_with_a_sheet_open_every_bar_button_and_tab_is_still_the_one_a_press_reaches(served, browser, monkeypatch, size, name, tab, panel, advanced):
    got = sheet_at(browser, served, monkeypatch, size, "dark", tab, panel, advanced)
    # at every width (the top is the phone's) with Advanced off none of these is drawn in the strip (the tab, Shell and Reload are gone from it, the menu button needs Advanced): nothing to press;
    # with the band the page's other list, it is open in the "onit" case and must not cover any of them either
    assert got["hit"] or not advanced, got["hit"]
    assert all(got["hit"].values()), got["hit"]
    assert ("top-menu-btn" in got["btn"]) is advanced, "the menu button is on the bar with Advanced on only (a phone's Shell is a row of the account popup, not of this menu)"
    assert all(v["w"] >= 32 and v["h"] >= 32 for v in got["btn"].values()), got["btn"]


LONG = "backend-reviewer-lane-3-b"
# The tabs' words 10% wider than the page's own face (a CI machine's fonts are not a dev box's): the tabs' room must come from what they need, not from one measurement
WIDE = "#chat-strip-wait .wait-tab, #v3-pill { letter-spacing: .1em !important; }"
ADV_MEASURE = """((label, panel, advanced, wide) => {
  const root = document.documentElement, who = document.querySelector('#v3-pill .v3-pill-name');
  if (wide) { const st = document.createElement('style'); st.textContent = wide; document.head.append(st); }
  if (advanced) { root.setAttribute('data-v3-advanced', ''); root.setAttribute('data-advanced', ''); }
  SalaV3Rail.pill('probe-key', label);   // the pill is the session's name on a phone, drawn with Advanced off too
  const ids = ['v3-rail-open', 'chat-strip-tab-move', 'v3-pill', 'shell-btn', 'menu-reload', 'top-menu-btn'], hit = {}, box = {};   // the tabs, Shell and Reload are not drawn up to 760 px: their width is 0
  for (const id of ids) { const e = document.getElementById(id), b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    if (!b.width) continue;   // not drawn: the drawer's button with Advanced off
    hit[id] = e === n || e.contains(n); box[id] = { w: b.width, h: b.height, l: b.left, r: b.right }; }
  const sheet = panel && document.getElementById(panel), wb = document.querySelector('#chat-strip-wait .wait-bar'), help = wb.querySelector('.wait-help');
  const barbox = document.getElementById('v3-bar').getBoundingClientRect(), wcs = getComputedStyle(who);
  return { hit, box, bar_r_edge: barbox.right, ell: [wcs.textOverflow, wcs.overflowX, wcs.whiteSpace], clip: [who.scrollWidth, who.clientWidth],
    bar_l_edge: barbox.left, bar: wb.getBoundingClientRect().width, row_h: wb.getBoundingClientRect().height, v3bar_h: barbox.height, bar_r: wb.getBoundingClientRect().right, help: help && !help.hidden ? help.getBoundingClientRect().left : null, view: root.clientWidth,
    cols: getComputedStyle(document.getElementById('v3-bar')).gridTemplateColumns, open: !!sheet && sheet.getClientRects().length > 0, page: [root.scrollWidth, root.clientWidth] };
})(%s, %s, %s, %s)"""


ADV_SIZES = [pytest.param((w, 800), id=str(w)) for w in (320, 360, 390, 399, 400, 401, 412, 480, 640)]


def _adv_cases():
    """A pairwise set, not the 144-case product: with Advanced on every pair of values (width, wide face, label, shut or open) appears at least once, and with it off every pair
    of (width, wide face, shut or open) does (the label is not drawn then, so it is no factor there). Each width gets two complementary rows from each set."""
    on = [((False, "helper", False), (True, LONG, True)), ((False, LONG, True), (True, "helper", False)),
          ((False, "helper", True), (True, LONG, False)), ((False, LONG, False), (True, "helper", True))]
    off = [((False, False), (True, True)), ((False, True), (True, False))]
    cases = []
    for i, size in enumerate(ADV_SIZES):
        for wide, label, opened in on[i % 4]:
            cases.append(pytest.param(label, opened, size.values[0], WIDE if wide else None, True, id=f"{size.id}-advanced-{'long' if label == LONG else 'short'}-{'wide' if wide else 'font'}-{'open' if opened else 'shut'}"))
        for wide, opened in off[i % 2]:
            cases.append(pytest.param("helper", opened, size.values[0], WIDE if wide else None, False, id=f"{size.id}-plain-{'wide' if wide else 'font'}-{'open' if opened else 'shut'}"))
    return cases


@pytest.mark.parametrize("label,opened,size,wide,advanced", _adv_cases())
def test_with_advanced_on_a_long_session_label_leaves_the_tabs_their_room(served, browser, monkeypatch, label, opened, size, wide, advanced):
    """Up to 760 px the strip holds the drawer's button, the session's label and the buttons that remain, so a long name never pushes a button off the bar: the label ellipsizes
    between the drawer's button and the menu button, the bar is one row and no wider than the screen, in a wider face, at every phone width from 320 px."""
    open_at(browser, served, monkeypatch, "/v3/chat", size, "dark", doc=api_chat(waiting=waiting(3), motion=lines()))
    assert wait_for(browser, "!document.querySelector('#chat-strip-wait').hidden && document.querySelectorAll('#chat-strip-wait .wait-tab').length === 1 && document.querySelectorAll('#chat-wait-band .wait-row').length > 0", 15.0)
    if opened:
        click(browser, MOVE_TAB)
        assert wait_for(browser, "document.getElementById('chat-strip-wait-panel').getClientRects().length > 0", 10.0)
        steady(browser, "#chat-strip-wait-panel")
    got = browser.evaluate(ADV_MEASURE % (json.dumps(label), json.dumps("chat-strip-wait-panel" if opened else None), json.dumps(advanced), json.dumps(wide)))
    assert got["open"] == opened, got
    assert all(got["hit"].values()), got["hit"]
    assert got["page"][0] <= got["page"][1] + 1, got
    for id, b in got["box"].items():
        assert b["w"] >= 32 and b["h"] >= 32, (id, got)
    for gone in ("chat-strip-tab-move", "shell-btn", "menu-reload"):
        assert gone not in got["box"], (f"{gone} is not drawn in the strip of a phone", got)
    assert all(b["r"] <= got["bar_r_edge"] + 1 for b in got["box"].values()), ("every button stays inside the bar", got)
    if advanced:
        who = got["box"].get("v3-pill")
        assert who, ("the session's pill is drawn on a phone, the tabs no longer need its room", got)
        assert got["ell"] == ["ellipsis", "hidden", "nowrap"], ("the label ellipsizes", got)
        assert "v3-rail-open" in got["box"] and "top-menu-btn" in got["box"], ("with Advanced on the drawer's button and the menu button are drawn", got)
        assert who["l"] >= got["box"]["v3-rail-open"]["r"] - 1 and who["r"] <= got["box"]["top-menu-btn"]["l"] + 1, ("the pill sits between the drawer's button and the menu button", got)
        if label == "helper":
            assert got["clip"][0] <= got["clip"][1] + 1, ("a short label is not cut", got)
    else:
        assert "v3-pill" in got["box"] and "top-menu-btn" not in got["box"], ("with Advanced off the pill is drawn as a label and there is no menu button", got)
    if not opened:
        assert got["v3bar_h"] <= 92, ("the shut bar is one row, not a tall column", got)
