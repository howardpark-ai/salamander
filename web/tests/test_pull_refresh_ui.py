"""Pull to refresh (static/v3-pull.js), with real touch events in a headless Chromium at a phone's width (skipped when none is installed; GitHub CI runs it). The board is
the local stand-in (helpers_board_stub.py).

Held:
  - a drag down from the top of the Board view reads the page again (the fragment in place, a framed page by its own reload), without a page load of the shell;
  - with the drawer open, a drag down on its list reads the counts, the marks and the list again, and the drawer stays open;
  - a drag that starts below the top, a sideways drag, a short drag and a tap refresh nothing, and the tap still clicks;
  - a Board page with typed text in it is left as it is."""

from __future__ import annotations

import time

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import open_drawer, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

PHONE = (390, 844)
WHERE = "(document.querySelector('#board-fragment #where') || {}).textContent"
INITS = "window.__ssi"
COUNT_FETCHES = ("window.__f = []; const real = window.fetch; window.fetch = (u, ...a) => { window.__f.push(String((u && u.url) || u)); return real(u, ...a); }; ''")
PANEL_READS = "['api/sessions', 'api/board-items', 'api/config'].every((p) => window.__f.some((u) => u.includes(p)))"


def at(browser, served, monkeypatch, path: str) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, PHONE, path=path, on=False, ready="true")
    browser.touch()
    assert wait_for(browser, "!!document.getElementById('v3-board-open')", 20.0)


def shows(browser, path: str) -> None:
    assert wait_for(browser, f"document.body.classList.contains('board-fragment') && {WHERE} === {path!r}", 20.0), browser.evaluate("[document.body.className, location.href]")


def middle(browser, selector: str) -> tuple[float, float]:
    x, y = browser.evaluate(f"(() => {{ const r = document.querySelector('{selector}').getBoundingClientRect(); return [r.left + r.width / 2, r.top + 60]; }})()")
    return x, y


def drag(browser, x: float, y: float, dx: float = 0, dy: float = 0, steps: int = 12) -> None:
    send = lambda kind, points: browser.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
    send("touchStart", [{"x": x, "y": y}])
    for i in range(1, steps + 1):
        send("touchMove", [{"x": x + dx * i / steps, "y": y + dy * i / steps}])
    send("touchEnd", [])


def test_a_pull_from_the_top_of_the_board_view_reads_the_page_again(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/board?/items/a1")
    shows(browser, "/items/a1")
    browser.evaluate("window.__marker = 'same page'; ''")
    was = browser.evaluate(INITS)
    drag(browser, *middle(browser, "#board-fragment"), dy=300)
    assert wait_for(browser, f"{INITS} === {was + 1}", 10.0), "the fragment was not drawn again"
    shows(browser, "/items/a1")
    assert browser.evaluate("window.__marker") == "same page", "the shell itself was loaded again"
    assert wait_for(browser, "document.getElementById('v3-pull').hidden", 5.0)


def test_scrolling_a_sideways_drag_a_short_pull_and_a_tap_refresh_nothing(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/board?/")
    shows(browser, "/")
    was = browser.evaluate(INITS)
    x, y = middle(browser, "#board-fragment")
    drag(browser, x, y, dy=60)                  # short: under the threshold
    drag(browser, x, y, dx=-200, dy=40)         # sideways (leftward: a rightward one is the browser's own Back)
    browser.evaluate("document.getElementById('board-fragment').scrollTop = 600; ''")
    drag(browser, x, y, dy=300)                 # from below the top: a scroll
    assert wait_for(browser, "document.getElementById('board-fragment').scrollTop < 600", 5.0), "the drag did not scroll the page"
    time.sleep(1.0)
    assert browser.evaluate(INITS) == was
    assert browser.evaluate("document.getElementById('v3-pull').hidden")
    # a tap with a finger that trembles is still a click
    browser.evaluate("document.getElementById('board-fragment').scrollTop = 0; window.__taps = 0; document.getElementById('where').addEventListener('click', () => window.__taps++); ''")
    drag(browser, *middle(browser, "#board-fragment #where")[:1], browser.evaluate("(() => { const r = document.getElementById('where').getBoundingClientRect(); return r.top + r.height / 2; })()"), dy=3, steps=2)
    assert wait_for(browser, "window.__taps === 1", 5.0), "the tap was swallowed"


def test_a_pull_keeps_a_page_that_holds_typed_text(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/board?/items/a1")
    shows(browser, "/items/a1")
    browser.evaluate("const t = document.createElement('textarea'); t.id = 'note'; document.querySelector('#board-fragment main').appendChild(t); t.value = 'half a note'; ''")
    was = browser.evaluate(INITS)
    drag(browser, *middle(browser, "#board-fragment"), dy=300)
    assert wait_for(browser, "document.getElementById('v3-pull').dataset.state === 'kept'", 5.0)
    assert browser.evaluate("document.getElementById('note').value") == "half a note"
    assert browser.evaluate(INITS) == was


def test_a_pull_left_for_the_chat_says_nothing_there(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/board?/items/a1")
    shows(browser, "/items/a1")
    # the page read again is never answered: it ends only when the shell cuts it short
    browser.evaluate("window.fetch = (u, o) => new Promise((_, no) => o.signal.addEventListener('abort', () => { window.__cut = true; no(new DOMException('', 'AbortError')); })); ''")
    drag(browser, *middle(browser, "#board-fragment"), dy=300)
    assert wait_for(browser, "document.getElementById('v3-pull').dataset.state === 'run'", 5.0)
    browser.evaluate("SalaBoardFragment.hide(); ''")   # what leaving the Board does
    assert wait_for(browser, "window.__cut === true", 5.0)
    said = browser.evaluate("new Promise((r) => setTimeout(() => r(document.getElementById('v3-pull').dataset.state), 100))")
    assert said == "run", f"the abandoned pull said {said!r}"
    assert wait_for(browser, "document.getElementById('v3-pull').hidden", 5.0)


def test_a_pull_on_a_framed_board_page_reloads_the_frame(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/board?/closed")
    frame = "document.getElementById('board-frame')"
    assert wait_for(browser, f"((({frame}.contentDocument || document).getElementById('where')) || {{}}).textContent === '/closed'", 20.0)
    time.sleep(0.3)   # the frame's load event
    browser.evaluate(f"{frame}.contentWindow.__old = true; ''")
    drag(browser, *middle(browser, "#board-frame"), dy=300)
    assert wait_for(browser, f"!{frame}.contentWindow.__old && !!{frame}.contentDocument.getElementById('where')", 10.0), "the frame was not loaded again"


def test_a_pull_on_the_open_drawer_reads_its_counts_again_and_leaves_it_open(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/chat")
    open_drawer(browser)
    browser.evaluate(COUNT_FETCHES)
    x, y = middle(browser, "#v3-side-scroll")
    drag(browser, x, y, dx=-200, dy=20)   # sideways
    time.sleep(0.5)
    assert browser.evaluate("document.getElementById('v3-pull') === null || document.getElementById('v3-pull').hidden")
    browser.evaluate("window.__f = []; ''")
    drag(browser, x, y, dy=300)
    assert wait_for(browser, PANEL_READS, 5.0), browser.evaluate("window.__f")
    assert browser.evaluate("document.body.classList.contains('side-open')"), "the pull closed the drawer"
    assert wait_for(browser, "document.getElementById('v3-pull').hidden", 5.0)
