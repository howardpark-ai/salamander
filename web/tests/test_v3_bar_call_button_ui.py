"""The /v3 bar's call button: drawn only inside the Android app (where window.salaApp, the app's bridge, exists), first of the right-hand buttons, a
36 px icon square with a 44 px tap area centred on the menu button's line, one message on a tap. It takes Reload's place: the app's bar is the browser's bar
(same height, same tabs, as many buttons) with the call button in and Reload out, and Reload is a row of the ⋯ menu on every page. The source checks need no
browser: the button's CSS holds no colour literal and its label key is in every language file. All names are invented."""

from __future__ import annotations

import json
import re

import pytest

from sala_web import app as A
from helpers_board_items_ui import wait_for
from helpers_v3_bar_ui import SCHEMES, chat_at, open_at, steady
from helpers_v3_menu_ui import IS_OPEN, click

BRIDGE = "window.__posts = []; window.salaApp = { postMessage: (m) => { window.__posts.push(m); } };"

BOXES = r"""(() => {
  const q = (s) => document.querySelector(s);
  const b = (e) => { const r = e.getBoundingClientRect(); return { w: r.width, h: r.height, r: r.right, cy: r.top + r.height / 2 }; };
  const call = q('#call-btn'), after = getComputedStyle(call, '::after');
  const line = q('#chat-strip-wait .wait-tab[data-list="move"] .wait-tab-line'), range = document.createRange();
  range.selectNodeContents(line);
  return { call: b(call), shell: b(q('#top-menu-btn')), bar: b(q('#v3-bar')), afterW: parseFloat(after.width), afterH: parseFloat(after.height),
           first: q('#v3-bar-end').firstElementChild === call, label: call.getAttribute('aria-label'), has: q('#v3-bar').classList.contains('v3-has-call'),
           lineRects: range.getClientRects().length, strip: q('#v3-bar-strip').getBoundingClientRect().width,
           scrollW: document.documentElement.scrollWidth, innerW: innerWidth, barR: q('#v3-bar').getBoundingClientRect().right }; })()"""


def test_a_browser_without_the_app_bridge_has_no_call_button(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (390, 844), "light")
    assert browser.evaluate("!document.querySelector('#call-btn') && !document.querySelector('#v3-bar').classList.contains('v3-has-call')")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_inside_the_app_the_call_button_is_first_with_a_big_tap_area_and_centred_on_shell(served, browser, monkeypatch, scheme):
    chat_at(browser, served, monkeypatch, (390, 844), scheme, scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    m = browser.evaluate(BOXES)
    assert m["first"] and m["has"], m
    assert round(m["call"]["w"], 1) == 36 and round(m["call"]["h"], 1) == 36, m
    assert m["afterW"] >= 44 and m["afterH"] >= 44, m
    assert abs(m["call"]["cy"] - m["shell"]["cy"]) <= 1, m
    assert m["label"] == browser.evaluate("SalaI18n.t('v3.bar.call')") and m["label"], m


def test_a_tap_on_the_call_button_posts_the_one_message_once(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (390, 844), "light", scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    browser.evaluate("window.__posts.length = 0; document.querySelector('#call-btn').click(); ''")   # the Notifications switch asked too, as the page opened
    assert browser.evaluate("window.__posts") == ['{"type":"call"}']


def test_on_a_wide_screen_the_call_button_is_a_36_px_square_with_a_big_tap_area(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (1280, 800), "light", scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    m = browser.evaluate(BOXES)
    assert m["first"] and round(m["call"]["w"], 1) == 36 and round(m["call"]["h"], 1) == 36 and m["afterW"] >= 44 and m["afterH"] >= 44, m


def test_the_call_button_is_drawn_with_advanced_off_and_on(served, browser, monkeypatch):
    for on in (False, True):
        chat_at(browser, served, monkeypatch, (390, 844), "dark", scripts=[BRIDGE], advanced=on)
        assert browser.evaluate("!!document.querySelector('#call-btn') && document.querySelector('#call-btn').getClientRects().length > 0"), on


# the bar as the eye has it: its height, each tab's box and type size, and the controls drawn on it (the ⋯ menu's rows are not on the bar)
BAR = r"""(() => {
  const bar = document.querySelector('#v3-bar');
  return { h: bar.getBoundingClientRect().height,
    tabs: [...bar.querySelectorAll('.wait-tab')].map((t) => { const r = t.getBoundingClientRect(); return [r.left, r.top, r.width, r.height, parseFloat(getComputedStyle(t).fontSize)]; }),
    controls: [...bar.querySelectorAll('button, a[href]')].filter((e) => !e.closest('#top-tools') && e.getClientRects().length > 0).map((e) => e.id || e.dataset.list) }; })()"""


@pytest.mark.parametrize("advanced", (False, True), ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", (320, 360, 390, 412))
def test_on_a_phone_the_apps_bar_is_the_browsers_bar_with_call_in_and_reload_out(served, browser, monkeypatch, width, advanced):
    got = {}
    for where, scripts in (("browser", []), ("app", [BRIDGE])):   # the browser first: a script added to the page stays for its later loads
        chat_at(browser, served, monkeypatch, (width, 844), "light", scripts=scripts, advanced=advanced)
        steady(browser, "#chat-pane")
        got[where] = browser.evaluate(BAR)
    web, app = got["browser"], got["app"]
    assert app["h"] == web["h"], got
    assert len(web["tabs"]) == 2 and app["tabs"] == web["tabs"], got
    assert set(web["controls"]) - set(app["controls"]) == {"menu-reload"}, got
    assert set(app["controls"]) - set(web["controls"]) == {"call-btn"}, got


# every page that has the bar: the chat, and the pages the body's class names
PAGES = ("", "overview-open", "new-open", "search-open", "harness-open", "list-open")
END_BUTTONS = "[...document.querySelectorAll('#v3-bar-end > button')].filter((e) => e.getClientRects().length > 0).length"


def reached(row):
    """JavaScript that is true when this row of the open menu is drawn, at least 44 px high, and a press on its middle lands on it."""
    return (f"(() => {{ const e = document.querySelector('#top-tools {row}'); if (!e || !e.getClientRects().length) return false; const r = e.getBoundingClientRect(); "
            "return r.height >= 44 && e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); })()")


REACHED = reached("#menu-reload")


@pytest.mark.parametrize("advanced", (False, True), ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", (360, 700, 1280))
def test_on_every_page_the_app_has_as_many_buttons_as_a_browser_and_reload_in_the_menu(served, browser, monkeypatch, width, advanced):
    count = {}
    for where, scripts in (("browser", []), ("app", [BRIDGE])):
        chat_at(browser, served, monkeypatch, (width, 844), "light", scripts=scripts, advanced=advanced)
        for page in PAGES:
            if page:
                browser.evaluate(f"document.body.classList.add('{page}'); ''")
            count[where, page] = browser.evaluate(END_BUTTONS)
            if where == "app":
                browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
                assert wait_for(browser, REACHED, 5.0), (page, count)
                if not advanced:   # the menu's button is in the Shell button's place, so Shell has to be a row of the menu
                    assert wait_for(browser, reached("#v3-shell-row"), 5.0), (page, count)
                browser.evaluate("setTopMenu(false); ''")
            if page:
                browser.evaluate(f"document.body.classList.remove('{page}'); ''")
    for page in PAGES:
        assert count["app", page] == count["browser", page], (page, count)


@pytest.mark.parametrize("path", ("/v3/chat", "/v3/search"))
def test_in_the_app_reload_in_the_menu_reloads_the_page(served, browser, monkeypatch, path):
    open_at(browser, served, monkeypatch, path, (390, 844), "light", ready="", scripts=[BRIDGE])
    assert wait_for(browser, "!!document.querySelector('#call-btn') && document.querySelector('#top-menu-btn').getClientRects().length > 0", 15.0)
    steady(browser, "#v3-bar-end")
    browser.evaluate("window.__stale = true; ''")
    click(browser, "#top-menu-btn")
    assert wait_for(browser, f"{IS_OPEN} && {REACHED}", 10.0)
    click(browser, "#menu-reload")
    assert wait_for(browser, "window.__stale === undefined && !!document.querySelector('#top-tools #menu-reload')", 15.0)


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
