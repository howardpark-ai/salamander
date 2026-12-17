"""The search icon of the phone's top bar (#v3-bar-search) in a headless Chromium (skipped when none is installed; GitHub CI runs it). All names and the address are invented.

Held, at 320, 360 and 390 px wide and 844 px tall, with the board link present and absent, in English and in Korean:
  - the icon is wholly inside the window and at least 44 px wide and high;
  - it overlaps no other button of the bar and no tab of the chat strip, and it is the element a touch at its centre and its four corners (4 px in, inside the 8 px rounding) reaches;
  - it is at the right of the strip's tabs and left of Reload and the menu button, so the row keeps its order."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
HEIGHT = 844

# every box of the bar that a finger can land on: its buttons, and the tabs of the chat strip (their ids are the page's own)
BOXES = """(() => { const r = (e) => { const b = e.getBoundingClientRect(); return { id: e.id || e.className, l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height }; };
  const shown = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const bar = document.getElementById('v3-bar');
  const others = [...bar.querySelectorAll('button, a, .wait-tab')].filter((e) => e.id !== 'v3-bar-search' && shown(e) && !e.closest('#top-tools') && !e.closest('.wait[role="tabpanel"]'));
  const s = document.getElementById('v3-bar-search'), b = s.getBoundingClientRect();
  const hit = (x, y) => { const e = document.elementFromPoint(x, y); return !!e && (e === s || s.contains(e)) ? '' : (e ? (e.id || e.className || e.tagName) : 'none'); };
  return { win: innerWidth, over: document.documentElement.scrollWidth - innerWidth, search: r(s), others: others.map(r), board: !!document.getElementById('v3-tab-board'),
    hits: [[b.left + b.width / 2, b.top + b.height / 2], [b.left + 4, b.top + 4], [b.right - 4, b.top + 4], [b.left + 4, b.bottom - 4], [b.right - 4, b.bottom - 4]].map(([x, y]) => hit(x, y)) }; })()"""


def put_lang(served, lang: str) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def overlap(a: dict, b: dict) -> bool:
    return a["l"] < b["r"] - 0.5 and b["l"] < a["r"] - 0.5 and a["t"] < b["b"] - 0.5 and b["t"] < a["b"] - 0.5


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("board", [True, False], ids=["board", "no-board"])
@pytest.mark.parametrize("width", [320, 360, 390])
def test_the_search_icon_is_inside_the_window_44_px_wide_and_overlaps_nothing(served, browser, monkeypatch, width, board, lang):
    if board:
        monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    else:
        monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    put_lang(served, lang)
    rail_at(browser, served, monkeypatch, (width, HEIGHT), "dark", on=False)
    assert wait_for(browser, "!!document.getElementById('v3-tabs') && document.documentElement.lang === " + json.dumps(lang), 20.0)
    assert wait_for(browser, "document.getElementById('v3-bar-search').getClientRects().length > 0", 10.0)
    time.sleep(0.5)   # the strip's tabs are drawn and a late font re-flow is over
    m = browser.evaluate(BOXES)
    s = m["search"]
    assert m["board"] is board, m
    assert s["l"] >= 0 and s["r"] <= m["win"] and s["t"] >= 0 and s["b"] <= 45, m
    assert s["w"] >= 44 and s["h"] >= 44, m
    assert m["over"] <= 0, m
    assert not [o for o in m["others"] if overlap(s, o)], m
    assert m["hits"] == [""] * 5, m
    ids = {o["id"]: o for o in m["others"]}
    assert ids["menu-reload"]["l"] >= s["r"] - 0.5 and ids["top-menu-btn"]["l"] >= s["r"] - 0.5, m
    tabs = [o for o in m["others"] if "wait-tab" in o["id"]]
    assert all(o["r"] <= s["l"] + 0.5 for o in tabs), m
