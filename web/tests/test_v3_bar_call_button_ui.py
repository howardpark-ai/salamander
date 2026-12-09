"""The /v3 bar's call button: drawn only inside the Android app (where window.salaApp, the app's bridge, exists), first of the right-hand buttons, a
36 px icon square (32 px wide on a phone) with a 44 px tap area centred on the menu button's line, one message on a tap, and room for it on a phone's width
(320 to 412 px, English and Korean, both colour schemes) with the strip's rows shown: both tabs keep one line, with a count and the late dot, and the bar is one
row. Where the bar has no tabs, `--v3-fixed` reserves the room the fourth button needs. The source checks need no browser: the button's CSS holds no colour
literal and its label key is in every language file. All names are invented."""

from __future__ import annotations

import json
import re
import time

import pytest

from sala_web import app as A
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import SCHEMES, chat_at, steady
from test_v3_bar_one_row_ui import EN, KO, set_lang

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
    assert round(m["call"]["w"], 1) == 32 and round(m["call"]["h"], 1) == 36, m   # a phone: 32 px wide, so the tabs keep their room
    assert m["afterW"] >= 44 and m["afterH"] >= 44, m
    assert abs(m["call"]["cy"] - m["shell"]["cy"]) <= 1, m
    assert m["label"] == browser.evaluate("SalaI18n.t('v3.bar.call')") and m["label"], m


def test_a_tap_on_the_call_button_posts_the_one_message_once(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (390, 844), "light", scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    browser.evaluate("document.querySelector('#call-btn').click(); ''")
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


TABS = r"""(() => {
  const q = (s) => document.querySelector(s), box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
  const lines = {};
  for (const k of ["move", "onit"]) {
    const tab = q('#chat-strip-wait .wait-tab[data-list="' + k + '"]'), line = tab.querySelector(".wait-tab-line"), range = document.createRange();
    range.selectNodeContents(line);
    lines[k] = { rects: range.getClientRects().length, cut: line.scrollWidth > line.clientWidth + 0.5, text: line.textContent.trim(), tab: box(tab) };
  }
  const bar = q("#v3-bar"), after = getComputedStyle(q("#call-btn"), "::after");
  return { lines, bar: box(bar), barScroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth], call: box(q("#call-btn")),
           reload: box(q("#menu-reload")), more: box(q("#top-menu-btn")), late: !q(".wait-latedot").hidden, tapW: parseFloat(after.width), tapH: parseFloat(after.height) }; })()"""


def busy(n: int) -> dict:
    """A chat with `n` rows in each list, the in-progress ones a long time old, so the late dot is in the second tab (the widest the two tabs get)."""
    waiting = [{"id": f"item#{i}", "subject": f"Move number {i}", "url": f"https://example.com/moves/{i}"} for i in range(n)]
    motion = [{"text": f"Open line {i}", "at": int(time.time()) - 400000 - i} for i in range(n)]
    return api_chat(waiting=waiting, motion=motion)


@pytest.mark.parametrize("count", (1, 10))
@pytest.mark.parametrize("width", (320, 360, 390, 412))
@pytest.mark.parametrize("lang", ("en", "ko"))
@pytest.mark.parametrize("scheme", SCHEMES)
def test_on_a_phone_with_rows_in_the_strip_the_call_button_leaves_both_tabs_one_line(served, browser, monkeypatch, scheme, lang, width, count):
    set_lang(served, lang)
    chat_at(browser, served, monkeypatch, (width, 844), scheme, scripts=[BRIDGE], doc=busy(count))
    steady(browser, "#chat-pane")
    m = browser.evaluate(TABS)
    words = KO if lang == "ko" else EN
    assert m["late"], m   # the late dot is drawn: the tabs are as wide as they get
    for key, line in m["lines"].items():
        assert line["text"].split(" " + chr(0xB7) + " ")[0] == words[key], m
        assert line["rects"] == 1 and not line["cut"], (key, m)   # one line of text, and no ellipsis
    assert m["bar"]["h"] <= 46, m   # the bar stays one row
    assert m["barScroll"][0] <= m["barScroll"][1] and m["page"][0] <= m["page"][1], m
    assert m["tapW"] >= 44 and m["tapH"] >= 44 and m["call"]["w"] >= 32, m
    row = sorted([m["lines"]["move"]["tab"], m["lines"]["onit"]["tab"], m["call"], m["reload"], m["more"]], key=lambda b: b["l"])
    for a, b in zip(row, row[1:]):
        assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)
    assert row[-1]["r"] <= m["bar"]["r"] + 0.5, m


# `--v3-fixed` is what the bar reserves for its other columns (the buttons, the drawer's button, the label's margins): the tabs' column keeps its floor in what is left. The
# call button is a fourth button, so the reserve is 36 px more with it than without it, at every width and with Advanced off and on (v3-bar.css for a wide screen,
# v3-rail.css up to 760 px). Where the floor bites (a page with no tabs, a narrow screen) a reserve that forgot the button lets the buttons crowd the label's column.
FIXED = "parseFloat(getComputedStyle(document.querySelector('#v3-bar')).getPropertyValue('--v3-fixed'))"


@pytest.mark.parametrize("advanced", (False, True))
@pytest.mark.parametrize("width", (400, 700, 1280))
def test_the_bar_reserves_36_px_more_for_its_columns_with_the_call_button(served, browser, monkeypatch, width, advanced):
    reserve = {}
    for bridge in (False, True):
        chat_at(browser, served, monkeypatch, (width, 800), "light", scripts=[BRIDGE] if bridge else [], advanced=advanced)
        steady(browser, "#chat-pane")
        reserve[bridge] = browser.evaluate(FIXED)
    assert reserve[False] > 0 and reserve[True] - reserve[False] == 36, (width, advanced, reserve)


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
