"""The bar's Board link never lies over a page's own buttons, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

On a wide screen the bar has no height: its buttons float at the top right of the window, over the page. The Board link is one of them (drawn only when the
page has a board address, SALA_BOARD_URL). At 1152 px the Jobs page's Reload button and the Overview's help link sit under that corner (with Advanced off the Overview has no Reload: its tab row, and the Reload on the Agents tab, are Advanced's).

At 1152, 1100, 1280 and 1440 px, on the Jobs page and on the Overview page, with the board address set:
  - the Board link is drawn and lies inside the window;
  - its box meets no other button, link or field that is drawn in the top 120 px of the window (the bar's own buttons and the page's header)."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_bar_ui import open_at, steady
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

WIDTHS = [1152, 1100, 1280, 1440]
PAGES = [("/jobs", "#jb-reload"), ("/v3/overview", "#sp-help")]

MEASURE = r"""(() => {
  const link = document.getElementById('v3-board');
  const drawn = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return e.getClientRects().length > 0 && r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && !e.closest('[hidden]'); };
  const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom }; };
  if (!link || !drawn(link)) return { link: null, w: innerWidth };
  const others = [...document.querySelectorAll('button, a[href], input, select, textarea, [role="button"]')]
    .filter((e) => e !== link && !link.contains(e) && drawn(e) && box(e).t < 120 && box(e).b > 0)
    .map((e) => ({ id: e.id || e.className || e.tagName, ...box(e) }));
  return { w: innerWidth, link: box(link), others }; })()"""


def meet(a, b):
    return a["l"] < b["r"] and b["l"] < a["r"] and a["t"] < b["b"] and b["t"] < a["b"]


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("path,ready", PAGES, ids=["jobs", "overview"])
def test_the_board_link_is_over_no_other_control(served, browser, monkeypatch, width, path, ready):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    open_at(browser, served, monkeypatch, path, (width, 800), "light", ready="")
    assert wait_for(browser, f"!!document.querySelector({json.dumps(ready)}) && document.querySelector({json.dumps(ready)}).getClientRects().length > 0", 20.0)
    steady(browser, ready)
    m = browser.evaluate(MEASURE)
    assert m["link"], ("the Board link is not drawn", m)
    assert m["link"]["l"] >= 0 and m["link"]["r"] <= m["w"], ("the link is outside the window", m)
    assert any(o["id"] == ready[1:] for o in m["others"]), ("the page's own button was not measured", m)
    hit = [o for o in m["others"] if meet(m["link"], o)]
    assert not hit, ("the Board link lies over", hit, m)
