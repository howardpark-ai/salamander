"""The /v3 bar's call button: drawn only inside the Android app (where window.salaApp, the app's bridge, exists), first of the right-hand buttons, a
36 px icon square with a 44 px tap area centred on the menu button's line, one message on a tap. It is the app's only addition: the app's bar is the browser's bar
(same height, same tabs, same buttons in the same order, Reload with its icon and name on the bar beside the call button, not in the ⋯ menu) with the call button
added, and on a phone it is still one row. The source checks need no browser: the button's CSS holds no colour literal and its label key is in every language
file. All names are invented."""

from __future__ import annotations

import json
import re
import time
import urllib.request

import pytest

from sala_web import app as A
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import SCHEMES, chat_at, open_at, steady
from helpers_v3_menu_ui import click, open_menu

# "first" is the first of the right-hand buttons the app adds to: nothing but the bar's own buttons may stand before the call button (the phone's search icon is gone, so the call button is the first child)
BRIDGE = "window.__posts = []; window.salaApp = { postMessage: (m) => { window.__posts.push(m); } };"

BOXES = r"""(() => {
  const q = (s) => document.querySelector(s);
  const b = (e) => { const r = e.getBoundingClientRect(); return { w: r.width, h: r.height, r: r.right, cy: r.top + r.height / 2 }; };
  const call = q('#call-btn'), after = getComputedStyle(call, '::after');
  const line = q('#chat-strip-wait .wait-tab[data-list="move"] .wait-tab-line'), range = document.createRange();
  range.selectNodeContents(line);
  return { call: b(call), shell: b(q('#v3-rail-open')), bar: b(q('#v3-bar')), afterW: parseFloat(after.width), afterH: parseFloat(after.height),
           first: [...q('#v3-bar-end').children].indexOf(call) === 0, label: call.getAttribute('aria-label'), has: q('#v3-bar').classList.contains('v3-has-call'),
           lineRects: range.getClientRects().length, strip: q('#v3-bar-strip').getBoundingClientRect().width,
           scrollW: document.documentElement.scrollWidth, innerW: innerWidth, barR: q('#v3-bar').getBoundingClientRect().right }; })()"""


def test_a_browser_without_the_app_bridge_has_no_call_button(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (390, 844), "light")
    assert browser.evaluate("!document.querySelector('#call-btn') && !document.querySelector('#v3-bar').classList.contains('v3-has-call')")


def test_a_tap_on_the_call_button_posts_the_one_message_once(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (390, 844), "light", scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    browser.evaluate("window.__posts.length = 0; document.querySelector('#call-btn').click(); ''")   # the Notifications switch asked too, as the page opened
    assert browser.evaluate("window.__posts") == ['{"type":"call"}']


def test_the_call_button_is_drawn_with_advanced_off_and_on(served, browser, monkeypatch):
    for on in (False, True):
        chat_at(browser, served, monkeypatch, (390, 844), "dark", scripts=[BRIDGE], advanced=on)
        assert browser.evaluate("!!document.querySelector('#call-btn') && document.querySelector('#call-btn').getClientRects().length > 0"), on


# the bar as the eye has it: its height, the tabs' words, the controls drawn on it left to right (the ⋯ menu's rows are not on the bar), and Reload's icon, name and place
BAR = r"""(() => {
  const bar = document.querySelector('#v3-bar'), reload = document.querySelector('#menu-reload');
  const shown = [...bar.querySelectorAll('button, a[href]')].filter((e) => !e.closest('#top-tools') && e.getClientRects().length > 0)
    .sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left);
  return { h: bar.getBoundingClientRect().height, text: [...bar.querySelectorAll('.wait-tab')].map((t) => t.textContent.trim()),
    controls: shown.map((e) => e.id || e.dataset.list), reloadIcon: reload.querySelector('svg').outerHTML, reloadName: reload.getAttribute('aria-label'),
    reloadInMenu: !!reload.closest('#top-tools'), reloadAtEnd: !!reload.closest('#v3-bar-end') }; })()"""


# the bar's boxes: every control and tab, to be inside the bar, in one row, and none over another
ROW = r"""(() => {
  const bar = document.querySelector('#v3-bar'), b = bar.getBoundingClientRect();
  const parts = [...bar.querySelectorAll('.wait-tab, #v3-rail-open, #call-btn, #menu-reload, #top-menu-btn')].filter((e) => e.getClientRects().length > 0)
    .map((e) => { const r = e.getBoundingClientRect(); return { id: e.id || e.dataset.list, l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width }; })
    .sort((x, y) => x.l - y.l);
  return { bar: { l: b.left, r: b.right, h: b.height }, parts, scroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth],
           text: [...bar.querySelectorAll('.wait-tab')].map((t) => t.textContent.trim()) }; })()"""


# every page that has the bar: the chat, and the pages the body's class names
PAGES = ("", "overview-open", "new-open", "search-open", "harness-open", "list-open")
END_BUTTONS = "[...document.querySelectorAll('#v3-bar-end > button')].filter((e) => e.getClientRects().length > 0).length"


def test_in_the_app_the_popups_reload_row_reloads_the_page(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/v3/chat", (390, 844), "light", ready="", scripts=[BRIDGE])
    assert wait_for(browser, "!!document.querySelector('#call-btn') && !!document.querySelector('#menu-reload')", 15.0)
    steady(browser, "#v3-bar-end")
    assert browser.evaluate("document.querySelector('#menu-reload').getClientRects().length") == 0, "a phone's bar draws no Reload button"
    open_menu(browser)   # the account popup's Reload row is the phone's reload
    browser.evaluate("window.__stale = true; ''")
    click(browser, "#v3-acc-reload")
    assert wait_for(browser, "window.__stale === undefined && !!document.querySelector('#menu-reload')", 15.0)


def call_rules() -> str:
    """Every rule of v3-bar.css and v3-strip.css that names the call button (its selector or the bar's v3-has-call class), whole, comments cut out."""
    css = "".join(re.sub(r"/\*.*?\*/", "", (A.STATIC / n).read_text(encoding="utf-8"), flags=re.S) for n in ("v3-bar.css", "v3-strip.css"))
    return "\n".join(m.group(0) for m in re.finditer(r"[^{}]*\{[^{}]*\}", css) if "call-btn" in m.group(0).split("{")[0] or "v3-has-call" in m.group(0).split("{")[0])


def test_the_call_buttons_css_holds_rules_and_no_colour_literal():
    body = call_rules()
    assert "#call-btn" in body and "--v3-fixed" not in body
    assert not re.search(r"(?<![\w-])#[0-9a-fA-F]{3,8}(?![\w-])", body), body
    assert not re.search(r"\b(rgb|rgba|hsl|hsla|oklch|oklab|lab|lch|hwb|color-mix|color)\(", body), body
    assert not re.search(r"\b(white|black|red|green|blue|gray|grey|orange|yellow|purple|pink)\b", body), body


def test_the_call_buttons_label_key_is_in_every_language_file():
    files = sorted(p for p in A.STATIC.glob("i18n-*.js"))
    assert len(files) >= 2, files
    for p in files:
        assert re.search(r'"v3\.bar\.call"\s*:\s*"[^"]+"', p.read_text(encoding="utf-8")), p.name
    assert 'data-i18n-aria-label", "v3.bar.call"' in (A.STATIC / "v3-bar.js").read_text(encoding="utf-8")


def test_the_call_button_posts_only_the_documented_message_string():
    js = (A.STATIC / "v3-bar.js").read_text(encoding="utf-8")
    assert json.dumps({"type": "call"}, separators=(",", ":")) in js
    assert "if (window.salaApp)" in js
