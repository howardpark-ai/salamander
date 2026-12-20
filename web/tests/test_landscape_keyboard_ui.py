"""A phone held sideways with the soft keyboard up still shows the chat's page and the editor, in a headless Chromium with touch on (skipped when none is
installed; GitHub CI runs it). All names and the address are invented.

The page is 865 x 331 (a phone in landscape: the wide layout), the editor takes the focus and both viewports are made 70 px tall, what a phone's keyboard
leaves of the screen in that position (Android Chrome resizes the layout and the visual viewport together). Held there:
  - the editor's box is inside the visible page (top and bottom), the composer's bottom is no lower than the page's;
  - the chat's page (the thread's pane) is at least FLOOR px tall: the top strip (45 px), the composer's paddings and the model line under the editor left it nothing before;
  - the top strip is drawn while the keyboard is closed and again when the focus leaves.
Portrait is not this rule's: a portrait phone with the keyboard up keeps its top strip (test_v3_tabs_keyboard_ui.py holds the rest)."""

from __future__ import annotations

import time

from helpers_board_items_ui import wait_for
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
WIDE, SHORT, ROOM = 865, 331, 70
FLOOR = 16
BAR = "getComputedStyle(document.getElementById('v3-bar')).display"
BOXES = """(() => { const r = (id) => { const b = document.getElementById(id).getBoundingClientRect(); return [b.top, b.bottom]; };
  return { editor: r('composer-editor'), composer: r('composer'), pane: r('chat-pane'), win: innerHeight, vv: visualViewport.height,
    cls: document.documentElement.className, bar: """ + BAR + """ }; })()"""


def landscape_page(browser, served, monkeypatch, height: int = SHORT, wide: int = WIDE) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    browser.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
    rail_at(browser, served, monkeypatch, (wide, height), "dark", on=False)
    assert wait_for(browser, "!!document.getElementById('v3-bar') && !!state.current", 20.0)
    # the page shows the session's model under the editor (the fake session has none): the real composer is taller by that line
    browser.evaluate("(() => { const m = document.getElementById('model-line'); m.textContent = 'Opus 5.5'; m.hidden = false; })()")


def keyboard_up(browser, room: int = ROOM, wide: int = WIDE) -> dict:
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": wide, "height": room, "deviceScaleFactor": 1, "mobile": True})
    browser.evaluate("window.dispatchEvent(new Event('resize')); ''")
    assert wait_for(browser, f"innerHeight === {room} && document.documentElement.classList.contains('kbd-shown')", 10.0), browser.evaluate(BOXES)
    time.sleep(1.0)   # a late font re-flow is over
    return browser.evaluate(BOXES)


def test_a_landscape_phone_with_the_keyboard_up_shows_the_editor_and_some_of_the_thread(served, browser, monkeypatch):
    landscape_page(browser, served, monkeypatch)
    assert browser.evaluate(BAR) == "block", "the floating controls are drawn while the keyboard is closed"
    b = keyboard_up(browser)
    assert b["editor"][0] >= 0 and b["editor"][1] <= ROOM + 1, ("the editor is not inside the visible page", b)
    assert b["composer"][1] <= ROOM + 1, ("the composer's lower part is under the keyboard", b)
    assert b["pane"][1] - b["pane"][0] >= FLOOR, (f"the thread's pane is under {FLOOR} px tall", b)
    browser.evaluate("document.activeElement.blur(); ''")
    assert wait_for(browser, f"{BAR} === 'block'", 5.0), "the floating controls are back when the focus leaves"
