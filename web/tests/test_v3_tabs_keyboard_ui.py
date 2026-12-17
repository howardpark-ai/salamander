"""The phone's tab bar with the soft keyboard up, in a headless Chromium with touch on (skipped when none is installed; GitHub CI runs it). The bar itself is
test_v3_tabs_ui.py. All names and the address are invented.

The keyboard is emulated by what a phone does that a window can: the page is 390 x 844, the editor takes the focus, and the window is made 390 x 480 (the
keyboard's room taken from the height). Held there:
  - the bar is not drawn while the editor has the focus and the keyboard's room is taken, and is back when the focus leaves;
  - the bar is back when the keyboard closes with the focus still on the editor (Android's Back closes the keyboard and leaves the focus), and hidden again
    when the keyboard comes up again;
  - a press on Send sends the message, and a press on the attach button reaches its handler; in both the editor keeps the focus, the bar is not drawn at any
    moment of the touch (a sample at every focus, pointer, touch and click event), and the composer's box and the button's box are the same before and after
    the press and the release (1 px);
  - the bar is back when the focus leaves, after the touch too.
Not held here: a real keyboard on Android resizes the visual viewport and not the window (the layout viewport keeps its height, or is resized by the app,
by the browser's setting); headless Chromium has no keyboard, so the editor's focus is the page's only signal, and this test pins that rule, not the
keyboard's own animation."""

from __future__ import annotations

import time

import pytest

from send_stub import spy_send
from helpers_board_items_ui import wait_for
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
WIDE, FULL, ROOM = 390, 844, 480
BAR = "getComputedStyle(document.getElementById('v3-tabs')).display"

# every event of a touch, and the focus moving, samples the bar's display and the editor's focus (capture phase, on the document: before the page's own handlers)
SAMPLER = """(() => { window.__log = []; const bar = () => getComputedStyle(document.getElementById('v3-tabs')).display;
  const editor = () => !!document.activeElement && !!document.activeElement.closest('#composer-editor');
  for (const t of ['focusin', 'focusout', 'pointerdown', 'pointerup', 'touchstart', 'touchend', 'mousedown', 'mouseup', 'click']) {
    document.addEventListener(t, () => window.__log.push([t, bar(), editor()]), true);
  }
  return true; })()"""

LAYOUT = """(() => { const r = (id) => { const b = document.getElementById(id).getBoundingClientRect(); return [b.top, b.bottom, b.left, b.right]; };
  return { composer: r('composer'), send: r('send'), attach: r('attach'), win: innerHeight, bar: """ + BAR + """,
    editor: !!document.activeElement && !!document.activeElement.closest('#composer-editor') }; })()"""

SPY_PICKS = """(() => { window.__picks = []; for (const id of ['file-input', 'photo-input']) document.getElementById(id).click = function () { window.__picks.push(this.id); };
  const m = document.getElementById('attach-menu'); const shown = () => !!m && getComputedStyle(m).display !== 'none';
  window.__menuShown = shown; return true; })()"""


def keyboard_page(browser, served, monkeypatch) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    browser.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
    rail_at(browser, served, monkeypatch, (WIDE, FULL), "dark", on=False)
    assert wait_for(browser, "!!document.getElementById('v3-tabs') && !!state.current", 20.0)
    browser.evaluate(spy_send())
    browser.evaluate(SPY_PICKS)
    assert browser.evaluate(BAR) == "flex"


def open_keyboard(browser, text: str = "") -> None:
    """The editor takes the focus (with `text` in it) and the window gives the keyboard's room."""
    browser.evaluate("document.querySelector('#input').focus(); ''")
    if text:
        browser.send("Input.insertText", {"text": text})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": WIDE, "height": ROOM, "deviceScaleFactor": 1, "mobile": True})
    assert wait_for(browser, f"innerHeight === {ROOM} && {BAR} === 'none'", 10.0), browser.evaluate(LAYOUT)
    assert wait_for(browser, "!!document.getElementById('send').getBoundingClientRect().height", 5.0)
    time.sleep(1.0)   # a late font re-flow is over
    browser.evaluate(SAMPLER)


def centre(browser, id_: str) -> list[float]:
    return browser.evaluate(f"(() => {{ const r = document.getElementById('{id_}').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")


def touch(browser, kind: str, x: float, y: float) -> None:
    """A press or a release at (x, y): the mouse events of the tap Chromium makes of a touch (Input.dispatchTouchEvent waits for a drawn frame, which a headless page may not give)."""
    browser.send("Input.dispatchMouseEvent", {"type": "mousePressed" if kind == "touchStart" else "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1})


def same(a: dict, b: dict) -> bool:
    return all(abs(x - y) <= 1 for k in ("composer", "send", "attach") for x, y in zip(a[k], b[k])) and a["win"] == b["win"]


def test_the_bar_is_hidden_while_the_editor_has_the_focus_in_the_keyboards_height_and_back_after(served, browser, monkeypatch):
    keyboard_page(browser, served, monkeypatch)
    open_keyboard(browser)
    assert browser.evaluate(BAR) == "none"
    assert browser.evaluate("document.getElementById('composer').getBoundingClientRect().bottom") <= ROOM + 1, "the composer is inside the keyboard's height"
    browser.evaluate("document.activeElement.blur(); ''")
    assert wait_for(browser, f"{BAR} === 'flex'", 5.0)


@pytest.mark.parametrize("button", ["send", "attach"])
def test_a_touch_on_a_composer_button_with_the_keyboard_up_keeps_the_bar_away_and_the_composer_still(served, browser, monkeypatch, button):
    keyboard_page(browser, served, monkeypatch)
    open_keyboard(browser, "hello from a phone")
    x, y = centre(browser, button)
    before = browser.evaluate(LAYOUT)
    assert before["bar"] == "none" and before["editor"], before
    touch(browser, "touchStart", x, y)
    pressed = browser.evaluate(LAYOUT)
    assert same(before, pressed) and pressed["bar"] == "none" and pressed["editor"], ("the press moved something, showed the bar or took the focus", before, pressed)
    touch(browser, "touchEnd", x, y)
    if button == "send":
        assert wait_for(browser, "__sent.length === 1 && __sent[0].text === 'hello from a phone'", 5.0), browser.evaluate("window.__sent")
    else:
        assert wait_for(browser, "__picks.length > 0 || __menuShown()", 5.0), "the touch did not reach the attach button's handler"
    time.sleep(0.5)
    after = browser.evaluate(LAYOUT)
    log = browser.evaluate("window.__log")
    assert any(e[0] == "click" for e in log), log
    assert all(e[1] == "none" for e in log), ("the bar was drawn during the touch", log)
    assert all(e[2] for e in log if e[0] in ("pointerdown", "mousedown", "click")), ("the editor lost the focus during the touch", log)
    assert after["bar"] == "none" and after["editor"] and same(before, after), (before, after)
    browser.evaluate("document.activeElement.blur(); ''")
    assert wait_for(browser, f"{BAR} === 'flex'", 5.0)


def resize(browser, height: int) -> None:
    """The keyboard comes or goes: both viewports take `height`, as Android Chrome does, and the resize event a phone fires is sent (a headless page, with no frame to draw, does not always send it)."""
    browser.send("Emulation.setDeviceMetricsOverride", {"width": WIDE, "height": height, "deviceScaleFactor": 1, "mobile": True})
    browser.evaluate("window.dispatchEvent(new Event('resize')); ''")


def test_the_bar_is_back_when_the_keyboard_closes_with_the_focus_still_on_the_editor(served, browser, monkeypatch):
    """Android's Back closes the keyboard and leaves the focus on the editor: the bar follows the keyboard, not the focus."""
    keyboard_page(browser, served, monkeypatch)
    open_keyboard(browser)
    assert browser.evaluate(BAR) == "none"
    resize(browser, FULL)
    assert wait_for(browser, f"innerHeight === {FULL} && {BAR} === 'flex'", 10.0), browser.evaluate(LAYOUT)
    assert browser.evaluate("!!document.activeElement.closest('#composer-editor')"), "the editor kept the focus, as after Back"
    resize(browser, ROOM)
    assert wait_for(browser, f"innerHeight === {ROOM} && {BAR} === 'none'", 10.0), browser.evaluate(LAYOUT)
    browser.evaluate("document.activeElement.blur(); ''")
    assert wait_for(browser, f"{BAR} === 'flex'", 5.0)
