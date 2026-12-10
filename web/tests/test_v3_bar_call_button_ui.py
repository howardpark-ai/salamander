"""The /v3 bar's call button: drawn only inside the Android app (where window.salaApp, the app's bridge, exists), first of the right-hand buttons, a
36 px icon square with a 44 px tap area centred on the menu button's line, one message on a tap. On a phone's width (320 to 412 px, English and Korean, both
colour schemes) the bar is then two rows, the buttons over the strip's tabs, so the tabs have room: both keep one line, with a count and the late dot, in 13 px
type, with their chevrons and at least 16 px between one tab's contents and the next's. Where the bar has no tabs, `--v3-fixed` reserves the room the fourth
button needs. The source checks need no browser: the button's CSS holds no colour literal and its label key is in every language file. All names are invented."""

from __future__ import annotations

import json
import re
import time

import pytest

from sala_web import app as A
from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import SCHEMES, chat_at, open_at, steady
from helpers_v3_menu_ui import click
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


TABS = r"""(() => {
  const q = (s) => document.querySelector(s), box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
  const lines = {};
  for (const k of ["move", "onit"]) {
    const tab = q('#chat-strip-wait .wait-tab[data-list="' + k + '"]'), line = tab.querySelector(".wait-tab-line"), range = document.createRange();
    range.selectNodeContents(line);
    const cs = getComputedStyle(tab), t = box(tab);
    lines[k] = { rects: range.getClientRects().length, cut: line.scrollWidth > line.clientWidth + 0.5, text: line.textContent.trim(), tab: t,
                 inkL: t.l + parseFloat(cs.paddingLeft), inkR: t.r - parseFloat(cs.paddingRight), font: parseFloat(cs.fontSize),
                 chev: tab.querySelector(".chev").getClientRects().length > 0, spill: tab.scrollWidth > tab.clientWidth + 0.5 };
  }
  const reached = (s) => { const e = q(s), r = e.getBoundingClientRect(), n = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return !!n && e.contains(n); };
  const unreachable = ['#v3-rail-open', '#call-btn', '#menu-reload', '#top-menu-btn', '#chat-strip-wait .wait-tab[data-list="move"]', '#chat-strip-wait .wait-tab[data-list="onit"]'].filter((s) => !reached(s));
  const bar = q("#v3-bar"), after = getComputedStyle(q("#call-btn"), "::after");
  return { lines, unreachable, drawer: box(q("#v3-rail-open")), bar: box(bar), barScroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth], call: box(q("#call-btn")),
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
def test_on_a_phone_in_the_app_the_tabs_have_a_row_of_their_own_with_room(served, browser, monkeypatch, scheme, lang, width, count):
    set_lang(served, lang)
    chat_at(browser, served, monkeypatch, (width, 844), scheme, scripts=[BRIDGE], doc=busy(count))
    steady(browser, "#chat-pane")
    m = browser.evaluate(TABS)
    words = KO if lang == "ko" else EN
    assert m["late"], m   # the late dot is drawn: the tabs are as wide as they get
    move, onit = m["lines"]["move"], m["lines"]["onit"]
    assert onit["inkL"] - move["inkR"] >= 16, ("the two tabs are crammed together", onit["inkL"] - move["inkR"], m)
    for key, line in m["lines"].items():
        assert line["text"].split(" " + chr(0xB7) + " ")[0] == words[key], m
        assert line["rects"] == 1 and not line["cut"] and not line["spill"], (key, m)   # one line of text, no ellipsis, nothing past the tab's box
        assert line["font"] >= 13 and line["chev"] and line["tab"]["h"] >= 44, (key, m)
    buttons = [m["drawer"], m["call"], m["reload"], m["more"]]
    tabs = [move["tab"], onit["tab"]]
    assert min(t["t"] for t in tabs) >= max(b["b"] for b in buttons) - 0.5, ("the tabs are not under the buttons", m)
    for row in (buttons, tabs):
        for a, b in zip(row, row[1:]):
            assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)
        assert row[0]["l"] >= m["bar"]["l"] - 0.5 and row[-1]["r"] <= m["bar"]["r"] + 0.5, m
    assert m["unreachable"] == [], m
    assert 88 <= m["bar"]["h"] <= 90, m   # two rows of 44 px and the rule
    assert m["barScroll"][0] <= m["barScroll"][1] and m["page"][0] <= m["page"][1], m
    assert m["tapW"] >= 44 and m["tapH"] >= 44, m


OPEN_LIST = "#chat-strip-wait .wait[role=tabpanel]:not([hidden])"
OPEN = r"""(() => { const p = document.querySelector('#chat-strip-wait .wait[role=tabpanel]:not([hidden])');
  const box = (e) => e.getBoundingClientRect(), b = box(p), bar = box(document.querySelector('#v3-bar')), tab = box(document.querySelector('#chat-strip-wait .wait-tab'));
  const help = box(document.querySelector('#chat-strip-wait .wait-help'));
  return { t: b.top, l: b.left, r: b.right, h: b.height, barL: bar.left, barR: bar.right, tabT: tab.top, tabB: tab.bottom, helpT: help.top, helpR: help.right,
           cut: [...document.querySelectorAll('#chat-strip-wait .wait-tab-line')].filter((e) => e.scrollWidth > e.clientWidth + 0.5).length }; })()"""


@pytest.mark.parametrize("lang", ("en", "ko"))
def test_in_the_app_an_open_list_is_under_the_tabs_and_the_menu_is_still_reached(served, browser, monkeypatch, lang):
    set_lang(served, lang)
    chat_at(browser, served, monkeypatch, (360, 844), "light", scripts=[BRIDGE], doc=busy(10))
    steady(browser, "#chat-pane")
    for key in ("move", "onit"):
        tap = f"document.querySelector('#chat-strip-wait .wait-tab[data-list={key}]').click()"
        browser.evaluate(tap)
        assert wait_for(browser, f"!!document.querySelector('{OPEN_LIST}')", 10.0)
        p = browser.evaluate(OPEN)
        assert p["h"] > 0 and p["t"] >= p["tabB"] - 1 and abs(p["l"] - p["barL"]) <= 1 and abs(p["r"] - p["barR"]) <= 1, p
        assert p["cut"] == 0 and abs(p["helpT"] - p["tabT"]) <= 1 and p["helpR"] <= p["barR"] + 0.5, p   # the (?) joins the tabs' row and cuts neither
        browser.evaluate(tap)
        assert wait_for(browser, f"!document.querySelector('{OPEN_LIST}')", 10.0)
    click(browser, "#top-menu-btn")
    assert wait_for(browser, "document.body.classList.contains('top-menu-open')", 10.0)
    assert browser.evaluate("(() => { const e = document.querySelector('#v3-shell-row'), r = e.getBoundingClientRect(); "
                            "return e.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); })()")   # the menu is drawn over the tabs' row


# a bar with no tabs, ever (no chat session set), is one row; a bar whose tabs are not drawn yet (api/chat has not answered) keeps their row, so their arrival moves nothing
ONE_ROW = r"""(() => { const bar = document.querySelector('#v3-bar'); return { h: bar.getBoundingClientRect().height, cls: bar.className,
  pane: document.querySelector('#chat-pane').getClientRects().length, tabs: document.querySelector('#chat-strip-wait').hidden }; })()"""
UNANSWERED = """(() => { const real = window.fetch.bind(window); window.fetch = (url, opts) => String(url).startsWith("api/chat") ? new Promise(() => {}) : real(url, opts); })()"""


def test_in_the_app_a_session_view_with_no_chat_session_keeps_a_bar_of_one_row(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, f"/v3/s/{NAME}", (360, 844), "light", ready="", chat=None, scripts=[BRIDGE])
    assert wait_for(browser, "typeof chatView === 'object' && chatView.data !== null && document.querySelector('#chat-pane').getClientRects().length > 0", 15.0)
    steady(browser, "#chat-pane")
    m = browser.evaluate(ONE_ROW)
    assert m["pane"] and m["tabs"] and 44 <= m["h"] <= 46, m


def test_in_the_app_the_tabs_row_is_there_before_the_tabs_are_drawn(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, f"/v3/s/{NAME}", (360, 844), "light", ready="", scripts=[BRIDGE, UNANSWERED])
    assert wait_for(browser, "!!document.querySelector('#call-btn') && document.querySelector('#chat-pane').getClientRects().length > 0", 15.0)
    steady(browser, "#chat-pane")
    m = browser.evaluate(ONE_ROW)
    assert m["tabs"] and 88 <= m["h"] <= 90, m


@pytest.mark.parametrize("key", ("move", "onit"))
def test_in_the_app_a_long_open_list_leaves_the_composer_on_the_screen(served, browser, monkeypatch, key):
    chat_at(browser, served, monkeypatch, (360, 844), "light", scripts=[BRIDGE], doc=busy(10))
    browser.evaluate(f"document.querySelector('#chat-strip-wait .wait-tab[data-list={key}]').click()")
    assert wait_for(browser, f"!!document.querySelector('{OPEN_LIST}')", 10.0)
    steady(browser, "#composer")
    m = browser.evaluate(f"""(() => {{ const p = document.querySelector('{OPEN_LIST}'), c = document.querySelector('#composer').getBoundingClientRect();
      p.scrollTop = p.scrollHeight; const rows = p.querySelectorAll('.wait-row'), last = rows[rows.length - 1].getBoundingClientRect(), b = p.getBoundingClientRect();
      return {{ composerT: c.top, composerB: c.bottom, innerH: innerHeight, listB: b.bottom, listH: b.height, lastB: last.bottom, rows: rows.length }}; }})()""")
    assert m["rows"] == 10 and m["composerB"] <= m["innerH"] + 0.5 and m["listB"] <= m["composerT"] + 0.5, m
    assert m["listH"] >= 300 and m["lastB"] <= m["listB"] + 0.5, ("the list's last row is reached by scrolling it", m)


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
