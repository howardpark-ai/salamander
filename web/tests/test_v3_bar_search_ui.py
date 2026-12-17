"""The phone's top bar has no search icon any more; Search is the drawer's own box, in a headless Chromium (skipped when none is installed;
GitHub CI runs it). All names and the address are invented.

Held, at 320, 360 and 390 px wide and 844 px tall, with the board link present and absent, in English and in Korean:
  - the bar holds no #v3-bar-search;
  - the drawer's search box (#side-q) is in the drawer once the drawer's button (#side-open) opened it, is wholly inside the window and at least 44 px high, and takes the cursor."""

from __future__ import annotations

import json
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
HEIGHT = 844


def put_lang(served, lang: str) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("board", [True, False], ids=["board", "no-board"])
@pytest.mark.parametrize("width", [320, 360, 390])
def test_the_bar_has_no_search_icon_and_the_drawers_box_is_reached_from_its_button(served, browser, monkeypatch, width, board, lang):
    if board:
        monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    else:
        monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    put_lang(served, lang)
    rail_at(browser, served, monkeypatch, (width, HEIGHT), "dark", on=False)
    assert wait_for(browser, "!!document.getElementById('v3-tabs') && document.documentElement.lang === " + json.dumps(lang), 20.0)
    assert browser.evaluate("!document.getElementById('v3-bar-search') && !document.querySelector('#v3-bar [data-i18n-aria-label=\"common.search\"]')")
    browser.evaluate("document.getElementById('side-open').click(); ''")
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.body.classList.contains('side-open') && document.getElementById('sidebar').getBoundingClientRect().left === 0)", 10.0)
    box = browser.evaluate("(() => { const b = document.getElementById('side-q').getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, h: b.height, w: innerWidth, vh: innerHeight }; })()")
    assert box["l"] >= 0 and box["r"] <= box["w"] and box["t"] >= 0 and box["b"] <= box["vh"] and box["h"] >= 44, box
    browser.evaluate("document.getElementById('side-q').focus(); ''")
    assert wait_for(browser, "document.activeElement === document.getElementById('side-q')", 5.0)
