"""Pull to refresh (static/v3-pull.js), with real touch events in a headless Chromium at a phone's width (skipped when none is installed; GitHub CI runs it). The board is
the local stand-in (helpers_board_stub.py).

Held:
  - a drag down from the top of the Board view reads the page again (the fragment in place, a framed page by its own reload), without a page load of the shell;
  - with the drawer open, a drag down on its list reads the counts, the marks and the list again, and the drawer stays open;
  - a drag that starts below the top, a sideways drag, a short drag and a tap refresh nothing, and the tap still clicks;
  - a Board page with typed text in it is left as it is;
  - every view with the phone's bottom bar reads its own data on a pull, without a page load; a pane, a tab of the Overview or an address that is added and not
    walked here (nor named in EXEMPT) fails;
  - the chat's thread and the terminal do not pull."""

from __future__ import annotations

import re
import time
from pathlib import Path

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import open_drawer, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

PHONE = (390, 844)
WHERE = "(document.querySelector('#board-fragment #where') || {}).textContent"
INITS = "window.__ssi"
COUNT_FETCHES = ("window.__f = []; const real = window.fetch; window.fetch = (u, ...a) => { window.__f.push(String((u && u.url) || u)); return real(u, ...a); }; ''")
PANEL_READS = "['api/sessions', 'api/board-items', 'api/config'].every((p) => window.__f.some((u) => u.includes(p)))"


def at(browser, served, monkeypatch, path: str, advanced: bool = False) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, PHONE, path=path, on=advanced, ready="true")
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


# view -> the reads a pull there makes (each a part of an address the page asks for). "#board=" views are the Board's two ways of drawing a page, held by their own tests below
WALK = {
    "#sessions": ["api/overview", "api/quota"],
    "#machines": ["api/machines"],
    "#usage": ["api/usage?"],
    "#lane=api": ["api/lanes/api", "api/overview"],
    "#jobs": ["api/jobs"],
    "#job=nightly": ["api/jobs"],
    "#search?q=hello": ["api/search?"],
    "#harness": ["api/harness"],
    "#new": ["api/spawn/options", "api/spawn/projects"],
    "#side=": ["api/spawn/options", "api/sessions"],
}
BOARD_VIEWS = ["#board=/items/a1", "#board=/closed"]
# the panes that do not pull: the chat loads older messages on a drag down; the terminal pane and the terminal page (/shell, termpage-pane) each hold a live
# terminal in a frame of its own, which keeps the drag for its scrollback
EXEMPT = {"chat-pane", "terminal-pane", "termpage-pane"}
# addresses with no pane of their own to walk: the chat and a session (chat-pane), the terminal page (termpage-pane, exempt above), older spellings, and
# search's name at the root
OTHER_ADDRESSES = {"chat", "s", "shell", "list", "schedules", "find", "v3"}
ADDRESS_JS = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static" / "address.js"
FIRST_PANE = "(() => { const p = [...document.querySelectorAll('#main > .pane')].find((e) => e.offsetParent && e.getBoundingClientRect().height > 100); return p && p.id; })()"
# a point near the top of `el` that is in it and is not a field (a drag that starts on a field is the field's)
POINT = """((sel) => { const box = document.querySelector(sel), r = box.getBoundingClientRect();
  for (let y = r.top + 4; y < Math.min(r.bottom, innerHeight) - 4; y += 6) for (const x of [r.left + r.width / 2, r.left + 6, r.right - 6]) {
    const t = document.elementFromPoint(x, y);
    if (t && box.contains(t) && !t.closest('input, textarea, select, [contenteditable], [draggable="true"]')) return [x, y];
  }
  return null; })"""


def pull(browser, selector: str) -> None:
    point = browser.evaluate(f"{POINT}({selector!r})")
    assert point, f"nowhere to start a drag in {selector}"
    drag(browser, *point, dy=240)


def test_every_view_with_the_bottom_bar_reads_its_own_data_on_a_pull(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/overview", advanced=True)   # the Machines tab, a lane's page and the new-session page are Advanced's
    browser.evaluate("document.documentElement.setAttribute('data-test', ''); window.__marker = 'same page'; " + COUNT_FETCHES)
    walked_panes, walked_tabs, missing = set(), set(), []
    for view, reads in WALK.items():
        browser.evaluate(f"go({view!r}); ''")
        pane = browser.evaluate(FIRST_PANE)
        assert pane and pane not in EXEMPT, (view, pane)
        assert browser.evaluate("!!document.getElementById('v3-tabs').offsetParent"), f"{view}: no bottom bar"
        walked_panes.add(pane)
        walked_tabs.add(browser.evaluate("(document.querySelector('#overview-pane .ov-tab[aria-selected=\"true\"]') || {}).id"))
        time.sleep(1.0)   # the view's own first reads
        browser.evaluate(f"document.getElementById({pane!r}).scrollTop = 0; for (const e of document.querySelectorAll('#{pane} .ns-form')) e.scrollTop = 0; window.__f = []; ''")
        pull(browser, "#" + pane)
        asked = f"{reads!r}.every((p) => window.__f.some((u) => u.includes(p)))"
        if not wait_for(browser, asked, 5.0):
            missing.append((view, browser.evaluate("window.__f")))
        wait_for(browser, "!document.getElementById('v3-pull') || document.getElementById('v3-pull').hidden", 8.0)
    assert not missing, f"no refresh, or not of the view's own data: {missing}"
    assert browser.evaluate("window.__marker") == "same page", "the app itself was loaded again"

    panes = set(browser.evaluate("[...document.querySelectorAll('#main > .pane')].map((e) => e.id)"))
    assert panes - walked_panes - EXEMPT == {"board-pane"}, "a pane with no walk here (the Board's is held by BOARD_VIEWS)"
    tabs = set(browser.evaluate("[...document.querySelectorAll('#overview-pane .ov-tab')].map((e) => e.id)"))
    assert tabs <= walked_tabs, f"an Overview tab with no walk here: {tabs - walked_tabs}"
    known = {browser.evaluate(f"SalaAddress.path({v!r})").split("/")[0].split("?")[0] for v in [*WALK, *BOARD_VIEWS]}
    source = ADDRESS_JS.read_text()
    of_path = source[source.index("function ofPath("):source.index("// with data-pages: the path of one")]
    plain = re.findall(r'\["#\w+", "(\w+)"\]', source)
    named = plain + re.findall(r'rest === "(\w+)"', of_path) + re.findall(r"/\^(\w+)\\/", of_path)
    assert {"overview", "jobs", "lane", "board"} <= set(named), "address.js is not read as expected"
    assert set(named) - OTHER_ADDRESSES <= known, f"an address with no walk here: {set(named) - OTHER_ADDRESSES - known}"


def test_a_pull_on_the_chat_thread_is_the_chats_own(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/chat")
    browser.evaluate(COUNT_FETCHES)
    browser.evaluate("document.getElementById('chat-pane').scrollTop = 0; window.__f = []; ''")
    pull(browser, "#chat")
    time.sleep(1.0)
    assert browser.evaluate("!document.getElementById('v3-pull') || document.getElementById('v3-pull').hidden")


def test_a_pull_on_an_open_list_of_the_chat_reads_its_marks(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "/chat")
    assert wait_for(browser, "!document.getElementById('chat-strip-wait').hidden", 10.0)
    browser.evaluate("chatOpenList('move'); " + COUNT_FETCHES)
    assert wait_for(browser, "!!document.querySelector('#chat-strip-wait .wait').offsetParent", 5.0)
    time.sleep(0.5)
    browser.evaluate("window.__f = []; ''")
    pull(browser, "#chat-strip-wait .wait")
    assert wait_for(browser, "window.__f.some((u) => u.includes('api/chat'))", 5.0), browser.evaluate("window.__f")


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
    at(browser, served, monkeypatch, "/board?/canvas/7")
    frame = "document.getElementById('board-frame')"
    assert wait_for(browser, f"((({frame}.contentDocument || document).getElementById('where')) || {{}}).textContent === '/canvas/7'", 20.0)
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
