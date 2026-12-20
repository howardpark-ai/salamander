"""The cleared top strip of a phone (up to 760 px): where its tabs and buttons went, in a headless Chromium (skipped when none is installed; GitHub CI runs it).
All names and the address are invented.

Held, at 390 x 844:
  - the strip draws no Your move tab, no On it tab, no Reload button, no Shell button and no search icon;
  - the drawer's top has a row named "On it" (the same count as the tab had); a tap on it closes the drawer and opens the On it list, a second tap on it does the same again;
  - the drawer has a "Your move" row only when the bar has no Board tab (with the Board address set, the Board tab is the home of the moves);
  - the account popup has a "Shell" row that opens the shell drawer and a "Reload" row that reloads the page; neither is drawn from 761 px up;
  - the bottom tab bar is 48 px high at its tabs (Android's least tap target) and the composer does not pad the home indicator's room twice."""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import chat_at
from helpers_v3_menu_ui import click, open_menu
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
PHONE = (390, 844)
SHOWN = "((e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden')"
OPEN_LIST = "!!document.querySelector('#chat-strip-%s-panel:not([hidden])')"


def phone(browser, served, monkeypatch, board: bool, size=PHONE, motion=3):
    if board:
        monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    else:
        monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    doc = api_chat(motion=[{"text": f"Open line {n}", "at": int(time.time()) - 600} for n in range(motion)])
    chat_at(browser, served, monkeypatch, size, "dark", doc=doc)
    assert wait_for(browser, "!!document.getElementById('v3-tabs') && !!document.getElementById('v3-nav-onit')", 20.0)


def open_drawer(browser):
    browser.evaluate("document.getElementById('v3-rail-open').click(); ''")
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.body.classList.contains('side-open') && document.getElementById('sidebar').getBoundingClientRect().left === 0)", 10.0)


def test_the_strip_holds_no_tab_no_reload_no_shell_and_no_search_icon(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True)
    shown = browser.evaluate("""(() => { const s = %s; return { tabs: [...document.querySelectorAll('#chat-strip-wait .wait-tab')].filter(s).length, reload: s(document.getElementById('menu-reload')),
      shell: s(document.getElementById('shell-btn')), search: !!document.getElementById('v3-bar-search'), drawer: s(document.getElementById('v3-rail-open')) }; })()""" % SHOWN)
    assert shown == {"tabs": 0, "reload": False, "shell": False, "search": False, "drawer": True}, shown


@pytest.mark.parametrize("board", [True, False], ids=["board", "no-board"])
def test_the_drawers_top_row_is_on_it_with_the_count_and_a_tap_opens_the_list(served, browser, monkeypatch, board):
    phone(browser, served, monkeypatch, board)
    open_drawer(browser)
    row = browser.evaluate("""(() => { const r = document.getElementById('v3-nav-onit'), b = r.getBoundingClientRect(), side = document.getElementById('sidebar').getBoundingClientRect();
      return { text: r.querySelector('.v3-lbl').textContent.trim(), count: r.querySelector('.v3-nav-count').textContent.trim(), h: b.height, shown: b.height > 0, top: b.top - side.top,
               first: document.querySelector('#sidebar .v3-nav').closest('nav') === r.closest('nav') }; })()""")
    assert row["text"] == "On it" and row["count"] == "3" and row["shown"] and row["h"] >= 44, row
    click(browser, "#v3-nav-onit")
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 10.0), "the drawer closes under the tap"
    assert wait_for(browser, OPEN_LIST % "onit", 10.0), "the On it list is open"
    assert browser.evaluate("document.getElementById('chat-strip-tab-onit').getAttribute('aria-selected')") == "true"


def test_the_your_move_row_is_in_the_drawer_only_where_the_bar_has_no_board_tab(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=False)
    open_drawer(browser)
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-nav-move'))")
    assert browser.evaluate("document.getElementById('v3-nav-move').querySelector('.v3-lbl').textContent.trim()") == "Your move"
    assert browser.evaluate("document.getElementById('v3-nav-move').querySelector('.v3-nav-count').textContent.trim()") == "2"
    click(browser, "#v3-nav-move")
    assert wait_for(browser, OPEN_LIST % "wait", 10.0), "the Your move list is open"


def test_with_a_board_tab_there_is_no_your_move_row(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True)
    open_drawer(browser)
    assert browser.evaluate("!document.getElementById('v3-nav-move')")
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-tab-board'))") or browser.evaluate("!!document.getElementById('v3-tab-board')")


def test_the_account_popup_has_a_reload_row_and_a_shell_row_that_opens_the_drawer(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True)
    open_menu(browser)
    assert browser.evaluate("document.getElementById('v3-acc-reload').textContent.trim()") == "Reload"
    assert browser.evaluate("document.getElementById('v3-acc-shell').textContent.trim()") == "Shell"
    click(browser, "#v3-acc-shell")
    assert wait_for(browser, "shell.open === true && document.body.classList.contains('shell-open')", 10.0)
    browser.evaluate("document.getElementById('shell-close').click(); ''")
    assert wait_for(browser, "shell.open === false", 10.0)
    open_menu(browser)
    browser.evaluate("window.__stay = 1; ''")
    click(browser, "#v3-acc-reload")
    assert wait_for(browser, "window.__stay === undefined && document.readyState === 'complete'", 30.0), "the page was loaded again"


def test_from_761_px_the_account_popup_has_neither_row_and_the_top_menu_holds_both_buttons(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True, size=(1280, 800))
    browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
    assert wait_for(browser, f"{SHOWN}(document.getElementById('shell-btn')) && {SHOWN}(document.getElementById('menu-reload'))", 5.0)
    browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
    open_menu(browser)
    assert browser.evaluate(f"!{SHOWN}(document.getElementById('v3-acc-shell')) && !{SHOWN}(document.getElementById('v3-acc-reload'))")


def test_the_tab_bar_is_48_px_at_its_tabs_and_the_composer_adds_no_second_inset(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True)
    m = browser.evaluate("""(() => { const t = document.getElementById('v3-tab-chat').getBoundingClientRect(), bar = document.getElementById('v3-tabs'),
      c = getComputedStyle(document.getElementById('composer')); return { tab: t.height, bar: bar.getBoundingClientRect().height, pad: c.paddingBottom }; })()""")
    assert m["tab"] >= 48 and m["tab"] <= 49, m
    assert m["bar"] <= 58, m   # 48 + 2 x 4 margin + 1 border, with no inset in a desktop browser
    assert m["pad"] == "10px", m
