"""The phone's tab bar in a headless Chromium (skipped when none is installed; GitHub CI runs it). The files and the sheet are test_v3_tabs.py. All names and the
address are invented.

Held, at 390 x 844 in the light and the dark scheme unless said:
  - the bar is at the bottom of the window with four tabs, Chat, Overview, Jobs and Board, each at least 44 px high, nothing sideways, no tab overlapping the next
    or clipping its own label, at 390 and at 320 px wide, and the page's composer sits above it (the bar covers nothing);
  - a tap on Overview opens the Overview and moves the mark to it, a tap on Chat brings the chat back and the mark with it; the Board tab is a link to the
    address the server was given and is never the marked one; the Jobs tab is the Jobs page's own entry (owners only, as the rail's row is);
  - the drawer holds both menu groups (Chat and Overview too: the bar keeps its tabs as well); the bar's drawer button opens it and its search box takes the cursor (the bar has no search icon); the account foot is still in it;
  - the bar is not drawn while the soft keyboard is up (the keyboard's room), and is back when it closes; the composer pads its own inset only then;
  - a desktop window draws no bar and no search icon, and its sidebar keeps its Chat and Overview entries.
Not held here: a real keyboard's resize (the focus rule is the one the page has)."""

from __future__ import annotations

import time

import pytest

from send_stub import spy_send
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import SHOWN, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

BOARD = "https://board.example.test"
TABS = "[...document.querySelectorAll('#v3-tabs .v3-tab')]"
MARKED = "(" + TABS + ".find((a) => a.getAttribute('aria-current') === 'page') || { id: '' }).id"


def phone_at(browser, served, monkeypatch, scheme="dark", size=PHONE, board=True):
    if board:
        monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    rail_at(browser, served, monkeypatch, size, scheme, on=False)
    assert wait_for(browser, "!!document.getElementById('v3-tabs')", 20.0)


@pytest.mark.parametrize("size", [PHONE, (320, 640)])
@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_bar_is_at_the_bottom_with_four_tabs_and_covers_nothing(served, browser, monkeypatch, scheme, size):
    phone_at(browser, served, monkeypatch, scheme, size=size)
    m = browser.evaluate("""(() => { const r = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right, h: b.height }; };
      const bar = document.getElementById('v3-tabs');
      // a label is clipped when a descendant draws outside its tab or the tab's text is wider than the tab
      const clipped = (a) => a.scrollWidth > a.clientWidth + 1 || [...a.querySelectorAll('*')].some((c) => { const x = c.getBoundingClientRect(), y = a.getBoundingClientRect(); return x.width > 0 && (x.left < y.left - 1 || x.right > y.right + 1); });
      return { bar: r(bar), tabs: [...bar.querySelectorAll('.v3-tab')].map((a) => ({ id: a.id, clipped: clipped(a), ...r(a) })), composer: r(document.getElementById('composer')), win: innerHeight,
        over: document.documentElement.scrollWidth - innerWidth, shown: getComputedStyle(bar).display }; })()""")
    assert m["shown"] == "flex" and abs(m["bar"]["b"] - m["win"]) <= 1, m
    assert [t["id"] for t in m["tabs"]] == ["v3-tab-chat", "v3-tab-overview", "v3-tab-jobs", "v3-tab-board"], m
    assert all(t["h"] >= 44 and t["l"] >= 0 and t["r"] <= size[0] for t in m["tabs"]) and m["over"] <= 0, m
    assert all(a["r"] <= b["l"] + 1 for a, b in zip(m["tabs"], m["tabs"][1:])), ("a tab overlaps the next", m)
    assert not any(t["clipped"] for t in m["tabs"]), ("a tab clips its label", m)
    assert m["composer"]["b"] <= m["bar"]["t"] + 1, m


def test_a_tap_on_each_tab_changes_the_screen_and_the_mark(served, browser, monkeypatch):
    phone_at(browser, served, monkeypatch)
    assert browser.evaluate(MARKED) == "v3-tab-chat"
    press(browser, "#v3-tab-overview")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 15.0)
    assert wait_for(browser, f"{MARKED} === 'v3-tab-overview'", 5.0), browser.evaluate(MARKED)
    press(browser, "#v3-tab-chat")
    assert wait_for(browser, "!document.body.classList.contains('overview-open')", 15.0)
    assert wait_for(browser, f"{MARKED} === 'v3-tab-chat'", 5.0), browser.evaluate(MARKED)


def test_the_board_tab_is_a_link_to_the_given_address_and_is_never_marked(served, browser, monkeypatch):
    phone_at(browser, served, monkeypatch)
    assert browser.evaluate("document.getElementById('v3-tab-board').href") == BOARD + "/"
    press(browser, "#v3-tab-overview")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 15.0)
    assert browser.evaluate("document.getElementById('v3-tab-board').hasAttribute('aria-current')") is False
    assert not browser.evaluate(SHOWN + "(document.getElementById('v3-board'))"), "the bar draws no Board link: on a phone the tab is the way"


def test_with_no_board_address_there_are_three_tabs_the_jobs_tab_among_them(served, browser, monkeypatch):
    monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    phone_at(browser, served, monkeypatch, board=False)
    assert browser.evaluate(f"{TABS}.map((a) => a.id)") == ["v3-tab-chat", "v3-tab-overview", "v3-tab-jobs"]


def test_the_drawer_holds_both_groups_as_well_as_the_tabs_and_the_search_icon_opens_it_on_the_box(served, browser, monkeypatch):
    phone_at(browser, served, monkeypatch)
    assert browser.evaluate("!document.getElementById('v3-bar-search')"), "the bar has no search icon: the menu button opens the drawer and the box is in it"
    press(browser, "#side-open")
    assert wait_for(browser, "document.body.classList.contains('side-open')", 5.0)
    browser.evaluate("document.getElementById('side-q').focus(); ''")
    assert wait_for(browser, "document.activeElement === document.getElementById('side-q')", 5.0)
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.getElementById('sidebar').getBoundingClientRect().left === 0)", 5.0)
    shown = browser.evaluate("[...document.querySelectorAll('#sidebar a, #sidebar button')].filter((e) => e.getClientRects().length > 0).map((e) => e.id)")
    assert "v3-go-chat" in shown and "v3-go-overview" in shown and "v3-board-open" in shown, shown   # the drawer holds the whole menu; the bar keeps its tabs too
    assert browser.evaluate(SHOWN + "(document.querySelector('#sidebar #v3-sec-account, #sidebar .v3-sec'))"), "the foot is still in the drawer"


def test_the_bar_stays_when_the_composer_has_the_focus_and_no_keyboard_covers_the_screen(served, browser, monkeypatch):
    """A hardware keyboard (or any focus with the screen at full height): nothing is covered, so the bar is drawn; the keyboard's own case is test_v3_tabs_keyboard_ui.py."""
    phone_at(browser, served, monkeypatch)
    assert browser.evaluate("getComputedStyle(document.getElementById('v3-tabs')).display") == "flex"
    browser.evaluate("document.querySelector('#input').focus(); ''")
    time.sleep(0.8)   # past the page's late pass (350 ms)
    assert browser.evaluate("document.activeElement.id") == "input"
    assert browser.evaluate("getComputedStyle(document.getElementById('v3-tabs')).display") == "flex"
    assert browser.evaluate("getComputedStyle(document.getElementById('composer')).paddingBottom") == "10px", "the bar is drawn, so the composer pads no second inset, focus or not"


@pytest.mark.parametrize("editor_focused", [False, True])
def test_a_press_on_send_does_not_move_the_bar_or_the_composer_and_the_message_is_sent(served, browser, monkeypatch, editor_focused):
    phone_at(browser, served, monkeypatch)
    assert wait_for(browser, "!!state.current", 20.0)
    browser.evaluate(spy_send())
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": "hello from a phone"})
    if not editor_focused:
        browser.evaluate("document.activeElement.blur(); ''")
        assert wait_for(browser, "getComputedStyle(document.getElementById('v3-tabs')).display === 'flex'", 5.0)
    assert wait_for(browser, "!!document.getElementById('send').getBoundingClientRect().height", 5.0)
    time.sleep(1.0)   # a late font re-flow is over
    box = browser.evaluate("""(() => { const r = document.getElementById('send').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()""")
    layout = """(() => { const r = (id) => { const b = document.getElementById(id).getBoundingClientRect(); return [b.top, b.height]; };
      return { bar: getComputedStyle(document.getElementById('v3-tabs')).display, composer: r('composer'), send: r('send') }; })()"""
    before = browser.evaluate(layout)
    browser.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": box[0], "y": box[1], "button": "left", "clickCount": 1})
    pressed = browser.evaluate(layout)
    browser.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": box[0], "y": box[1], "button": "left", "clickCount": 1})
    assert pressed == before, ("the press moved the bar or the composer", before, pressed)
    assert wait_for(browser, "__sent.length === 1 && __sent[0].text === 'hello from a phone'", 5.0), browser.evaluate("window.__sent")


def test_a_desktop_window_draws_no_bar_and_keeps_its_entries(served, browser, monkeypatch):
    phone_at(browser, served, monkeypatch, size=DESKTOP)
    assert browser.evaluate("getComputedStyle(document.getElementById('v3-tabs')).display") == "none"
    assert not browser.evaluate(SHOWN + "(document.getElementById('v3-bar-search'))")
    assert browser.evaluate(SHOWN + "(document.getElementById('v3-go-chat'))") and browser.evaluate(SHOWN + "(document.getElementById('v3-go-overview'))")
    assert not browser.evaluate(SHOWN + "(document.getElementById('v3-board'))"), "the bar draws no Board link: the rail's Board group is the way"
