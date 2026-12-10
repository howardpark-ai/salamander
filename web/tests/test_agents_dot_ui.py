"""What a browser draws for a working session's dot on the Agents tab, the key to the dots behind its "?", and the project groups of a live app.

A working session is the idle green with a ring that pulses (a still ring with reduced motion), so it reads neither as idle nor as asleep. The key
opens on a press only, and a second press, a press elsewhere or Escape closes it. A session the app's own sessions list holds under no project is
grouped as that list groups it. All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_menu_ui import click, click_at, mouse, center

BUSY = {"name": "demo-worker", "status": "busy"}

ROW_DOT = "#sp-table .sp-status .dot"
DOT = """(() => { const d = document.querySelector('#sp-table .sp-status .dot'), s = getComputedStyle(d);
  const probe = document.createElement('i'); probe.style.background = 'var(--idle)'; document.body.append(probe);
  const idle = getComputedStyle(probe).backgroundColor; probe.remove();
  return { cls: d.className, bg: s.backgroundColor, idle, ring: s.outlineStyle, anim: s.animationName }; })()"""
BUTTON = "#ag-legend .v3-tip-btn"
OPEN = "(() => { const t = document.getElementById('v3-tip'); return !!t && !t.hidden; })()"


def open_tab(browser, served) -> None:
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Page.navigate", {"url": served["url"] + "/#sessions"})
    assert wait_for(browser, f"!!document.querySelector('{ROW_DOT}') && !!document.querySelector('{BUTTON}')", 30.0)


@pytest.mark.parametrize("served", [BUSY], indirect=True)
def test_a_working_row_is_green_with_a_ring_that_stands_still_on_reduced_motion(served, advanced, browser):
    open_tab(browser, served)
    got = browser.evaluate(DOT)
    assert got["cls"] == "dot busy" and got["bg"] == got["idle"], got
    assert got["ring"] == "solid" and got["anim"] == "v3-dot-pulse", got
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
    assert wait_for(browser, f"getComputedStyle(document.querySelector('{ROW_DOT}')).animationName === 'none'", 5.0)
    assert browser.evaluate(DOT)["ring"] == "solid"


@pytest.mark.parametrize("served", [BUSY], indirect=True)
def test_the_key_to_the_dots_opens_on_a_press_only_and_closes_three_ways(served, advanced, browser):
    open_tab(browser, served)
    size = browser.evaluate(f"(() => {{ const b = document.querySelector('{BUTTON}').getBoundingClientRect(); return [b.width, b.height]; }})()")
    assert size[0] >= 44 and size[1] >= 44, size
    mouse(browser, "mouseMoved", *center(browser, BUTTON))
    assert not browser.evaluate(OPEN)
    click(browser, BUTTON)
    assert wait_for(browser, OPEN, 5.0)
    dots = browser.evaluate("[...document.querySelectorAll('#v3-tip li .dot')].map((d) => d.className)")
    assert dots == ["dot busy", "dot idle", "dot waiting", "dot shell", "dot sleeping", "dot"], dots
    box = browser.evaluate("(() => { const b = document.getElementById('v3-tip').getBoundingClientRect(); return [b.left, b.right, innerWidth]; })()")
    assert box[0] >= 0 and box[1] <= box[2], box
    click(browser, BUTTON)
    assert not browser.evaluate(OPEN)
    click(browser, BUTTON)
    click_at(browser, 20, 700)
    assert not browser.evaluate(OPEN)
    click(browser, BUTTON)
    browser.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})
    assert not browser.evaluate(OPEN)


@pytest.mark.parametrize("served", [BUSY], indirect=True)
def test_project_groups_come_from_the_apps_sessions_list(served, advanced, browser):
    open_tab(browser, served)
    browser.evaluate("document.querySelector('#ag-bar [data-by=project]').click()")
    assert wait_for(browser, "[...document.querySelectorAll('#sp-table .ag-gname')].map((n) => n.textContent).join() === 'Sessions with no project'", 10.0)
    assert browser.evaluate("document.querySelector('#sp-table .ag-gh').dataset.gkey") == "project:Unregistered"   # the sessions list's own key for them
