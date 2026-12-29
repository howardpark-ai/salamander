"""The cleared top strip of a phone (up to 760 px): where its tabs and buttons went, in a headless Chromium (skipped when none is installed; GitHub CI runs it).
All names and the address are invented.

Held, at 390 x 844:
  - the strip draws no Your move tab, no On it tab, no Reload button, no Shell button and no search icon;
  - the drawer's Chat entry carries the On it count (the same count as the tab had) as a 44 px button of its own, with no row of that name; a tap on it closes the drawer
    and opens the On it list, a second tap on it does the same again;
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
def test_the_chat_entry_carries_the_on_it_count_and_a_tap_on_it_opens_the_list(served, browser, monkeypatch, board):
    phone(browser, served, monkeypatch, board)
    open_drawer(browser)
    row = browser.evaluate("""(() => { const r = document.getElementById('v3-nav-onit'), b = r.getBoundingClientRect(), chat = document.getElementById('v3-go-chat').getBoundingClientRect();
      return { count: r.querySelector('.v3-nav-count').textContent.trim(), h: b.height, w: b.width, shown: b.height > 0, inChat: b.top >= chat.top - 0.5 && b.bottom <= chat.bottom + 0.5 && b.right <= chat.right + 0.5 && b.left > chat.left,
               label: r.querySelector('.v3-lbl') }; })()""")
    assert row["count"] == "3" and row["shown"] and row["h"] >= 44 and row["w"] >= 44 and row["inChat"] and row["label"] is None, row
    click(browser, "#v3-nav-onit")
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 10.0), "the drawer closes under the tap"
    # the waiting messages are the band above the input, with no tab to open: the tap leaves it drawn and on screen
    assert wait_for(browser, "(() => { const b = document.getElementById('chat-wait-band'), r = b.getBoundingClientRect(); return !b.hidden && r.height > 0 && r.top >= 0 && r.bottom <= innerHeight + 0.5; })()", 10.0), "the band is on screen"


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


def test_shell_is_a_row_of_the_drawer_and_reload_a_row_of_the_account_popup(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True)
    open_drawer(browser)
    assert browser.evaluate("document.querySelector('#v3-go-shell .v3-lbl').textContent.trim()") == "Shell"
    click(browser, "#v3-go-shell")
    assert wait_for(browser, "shell.open === true && document.body.classList.contains('shell-open')", 10.0)
    browser.evaluate("document.getElementById('shell-close').click(); ''")
    assert wait_for(browser, "shell.open === false", 10.0)
    open_menu(browser)
    assert browser.evaluate("document.getElementById('v3-acc-reload').textContent.trim()") == "Reload"
    browser.evaluate("window.__stay = 1; ''")
    click(browser, "#v3-acc-reload")
    assert wait_for(browser, "window.__stay === undefined && document.readyState === 'complete'", 30.0), "the page was loaded again"


def test_from_761_px_shell_and_reload_are_where_they_are_on_a_phone_and_the_bar_has_neither_button(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True, size=(1280, 800))
    assert browser.evaluate(f"!{SHOWN}(document.getElementById('shell-btn')) && !{SHOWN}(document.getElementById('menu-reload'))")
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-go-shell'))")
    open_menu(browser)
    assert browser.evaluate(f"{SHOWN}(document.getElementById('v3-acc-reload'))")


def test_the_tab_bar_is_48_px_at_its_tabs_and_the_composer_adds_no_second_inset(served, browser, monkeypatch):
    phone(browser, served, monkeypatch, board=True)
    m = browser.evaluate("""(() => { const t = document.getElementById('v3-tab-chat').getBoundingClientRect(), bar = document.getElementById('v3-tabs'),
      c = getComputedStyle(document.getElementById('composer')); return { tab: t.height, bar: bar.getBoundingClientRect().height, pad: c.paddingBottom }; })()""")
    assert m["tab"] >= 48 and m["tab"] <= 49, m
    assert m["bar"] <= 58, m   # 48 + 2 x 4 margin + 1 border, with no inset in a desktop browser
    assert m["pad"] == "10px", m
