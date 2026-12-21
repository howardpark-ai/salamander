"""The left menu's search box and Chat entry, and the On it count, in a headless Chromium (skipped when none is installed; GitHub CI runs it). All names and the
address are invented.

Held, with a board address given, in the drawer at 390 x 844 and in the open sidebar at 1280 x 800:
  - the search box and the Chat entry keep apart by at least the gap the menu's groups keep between them, so Chat's highlight does not touch the box;
  - the sidebar has no row of its own named On it (that name is the chat strip's list, now reached from the Chat entry), and the Board group is one Open items row, Closed, and the two greyed rows (the old Working row is gone with the other per-state Board rows);
  - on the phone the Chat entry carries the On it count as a 44 px button, and a tap on it opens the list."""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, api_chat
from helpers_v3_bar_ui import chat_at
from helpers_v3_menu_ui import click
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
PHONE = (390, 844)

GAPS = """(() => { const r = (e) => e.getBoundingClientRect(), box = r(document.querySelector('#v3-sec-search .v3-search')), chat = r(document.getElementById('v3-go-chat'));
  const group = parseFloat(getComputedStyle(document.getElementById('v3-screens')).marginTop);
  return { gap: chat.top - box.bottom, group, rows: [...document.querySelectorAll('#sidebar .v3-nav')].filter((e) => e.getClientRects().length).map((e) => (e.textContent || '').trim()) }; })()"""


def page(browser, served, monkeypatch, size):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    doc = api_chat(motion=[{"text": f"Open line {n}", "at": int(time.time()) - 600} for n in range(2)])
    chat_at(browser, served, monkeypatch, size, "dark", doc=doc)
    assert wait_for(browser, "!!document.getElementById('v3-nav-onit') && !!document.getElementById('v3-go-chat')", 20.0)


def open_drawer(browser):
    browser.evaluate("document.getElementById('v3-rail-open').click(); ''")
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.body.classList.contains('side-open') && document.getElementById('sidebar').getBoundingClientRect().left === 0)", 10.0)


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_chat_keeps_the_groups_gap_from_the_search_box_and_on_it_is_no_row(served, browser, monkeypatch, size):
    page(browser, served, monkeypatch, size)
    if size == PHONE:
        open_drawer(browser)
    got = browser.evaluate(GAPS)
    assert got["group"] > 0 and got["gap"] >= got["group"], got
    assert not [t for t in got["rows"] if t.startswith("On it")], got
    assert not [t for t in got["rows"] if t.startswith("Working")], got
    assert sum(1 for t in got["rows"] if t.startswith("Open items")) == 1, got


def test_the_chat_count_is_a_44_px_button_that_opens_the_list(served, browser, monkeypatch):
    page(browser, served, monkeypatch, PHONE)
    open_drawer(browser)
    box = browser.evaluate("(() => { const b = document.getElementById('v3-nav-onit').getBoundingClientRect(); return [b.width, b.height]; })()")
    assert box[0] >= 44 and box[1] >= 44, box
    click(browser, "#v3-nav-onit")
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 10.0), "the drawer closes under the tap"
    assert wait_for(browser, "!!document.querySelector('#chat-strip-onit-panel:not([hidden])')", 10.0), "the list is open"
