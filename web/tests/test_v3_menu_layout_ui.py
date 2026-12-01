"""The /v3 menu's layout: one width that fits its longest label, one grid for every row, and the menu over the chat.

A headless Chromium at 1440 x 900 and 390 x 844, light and dark, in Korean and in English (skipped where none is installed; GitHub CI runs it). The page's
own words are read from the page, none is written here. Held, with the chat session open and the menu open:
  - no label wraps: every text of a label, a link, the thinking toggle and a segment button is drawn on one line;
  - the controls (the colour mode's segments, the language switch, the Advanced switch, the search box) end on one line, within 1 px, and the tooltip
    buttons end on another, the same distance inside the menu's own edge; the language switch is drawn as the colour mode's segments (same height, same
    track);
  - the menu lies inside the window, its last row inside its own box, and its background is opaque;
  - the element at the menu's centre, and at a point in each row, is part of the menu and not the chat under it.
Not held here: a window narrower than 390 px; a label longer than the two tables hold."""

from __future__ import annotations

import time

import pytest

from test_chat_session_view_ui import PHONE
from test_v3_bar_ui import SCHEMES
from test_v3_menu_ui import menu_at

WIDE = (1440, 900)
SIZES = [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")]

LAYOUT = r"""(() => {
  const menu = document.getElementById('top-tools');
  const shown = (e) => e.getClientRects().length > 0;
  const lines = (e) => {   // how many lines the text inside `e` is drawn on
    const tops = new Set(), w = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      if (!n.textContent.trim()) continue;
      const r = document.createRange(); r.selectNodeContents(n);
      for (const b of r.getClientRects()) if (b.width > 0) tops.add(Math.round(b.top));
    }
    return tops.size;
  };
  const m = menu.getBoundingClientRect();
  const right = (sel) => [...menu.querySelectorAll(sel)].filter(shown).map((e) => Math.round(e.getBoundingClientRect().right * 10) / 10);
  const texts = [...menu.querySelectorAll('.v3-label, a.v3-link, .top-toggle, .v3-seg-btn, .side-lang button')].filter(shown)
    .map((e) => ({ text: e.textContent.trim(), lines: lines(e) }));
  const rows = [...menu.querySelectorAll('.v3-row')].filter(shown).map((e) => { const b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2, e.className]; });
  const inMenu = (x, y) => { const n = document.elementFromPoint(x, y); return !!n && menu.contains(n); };
  const last = [...menu.children].filter(shown).filter((e) => !e.matches('#v3-tip')).pop().getBoundingClientRect();
  const seg = menu.querySelector('.v3-seg').getBoundingClientRect(), lang = menu.querySelector('.side-lang').getBoundingClientRect();
  return {
    w: innerWidth, h: innerHeight, menu: { l: m.left, r: m.right, t: m.top, b: m.bottom }, texts,
    controls: [...right('.v3-seg'), ...right('.side-lang'), ...right('.v3-switch'), ...right('#side-search')],
    tips: right('.v3-tip-btn'),
    segBox: [seg.height, lang.height],
    lastBottom: last.bottom,
    bg: getComputedStyle(menu).backgroundColor,
    center: inMenu(m.left + m.width / 2, m.top + m.height / 2),
    rowsHit: rows.filter(([x, y]) => y < innerHeight).map(([x, y, c]) => [c, inMenu(x, y)]),
    z: getComputedStyle(menu).zIndex,
  };
})()"""


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_menu_is_one_width_on_one_grid_and_over_the_chat(served, browser, monkeypatch, size, scheme, lang):
    menu_at(browser, served, monkeypatch, size, scheme)
    browser.evaluate(f"document.querySelector(\".side-lang [data-lang='{lang}']\").click(); ''")
    deadline = time.time() + 5
    while time.time() < deadline and browser.evaluate("document.documentElement.lang") != lang:
        time.sleep(0.1)
    time.sleep(0.3)
    m = browser.evaluate(LAYOUT)
    assert m["texts"] and all(t["lines"] == 1 for t in m["texts"]), [t for t in m["texts"] if t["lines"] != 1]
    # the controls end on one line, the tooltip buttons on another, both the same distance in from the menu's edge
    assert len(m["controls"]) == 4 and max(m["controls"]) - min(m["controls"]) <= 1, m["controls"]
    assert len(m["tips"]) >= 4 and max(m["tips"]) - min(m["tips"]) <= 1, m["tips"]
    assert 0 < m["menu"]["r"] - m["tips"][0] < 24 and 40 < m["tips"][0] - m["controls"][0] < 56, m
    assert abs(m["segBox"][0] - m["segBox"][1]) <= 1, m["segBox"]   # the language switch and the colour mode are the same height
    # inside the window; the last row inside the menu's own box; opaque; above the chat
    assert m["menu"]["l"] >= 0 and m["menu"]["r"] <= m["w"] and m["menu"]["t"] >= 0 and m["menu"]["b"] <= m["h"], m
    assert m["lastBottom"] <= m["menu"]["b"] + 0.5, m
    assert m["bg"].startswith("rgb(") or m["bg"].endswith(", 1)"), m["bg"]
    assert m["center"] is True and m["z"] != "auto", m
    assert m["rowsHit"] and all(hit for _, hit in m["rowsHit"]), m["rowsHit"]
