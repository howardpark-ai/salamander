"""The /v3 menu's layout: one fixed width that fits its longest label, one group of rows per section with its controls on the right, and the sidebar (its drawer over the chat on a phone, docked beside it on a desktop).

A headless Chromium at 1440 x 900 and 390 x 844, light and dark, in Korean and in English (skipped where none is installed; GitHub CI runs it). The page's
own words are read from the page, none is written here. Held, with the chat session open and the account row's popup open (the popup is the menu: it holds the controls):
  - no label wraps: every text of a label, a link and a segment button is drawn on one line (in the popup and in the sidebar, the account row's name too), and neither has a sideways scroll;
  - the controls on the right of a row (the theme button, the language switch, the two switches) end inside their section's box, within 16 px of its
    right edge, and so does the search row's tooltip button; every box is inside the popup;
  - the popup lies inside the window, its last row inside its own box, and its background is opaque;
  - the element at the popup's centre, and at a point in each of its rows, is part of the popup and not the chat under it.
Not held here: a window narrower than 390 px; a label longer than the two tables hold."""

from __future__ import annotations

import time

import pytest

from helpers_chat_session_view_ui import PHONE
from helpers_v3_bar_ui import SCHEMES
from helpers_v3_menu_ui import menu_at

WIDE = (1440, 900)
SIZES = [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")]

LAYOUT = r"""(() => {
  const side = document.getElementById('sidebar'), menu = document.getElementById('v3-acc-pop');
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
  const texts = [...side.querySelectorAll('.v3-grow, a.v3-link, .v3-nav .v3-lbl'), ...menu.querySelectorAll('.v3-grow, a.v3-link, .side-lang button')].filter(shown)
    .map((e) => ({ text: e.textContent.trim(), lines: lines(e) }));
  const rows = [...menu.querySelectorAll('.v3-row')].filter(shown).map((e) => { const b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2, e.className]; });
  const inMenu = (x, y) => { const n = document.elementFromPoint(x, y); return !!n && menu.contains(n); };
  const last = [...menu.children].filter(shown).filter((e) => !e.matches('#v3-tip')).pop().getBoundingClientRect();
  const grpRight = (e) => e.closest('.v3-grp').getBoundingClientRect().right;
  const inset = (sel) => [...menu.querySelectorAll(sel)].filter(shown).map((e) => Math.round((grpRight(e) - e.getBoundingClientRect().right) * 10) / 10);
  return {
    w: innerWidth, h: innerHeight, menu: { l: m.left, r: m.right, t: m.top, b: m.bottom }, texts,
    sideways: Math.max(menu.scrollWidth - menu.clientWidth, side.scrollWidth - side.clientWidth),
    controls: [...inset('#v3-theme'), ...inset('.side-lang'), ...inset('.v3-switch')],
    tips: [...side.querySelectorAll('.v3-search .v3-tip-btn')].filter(shown).map((e) => Math.round((e.closest('.v3-grp').getBoundingClientRect().right - e.getBoundingClientRect().right) * 10) / 10),
    boxes: [...menu.querySelectorAll('.v3-grp')].filter(shown).map((g) => { const r = g.getBoundingClientRect(); return [r.left - m.left, m.right - r.right]; }),
    lastBottom: last.bottom,
    bg: getComputedStyle(menu).backgroundColor,
    center: inMenu(m.left + m.width / 2, m.top + m.height / 2),
    rowsHit: rows.filter(([x, y]) => y < innerHeight).map(([x, y, c]) => [c, inMenu(x, y)]),
    z: getComputedStyle(menu).zIndex, sideZ: getComputedStyle(side).zIndex, side: { r: side.getBoundingClientRect().right }, mainL: document.getElementById('main').getBoundingClientRect().left,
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
    assert m["sideways"] <= 0, "the menu does not scroll sideways"
    # the controls on the right end inside their box, near its edge; so does the search row's tooltip button; every box is inside the menu, the same distance from both edges
    assert len(m["controls"]) == 4 and all(0 <= x <= 16 for x in m["controls"]), m["controls"]
    assert len(m["tips"]) == 1 and all(0 <= x <= 16 for x in m["tips"]), m["tips"]
    assert m["boxes"] and all(l >= 0 and r >= 0 and abs(l - r) <= 1.5 for l, r in m["boxes"]), m["boxes"]
    # inside the window; the last row inside the menu's own box; opaque; above the chat
    assert m["menu"]["l"] >= 0 and m["menu"]["r"] <= m["w"] and m["menu"]["t"] >= 0 and m["menu"]["b"] <= m["h"], m
    assert m["lastBottom"] <= m["menu"]["b"] + 0.5, m
    assert m["bg"].startswith("rgb(") or m["bg"].endswith(", 1)"), m["bg"]
    # the popup lies over the page; a phone's drawer lies over the chat (a stacking order); a docked sidebar lies beside it (the page starts where the sidebar ends)
    assert m["center"] is True and m["z"] != "auto" and (m["sideZ"] != "auto" if size == PHONE else m["side"]["r"] <= m["mainL"] + 0.5), m   # the popup is over the page
    assert m["rowsHit"] and all(hit for _, hit in m["rowsHit"]), m["rowsHit"]
