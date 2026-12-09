"""The /v3 page's bar is ONE row on a phone, 360 to 430 px wide, with Advanced off and on and in both languages, in a headless Chromium (skipped when none is
installed; GitHub CI runs it). All names are invented. The world is the chat strip's: two lines in "Your move", one in "On it".
At 360, 390 and 412 px, in English and in Korean, with Advanced off and on, in light and dark:
  - the bar is one row: at most 46 px high, the tabs' top is the top of the drawer's button and of the buttons' row, the bar does not scroll sideways;
  - every tab and button box lies inside the bar and is at least 36 px tall and 36 px wide;
  - the tab words are the same in both languages (English: Your move and On it; Korean: two words, spelled with chr());
  - a tap on a tab opens its list under the bar, as wide as the bar, and a second tap closes it.
A tab's words and count are one line: with a count of 99 or 123 in both tabs the bar is still at most 46 px high at 360, 390 and 412 px. The session's label is not drawn
beside the tabs on a phone (no room); a bar with no tabs draws it.
Also, at 360 px the tabs and the two buttons (Reload and the menu's) and a third 36 px button fit one row.
On a phone (up to 640 px) the Shell button is not in the bar and the menu has a Shell entry, which opens and closes the same drawer the button does, with the mouse
and with the keyboard (Tab reaches it, Escape closes the menu); at 641 px and wider the bar has the Shell button and the menu has no Shell entry."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import chat_at, key
from helpers_v3_menu_ui import click

KO = {"move": "".join(chr(c) for c in (0xB0B4, 0x20, 0xCC28, 0xB840)), "onit": "".join(chr(c) for c in (0xC9C4, 0xD589, 0x20, 0xC911))}
EN = {"move": "Your move", "onit": "On it"}

ROW = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const bar = q('#v3-bar');
  const ids = ['#v3-rail-open', '#shell-btn', '#menu-reload', '#top-menu-btn'];
  const parts = {};
  for (const s of ids) { const e = q(s); if (shown(e)) parts[s] = box(e); }
  const tabs = [...document.querySelectorAll('#chat-strip-wait .wait-tab')].map(box);
  const who = q('#v3-rail-who');
  return { w: innerWidth, bar: box(bar), scroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth], parts, tabs,
           text: [...document.querySelectorAll('#chat-strip-wait .wait-tab')].map((t) => t.textContent.trim()),
           who: shown(who) ? box(who) : null }; })()"""

PANEL = r"""(() => { const p = document.querySelector('#chat-strip-wait .wait[role="tabpanel"]:not([hidden])'); if (!p) return null;
  const b = p.getBoundingClientRect(), bar = document.querySelector('#v3-bar').getBoundingClientRect();
  return { t: b.top, l: b.left, r: b.right, barB: bar.bottom, barL: bar.left, barR: bar.right }; })()"""


def set_lang(served, lang):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def row_at(browser, served, monkeypatch, width, lang, advanced, scheme="dark", count=10):
    set_lang(served, lang)
    waiting = [{"id": f"item#{n}", "subject": f"Move number {n}", "url": f"https://example.com/moves/{n}"} for n in range(1, count + 1)]   # a count of 10, as a busy day has
    motion = [{"text": f"Open line {n}", "at": int(time.time()) - 600} for n in range(count)] if count > 10 else None   # the second tab's count is as long as the first's
    chat_at(browser, served, monkeypatch, (width, 800), scheme, advanced=advanced, doc=api_chat(waiting=waiting, motion=motion) if motion else api_chat(waiting=waiting))
    return browser.evaluate(ROW)


def check_one_row(m, lang, width):
    bar = m["bar"]
    assert bar["h"] <= 46, m
    assert m["scroll"][0] <= m["scroll"][1] and m["page"][0] <= m["page"][1], m
    assert len(m["tabs"]) == 2, m
    words = KO if lang == "ko" else EN
    assert [t.split(" " + chr(0xB7) + " ")[0] for t in m["text"]] == [words["move"], words["onit"]], m
    everything = list(m["tabs"]) + list(m["parts"].values())
    top = min(b["t"] for b in everything)
    for b in everything:
        assert b["t"] - top <= 8 and b["h"] >= 36 and b["w"] >= 36, (b, m)
        assert b["l"] >= bar["l"] - 0.5 and b["r"] <= bar["r"] + 0.5 and b["t"] >= bar["t"] - 0.5 and b["b"] <= bar["b"] + 0.5, (b, m)
    for b in m["tabs"]:
        assert b["t"] - bar["t"] <= 1 and b["h"] >= 40, (b, m)
    rects = sorted(everything, key=lambda b: b["l"])
    for a, b in zip(rects, rects[1:]):
        assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_the_bar_is_one_row_on_a_phone(served, browser, monkeypatch, width, lang, advanced, scheme):
    m = row_at(browser, served, monkeypatch, width, lang, advanced, scheme)
    check_one_row(m, lang, width)


@pytest.mark.parametrize("count", [99, 123])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_the_bar_stays_one_line_high_with_a_count_of_two_or_three_digits(served, browser, monkeypatch, width, lang, advanced, count):
    """A tab's words and count are one line: a long count never wraps under its word and grows the bar (at most 46 px, as with a count of 10)."""
    m = row_at(browser, served, monkeypatch, width, lang, advanced, count=count)
    check_one_row(m, lang, width)
    assert all(t["h"] <= 46 for t in m["tabs"]), m
    assert m["text"][0].endswith(str(count)), m


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", [360, 412])
def test_a_tab_opens_its_list_under_the_bar_and_a_second_tap_closes_it(served, browser, monkeypatch, width, advanced):
    row_at(browser, served, monkeypatch, width, "en", advanced)
    for key in ("move", "onit"):
        browser.evaluate("document.querySelector('#chat-strip-wait .wait-tab[data-list=\"%s\"]').click()" % key)
        assert wait_for(browser, "!!document.querySelector('#chat-strip-wait .wait[role=\"tabpanel\"]:not([hidden])')", 10.0)
        p = browser.evaluate(PANEL)
        assert p["t"] >= 44 - 1 and p["t"] <= p["barB"] + 1, p   # under the 44 px row, inside the bar's box the open list makes taller
        assert abs(p["l"] - p["barL"]) <= 1 and abs(p["r"] - p["barR"]) <= 1, p
        browser.evaluate("document.querySelector('#chat-strip-wait .wait-tab[data-list=\"%s\"]').click()" % key)
        assert wait_for(browser, "!document.querySelector('#chat-strip-wait .wait[role=\"tabpanel\"]:not([hidden])')", 10.0)


# a call button of 44 px added to the right-hand group (the button that is to come), after Reload and the menu's button
FOURTH = r"""(() => { const end = document.querySelector('#v3-bar-end'); const b = document.createElement('button'); b.id = 'probe-call';
  b.style.cssText = 'box-sizing:border-box;width:44px;min-width:44px;height:44px;margin:0;padding:0;border:0;flex:none'; end.insertBefore(b, end.firstChild); })()"""


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_row_holds_down_to_360_px_with_a_44_px_call_button(served, browser, monkeypatch, lang, advanced):
    row_at(browser, served, monkeypatch, 360, lang, advanced)
    browser.evaluate(FOURTH)
    m = browser.evaluate(ROW)
    assert m["bar"]["h"] <= 46 and m["scroll"][0] <= m["scroll"][1], m
    assert all(b["t"] - m["bar"]["t"] <= 8 for b in m["tabs"]), m


# ── the Shell button on a phone is an entry of the menu ──────────────────────
SHELL_STATE = r"""(() => { const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const bar = q('#v3-bar'), btn = q('#shell-btn'), row = q('#v3-shell-row'), menu = q('#top-tools'), more = q('#top-menu-btn');
  const mb = shown(menu) ? menu.getBoundingClientRect() : null, rb = shown(row) ? row.getBoundingClientRect() : null, bb = bar.getBoundingClientRect();
  return { barShell: shown(btn) && bar.contains(btn), rowShown: shown(row), rowCount: document.querySelectorAll('#v3-shell-row').length, moreShown: shown(more),
           menuOpen: document.body.classList.contains('top-menu-open'), rowH: rb && rb.height, rowW: rb && rb.width, menuTop: mb && mb.top, barBottom: bb.bottom,
           rowIn: !!rb && !!mb && rb.left >= mb.left - 0.5 && rb.right <= mb.right + 0.5 && rb.top >= mb.top - 0.5 && rb.bottom <= mb.bottom + 0.5,
           word: row && row.textContent.trim(), label: row && row.getAttribute('aria-label'), active: document.activeElement && document.activeElement.id,
           expanded: row && row.getAttribute('aria-expanded'), drawer: !!(window.shell && shell.open) }; })()"""
DRAWER_OPEN = "shell.open === true && document.body.classList.contains('shell-open') && !document.getElementById('shell-drawer').hidden && document.getElementById('shell-btn').getAttribute('aria-expanded') === 'true'"
DRAWER_SHUT = "shell.open === false && !document.body.classList.contains('shell-open')"


def open_menu_by_hand(browser):
    click(browser, "#top-menu-btn")
    assert wait_for(browser, "document.body.classList.contains('top-menu-open') && document.getElementById('top-tools').getClientRects().length > 0", 10.0)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_on_a_phone_the_bar_has_no_shell_button_and_the_menu_has_a_shell_entry_that_opens_the_drawer(served, browser, monkeypatch, width, advanced, scheme):
    row_at(browser, served, monkeypatch, width, "en", advanced, scheme)
    m = browser.evaluate(SHELL_STATE)
    assert not m["barShell"] and m["moreShown"] and not m["menuOpen"], m
    assert set(browser.evaluate(ROW)["parts"]) >= {"#menu-reload", "#top-menu-btn"} and "#shell-btn" not in browser.evaluate(ROW)["parts"], m
    open_menu_by_hand(browser)
    m = browser.evaluate(SHELL_STATE)
    assert m["rowShown"] and m["rowCount"] == 1 and m["rowIn"] and m["rowH"] >= 44 and m["rowW"] >= 200, m
    assert m["menuTop"] >= m["barBottom"] - 1, m   # the menu opens under the bar
    assert m["word"] == "Shell" and m["label"] is None and m["expanded"] == "false", m
    if not advanced:   # the menu holds the Shell entry alone: no title of an emptied section is left under it
        assert browser.evaluate("[...document.querySelectorAll('#top-tools .menu-head')].filter((h) => h.getClientRects().length > 0).length") == 0, m
    click(browser, "#v3-shell-row")
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)
    m = browser.evaluate(SHELL_STATE)
    assert not m["menuOpen"] and m["expanded"] == "true", m   # the menu closed under the press, the entry says the drawer is open
    browser.evaluate("document.getElementById('shell-close').click(); ''")   # a phone's sheet covers the bar: it closes by its own button
    assert wait_for(browser, DRAWER_SHUT, 10.0), browser.evaluate(SHELL_STATE)
    assert browser.evaluate("document.getElementById('v3-shell-row').getAttribute('aria-expanded')") == "false"


def test_the_menu_entry_says_shell_in_korean_with_the_same_word_as_the_button(served, browser, monkeypatch):
    row_at(browser, served, monkeypatch, 390, "ko", True)
    open_menu_by_hand(browser)
    assert browser.evaluate("document.querySelector('#v3-shell-row').textContent.trim()") == browser.evaluate("SalaI18n.t('common.shell')")


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
def test_the_shell_entry_is_reached_with_tab_and_the_menu_closes_with_escape(served, browser, monkeypatch, advanced):
    row_at(browser, served, monkeypatch, 390, "en", advanced)
    open_menu_by_hand(browser)
    key(browser, "Tab", "Tab", 9)
    assert wait_for(browser, "document.activeElement && document.activeElement.id === 'v3-shell-row'", 5.0), browser.evaluate(SHELL_STATE)
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, "!document.body.classList.contains('top-menu-open')", 5.0), browser.evaluate(SHELL_STATE)
    open_menu_by_hand(browser)
    browser.evaluate("document.querySelector('#v3-shell-row').focus(); ''")
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "text": "\r"})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13})
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)


@pytest.mark.parametrize("width", [641, 800, 1280])
def test_from_641_px_the_shell_button_is_in_the_bar_and_the_menu_has_no_shell_entry(served, browser, monkeypatch, width):
    row_at(browser, served, monkeypatch, width, "en", True)
    m = browser.evaluate(SHELL_STATE)
    assert m["barShell"] and not m["rowShown"], m
    open_menu_by_hand(browser)
    m = browser.evaluate(SHELL_STATE)
    assert m["barShell"] and not m["rowShown"], m
    assert browser.evaluate("document.querySelector('#top-tools').innerText.indexOf('Shell')") == -1
    click(browser, "#shell-btn")
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)
    click(browser, "#shell-btn")
    assert wait_for(browser, DRAWER_SHUT, 10.0)


def test_640_px_is_a_phone_and_the_overview_keeps_the_shell_button_in_the_bar(served, browser, monkeypatch):
    row_at(browser, served, monkeypatch, 640, "en", False)
    assert not browser.evaluate(SHELL_STATE)["barShell"]
    browser.evaluate("document.body.classList.add('overview-open'); ''")   # the pages that hide the menu keep the button where a hand can reach it
    assert wait_for(browser, "document.getElementById('shell-btn').getClientRects().length > 0", 5.0)


@pytest.mark.parametrize("width", [360, 412])
def test_where_the_bar_has_no_tabs_the_session_label_is_drawn_on_a_phone(served, browser, monkeypatch, width):
    """The label (an open session that is not the chat) is not drawn beside the tabs, which leave it no room; a bar with no tabs draws it, inside the bar."""
    row_at(browser, served, monkeypatch, width, "en", True)
    browser.evaluate("""(() => { const w = document.getElementById('v3-rail-who'); w.hidden = false; w.textContent = 'backend-reviewer-lane-3-b';
      document.getElementById('v3-bar').classList.add('v3-nostrip'); })()""")
    assert wait_for(browser, "document.getElementById('v3-rail-who').getClientRects().length > 0", 5.0)
    got = browser.evaluate("""(() => { const b = document.getElementById('v3-rail-who').getBoundingClientRect(), bar = document.getElementById('v3-bar').getBoundingClientRect();
      return { w: b.width, l: b.left, r: b.right, barL: bar.left, barR: bar.right, h: bar.height }; })()""")
    assert got["w"] >= 60 and got["l"] >= got["barL"] and got["r"] <= got["barR"] and got["h"] <= 46, got
