"""The /v3 page's bar is ONE row on a phone, 360 to 430 px wide, with Advanced off and on and in both languages, in a headless Chromium (skipped when none is
installed; GitHub CI runs it). All names are invented. The world is the chat strip's: two lines in "Your move", one in "On it".
At 360, 390 and 412 px, in English and in Korean, with Advanced off and on, in light and dark:
  - the bar is one row: at most 46 px high (on a phone it has no height: the controls float over the screen), the bar does not scroll sideways;
  - the strip has no tabs, no Reload button, no Shell button and no search icon: what is left is the drawer's button, the session label, the call button when
    the app has one, and (Advanced on) the menu's button; the pill with the session's name floats between them; every box of them lies in the 52 px band at the top of the window, inside its sides, and is at least 36 px tall and 36 px wide;
  - a count of two or three digits changes nothing (the counts are in the drawer's rows, not in the bar);
  - a 44 px call button added to the right-hand group still leaves the bar one row at 360 px.
The Shell entry is a row of the sidebar (#v3-go-shell; on a phone the sidebar is the drawer), which opens the same shell drawer the button does, with the mouse and
with the keyboard; the Reload entry is a row of the account popup (#v3-acc-reload). At no width does the bar have a Shell button."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import chat_at
from helpers_v3_menu_ui import click, open_menu
from helpers_v3_rail_ui import open_drawer

ROW = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const bar = q('#v3-bar');
  const ids = ['#v3-rail-open', '#v3-pill', '#shell-btn', '#menu-reload', '#top-menu-btn', '#v3-bar-search'];
  const parts = {};
  for (const s of ids) { const e = q(s); if (shown(e)) parts[s] = box(e); }
  const who = q('#v3-rail-who');
  return { w: innerWidth, bar: box(bar), scroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth], parts,
           tabs: [...document.querySelectorAll('#chat-strip-wait .wait-tab')].filter(shown).length,
           who: shown(who) ? box(who) : null }; })()"""


def set_lang(served, lang):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def row_at(browser, served, monkeypatch, width, lang, advanced, scheme="dark", count=10):
    set_lang(served, lang)
    waiting = [{"id": f"item#{n}", "subject": f"Move number {n}", "url": f"https://example.com/moves/{n}"} for n in range(1, count + 1)]   # a count of 10, as a busy day has
    motion = [{"text": f"Open line {n}", "at": int(time.time()) - 600} for n in range(count)] if count > 10 else None
    chat_at(browser, served, monkeypatch, (width, 800), scheme, advanced=advanced, doc=api_chat(waiting=waiting, motion=motion) if motion else api_chat(waiting=waiting))
    return browser.evaluate(ROW)


def check_one_row(m):
    bar = m["bar"]
    assert bar["h"] <= 46, m
    assert m["scroll"][0] <= m["scroll"][1] and m["page"][0] <= m["page"][1], m
    assert m["tabs"] == 0, "the strip draws no tab on a phone: the drawer holds its rows"
    assert not set(m["parts"]) & {"#shell-btn", "#menu-reload", "#v3-bar-search"}, m
    everything = list(m["parts"].values())
    for b in everything:
        assert b["h"] >= 36 and b["w"] >= 36, (b, m)
        # the bar has no height on a phone: the controls lie in the 52 px band under the safe area's edge, inside the window's sides
        assert b["l"] >= bar["l"] - 0.5 and b["r"] <= bar["r"] + 0.5 and b["t"] >= bar["t"] - 0.5 and b["b"] <= bar["t"] + 52.5, (b, m)
    rects = sorted(everything, key=lambda b: b["l"])
    for a, b in zip(rects, rects[1:]):
        assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_the_bar_is_one_row_on_a_phone(served, browser, monkeypatch, width, lang, advanced, scheme):
    m = row_at(browser, served, monkeypatch, width, lang, advanced, scheme)
    check_one_row(m)
    assert "#v3-rail-open" in m["parts"], m


@pytest.mark.parametrize("count", [99, 123])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", [360, 412])
def test_the_bar_stays_one_row_with_a_count_of_two_or_three_digits(served, browser, monkeypatch, width, advanced, count):
    m = row_at(browser, served, monkeypatch, width, "en", advanced, count=count)
    check_one_row(m)


# a call button of 44 px added to the right-hand group (the button that is to come)
FOURTH = r"""(() => { const end = document.querySelector('#v3-bar-end'); const b = document.createElement('button'); b.id = 'probe-call';
  b.style.cssText = 'box-sizing:border-box;width:44px;min-width:44px;height:44px;margin:0;padding:0;border:0;flex:none'; end.insertBefore(b, end.firstChild); })()"""


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_row_holds_down_to_360_px_with_a_44_px_call_button(served, browser, monkeypatch, lang, advanced):
    row_at(browser, served, monkeypatch, 360, lang, advanced)
    browser.evaluate(FOURTH)
    m = browser.evaluate(ROW)
    assert m["bar"]["h"] <= 46 and m["scroll"][0] <= m["scroll"][1], m


# ── on a phone Shell is a row of the sidebar's drawer and Reload a row of the account popup ──
SHELL_STATE = r"""(() => { const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const bar = q('#v3-bar'), btn = q('#shell-btn'), row = q('#v3-go-shell'), side = q('#sidebar');
  const rb = shown(row) ? row.getBoundingClientRect() : null, sb = side.getBoundingClientRect();
  return { barShell: shown(btn) && bar.contains(btn), rowShown: shown(row), rowCount: document.querySelectorAll('#v3-go-shell').length, popRow: !!q('#v3-acc-shell'),
           rowH: rb && rb.height, rowIn: !!rb && side.contains(row) && rb.left >= sb.left - 0.5 && rb.right <= sb.right + 0.5,
           word: row && row.querySelector('.v3-lbl') && row.querySelector('.v3-lbl').textContent.trim(), active: document.activeElement && document.activeElement.id,
           expanded: row && row.getAttribute('aria-expanded'), drawer: !!(window.shell && shell.open) }; })()"""
DRAWER_OPEN = "shell.open === true && document.body.classList.contains('shell-open') && !document.getElementById('shell-drawer').hidden && document.getElementById('shell-btn').getAttribute('aria-expanded') === 'true'"
DRAWER_SHUT = "shell.open === false && !document.body.classList.contains('shell-open')"


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_on_a_phone_the_bar_has_no_shell_button_and_the_drawer_has_a_shell_row_that_opens_the_shell(served, browser, monkeypatch, width, advanced, scheme):
    row_at(browser, served, monkeypatch, width, "en", advanced, scheme)
    assert not browser.evaluate(SHELL_STATE)["barShell"]
    open_menu(browser)
    assert browser.evaluate("document.querySelector('#v3-acc-reload').textContent.trim()") == "Reload"
    open_drawer(browser)
    m = browser.evaluate(SHELL_STATE)
    assert m["rowShown"] and m["rowCount"] == 1 and not m["popRow"] and m["rowIn"] and m["rowH"] >= 44, m
    assert m["word"] == "Shell" and m["expanded"] == "false", m
    click(browser, "#v3-go-shell")
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)
    browser.evaluate("document.getElementById('shell-close').click(); ''")   # a phone's sheet covers the bar: it closes by its own button
    assert wait_for(browser, DRAWER_SHUT, 10.0), browser.evaluate(SHELL_STATE)


def test_the_shell_row_and_the_reload_row_say_the_same_words_as_the_buttons_in_korean(served, browser, monkeypatch):
    row_at(browser, served, monkeypatch, 390, "ko", True)
    open_menu(browser)
    assert browser.evaluate("document.querySelector('#v3-acc-reload').textContent.trim()") == browser.evaluate("SalaI18n.t('common.reload')")
    assert browser.evaluate("document.querySelector('#v3-go-shell .v3-lbl').textContent.trim()") == browser.evaluate("SalaI18n.t('common.shell')")


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
def test_the_shell_row_opens_the_drawer_from_the_keyboard(served, browser, monkeypatch, advanced):
    row_at(browser, served, monkeypatch, 390, "en", advanced)
    open_drawer(browser)
    browser.evaluate("document.querySelector('#v3-go-shell').focus(); ''")
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "text": "\r"})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13})
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)


@pytest.mark.parametrize("width", [761, 800, 1280])
def test_from_761_px_the_shell_is_a_sidebar_row_and_the_bar_has_no_button(served, browser, monkeypatch, width):
    row_at(browser, served, monkeypatch, width, "en", True)
    m = browser.evaluate(SHELL_STATE)
    assert not m["barShell"] and m["rowShown"] and m["rowCount"] == 1 and not m["popRow"] and m["rowIn"] and m["word"] == "Shell", m
    click(browser, "#v3-go-shell")
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)
    browser.evaluate("document.getElementById('shell-close').click(); ''")
    assert wait_for(browser, DRAWER_SHUT, 10.0)


@pytest.mark.parametrize("width", [360, 412])
def test_where_the_bar_has_no_tabs_the_session_label_is_drawn_on_a_phone(served, browser, monkeypatch, width):
    """The tabs are gone from the bar, so the label (an open session that is not the chat) has the room: the session's pill floats between the drawer's button and the menu button."""
    row_at(browser, served, monkeypatch, width, "en", True)
    browser.evaluate("SalaV3Rail.pill('probe-key', 'backend-reviewer-lane-3-b'); ''")
    assert wait_for(browser, "document.getElementById('v3-pill').getClientRects().length > 0", 5.0)
    got = browser.evaluate("""(() => { const b = document.getElementById('v3-pill').getBoundingClientRect(), bar = document.getElementById('v3-bar').getBoundingClientRect(),
      o = document.getElementById('v3-rail-open').getBoundingClientRect(), m = document.getElementById('top-menu-btn').getBoundingClientRect();
      return { w: b.width, l: b.left, r: b.right, barL: bar.left, barR: bar.right, h: bar.height, openR: o.right, moreL: m.left }; })()""")
    assert got["w"] >= 60 and got["l"] >= got["openR"] and got["r"] <= got["moreL"] and got["l"] >= got["barL"] and got["r"] <= got["barR"] and got["h"] <= 46, got
