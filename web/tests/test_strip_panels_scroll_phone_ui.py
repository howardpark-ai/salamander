"""The two open lists of the chat's strip (the "your move" list and the "in progress" list) scroll by touch on a phone, in a headless Chromium.

The rule: an open list with many rows is bounded by the window (its own box scrolls, its last row can be reached and is inside the window), at 390 and 320 px.
(The cause: on v3 the strip is a subgrid in the bar, so style.css's `max-height: 40vh` on the strip bounds nothing, and only the Android app's two-row bar capped the
panel; a plain phone's panel was as tall as its rows, ran past the window and the page, not the list, was what a drag moved.) A wide screen keeps its list as before.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import shutil
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB
from helpers_chat_session_view_ui import api_chat
from helpers_v3_strip_ui import open_list, open_v3

PANELS = [pytest.param(MOVE_TAB, "chat-strip-wait-panel", id="move")]   # the second list is the band above the input, which has its own test (test_chat_wait_band_ui)


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def long_world() -> dict:
    now = int(time.time())
    return api_chat(
        waiting=[{"id": f"demo#{i}", "subject": f"Decide move number {i} for the autumn offsite", "url": f"https://example.com/moves/{i}"} for i in range(1, 11)],
        motion=[{"text": f"Working on line {i} of the offsite plan", "at": now - 300 - i, "item": {"id": f"demo#{50 + i}", "url": f"https://example.com/moves/{50 + i}"}} for i in range(12)])


def measure(browser, pid: str) -> dict:
    return browser.evaluate("""(() => { const p = document.getElementById('%s'), r = p.getBoundingClientRect(), rows = p.querySelectorAll('.wait-row'), last = rows[rows.length - 1];
      p.style.scrollBehavior = 'auto';
      return { top: r.top, bottom: r.bottom, h: p.clientHeight, sh: p.scrollHeight, oy: getComputedStyle(p).overflowY, ih: innerHeight, rows: rows.length,
               doc: document.scrollingElement.scrollHeight - document.scrollingElement.clientHeight, st: p.scrollTop, x: r.left + r.width / 2, y: r.top + Math.min(r.height, innerHeight - r.top) / 2 }; })()""" % pid)


def swipe_up(browser, x: float, y: float, dist: int = 200) -> None:
    """A real touch drag (the compositor's own, as a finger does it), the finger moving up by `dist`."""
    browser.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for i in range(1, 11):
        browser.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y - dist * i / 10}]})
        time.sleep(0.02)
    browser.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


@pytest.mark.parametrize("width", [390, 320])
@pytest.mark.parametrize("tab, pid", PANELS)
def test_an_open_list_with_many_rows_scrolls_by_touch_inside_the_window_on_a_phone(served, browser, monkeypatch, width, tab, pid):
    open_v3(browser, served, monkeypatch, (width, 844), doc=long_world())
    open_list(browser, tab)
    assert wait_for(browser, f"document.getElementById('{pid}').querySelectorAll('.wait-row').length >= 8", 10.0)
    m = measure(browser, pid)
    assert m["oy"] in ("auto", "scroll"), m
    assert m["bottom"] <= m["ih"], f"the list runs past the window: {m}"
    assert m["sh"] > m["h"], f"the list holds its rows in full, so there is nothing to scroll: {m}"
    swipe_up(browser, m["x"], m["y"])
    assert wait_for(browser, f"document.getElementById('{pid}').scrollTop > 0", 5.0), f"a touch drag did not move the list: {measure(browser, pid)}"
    # the end is reachable: the last row's bottom comes inside the list's box
    browser.evaluate(f"(() => {{ const p = document.getElementById('{pid}'); p.scrollTop = p.scrollHeight; return ''; }})()")
    ends = browser.evaluate(f"""(() => {{ const p = document.getElementById('{pid}'), rows = p.querySelectorAll('.wait-row'), l = rows[rows.length - 1].getBoundingClientRect(), b = p.getBoundingClientRect();
      return {{ lastBottom: l.bottom, boxBottom: b.bottom, ih: innerHeight }}; }})()""")
    assert ends["lastBottom"] <= ends["boxBottom"] + 1 and ends["lastBottom"] <= ends["ih"], ends


@pytest.mark.parametrize("tab, pid", PANELS)
def test_a_wide_screen_still_shows_the_list_in_its_own_column(served, browser, monkeypatch, tab, pid):
    open_v3(browser, served, monkeypatch, (1280, 800), doc=long_world())
    open_list(browser, tab)
    m = browser.evaluate(f"(() => {{ const p = document.getElementById('{pid}'), r = p.getBoundingClientRect(); return {{ w: r.width, oy: getComputedStyle(p).overflowY, mh: getComputedStyle(p).maxHeight, rows: p.querySelectorAll('.wait-row').length }}; }})()")
    assert 0 < m["w"] <= 920 and m["oy"] == "auto" and m["rows"] >= 8, m
    assert m["mh"] != "none", m   # the list has the top's one cap at every width (v3-strip.css), and scrolls inside it
