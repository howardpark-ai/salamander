"""The rail's count badges in a headless Chromium (skipped when none is installed; GitHub CI runs it). Invented data; the board is the stand-in of
helpers_board_stub.py.

Held, at 1280 px (the rail) and 390 px (the drawer), with Advanced off and on, in the light and the dark scheme:
  - every count of the rail is the one badge style (a filled bubble in the accent colours, never the plain grey number), and the badges that stand alone on a row end
    at one right edge (within 1 px): On it, Open items, Schedules, Machines (Chat's own unread badge sits left of On it while both show);
  - the Overview row has no count at all, whatever the session list holds."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import open_drawer, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

SIZES = [pytest.param(DESKTOP, id="1280"), pytest.param(PHONE, id="390")]
BADGES = """(() => [...document.querySelectorAll('#sidebar .v3-nav-count')].filter((c) => c.getClientRects().length > 0).map((c) => {
  const s = getComputedStyle(c), r = c.getBoundingClientRect(), row = c.closest('a[id], button[id]');
  return { id: row ? row.id : '', text: c.textContent, right: r.right, bg: s.backgroundColor, fg: s.color, radius: s.borderTopLeftRadius };
}))()"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
@pytest.mark.parametrize("size", SIZES)
def test_every_rail_count_is_the_same_bubble_on_one_right_edge_and_overview_has_none(served, browser, monkeypatch, size, advanced, scheme):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    rail_at(browser, served, monkeypatch, size, scheme, on=advanced)
    assert wait_for(browser, "!!document.getElementById('v3-board-open')", 20.0)
    if size == PHONE:
        open_drawer(browser)
    browser.evaluate("SalaBoardOpen.setFeed('data:application/json,' + JSON.stringify({ mine: 1, total: 12 })); ''")
    browser.evaluate("SalaV3Waits.paint({ on: true, n: 2, onit: 3 }); ''")
    if advanced:
        browser.evaluate("SalaV3Rail.count('schedules', 4); SalaV3Rail.count('machines', 5); ''")
    assert wait_for(browser, "document.querySelector('#v3-board-open .v3-nav-count').textContent === '1'", 10.0)
    assert browser.evaluate("document.querySelectorAll('#v3-go-overview .v3-nav-count').length") == 0, "the Overview row has no count"
    got = browser.evaluate(BADGES)
    ids = {g["id"] for g in got}
    assert {"v3-nav-onit", "v3-board-open"} <= ids, got
    if advanced:
        assert {"v3-go-schedules", "v3-go-machines"} <= ids, got
    assert all(g["bg"] not in ("rgba(0, 0, 0, 0)", "transparent") for g in got), ("a plain grey number", got)
    assert len({(g["bg"], g["fg"], g["radius"]) for g in got}) == 1, ("one style", got)
    stand = [g for g in got if g["id"] != "v3-go-chat"]   # Chat's own badge sits left of On it while both show: they cannot share one edge
    assert max(g["right"] for g in stand) - min(g["right"] for g in stand) <= 1, ("one right edge", stand)
