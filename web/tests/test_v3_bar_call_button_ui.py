"""The /v3 bar's call button: drawn only inside the Android app (where window.salaApp, the app's bridge, exists), first of the right-hand buttons, a
36 px icon square with a 44 px tap area centred on the menu button's line, one message on a tap, and room for it on a phone's width in both colour
schemes. The source checks need no browser: the button's CSS holds no colour literal and its label key is in every language file. All names are invented."""

from __future__ import annotations

import json
import re

import pytest

from sala_web import app as A
from helpers_v3_bar_ui import SCHEMES, chat_at, steady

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
def test_inside_the_app_the_call_button_is_first_square_with_a_big_tap_area_and_centred_on_shell(served, browser, monkeypatch, scheme):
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
    browser.evaluate("document.querySelector('#call-btn').click(); ''")
    assert browser.evaluate("window.__posts") == ['{"type":"call"}']


def test_the_call_button_is_drawn_with_advanced_off_and_on(served, browser, monkeypatch):
    for on in (False, True):
        chat_at(browser, served, monkeypatch, (390, 844), "dark", scripts=[BRIDGE], advanced=on)
        assert browser.evaluate("!!document.querySelector('#call-btn') && document.querySelector('#call-btn').getClientRects().length > 0"), on


@pytest.mark.parametrize("width", (320, 360, 390, 412))
@pytest.mark.parametrize("scheme", SCHEMES)
def test_on_a_phone_the_call_button_overflows_nothing_and_your_move_keeps_one_line(served, browser, monkeypatch, scheme, width):
    m0 = chat_at(browser, served, monkeypatch, (width, 844), scheme, scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    m = browser.evaluate(BOXES)
    assert m0["scrollW"] <= m0["innerW"] and m["scrollW"] <= m["innerW"], (m0, m)
    assert m["barR"] <= m["innerW"] + 0.5, m
    assert m["call"]["w"] > 0 and m["call"]["r"] <= m["innerW"] + 0.5, m   # the call button stays drawn, inside the screen
    assert m["bar"]["h"] <= 46, m   # the bar stays one row
    assert m["lineRects"] == 1, m   # "Your move" is one line of text


def call_rules() -> str:
    """Every rule of v3-bar.css and v3-strip.css that names the call button (its selector or the bar's v3-has-call class), whole, comments cut out."""
    css = "".join(re.sub(r"/\*.*?\*/", "", (A.STATIC / n).read_text(encoding="utf-8"), flags=re.S) for n in ("v3-bar.css", "v3-strip.css"))
    return "\n".join(m.group(0) for m in re.finditer(r"[^{}]*\{[^{}]*\}", css) if "call-btn" in m.group(0).split("{")[0] or "v3-has-call" in m.group(0).split("{")[0])


def test_the_call_buttons_css_holds_rules_and_no_colour_literal():
    body = call_rules()
    assert "#call-btn" in body and "--v3-fixed: 156px" in body and "padding-inline" not in body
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
