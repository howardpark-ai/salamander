"""The Overview's Schedules tab with Advanced off, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, for the owner's page at a desktop and a phone size:
  - with Advanced off the Schedules tab is in the tab row, drawn and inside the window, beside the Usage analysis tab; a press on it opens the tab and its jobs
    list shows every job the page was given, with the tab's own Reload button;
  - the address of the tab (/schedules) opens it with Advanced off and is not rewritten to another;
  - what stays Advanced's stays out with it off (the Agents and Machines tabs and panels, the sidebar's Schedules and Machines rows): the tab has no control
    of its own that only Advanced shows;
  - with Advanced on all four tabs are there and the jobs list is the same.
All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_schedules import FAKE, STUB, WAIT_ROWS
from helpers_v3_advanced_ui import overview_up
from helpers_v3_bar_ui import open_at
from helpers_v3_rail_ui import SESSIONS_STUB, add_peers, reap, save_advanced  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

# the tab and its Reload are drawn (a box, inside the window)
DRAWN = """((sel) => { const e = document.querySelector(sel); if (!e) return false; const r = e.getBoundingClientRect();
  return e.getClientRects().length > 0 && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth + 1; })"""
ABSENT = ["#ov-tab-sessions", "#ov-tab-machines", "#mc-reload", "#ov-agents", "#ov-machines", "#v3-go-schedules", "#v3-go-machines"]


def schedules_at(browser, served, monkeypatch, path, on, size):
    add_peers(served)
    save_advanced(served, on)
    open_at(browser, served, monkeypatch, path, size, "light", scripts=[SESSIONS_STUB, STUB], ready="")


def tabs(browser):
    return browser.evaluate("[...document.querySelectorAll('#overview-pane .ov-tab')].map((a) => a.id)")


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_schedules_tab_is_there_opens_and_lists_the_jobs_with_advanced_off(served, browser, monkeypatch, size):
    schedules_at(browser, served, monkeypatch, "/v3/overview", False, size)
    overview_up(browser)
    assert "ov-tab-schedules" in tabs(browser), tabs(browser)
    assert browser.evaluate(f"({DRAWN})('#ov-tab-schedules')"), "the tab is drawn"
    browser.evaluate("document.querySelector('#ov-tab-schedules').click(); ''")
    assert wait_for(browser, "document.getElementById('overview-pane').dataset.tab === 'schedules'", 15.0)
    assert browser.evaluate("document.getElementById('ov-tab-schedules').getAttribute('aria-selected')") == "true"
    assert browser.evaluate(WAIT_ROWS) == len(FAKE["timers"]), "every job is listed"
    assert browser.evaluate(f"({DRAWN})('#ov-schedules #sc-body .sc-row') && ({DRAWN})('#sc-reload')")
    left = browser.evaluate("[...document.querySelectorAll(" + repr(", ".join(ABSENT)) + ")].map((e) => e.id)")
    assert left == [], f"Advanced's pieces stay out: {left}"


def test_the_schedules_address_opens_the_tab_with_advanced_off(served, browser, monkeypatch):
    schedules_at(browser, served, monkeypatch, "/v3/schedules", False, DESKTOP)
    assert wait_for(browser, "location.pathname.endsWith('/schedules') && document.body.classList.contains('overview-open')", 20.0), browser.evaluate("location.href")
    assert browser.evaluate(WAIT_ROWS) == len(FAKE["timers"])
    assert browser.evaluate("document.getElementById('overview-pane').dataset.tab") == "schedules"
    assert browser.evaluate("history.length") <= 2, "the address was not rewritten"


def test_with_advanced_on_all_four_tabs_and_the_same_jobs_list_stay(served, browser, monkeypatch):
    schedules_at(browser, served, monkeypatch, "/v3/schedules", True, DESKTOP)
    assert wait_for(browser, "location.pathname.endsWith('/schedules') && document.body.classList.contains('overview-open')", 20.0), browser.evaluate("location.href")
    assert tabs(browser) == ["ov-tab-sessions", "ov-tab-schedules", "ov-tab-machines", "ov-tab-usage"]
    assert browser.evaluate(WAIT_ROWS) == len(FAKE["timers"])
    assert browser.evaluate(f"({DRAWN})('#ov-tab-schedules') && ({DRAWN})('#sc-reload')")
