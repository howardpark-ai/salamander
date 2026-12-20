"""The Shell and Reload rows of the account popup on a phone, and the call button of the app, in a headless Chromium (skipped when none is installed; GitHub CI runs it).
All names are invented. The top strip is gone (the floating controls: test_v3_floating_top_ui.py), so what is held here is what stayed:
  - the call button added to the right-hand group stays reachable at 360 px, in English and in Korean, with Advanced off and on;
  - on a phone (up to 760 px) the Shell entry is a row of the account popup (#v3-acc-shell), which opens and closes the same drawer the menu's button does, with the mouse and
    with the keyboard; the Reload entry is the row below it (#v3-acc-reload)."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import chat_at
from helpers_v3_menu_ui import click, open_menu

ROW = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const bar = q('#v3-bar');
  const ids = ['#v3-rail-open', '#shell-btn', '#menu-reload', '#top-menu-btn', '#v3-bar-search'];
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
        assert b["l"] >= bar["l"] - 0.5 and b["r"] <= bar["r"] + 0.5 and b["t"] >= bar["t"] - 0.5 and b["b"] <= bar["b"] + 0.5, (b, m)
    rects = sorted(everything, key=lambda b: b["l"])
    for a, b in zip(rects, rects[1:]):
        assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)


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


# ── the Shell and Reload buttons on a phone are two rows of the account popup ──
SHELL_STATE = r"""(() => { const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const bar = q('#v3-bar'), btn = q('#shell-btn'), row = q('#v3-acc-shell'), pop = q('#v3-acc-pop');
  const rb = shown(row) ? row.getBoundingClientRect() : null, pb = shown(pop) ? pop.getBoundingClientRect() : null;
  return { barShell: shown(btn) && bar.contains(btn), rowShown: shown(row), rowCount: document.querySelectorAll('#v3-acc-shell').length, popShown: shown(pop),
           rowH: rb && rb.height, rowW: rb && rb.width, rowIn: !!rb && !!pb && rb.left >= pb.left - 0.5 && rb.right <= pb.right + 0.5 && rb.top >= pb.top - 0.5 && rb.bottom <= pb.bottom + 0.5,
           word: row && row.textContent.trim(), active: document.activeElement && document.activeElement.id,
           expanded: row && row.getAttribute('aria-expanded'), drawer: !!(window.shell && shell.open) }; })()"""
DRAWER_OPEN = "shell.open === true && document.body.classList.contains('shell-open') && !document.getElementById('shell-drawer').hidden && document.getElementById('shell-btn').getAttribute('aria-expanded') === 'true'"
DRAWER_SHUT = "shell.open === false && !document.body.classList.contains('shell-open')"


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", [360, 390, 412])
def test_on_a_phone_the_bar_has_no_shell_button_and_the_popup_has_a_shell_row_that_opens_the_drawer(served, browser, monkeypatch, width, advanced, scheme):
    row_at(browser, served, monkeypatch, width, "en", advanced, scheme)
    assert not browser.evaluate(SHELL_STATE)["barShell"]
    open_menu(browser)
    m = browser.evaluate(SHELL_STATE)
    assert m["rowShown"] and m["rowCount"] == 1 and m["rowIn"] and m["rowH"] >= 44 and m["rowW"] >= 200, m
    assert m["word"] == "Shell" and m["expanded"] == "false", m
    assert browser.evaluate("document.querySelector('#v3-acc-reload').textContent.trim()") == "Reload"
    click(browser, "#v3-acc-shell")
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)
    browser.evaluate("document.getElementById('shell-close').click(); ''")   # a phone's sheet covers the bar: it closes by its own button
    assert wait_for(browser, DRAWER_SHUT, 10.0), browser.evaluate(SHELL_STATE)


def test_the_popup_rows_say_shell_and_reload_in_korean_with_the_same_words_as_the_buttons(served, browser, monkeypatch):
    row_at(browser, served, monkeypatch, 390, "ko", True)
    open_menu(browser)
    assert browser.evaluate("document.querySelector('#v3-acc-shell').textContent.trim()") == browser.evaluate("SalaI18n.t('common.shell')")
    assert browser.evaluate("document.querySelector('#v3-acc-reload').textContent.trim()") == browser.evaluate("SalaI18n.t('common.reload')")


@pytest.mark.parametrize("advanced", [False, True], ids=["adv-off", "adv-on"])
def test_the_shell_row_opens_the_drawer_from_the_keyboard(served, browser, monkeypatch, advanced):
    row_at(browser, served, monkeypatch, 390, "en", advanced)
    open_menu(browser)
    browser.evaluate("document.querySelector('#v3-acc-shell').focus(); ''")
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13, "text": "\r"})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13})
    assert wait_for(browser, DRAWER_OPEN, 10.0), browser.evaluate(SHELL_STATE)

