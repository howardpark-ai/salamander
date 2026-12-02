"""The two dropdown sheets of the /v3 chat view ("Your move" and "On it") and their cards use the bar's whole width on a phone, in a headless Chromium (skipped when
none is installed; GitHub CI runs it). All names are invented.

The rule: the sheet is as wide as the page's bar (the buttons at the bar's right end are in the row of tabs only, not over the sheet), and its cards fill the sheet
less its own side padding, at 390 px and at any width up to 640 px; on a wide screen the sheet keeps its 920 px column.
Also held: with a sheet open, the tabs and the Shell, Reload and menu buttons are still what a press at their centre reaches (the strip is not over them). The cause was the layout: the strip was a
flex item beside the buttons, so its sheets could be no wider than the space the buttons left (about two thirds of a 390 px phone). Held here:
  - 390, 360 and 640 px, each sheet ("Your move", "On it", whose list holds a "Reply ready" row too): the sheet's box is the viewport's width (within 1 px) and
    every card is the sheet's inner width (its width less its side padding, within 1 px);
  - 1280 px: the sheet and its cards are not wider than 920 px (in the tabs' column, as before: its left edge is the tab row's);
  - at each of these there is no sideways scroll: the page, the bar and the sheet are no wider than their own box;
  - in light and in dark.

What a wrong answer costs: a third of a phone's screen left empty beside every row of a list the owner reads to decide what to do next. The rest of the strip is
test_chat_onit_ui.py and test_v3_strip_ui.py."""

from __future__ import annotations

import time

import pytest

from test_board_items_ui import wait_for
from test_chat_onit_ui import MOVE_TAB, ONIT_TAB, click, waiting
from test_chat_session_view_ui import api_chat
from test_v3_bar_ui import open_at, steady

SHEETS = [("move", MOVE_TAB, "chat-strip-wait-panel"), ("onit", ONIT_TAB, "chat-strip-onit-panel")]
PHONES = [pytest.param((390, 844), id="390"), pytest.param((360, 740), id="360"), pytest.param((640, 900), id="640")]

MEASURE = """(() => {
  const sheet = document.getElementById(%r), bar = document.querySelector('#v3-bar'), cs = getComputedStyle(sheet);
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, w: b.width }; };
  const inner = parseFloat(cs.width) - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  const ids = ['chat-strip-tab-move', 'chat-strip-tab-onit', 'shell-btn', 'menu-reload', 'top-menu-btn'], hit = {}, btn = {};
  for (const id of ids) { const e = document.getElementById(id), b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    hit[id] = e === n || e.contains(n); btn[id] = { w: b.width, h: b.height }; }
  return { hit, btn, tabs_l: document.querySelector('#chat-strip-wait .wait-bar').getBoundingClientRect().left, shown: sheet.getClientRects().length > 0, sheet: box(sheet), bar: box(bar), view: document.documentElement.clientWidth, inner,
    cards: [...sheet.querySelectorAll('.wait-row')].map((r) => box(r)),
    scroll: { page: [document.documentElement.scrollWidth, document.documentElement.clientWidth], bar: [bar.scrollWidth, bar.clientWidth], sheet: [sheet.scrollWidth, sheet.clientWidth] } };
})()"""


def lines() -> list[dict]:
    """The second list: an open line, and a line the session marked ready ("Reply ready"), both with a long title."""
    now = int(time.time())
    title = "a line whose title keeps going and going until a phone cannot hold it "
    return [{"text": "Open line " + title, "at": now - 600}, {"text": "Ready line " + title, "at": now - 900, "ready": now - 100}]


def sheet_at(browser, served, monkeypatch, size, scheme, tab, panel) -> dict:
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=api_chat(waiting=waiting(3), motion=lines()))
    assert wait_for(browser, "!document.querySelector('#chat-strip-wait').hidden && document.querySelectorAll('#chat-strip-wait .wait-tab').length === 2", 15.0)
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
    assert abs(got["sheet"]["l"] - got["bar"]["l"]) <= 1 and abs(got["sheet"]["w"] - got["view"]) <= 1, got
    for card in got["cards"]:
        assert abs(card["w"] - got["inner"]) <= 1, (card, got)
    if name == "onit":
        assert len(got["cards"]) == 2, "the Reply ready row is in the same list"
    no_sideways_scroll(got)


@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
def test_on_a_wide_screen_the_sheet_and_its_cards_stay_within_920_px(served, browser, monkeypatch, name, tab, panel):
    got = sheet_at(browser, served, monkeypatch, (1280, 800), "dark", tab, panel)
    assert got["sheet"]["w"] <= 920 + 1, got
    assert all(card["w"] <= 920 for card in got["cards"]), got
    assert abs(got["sheet"]["l"] - got["tabs_l"]) <= 2, "the column sits under the tabs, in the tabs' column, as it did"
    no_sideways_scroll(got)


@pytest.mark.parametrize("size", [pytest.param((390, 844), id="390"), pytest.param((1280, 800), id="1280")])
@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
def test_with_a_sheet_open_every_bar_button_and_tab_is_still_the_one_a_press_reaches(served, browser, monkeypatch, size, name, tab, panel):
    got = sheet_at(browser, served, monkeypatch, size, "dark", tab, panel)
    assert got["hit"] and all(got["hit"].values()), got["hit"]
    assert all(v["w"] >= 32 and v["h"] >= 32 for v in got["btn"].values()), got["btn"]
