"""The two dropdown sheets of the /v3 chat view ("Your move" and "On it") and their cards use the bar's whole width on a phone, in a headless Chromium (skipped when
none is installed; GitHub CI runs it). All names are invented.

The rule: the sheet is as wide as the page's bar (the buttons at the bar's right end are in the row of tabs only, not over the sheet), and its cards fill the sheet
less its own side padding, at 390 px and at any width up to 640 px; on a wide screen the sheet keeps its 920 px column.
Also held: with a sheet open, the tabs and the Shell, Reload and menu buttons are still what a press at their centre reaches (the strip is not over them). The cause was the layout: the strip was a
flex item beside the buttons, so its sheets could be no wider than the space the buttons left (about two thirds of a 390 px phone). Held here:
  - 390, 360 and 640 px, each sheet ("Your move", "On it", whose list holds a "Reply ready" row too): the sheet's box is the viewport's width (within 1 px) and
    every card is the sheet's inner width (its width less its side padding, within 1 px);
  - 1000, 1040 and 1280 px: the sheet and its cards are not wider than 920 px (in the tabs' column, as before: its left edge is the tab row's);
  - Advanced on and off at 320, 360, 390, 399, 400, 401, 412, 480 and 640 px, the face as it is and 10% wider, the label short ("helper") and long
    ("backend-reviewer-lane-3-b"), the sheet shut and open (its (?) in the tab row): every tab and button is at least 32 x 32 px, the label is not drawn beside the tabs (Advanced on; it is drawn where the bar has no tabs: test_v3_bar_one_row_ui.py), from 360 px the Your move tab is at least 39 px wide (100 px with Advanced on) and at most 80 px high (the On it tab and the row of tabs too:
    one line or two short ones, never a column of letters, and no jump across the 400 px line), the shut bar is at most 92 px high, the On it tab ends before the (?),
    the tab row is at least 120 px wide, and a press at the centre of every control reaches it;
  - at each of these there is no sideways scroll: the page, the bar and the sheet are no wider than their own box;
  - in light and in dark.

What a wrong answer costs: a third of a phone's screen left empty beside every row of a list the owner reads to decide what to do next. The rest of the strip is
test_chat_onit_ui.py and test_v3_strip_ui.py."""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, ONIT_TAB, click, waiting
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import open_at, steady

SHEETS = [("move", MOVE_TAB, "chat-strip-wait-panel"), ("onit", ONIT_TAB, "chat-strip-onit-panel")]
PHONES = [pytest.param((390, 844), id="390"), pytest.param((360, 740), id="360"), pytest.param((640, 900), id="640")]

MEASURE = """(() => {
  const sheet = document.getElementById(%r), bar = document.querySelector('#v3-bar'), cs = getComputedStyle(sheet);
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, w: b.width }; };
  const inner = parseFloat(cs.width) - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  const ids = ['chat-strip-tab-move', 'chat-strip-tab-onit', 'shell-btn', 'menu-reload', 'top-menu-btn'], hit = {}, btn = {};
  for (const id of ids) { const e = document.getElementById(id), b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    if (!b.width) continue;   // not drawn: the menu button with Advanced off (its menu is empty)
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


def sheet_at(browser, served, monkeypatch, size, scheme, tab, panel, advanced=False) -> dict:
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=api_chat(waiting=waiting(3), motion=lines()), advanced=advanced)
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


@pytest.mark.parametrize("size", [pytest.param((1000, 800), id="1000"), pytest.param((1040, 800), id="1040"), pytest.param((1280, 800), id="1280")])
@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
def test_on_a_wide_screen_the_sheet_and_its_cards_stay_within_920_px(served, browser, monkeypatch, size, name, tab, panel):
    """At 1000 and 1040 px the tabs' column is narrower than 920 px, so the sheet fills it from the tab row's left edge (it is not centred 40 px in from it)."""
    got = sheet_at(browser, served, monkeypatch, size, "dark", tab, panel)
    assert got["sheet"]["w"] <= 920 + 1, got
    assert all(card["w"] <= 920 for card in got["cards"]), got
    assert abs(got["sheet"]["l"] - got["tabs_l"]) <= 2, "the column sits under the tabs, in the tabs' column, as it did"
    no_sideways_scroll(got)


@pytest.mark.parametrize("size", [pytest.param((390, 844), id="390"), pytest.param((1280, 800), id="1280")])
@pytest.mark.parametrize("name,tab,panel", SHEETS, ids=[s[0] for s in SHEETS])
@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
def test_with_a_sheet_open_every_bar_button_and_tab_is_still_the_one_a_press_reaches(served, browser, monkeypatch, size, name, tab, panel, advanced):
    got = sheet_at(browser, served, monkeypatch, size, "dark", tab, panel, advanced)
    assert got["hit"] and all(got["hit"].values()), got["hit"]
    assert ("top-menu-btn" in got["btn"]) is (advanced or size[0] <= 640), "the menu button is on the bar with Advanced on, and on a phone (it holds the Shell entry)"
    assert all(v["w"] >= 32 and v["h"] >= 32 for v in got["btn"].values()), got["btn"]


LABELS = [pytest.param("helper", id="short"), pytest.param("backend-reviewer-lane-3-b", id="long")]
# The tabs' words 10% wider than the page's own face (a CI machine's fonts are not a dev box's): the tabs' room must come from what they need, not from one measurement
WIDE = "#chat-strip-wait .wait-tab, #v3-rail-who { letter-spacing: .1em !important; }"
ADV_MEASURE = """((label, panel, advanced, wide) => {
  const root = document.documentElement, who = document.getElementById('v3-rail-who');
  if (wide) { const st = document.createElement('style'); st.textContent = wide; document.head.append(st); }
  if (advanced) { root.setAttribute('data-v3-advanced', ''); root.setAttribute('data-advanced', ''); who.hidden = false; who.textContent = label; }
  const ids = ['v3-rail-open', 'chat-strip-tab-move', 'chat-strip-tab-onit', 'v3-rail-who', 'shell-btn', 'menu-reload', 'top-menu-btn'], hit = {}, box = {};
  for (const id of ids) { const e = document.getElementById(id), b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    if (!b.width) continue;   // not drawn: the drawer's button with Advanced off
    hit[id] = e === n || e.contains(n); box[id] = { w: b.width, h: b.height, r: b.right }; }
  const sheet = panel && document.getElementById(panel), wb = document.querySelector('#chat-strip-wait .wait-bar'), help = wb.querySelector('.wait-help');
  const barbox = document.getElementById('v3-bar').getBoundingClientRect();
  return { hit, box, bar: wb.getBoundingClientRect().width, row_h: wb.getBoundingClientRect().height, v3bar_h: barbox.height, bar_r: wb.getBoundingClientRect().right, help: help && !help.hidden ? help.getBoundingClientRect().left : null, view: root.clientWidth,
    cols: getComputedStyle(document.getElementById('v3-bar')).gridTemplateColumns, open: !!sheet && sheet.getClientRects().length > 0, page: [root.scrollWidth, root.clientWidth] };
})(%s, %s, %s, %s)"""


ADV_SIZES = [pytest.param((w, 800), id=str(w)) for w in (320, 360, 390, 399, 400, 401, 412, 480, 640)]


@pytest.mark.parametrize("advanced", [pytest.param(True, id="advanced"), pytest.param(False, id="plain")])
@pytest.mark.parametrize("wide", [pytest.param(None, id="font"), pytest.param(WIDE, id="wide")])
@pytest.mark.parametrize("size", ADV_SIZES)
@pytest.mark.parametrize("label", LABELS)
@pytest.mark.parametrize("opened", [pytest.param(False, id="shut"), pytest.param(True, id="open")])
def test_with_advanced_on_a_long_session_label_leaves_the_tabs_their_room(served, browser, monkeypatch, label, opened, size, wide, advanced):
    """The tabs' column is the least that holds the tabs (the Your move dot, the On it tab, and the (?) an open list adds), and the label's column is at most a quarter of the
    bar and ellipsizes, so the tabs keep their room however long the name is, in a wider face, at every phone width from 360 px; at 320 px the bar is held within the screen."""
    open_at(browser, served, monkeypatch, "/v3/chat", size, "dark", doc=api_chat(waiting=waiting(3), motion=lines()))
    assert wait_for(browser, "!document.querySelector('#chat-strip-wait').hidden && document.querySelectorAll('#chat-strip-wait .wait-tab').length === 2", 15.0)
    if opened:
        click(browser, ONIT_TAB)
        assert wait_for(browser, "document.getElementById('chat-strip-onit-panel').getClientRects().length > 0", 10.0)
        steady(browser, "#chat-strip-onit-panel")
    got = browser.evaluate(ADV_MEASURE % (json.dumps(label), json.dumps("chat-strip-onit-panel" if opened else None), json.dumps(advanced), json.dumps(wide)))
    assert got["open"] == opened, got
    assert all(got["hit"].values()), got["hit"]
    assert got["page"][0] <= got["page"][1] + 1, got
    roomy = size[0] >= 360
    for id, b in got["box"].items():
        if id != "v3-rail-who":
            assert b["w"] >= 32 and b["h"] >= 32, (id, got)
    if advanced:
        # up to 640 px the bar is one row and the label has no room beside the tabs (measured: at 360 px the tabs, in one line, leave the buttons 28 px): it is not drawn there
        assert "v3-rail-who" not in got["box"], ("the session's label is not drawn beside the tabs on a phone", got)
    if roomy:
        move, onit = got["box"]["chat-strip-tab-move"], got["box"]["chat-strip-tab-onit"]
        assert move["w"] >= 39, ("the Your move tab keeps its dot and its padding", got)
        limit = 80 if advanced else 100   # Advanced off is as it was: at 360 px with the (?) and a wider face the Your move words take three lines (91 px)
        assert move["h"] <= limit and onit["h"] <= limit and got["row_h"] <= limit, ("a tab, and the row of tabs, is one line or two short ones, never a column of letters", got)
        if not opened:
            assert got["v3bar_h"] <= 92, ("the bar is the tab row, or the buttons' row and the tab row, not a tall column", got)   # 92: the tabs are 44 px high now (36 before), so the two rows are 8 px taller
        if advanced:
            assert move["w"] >= 90, ("with Advanced on the Your move tab is wide enough for its words in one line (94 px at 360 px, the chevron not drawn)", got)
        assert onit["r"] <= (got["help"] or got["bar_r"]) + 1, ("the On it tab ends before the (?) and the tab row's end", got)
        assert got["bar"] >= 120, ("the tab row was 120 px wide at 390 px before the bar became a grid", got)
