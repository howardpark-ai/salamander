"""The Machines, Usage analysis and Runners entries are an admin's, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

The server asks test_signin_gate's stand-in board server about the identity header the browser sends: a synthetic admin, and a member it says yes to without
saying admin (an account it answers no, or gives no answer about, gets no page at all: test_admin_pages.py). The board itself answers 200 to the runners page's data and a yes is kept in the browser from before, so nothing but the server's mark
on the page keeps Runners out. Held wide, with the sidebar folded and on a phone (the drawer and the tab bar), Advanced on and off, and on the terminal
page's own rail. The routes' refusals are test_admin_pages.py. All names are invented."""

from __future__ import annotations

import json
import urllib.request

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from helpers_v3_rail_ui import SHOWN, open_drawer, press
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_runners_entry_ui import board, fronted  # noqa: F401  (the fixtures that put the board's runners page in front of the server)
from test_signin_check import key  # noqa: F401  (key is a fixture)
from test_signin_gate import HEADER, BoardServer

ADMIN, MEMBER = "admin@example.test", "member@example.test"
ADMINS = ["v3-go-runners", "v3-go-machines", "v3-go-usage"]
ROWS = f"[...document.querySelectorAll('#v3-screens .v3-nav')].filter({SHOWN}).map((e) => e.id)"
EVERY = "[...document.querySelectorAll('[id^=v3-go-], [id^=v3-tab-], [id^=term-go-]')].map((e) => e.id)"
KEPT_YES = "try { localStorage.setItem('sala-v3-runners', '1') } catch (e) {}"


@pytest.fixture
def server():
    s = BoardServer()
    s.reasons[MEMBER] = "member"        # a yes that does not say admin
    yield s
    s.close()


def save_advanced(served, on: bool) -> None:
    """The saved Advanced switch, sent as the admin: with a board server named, a request with no identity is refused."""
    req = urllib.request.Request(served["url"] + "/sessions/api/prefs",   # the front forwards the app's own paths under this prefix
                                 data=json.dumps({"v3Advanced": on}).encode(), method="PUT", headers={"Content-Type": "application/json", HEADER: ADMIN})
    urllib.request.urlopen(req, timeout=10).read()


@pytest.fixture
def signed(board, served, browser, monkeypatch, server, key):  # noqa: F811
    """Opens `path` as `who` in a window of `size`."""
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", server.url)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/")

    def at(who, size=DESKTOP, path="/chat", advanced=True, ready="!!document.getElementById('v3-go-chat')"):
        save_advanced(served, advanced)
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: who}})
        if path.endswith("/terminal"):   # an old address: it moves to /shell, which open_at's own navigation would not follow
            browser.width, browser.height = size
            browser.send("Page.enable")
            browser.send("Emulation.setDeviceMetricsOverride",
                         {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
            browser.send("Page.navigate", {"url": served["url"] + path})
            assert wait_for(browser, f"document.readyState === 'complete' && {ready}", 30.0), "the terminal page did not load"
            return browser
        open_at(browser, served, monkeypatch, path, size, ready=ready, scripts=[KEPT_YES], chat=NAME)
        return browser

    return at


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["wide", "phone"])
def test_an_account_that_is_not_an_admin_has_no_row_for_the_three_pages(signed, size):
    page = signed(MEMBER, size)
    if size == PHONE:
        open_drawer(page)
    assert wait_for(page, "document.documentElement.hasAttribute('data-v3-advanced') && !!document.getElementById('v3-go-shell')")
    assert page.evaluate(ROWS) == ["v3-go-agents", "v3-go-jobs", "v3-go-shell"]
    if size == DESKTOP:
        press(page, "#v3-side-fold")
        assert wait_for(page, "document.documentElement.dataset.v3Side === 'folded'")
        assert page.evaluate(ROWS) == ["v3-go-agents", "v3-go-jobs", "v3-go-shell"]
    assert [i for i in page.evaluate(EVERY) if i in ADMINS] == []
    assert page.evaluate("localStorage.getItem('sala-v3-runners')") is None


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["wide", "phone"])
def test_a_page_marked_as_not_the_owner_s_has_no_shell_row(signed, browser, size):
    # no sign-in mode here serves the app to a non-owner (the list refuses the page),
    # so the server's mark is put on before the page's scripts run
    browser.send("Page.enable")
    mark = ("new MutationObserver((m, o) => { if (document.documentElement) {"
            " document.documentElement.dataset.owner = '0'; o.disconnect(); } })"
            ".observe(document, { childList: true });")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": mark})
    page = signed(MEMBER, size)
    if size == PHONE:
        open_drawer(page)
    assert wait_for(page, "document.documentElement.hasAttribute('data-v3-advanced')")
    assert page.evaluate("document.documentElement.dataset.owner") == "0"
    assert page.evaluate("!document.getElementById('v3-go-shell')")
    assert page.evaluate("!document.getElementById('v3-acc-shell')")


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["wide", "phone"])
def test_an_admin_has_all_three(signed, size):
    page = signed(ADMIN, size)
    if size == PHONE:
        open_drawer(page)
    want = ["v3-go-agents", "v3-go-jobs",
            "v3-go-runners", "v3-go-machines", "v3-go-usage", "v3-go-shell"]
    assert wait_for(page, f"JSON.stringify({ROWS}) === JSON.stringify({want})"), page.evaluate(ROWS)


@pytest.mark.parametrize("advanced", [True, False], ids=["advanced", "daily"])
def test_a_member_has_no_machines_or_usage_page_and_their_addresses_close(signed, advanced):
    page = signed(MEMBER, path="/overview", advanced=advanced)
    assert wait_for(page, "document.body.classList.contains('overview-open') && SalaAddress.here() === '#sessions'")
    assert [i for i in page.evaluate(EVERY) if i in ("v3-go-usage", "v3-go-machines")] == []
    assert page.evaluate("document.getElementById('overview-pane').dataset.tab") == "sessions"
    assert page.evaluate("['ov-machines', 'ov-usage', 'mc-reload', 'us-reload'].filter((i) => document.getElementById(i))") == []
    for view in ("#machines", "#usage"):
        page.evaluate(f"go('{view}'); ''")
        assert wait_for(page, f"SalaAddress.here() !== '{view}'"), view
        assert page.evaluate("document.getElementById('overview-pane').dataset.tab") == "sessions"


def test_an_admin_s_page_keeps_both_reload_buttons(signed):
    page = signed(ADMIN, path="/usage")
    assert wait_for(page, "!!document.getElementById('us-reload') && !!document.getElementById('mc-reload')"), \
        page.evaluate(EVERY)


@pytest.mark.parametrize("who,shown", [(MEMBER, False), (ADMIN, True)], ids=["member", "admin"])
def test_the_old_terminal_address_keeps_each_account_s_rows(signed, who, shown):
    inner = "document.querySelector('#termpage-pane iframe')?.contentDocument"
    ready = ("location.pathname === '/shell' && !!document.getElementById('v3-go-shell')"
             f" && !!{inner}?.getElementById('term-go-jobs')")
    page = signed(who, path="/sessions/terminal", ready=ready)
    want = ["v3-go-agents", "v3-go-jobs", *(ADMINS if shown else []), "v3-go-shell"]
    assert wait_for(page, f"JSON.stringify({ROWS}) === JSON.stringify({want})"), page.evaluate(ROWS)
    # the terminal page's own rail is hidden inside the frame; without the frame's mark (the page as a front with no
    # /shell serves it) it keeps the account's links
    rail = f"['term-go-jobs', 'term-go-machines', 'term-go-usage'].map((i) => {SHOWN}({inner}.getElementById(i)))"
    assert page.evaluate(rail) == [False, False, False]
    page.evaluate(f"{inner}.documentElement.removeAttribute('data-framed'); ''")
    assert page.evaluate(rail) == [True, shown, shown]
    assert page.evaluate(f"{SHOWN}({inner}.getElementById('term-go-agents'))") is not shown   # every other account has Usage


@pytest.mark.parametrize("size", [DESKTOP, PHONE], ids=["wide", "phone"])
@pytest.mark.parametrize("advanced", [True, False], ids=["advanced", "daily"])
def test_a_member_at_the_old_overview_address_has_no_lane_cards_or_api_spend_and_asks_for_none(signed, advanced, size):
    page = signed(MEMBER, size, path="/overview", advanced=advanced)
    assert wait_for(page, "document.body.classList.contains('overview-open') && !document.getElementById('quota')")
    assert page.evaluate("['quota', 'q-cards', 'q-strip'].filter((i) => document.getElementById(i))") == []
    assert page.evaluate("document.querySelectorAll('.q-card').length") == 0
    asked = ("performance.getEntriesByType('resource').map((e) => e.name)"
             ".filter((n) => /api\\/(quota|credit|spend|bedrock-key|lanes)/.test(n))")
    assert page.evaluate(asked) == []
    page.evaluate("go('#lane=api'); ''")
    assert wait_for(page, "SalaAddress.here() !== '#lane=api'")
    assert not page.evaluate("document.body.classList.contains('lane-open')")


def test_an_admin_s_usage_page_has_the_lane_cards(signed):
    page = signed(ADMIN, path="/usage")
    assert wait_for(page, "document.querySelectorAll('#q-cards .q-card').length > 0")
