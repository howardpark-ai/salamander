"""The Board group of the left rail and the phone drawer in a headless Chromium (skipped when none is installed; GitHub CI runs it). The board is the tiny stand-in
(helpers_board_stub.py) on the test server's own origin; the count feed is a data: address handed to static/board-open-count.js, with invented numbers.

Held, at 1280 and at 390 px (the rail and the drawer), in the light and the dark scheme:
  - the group is Open items, Closed, Projects, Canvas (in preparation); Open items, Closed and Projects are links that resolve to a real address (the shell's
    own /board address of the board's page, which the server answers), Closed at /closed under the board;
  - Canvas is greyed, is no link (no href, no tab stop, aria-disabled), do nothing on a click (no address change) and have no hover look;
  - Open items shows the number of items on the owner's move (the feed's `mine`) and a red dot while it is above zero; neither shows when it is zero, while the feed does not answer or answers with something that
    is not whole numbers (never a zero)."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import SHOWN, open_drawer, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

SIZES = [pytest.param(DESKTOP, id="1280"), pytest.param(PHONE, id="390")]
GROUP = """(() => [...document.querySelectorAll('#v3-board-group .v3-nav')].map((e) => ({ id: e.id, tag: e.tagName, name: e.querySelector('.v3-lbl').textContent,
  href: e.getAttribute('href'), role: e.getAttribute('role'), disabled: e.getAttribute('aria-disabled'), tab: e.tabIndex, shown: e.getClientRects().length > 0 })))()"""


def feed(rows: dict) -> str:
    return "data:application/json," + json.dumps(rows, separators=(",", ":"))


def at(browser, served, monkeypatch, size, scheme="dark"):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    rail_at(browser, served, monkeypatch, size, scheme, on=False)
    assert wait_for(browser, "!!document.getElementById('v3-board-open')", 20.0)
    if size == PHONE:
        open_drawer(browser)


def set_feed(browser, url):
    browser.evaluate(f"SalaBoardOpen.setFeed({json.dumps(url)}); ''")


def shown(browser):
    return browser.evaluate("""(() => { const a = document.getElementById('v3-board-open'), c = a.querySelector('.v3-nav-count'), d = document.getElementById('v3-board-open-dot');
      return { count: c.hidden ? null : c.textContent, dot: !d.hidden && d.getClientRects().length > 0, text: a.textContent.trim() }; })()""")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_every_board_link_resolves_and_the_greyed_row_is_no_link(served, browser, monkeypatch, size, scheme):
    at(browser, served, monkeypatch, size, scheme)
    assert wait_for(browser, "document.getElementById('v3-board-projects').hasAttribute('href')", 10.0)   # once the board's projects address is known
    got = browser.evaluate(GROUP)
    assert [(g["id"], g["name"]) for g in got] == [("v3-board-open", "Open items"), ("v3-board-done", "Closed"), ("v3-board-projects", "Projects"),
                                                   ("v3-board-canvas", "Canvas (in preparation)")], got
    assert all(g["shown"] for g in got), got
    links, off = got[:3], got[3:]
    assert all(g["tag"] == "A" and g["href"] for g in links), links
    for g in links:   # a real address: the shell's own address of the board's page, which the server answers
        r = browser.evaluate(f"fetch(document.getElementById({json.dumps(g['id'])}).href).then((r) => [r.status, new URL(r.url).origin === location.origin])")
        assert r == [200, True], (g, r)
    assert browser.evaluate("document.getElementById('v3-board-done').href").endswith("/board?/closed")
    for g in off:
        assert g["tag"] == "SPAN" and g["href"] is None and g["role"] == "link" and g["disabled"] == "true" and g["tab"] == -1, g
    # the greyed row takes no focus, a click changes nothing and nothing shows on a hover
    for name in ("canvas",):
        sel = f"#v3-board-{name}"
        browser.evaluate(f"document.querySelector({json.dumps(sel)}).focus(); ''")
        assert browser.evaluate("document.activeElement === document.querySelector(" + json.dumps(sel) + ")") is False, "no focus"
        before = browser.evaluate("[location.href, history.length]")
        x, y = browser.evaluate(f"(() => {{ const r = document.querySelector({json.dumps(sel)}).getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
        browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        bg = browser.evaluate(f"getComputedStyle(document.querySelector({json.dumps(sel)})).backgroundColor")
        assert bg in ("rgba(0, 0, 0, 0)", "transparent"), ("no hover look", bg)
        for kind in ("mousePressed", "mouseReleased"):
            browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})
        assert browser.evaluate("[location.href, history.length]") == before, "a click on a greyed row goes nowhere"
        assert browser.evaluate(f"getComputedStyle(document.querySelector({json.dumps(sel)})).cursor") == "default"
        assert float(browser.evaluate(f"getComputedStyle(document.querySelector({json.dumps(sel)})).opacity")) < 1, "greyed"
    assert browser.evaluate("document.querySelectorAll('#v3-board-group a[href]').length") == 3


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_open_items_shows_the_number_on_the_owners_move_and_a_red_dot_while_it_is_above_zero(served, browser, monkeypatch, size, scheme):
    at(browser, served, monkeypatch, size, scheme)
    set_feed(browser, feed({"mine": 2, "active": 3, "release": 1, "waiting": 1, "total": 7}))
    assert wait_for(browser, "document.querySelector('#v3-board-open .v3-nav-count').textContent === '2'", 10.0), shown(browser)
    got = shown(browser)
    assert got["count"] == "2" and got["dot"] is True, got
    red = browser.evaluate("getComputedStyle(document.getElementById('v3-board-open-dot')).backgroundColor")
    r, g, b = [int(x) for x in red[red.index("(") + 1:-1].split(",")[:3]]
    assert r > 150 and r > g + 60 and r > b + 60, ("the dot is red", red)
    assert browser.evaluate("document.getElementById('v3-board-open').getAttribute('aria-describedby')") == "v3-board-open-count v3-board-open-dot"
    assert browser.evaluate("document.getElementById('v3-board-open-dot').getAttribute('aria-label')") == "Something needs a decision"
    set_feed(browser, feed({"mine": 0, "active": 4, "release": 0, "waiting": 0, "total": 4}))
    assert wait_for(browser, "document.querySelector('#v3-board-open .v3-nav-count').hidden", 10.0)
    got = shown(browser)
    assert got["dot"] is False and got["count"] is None, ("nothing on his move: no dot, no zero", got)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("bad", ["unreachable", "page", "negative", "text"])
def test_with_no_feed_answer_open_items_shows_no_number_and_no_dot(served, browser, monkeypatch, size, bad):
    at(browser, served, monkeypatch, size)
    set_feed(browser, feed({"mine": 3, "total": 3}))
    assert wait_for(browser, "document.querySelector('#v3-board-open .v3-nav-count').textContent === '3'", 10.0)
    url = {"unreachable": "http://127.0.0.1:9/feed", "page": served["url"] + BASE + "/open", "negative": feed({"mine": -2, "total": 3}),
           "text": feed({"mine": "1"})}[bad]
    set_feed(browser, url)   # it replaces the good answer: a failure never leaves the last number up as if it were current
    assert wait_for(browser, "document.querySelector('#v3-board-open .v3-nav-count').hidden", 10.0), shown(browser)
    got = shown(browser)
    assert got["count"] is None and got["dot"] is False and got["text"] == "Open items", got
    assert browser.evaluate("document.getElementById('v3-board-open').hasAttribute('aria-describedby')") is False


@pytest.mark.parametrize("size", SIZES)
def test_the_default_feed_is_asked_through_the_pages_board_address(served, browser, monkeypatch, size):
    """With no stub the reader builds the feed's address from SalaAddress (the board's own path under the page's origin), and with nothing on the reader's move shows nothing."""
    at(browser, served, monkeypatch, size)
    assert browser.evaluate("SalaAddress.board.at(SalaBoardOpen.ADDR.feed)") == served["url"] + BASE + "/open-counts.json"
    assert shown(browser)["count"] is None
