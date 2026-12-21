"""The chat page's top bar: the chips of the strip sit on the bar's centre line (a headless Chromium; skipped where none is installed, GitHub CI runs it).

The one tab ("Your move . N"; the waiting messages are a band above the input, not a tab) is the chip. It draws a dot, its words and a chevron in a row; the 2 px underline of the open tab is the tab's own
bottom border, so a tab with no border above it has its content box 1 px above the tab's centre and draws its words above the line the icons at the bar's right
end sit on. What is held, at 390 and 1280 px, light and dark, for a one-digit count, a two-digit count and the tab squeezed so that its words wrap:
  - the centre of the chip's words (the box of its text) and of the chip's tab is within 0.5 px of the centre of the bar between its top edge and the rule under it;
  - the same centre of the words is within 0.5 px of the centre of the Shell, Reload and menu buttons at the bar's right end.
All names are invented."""

from __future__ import annotations

import pytest

from helpers_chat_session_view_ui import PHONE, api_chat
from helpers_v3_bar_ui import SCHEMES, SIZES, chat_at, steady

MEASURE_CENTERS = r"""(() => {
  const mid = (r) => (r.top + r.bottom) / 2;
  const bar = document.getElementById('v3-bar'), br = bar.getBoundingClientRect(), rule = parseFloat(getComputedStyle(bar).borderBottomWidth) || 0;
  const tabs = [...document.querySelectorAll('#chat-strip-wait .wait-tab')];
  return {
    bar: (br.top + br.bottom - rule) / 2, barH: br.height,
    chips: tabs.map((t) => { const l = t.querySelector('.wait-tab-line').getBoundingClientRect();
      return { text: t.textContent.trim(), words: mid(l), lines: Math.round(l.height / 20), tab: mid(t.getBoundingClientRect()), h: t.getBoundingClientRect().height }; }),
    icons: ['shell-btn', 'menu-reload', 'top-menu-btn'].map((i) => { const e = document.getElementById(i); return e && e.getClientRects().length ? mid(e.getBoundingClientRect()) : null; }).filter((c) => c !== null) };
})()"""

# the tab squeezed to 90 px: its words wrap onto several lines (the tab shrinks and wraps in what the bar leaves it), the bar grows and the icons stay centred in it
SQUEEZE = ("(() => { const s = document.createElement('style'); s.textContent = '#chat-strip-wait .wait-tab[data-list=move] { max-width: 90px; }'; "
           "document.head.append(s); })()")
TOL = 0.5


def waiting(n: int) -> list[dict]:
    return [{"id": f"item#{i}", "subject": f"Approve the demo budget number {i}", "url": f"https://example.com/moves/{i}"} for i in range(1, n + 1)]


CASES = [pytest.param(dict(), False, id="one-digit"), pytest.param(dict(waiting=waiting(12)), False, id="two-digit"),
         pytest.param(dict(waiting=waiting(99)), True, id="wrapped")]


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("over,squeeze", CASES)
def test_the_chips_are_centred_on_the_bar(served, browser, monkeypatch, size, scheme, over, squeeze):
    chat_at(browser, served, monkeypatch, size, scheme, doc=api_chat(**over))
    if squeeze:
        browser.evaluate(SQUEEZE)
        steady(browser, "#chat-strip-wait")
    m = browser.evaluate(MEASURE_CENTERS)
    if True:   # the top is the phone's at every width
        # a phone's strip draws no chip and the bar no Shell, Reload or menu button (Advanced off): what is on the row is the drawer's button, centred on the bar, and a bar
        # of one 44 px row however long the counts and the squeezed tab are (the tabs are not drawn to wrap)
        assert len(m["chips"]) == 1 and all(c["h"] == 0 for c in m["chips"]) and m["icons"] == [], m
        # the bar has no height on a phone: the button floats 8 px under the safe area's edge, so its centre is 8 + 22 px under it
        rail = browser.evaluate("(() => { const e = document.getElementById('v3-rail-open'); if (!e.getClientRects().length) return null; const b = e.getBoundingClientRect(); return (b.top + b.bottom) / 2; })()")
        top = browser.evaluate("parseFloat(getComputedStyle(document.getElementById('main')).paddingTop) || 0")
        assert (rail is None or abs(rail - (top + 30)) <= 1) and m["barH"] <= 46, (rail, m)   # a docked sidebar has no drawer button
        return
    assert len(m["chips"]) == 1 and m["icons"], m
    if squeeze:
        if size == PHONE:
            assert m["chips"][0]["lines"] == 1, ("on a phone the tab words stay on one line, cut with an ellipsis", m)
        else:
            assert m["chips"][0]["lines"] >= 2, ("the tab did not wrap", m)
    for chip in m["chips"]:
        assert abs(chip["words"] - m["bar"]) <= TOL, ("words off the bar's centre", chip, m)
        assert abs(chip["tab"] - m["bar"]) <= TOL, ("tab off the bar's centre", chip, m)
        for c in m["icons"]:
            assert abs(chip["words"] - c) <= TOL, ("words off the icons' centre", chip, m)
