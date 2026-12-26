"""The board's pages open INSIDE the shell (static/address.js `#board=`, app.js showBoardPage, v3-rail.js, board.css), in a headless Chromium (skipped when none is
installed; GitHub CI runs it). The board is a tiny local page (helpers_board_stub.py) served by the test server on its own origin, never the real one.

Held:
  - every link of the rail's Board group (Open items, Closed, Projects, Canvas) opens its board page in the shell without the frame (the
    board lists it), the address becomes /board?<path> and the page is not reloaded; on a wide window the sidebar stays at the left, at 390 px the drawer's button and
    the tab bar stay and the page sits between them with nothing of the floating controls over it;
  - Chat to Board and back keeps the same page (a marker on window survives), and the browser's Back and Forward return to the same views;
  - a reload on the board's address returns to the board view; a link clicked inside the frame moves the frame alone and the address follows it (a reload then draws
    a listed page without the frame);
  - a board on another origin is not framed: the rail's links stay plain links to its address, and the board's address of the shell opens the chat."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import SHOWN, open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

WIDE = (1280, 800)
PHONE = (390, 844)
FRAME = "document.getElementById('board-frame')"
# the frame's own location, as "<path>|<hash>", once its document is loaded
FRAME_AT = f"(() => {{ try {{ const w = {FRAME}.contentWindow; return w.document.readyState === 'complete' ? w.location.pathname + '|' + w.location.hash : ''; }} catch {{ return ''; }} }})()"
# (rail link, the page the fragment's heading names, the shell's address query); the frame tests below use a canvas, which the board has framed
LINKS = [
    ("open", "/open", "?/open"),
    ("done", "/closed", "?/closed"),
    ("projects", "/projects", "?/projects"),
    ("canvas", "/canvas", "?/canvas"),
]


def at(browser, served, monkeypatch, size, path="/chat", board=None, **kw) -> None:
    monkeypatch.setenv("SALA_BOARD_URL", board or served["url"] + BASE)
    rail_at(browser, served, monkeypatch, size, path=path, on=False, **kw)
    assert wait_for(browser, "!!document.getElementById('v3-board-done')", 20.0)


def open_link(browser, name: str, phone: bool) -> None:
    if phone:
        open_drawer(browser)
    assert wait_for(browser, f"!!document.querySelector('#v3-board-{name}[href]')", 10.0), name   # the Projects and Canvas rows are links once their addresses are known
    press(browser, f"#v3-board-{name}")


def fragment_shows(browser, want: str) -> None:
    """The board's home or an item page as the fragment (board-fragment.js): its heading names the path; the frame is hidden."""
    assert wait_for(browser, f"document.body.classList.contains('board-open') && document.body.classList.contains('board-fragment') && (document.querySelector('#board-fragment #where') || {{}}).textContent === {want!r}", 20.0), browser.evaluate(
        "[document.body.className, location.href, document.getElementById('board-fragment').innerHTML.slice(0, 200)]")


def to_canvas(browser) -> None:
    """The shell is moved to a canvas's address the way Back does (the rail links the canvas list, not one canvas)."""
    browser.evaluate("history.pushState(null, '', location.pathname.replace(/\\/[^/]*$/, '') + '/board?/canvas/7'); dispatchEvent(new PopStateEvent('popstate')); ''")


def frame_shows(browser, want: str) -> None:
    assert wait_for(browser, f"document.body.classList.contains('board-open') && {FRAME_AT} === {want!r}", 20.0), browser.evaluate(
        f"[document.body.className, location.href, {FRAME_AT}]")


@pytest.mark.parametrize("size", [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")])
@pytest.mark.parametrize("name, want, query", LINKS, ids=[x[0] for x in LINKS])
def test_each_board_link_opens_its_page_in_the_shell_with_the_shells_controls_in_place(served, browser, monkeypatch, size, name, want, query):
    phone = size == PHONE
    at(browser, served, monkeypatch, size)
    browser.evaluate("window.__marker = 'same page'; ''")
    open_link(browser, name, phone)
    page = "board-fragment"
    fragment_shows(browser, want)
    assert browser.evaluate("location.pathname.endsWith('/board') && location.search") == query
    assert wait_for(browser, "!document.body.classList.contains('side-open') && (document.getAnimations().forEach((a) => a.finish()), true)", 5.0), "the drawer stays open over the page"
    assert browser.evaluate("window.__marker") == "same page", "the page was reloaded"
    m = browser.evaluate("""(() => { const r = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom }; };
      const f = document.getElementById(%r), fr = r(f), pts = [[fr.l + 6, fr.t + 6], [fr.r - 6, fr.t + 6], [fr.l + 6, fr.b - 6], [fr.r - 6, fr.b - 6], [(fr.l + fr.r) / 2, (fr.t + fr.b) / 2]];
      const q = (id) => { const e = document.getElementById(id); return e ? r(e) : null; };
      return { frame: fr, covered: pts.filter(([x, y]) => !f.contains(document.elementFromPoint(x, y))).length, sidebar: q('sidebar'), open: q('v3-rail-open'), tabs: q('v3-tabs'), win: [innerWidth, innerHeight] }; })()""" % page)
    assert m["covered"] == 0, ("something covers the frame", m)
    assert m["frame"]["r"] - m["frame"]["l"] > 200 and m["frame"]["b"] - m["frame"]["t"] > 200, m
    if phone:
        assert browser.evaluate(SHOWN + "(document.getElementById('v3-rail-open'))") and browser.evaluate(SHOWN + "(document.getElementById('v3-tabs'))"), m
        assert m["frame"]["t"] >= m["open"]["b"] - 1 and m["frame"]["b"] <= m["tabs"]["t"] + 1, ("the frame sits between the button and the tab bar", m)
        assert m["frame"]["l"] >= 0 and m["frame"]["r"] <= 390, m
    else:
        assert browser.evaluate(SHOWN + "(document.getElementById('sidebar'))") and browser.evaluate(SHOWN + "(document.getElementById('v3-go-chat'))"), m
        assert m["sidebar"]["l"] >= 0 and m["sidebar"]["r"] <= m["frame"]["l"] + 1, ("the rail is at the frame's left", m)


def test_chat_to_board_and_back_keeps_the_page_and_back_and_forward_return_to_the_views(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE)
    browser.evaluate("window.__marker = 'same page'; ''")
    to_canvas(browser)
    frame_shows(browser, BASE + "/canvas/7|")
    press(browser, "#v3-go-chat")
    assert wait_for(browser, "!document.body.classList.contains('board-open')", 15.0)
    assert browser.evaluate("window.__marker") == "same page"
    browser.evaluate("history.back(); ''")
    frame_shows(browser, BASE + "/canvas/7|")
    assert browser.evaluate("location.search") == "?/canvas/7"
    browser.evaluate("history.forward(); ''")
    assert wait_for(browser, "!document.body.classList.contains('board-open')", 15.0)
    assert browser.evaluate("window.__marker") == "same page", "a Back and a Forward reloaded the page"


@pytest.mark.parametrize("size", [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")])
def test_a_reload_on_the_boards_address_returns_to_the_board_view(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, path="/board?/canvas/7", ready="true")
    frame_shows(browser, BASE + "/canvas/7|")
    browser.reload()
    frame_shows(browser, BASE + "/canvas/7|")
    assert browser.evaluate("location.search") == "?/canvas/7"
    assert browser.evaluate(SHOWN + ("(document.getElementById('v3-tabs'))" if size == PHONE else "(document.getElementById('sidebar'))"))


def test_a_link_inside_the_frame_moves_the_frame_alone_and_the_address_follows_it(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE)
    to_canvas(browser)
    frame_shows(browser, BASE + "/canvas/7|")
    browser.evaluate("window.__marker = 'same page'; " + FRAME + ".contentDocument.getElementById('to-closed').click(); ''")
    frame_shows(browser, BASE + "/closed|")
    browser.evaluate("window.__marker = 'same page'; " + FRAME + ".contentDocument.getElementById('to-projects').click(); ''")
    frame_shows(browser, BASE + "/projects|")
    assert wait_for(browser, "location.search === '?/projects'", 10.0), browser.evaluate("location.href")
    assert browser.evaluate("window.__marker") == "same page"
    browser.reload()
    fragment_shows(browser, "/projects")   # loaded by the shell, a listed page is drawn without the frame


def test_a_board_on_another_origin_is_not_framed_and_its_links_stay_plain(served, browser, monkeypatch):
    other = "https://board.example.test"
    at(browser, served, monkeypatch, WIDE, board=other)
    hrefs = browser.evaluate("['open', 'done'].map((n) => document.getElementById('v3-board-' + n).href)")
    assert hrefs == [other + "/open", other + "/closed"], hrefs
    at(browser, served, monkeypatch, WIDE, path="/board?/closed", board=other)
    assert wait_for(browser, "!!state.selected || document.body.classList.contains('overview-open')", 15.0)
    assert browser.evaluate("document.body.classList.contains('board-open')") is False
    assert browser.evaluate("document.getElementById('board-frame').getAttribute('src')") is None


@pytest.mark.parametrize("payload", ["@evil.example/x", "//evil.example/x", "/\\evil.example/x", "https://evil.example/x", "javascript:alert(1)", "user@example.test/x"])
def test_a_root_mounted_board_never_frames_a_third_party_page_for_a_shared_address(served, browser, monkeypatch, payload):
    at(browser, served, monkeypatch, WIDE, path="/board?" + payload, board=served["url"], ready="true")
    assert wait_for(browser, "!!state.selected || document.body.classList.contains('overview-open')", 15.0), browser.evaluate("location.href")
    assert browser.evaluate("document.body.classList.contains('board-open')") is False, "the shell shows its normal page instead of the frame"
    src = browser.evaluate("document.getElementById('board-frame').getAttribute('src')")
    assert src is None or src.startswith(served["url"] + "/"), src


def test_a_root_mounted_board_still_frames_a_normal_path(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE, path="/board?" + BASE + "/closed", board=served["url"], ready="true")
    frame_shows(browser, BASE + "/closed|")
    assert browser.evaluate(FRAME + ".getAttribute('src')") == served["url"] + BASE + "/closed"
