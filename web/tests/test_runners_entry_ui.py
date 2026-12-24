"""The sidebar's Runners entry (static/v3-rail.js), in a headless Chromium, at a phone's width (390 px) and a desktop's.

The front of test_chat_at_root_ui.py with the board's runners page added the way the board server answers it: the whole tab (Sec-Fetch-Dest: document) is a 302
to the shell's /board?<path>, a frame gets the board's own page, and the page's data (runners.json) answers a HEAD by who asks: 200 the board's admin, 403 anyone
else signed in, 401 signed out. All names are invented."""

from __future__ import annotations

import json
import urllib.request

import pytest

import conftest
from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SIZES
from helpers_v3_rail_ui import open_drawer, press
from test_app_links_ui import APP
from test_chat_at_root_ui import AT, CHAT_VIEW, FRAME, fronted  # noqa: F401 (a fixture)
from test_i18n import EN, KO

ENTRY = "document.getElementById('v3-go-runners')"
MARKED = "[...document.querySelectorAll('#sidebar [aria-current], #v3-tabs [aria-current]')].map((e) => e.id)"
ROWS = "[...document.querySelectorAll('#v3-screens .v3-nav')].map((e) => e.id)"
# the shell is up and the board view's frame holds the board's runners page, not this app again
ON_PAGE = (f"!!document.getElementById('sidebar') && document.body.classList.contains('board-open') && "
           f"{FRAME}?.contentDocument?.getElementById('where')?.textContent === '/runners' && !{FRAME}.contentDocument.getElementById('sidebar')")
PAGE = b'<!doctype html><meta charset="utf-8"><title>CI runners</title><h1 id="where">/runners</h1>'


@pytest.fixture
def board(fronted, monkeypatch):  # noqa: F811
    """What the board answers this viewer, set by a test: "data" the status of runners.json, "counts" of its count feed; "asked" lists the requests for runners.json."""
    says = {"data": 200, "counts": 200, "asked": []}
    real = conftest.create_app

    def create(settings):
        inner = real(settings)

        async def front(scope, receive, send):
            path = scope.get("path", "")
            if scope["type"] != "http" or path not in ("/runners", "/runners.json", "/open-counts.json"):
                return await inner(scope, receive, send)
            headers = {k.decode(): v.decode() for k, v in scope["headers"]}
            extra, body = [], b""
            if path == "/runners":
                if headers.get("sec-fetch-dest") == "document":
                    status, extra = 302, [(b"location", b"/board?/runners")]
                else:
                    status, extra, body = 200, [(b"content-type", b"text/html; charset=utf-8")], PAGE
            elif path == "/open-counts.json":
                status, extra, body = says["counts"], [(b"content-type", b"application/json")], b'{"mine": 0}'
            else:
                says["asked"].append(scope["method"])
                status = says["data"]
            await send({"type": "http.response.start", "status": status, "headers": [(b"cache-control", b"no-store"), *extra]})
            await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else body})
        return front

    monkeypatch.setattr(conftest, "create_app", create)
    return says


@pytest.fixture
def shell(board, served, browser, monkeypatch):
    """Opens the chat page behind that front, the chat session and the board set; `size` is the window."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/")
    browser.send("Page.enable")

    def at(size=DESKTOP):
        browser.width, browser.height = size
        browser.open(f"{served['url']}/chat")
        browser.wait_ready(CHAT_VIEW)
        return browser

    return at


def open_runners(page, size) -> None:
    assert wait_for(page, f"!!{ENTRY}"), page.evaluate(ROWS)
    if size == PHONE:
        open_drawer(page)
    press(page, "#v3-go-runners")


def on_runners(page, address: str = "/runners") -> None:
    assert wait_for(page, ON_PAGE), page.evaluate(AT)
    assert wait_for(page, f"{AT} === {address!r}"), page.evaluate(AT)
    assert wait_for(page, f"JSON.stringify({MARKED}) === '[\"v3-go-runners\"]'"), page.evaluate(MARKED)
    assert page.evaluate("document.querySelector('#title .name').textContent") == EN["v3.menu.runners"]


@pytest.mark.parametrize("size", SIZES)
def test_the_entry_follows_jobs_and_opens_the_page_at_runners_which_a_reload_keeps(shell, board, size):
    page = shell(size)
    assert wait_for(page, f"!!{ENTRY}"), page.evaluate(ROWS)
    assert page.evaluate(ROWS)[:3] == ["v3-go-overview", "v3-go-jobs", "v3-go-runners"]
    assert page.evaluate(f"{ENTRY}.textContent") == EN["v3.menu.runners"]
    assert page.evaluate(f"{ENTRY}.pathname + {ENTRY}.search") == "/runners"
    open_runners(page, size)
    on_runners(page)
    assert not page.evaluate("document.body.classList.contains('side-open')"), "a phone's drawer closes on the entry"
    assert page.evaluate("document.title") == "CI runners \u00b7 sala"

    page.reload("document.body.classList.contains('board-open')")
    on_runners(page)
    assert set(board["asked"]) == {"HEAD"}, "asked without the page's data"

    page.evaluate("go('#board='); ''")   # another board page is the Board's again
    assert wait_for(page, f"JSON.stringify({MARKED}) === '[\"v3-tab-board\"]'"), page.evaluate(MARKED)
    assert page.evaluate("document.querySelector('#title .name').textContent") == EN["v3.menu.board"]


@pytest.mark.parametrize("old", ["/board?/runners", "/sessions/board?/runners"])
def test_the_old_address_becomes_runners_in_place(shell, served, old):
    page = shell()
    page.send("Page.navigate", {"url": served["url"] + "/overview"})
    page.wait_ready("document.body.classList.contains('overview-open')")
    before = page.evaluate("history.length")
    page.send("Page.navigate", {"url": served["url"] + old})
    page.wait_ready("document.body.classList.contains('board-open')")
    on_runners(page)
    assert page.evaluate("history.length") == before + 1, "rewritten in place: no entry of its own"


def test_the_android_app_shows_the_entry_and_keeps_the_address_form_it_uses(shell, served):
    page = shell(PHONE)
    page.send("Emulation.setUserAgentOverride", {"userAgent": APP})
    page.send("Page.navigate", {"url": served["url"] + "/overview"})
    page.wait_ready("document.body.classList.contains('overview-open')")
    open_runners(page, PHONE)
    on_runners(page, "/board?/runners")


def test_a_viewer_the_board_refuses_has_no_entry_also_after_having_had_it(shell, board):
    page = shell()
    assert wait_for(page, f"!!{ENTRY}"), page.evaluate(ROWS)
    board["data"] = 403
    board["asked"].clear()
    page.reload(CHAT_VIEW)
    assert wait_for(page, f"!{ENTRY}"), "the board's no takes the entry out"
    assert board["asked"], "the board was asked again"
    page.reload(CHAT_VIEW)
    assert wait_for(page, "!!document.getElementById('v3-go-jobs')")
    assert not page.evaluate(f"!!{ENTRY}")


def test_signed_out_of_the_board_the_entry_comes_once_the_board_answers(shell, board):
    board["data"] = board["counts"] = 401
    page = shell()
    assert wait_for(page, "performance.getEntriesByType('resource').some((e) => e.name.endsWith('/runners.json'))")
    assert not page.evaluate(f"!!{ENTRY}")
    board["data"] = board["counts"] = 200
    page.evaluate("SalaBoardOpen.fresh(); ''")   # the board's count is read again (a pull to refresh, the timer)
    assert wait_for(page, f"!!{ENTRY}"), page.evaluate(ROWS)


def test_with_no_board_there_is_no_entry_and_nothing_is_asked(board, served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    browser.send("Page.enable")
    browser.open(f"{served['url']}/chat")
    browser.wait_ready(CHAT_VIEW)
    assert wait_for(browser, "!!document.getElementById('v3-go-jobs')")
    assert not browser.evaluate(f"!!{ENTRY}")
    assert board["asked"] == []


def test_the_entry_speaks_korean(shell, served):
    req = urllib.request.Request(served["url"] + "/sessions/api/prefs", data=json.dumps({"lang": "ko"}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()
    page = shell()
    assert wait_for(page, f"!!{ENTRY}"), page.evaluate(ROWS)
    assert page.evaluate(f"{ENTRY}.textContent") == KO["v3.menu.runners"]
