"""The /v3 bar's right-hand icons (Shell, Reload, the menu button) sit on the same horizontal centre line as the tabs and the (?) of an open list, in a phone's
and a desktop's width, in both colour schemes, with the strip drawn and with no strip (the row's own height is then the reference). All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_bar_ui import SCHEMES, SIZES, chat_at, open_at, steady

CENTRES = r"""(() => {
  const c = (s) => { const e = document.querySelector(s); if (!e || !e.getClientRects().length) return null; const b = e.getBoundingClientRect(); return b.top + b.height / 2; };
  const bar = document.querySelector('#v3-bar').getBoundingClientRect();
  return { bar: bar.top + bar.height / 2, barH: bar.height,  shell: c('#shell-btn'), reload: c('#menu-reload'), more: c('#top-menu-btn'),
           tab: c('#chat-strip-wait .wait-tab[data-list="move"]'), tab2: c('#chat-strip-wait .wait-tab[data-list="onit"]'), help: c('#chat-strip-wait .wait-help'),
           row: c('#chat-strip-wait .wait-bar') }; })()"""


def offsets(m: dict, ref: str) -> dict:
    return {k: (None if v is None else round(v - m[ref], 2)) for k, v in m.items() if k != "barH"}


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_icons_are_centred_on_the_tabs_and_the_question_mark(served, browser, monkeypatch, size, scheme):
    chat_at(browser, served, monkeypatch, size, scheme)
    browser.evaluate("document.querySelector('#chat-strip-wait .wait-tab[data-list=\"move\"]').click(); ''")
    assert wait_for(browser, "!!document.querySelector('#chat-strip-wait .wait-help') && document.querySelector('#chat-strip-wait .wait-help').getClientRects().length > 0", 5.0)
    steady(browser, "#chat-pane")
    m = browser.evaluate(CENTRES)
    phone = size[0] <= 640
    if phone:
        # the strip draws no tab and the bar no Reload, Shell or menu button (Advanced off): the (?) of the open list is centred on the bar's row
        assert m["tab"] is None and m["tab2"] is None and m["reload"] is None and m["shell"] is None and m["more"] is None, m
        # the open list is a card under the floating controls: the bar is no row, so its first row (the list's own bar, which holds the (?)) is the reference
        assert m["help"] is not None and m["row"] is not None and abs(m["help"] - m["row"]) <= 1, m
        return
    off = offsets(m, "tab")
    assert off["tab2"] is None and abs(off["help"]) <= 1, off      # the second list has no tab: it is the band above the input
    for k in ("shell", "reload"):
        assert abs(off[k]) <= 1, (off, m)
    if True:
        assert off["more"] is None, "no \u22ef button with Advanced off on a desktop (its menu is empty)"


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
def test_with_no_strip_the_icons_are_centred_in_the_row(served, browser, monkeypatch, size, scheme, advanced):
    open_at(browser, served, monkeypatch, "/v3/overview", size, scheme, ready="", advanced=advanced, chat=None)
    assert wait_for(browser, "document.body.classList.contains('overview-open') && document.getElementById('v3-bar').classList.contains('v3-nostrip')", 15.0)
    steady(browser, "#v3-bar")
    m = browser.evaluate(CENTRES)
    off = offsets(m, "bar")
    if size[0] <= 640:
        assert off["reload"] is None, "a phone's bar draws no Reload (the account popup has it)"
    else:
        assert abs(off["reload"]) <= 1, off
    if advanced and size[0] <= 640:
        # the bar has no height on a phone: the ⋯ button floats on the menu button's line
        rail = browser.evaluate("(() => { const b = document.querySelector('#v3-rail-open').getBoundingClientRect(); return b.top + b.height / 2; })()")
        assert abs(m["more"] - rail) <= 1, (m, rail)
    elif advanced:
        assert abs(off["more"]) <= 1, off
    else:
        assert off["more"] is None, "no ⋯ button with Advanced off (its menu is empty)"


MENU = r"""(() => { const b = document.querySelector('#top-tools').getBoundingClientRect(); return { top: b.top, left: b.left, w: b.width, h: b.height }; })()"""
WIDTHS = [360, 390, 430, 768, 1280]


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("touch", [False, True], ids=["pointer", "touch"])
def test_the_menu_opens_where_it_always_did_under_the_centred_icons(served, browser, monkeypatch, touch, width, scheme):
    chat_at(browser, served, monkeypatch, (width, 800), scheme, advanced=True)   # the ⋯ button is drawn with Advanced on
    browser.touch(touch)
    steady(browser, "#chat-pane")
    browser.evaluate("document.querySelector('#top-menu-btn').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('top-menu-open') && document.querySelector('#top-tools').getClientRects().length > 0", 5.0)
    steady(browser, "#chat-pane")
    m = browser.evaluate(MENU)
    # a wide screen: the bar's 45 px (it was 36 px of buttons and the 4 px gap, 40): the stretched container (the tabs' height) does not move it;
    # a phone: 4 px under the floating ⋯ button (8 px from the top, 44 px high)
    assert abs(m["top"] - (56 if width <= 760 else 45)) <= 0.5, m


@pytest.mark.parametrize("scheme", SCHEMES)
def test_with_advanced_on_the_icons_are_centred_on_the_drawer_button(served, browser, monkeypatch, scheme):
    from helpers_v3_rail_ui import rail_at

    rail_at(browser, served, monkeypatch, (390, 800), scheme, on=True)
    browser.touch(True)
    steady(browser, "#chat-pane")
    m = browser.evaluate(CENTRES)
    rail = browser.evaluate("(() => { const b = document.querySelector('#v3-rail-open').getBoundingClientRect(); return b.top + b.height / 2; })()")
    assert m["shell"] is None and m["reload"] is None, "on a phone the Shell and Reload buttons are rows of the account popup, not on the bar"
    assert abs(m["more"] - rail) <= 1, (m, rail)
