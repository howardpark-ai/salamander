"""The /v3 bar's call button: drawn only inside the Android app (where window.salaApp, the app's bridge, exists), first of the right-hand buttons, a
36 px icon square with a 44 px tap area centred on the menu button's line, one message on a tap. It is the app's only addition: the app's bar is the browser's bar
(same height, same tabs, same buttons in the same order, Reload with its icon and name on the bar beside the call button, not in the ⋯ menu) with the call button
added, and on a phone it is still one row. On a wide screen it floats over the top right of the window, and the pages keep that room, so it lies over none of
their controls. The source checks need no browser: the button's CSS holds no colour literal and its label key is in every language file. All names are invented."""

from __future__ import annotations

import json
import re
import time
import urllib.request

import pytest

from sala_web import app as A
from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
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


@pytest.mark.parametrize("scheme", SCHEMES)
def test_inside_the_app_the_call_button_is_first_with_a_big_tap_area_and_centred_on_shell(served, browser, monkeypatch, scheme):
    chat_at(browser, served, monkeypatch, (390, 844), scheme, scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    m = browser.evaluate(BOXES)
    assert m["first"] and m["has"], m
    # on a phone the button floats and is the whole 44 px round tap target itself (no extra tap area drawn round a 36 px icon)
    assert round(m["call"]["w"], 1) == 44 and round(m["call"]["h"], 1) == 44, m
    assert abs(m["call"]["cy"] - m["shell"]["cy"]) <= 1, m   # "shell" is the drawer's button, the bar's one other control drawn on a phone (the menu button is not drawn with Advanced off)
    assert m["label"] == browser.evaluate("SalaI18n.t('v3.bar.call')") and m["label"], m


def test_a_tap_on_the_call_button_posts_the_one_message_once(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (390, 844), "light", scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    browser.evaluate("window.__posts.length = 0; document.querySelector('#call-btn').click(); ''")   # the Notifications switch asked too, as the page opened
    assert browser.evaluate("window.__posts") == ['{"type":"call"}']


def test_on_a_wide_screen_the_call_button_is_the_phones_44_px_round_tap_target(served, browser, monkeypatch):
    chat_at(browser, served, monkeypatch, (1280, 800), "light", scripts=[BRIDGE])
    steady(browser, "#chat-pane")
    m = browser.evaluate(BOXES)
    assert m["first"] and round(m["call"]["w"], 1) == 44 and round(m["call"]["h"], 1) == 44, m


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


@pytest.mark.parametrize("advanced", (False, True), ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", (320, 360, 390, 412))
def test_on_a_phone_the_apps_bar_is_the_browsers_bar_with_the_call_button_added_before_reload(served, browser, monkeypatch, width, advanced):
    got = {}
    for where, scripts in (("browser", []), ("app", [BRIDGE])):   # the browser first: a script added to the page stays for its later loads
        chat_at(browser, served, monkeypatch, (width, 844), "light", scripts=scripts, advanced=advanced)
        steady(browser, "#chat-pane")
        got[where] = browser.evaluate(BAR)
    web, app = got["browser"], got["app"]
    assert app["h"] == web["h"] and app["text"] == web["text"], got
    assert "menu-reload" not in web["controls"] and "menu-reload" not in app["controls"], got   # a phone's Reload is the account popup's row, in the browser and in the app alike
    assert app["controls"] == web["controls"] + ["call-btn"] if not advanced else app["controls"] == web["controls"][:-1] + ["call-btn"] + web["controls"][-1:], got   # the app adds the call button and nothing else, before the menu button where the bar has it
    assert app["reloadIcon"] == web["reloadIcon"] and app["reloadName"] == web["reloadName"] and app["reloadName"], got
    assert app["reloadAtEnd"] and not app["reloadInMenu"] and not web["reloadInMenu"], got


# the bar's boxes: every control and tab, to be inside the bar, in one row, and none over another
ROW = r"""(() => {
  const bar = document.querySelector('#v3-bar'), b = bar.getBoundingClientRect();
  const parts = [...bar.querySelectorAll('.wait-tab, #v3-rail-open, #call-btn, #menu-reload, #top-menu-btn')].filter((e) => e.getClientRects().length > 0)
    .map((e) => { const r = e.getBoundingClientRect(); return { id: e.id || e.dataset.list, l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width }; })
    .sort((x, y) => x.l - y.l);
  return { bar: { l: b.left, r: b.right, h: b.height }, parts, scroll: [bar.scrollWidth, bar.clientWidth], page: [document.documentElement.scrollWidth, innerWidth],
           text: [...bar.querySelectorAll('.wait-tab')].map((t) => t.textContent.trim()) }; })()"""


@pytest.mark.parametrize("counts", ((10, 8), (99, 99)), ids=["10-and-8", "99-and-99"])
@pytest.mark.parametrize("advanced", (False, True), ids=["adv-off", "adv-on"])
def test_in_the_app_the_bar_with_reload_is_one_row_at_360_px_with_two_digit_counts(served, browser, monkeypatch, counts, advanced):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": "ko"}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()
    waiting = [{"id": f"item#{n}", "subject": f"Move number {n}", "url": f"https://example.com/moves/{n}"} for n in range(counts[0])]
    motion = [{"text": f"Open line {n}", "at": int(time.time()) - 600} for n in range(counts[1])]
    chat_at(browser, served, monkeypatch, (360, 800), "light", scripts=[BRIDGE], advanced=advanced, doc=api_chat(waiting=waiting, motion=motion))
    steady(browser, "#chat-pane")
    m = browser.evaluate(ROW)
    ids = [p["id"] for p in m["parts"]]
    assert "menu-reload" not in ids and (ids[-2:] == ["call-btn", "top-menu-btn"] if advanced else ids[-1:] == ["call-btn"]), m   # call, then the ⋯ button where the bar has it (Reload is the popup's row)
    assert m["bar"]["h"] <= 46 and m["scroll"][0] <= m["scroll"][1] and m["page"][0] <= m["page"][1], m
    assert [t.rsplit(" ", 1)[-1] for t in m["text"]] == [str(counts[0])], m      # the second list has no tab: it is the band above the input
    top = min(p["t"] for p in m["parts"])
    for p in m["parts"]:
        assert p["t"] - top <= 8 and p["l"] >= m["bar"]["l"] - 0.5 and p["r"] <= m["bar"]["r"] + 0.5, (p, m)   # one row, inside the bar
    for a, b in zip(m["parts"], m["parts"][1:]):
        assert a["r"] <= b["l"] + 0.5, ("overlap", a, b, m)


# on a wide screen the call button floats over the top right of the pane: the pages whose own controls sit there, and one control of each
UNDER_PAGES = [("/jobs", "#jb-reload"), ("/v3/overview", "#sp-help"), ("/search", "#shell-se-query"), ("/board?/canvas/7", "#board-frame")]
UNDER = r"""((sel) => {
  const e = document.querySelector(sel), a = e.getBoundingClientRect(), b = document.querySelector('#call-btn').getBoundingClientRect();
  // the middle of the control; of the board's frame, which fills the pane, a point near its top right corner
  const frame = sel === '#board-frame', n = document.elementFromPoint(frame ? a.right - 30 : a.left + a.width / 2, frame ? a.top + 30 : a.top + a.height / 2);
  return { hit: !!n && e.contains(n), at: n && (n.id || n.className || n.tagName), under: a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom,
           control: [a.left, a.top, a.right, a.bottom], call: [b.left, b.top, b.right, b.bottom] }; })"""


@pytest.mark.parametrize("size", [(800, 1280), (844, 390), (1152, 800)], ids=["800", "844", "1152"])
@pytest.mark.parametrize("path,control", UNDER_PAGES, ids=["jobs", "overview", "search", "board"])
def test_in_the_app_on_a_wide_screen_the_call_button_lies_over_no_control_of_a_page(served, browser, monkeypatch, path, control, size):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    open_at(browser, served, monkeypatch, path, size, "light", ready="", scripts=[BRIDGE])
    drawn = f"!!document.querySelector('#call-btn') && !!document.querySelector('{control}') && document.querySelector('{control}').getClientRects().length > 0"
    assert wait_for(browser, drawn, 20.0), browser.evaluate("[location.href, document.body.className]")
    steady(browser, control)
    m = browser.evaluate(f"{UNDER}({json.dumps(control)})")
    assert m["hit"] and not m["under"], m


# the board view's top controls: which of the three are drawn, the tab bar, and where the board's page starts against the drawer button's foot
BOARD_TOP = r"""((page) => { const shown = (s) => { const e = document.querySelector(s); return !!e && e.getClientRects().length > 0; };
  const foot = document.querySelector('#v3-rail-open').getBoundingClientRect().bottom;
  return { sala: shown('#v3-home'), call: shown('#call-btn'), drawer: shown('#v3-rail-open'), tabs: shown('#v3-tabs'),
           clear: document.querySelector(page).getBoundingClientRect().top >= foot - 0.5 }; })"""


@pytest.mark.parametrize("path,page", [("/board?/", "#board-fragment"), ("/board?/canvas/7", "#board-frame")], ids=["home", "frame"])
def test_in_the_app_the_board_view_has_the_drawer_button_and_the_tab_bar_and_no_sala_or_call_button(served, browser, monkeypatch, path, page):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    open_at(browser, served, monkeypatch, path, (390, 844), "light", ready="", scripts=[BRIDGE])
    drawn = f"document.body.classList.contains('board-open') && !!document.querySelector('#v3-tabs') && !!document.querySelector('#call-btn') && document.querySelector('{page}').getClientRects().length > 0"
    assert wait_for(browser, drawn, 20.0), browser.evaluate("[location.href, document.body.className]")
    steady(browser, page)
    m = browser.evaluate(f"{BOARD_TOP}({json.dumps(page)})")
    assert m == {"sala": False, "call": False, "drawer": True, "tabs": True, "clear": True}, m


# every page that has the bar: the chat, and the pages the body's class names
PAGES =("", "overview-open", "new-open", "search-open", "harness-open", "list-open")
END_BUTTONS = "[...document.querySelectorAll('#v3-bar-end > button')].filter((e) => e.getClientRects().length > 0).length"


@pytest.mark.parametrize("advanced", (False, True), ids=["adv-off", "adv-on"])
@pytest.mark.parametrize("width", (360, 700, 1280))
def test_on_every_page_the_app_has_one_button_more_than_a_browser_and_reload_is_not_in_the_menu(served, browser, monkeypatch, width, advanced):
    count = {}
    for where, scripts in (("browser", []), ("app", [BRIDGE])):
        chat_at(browser, served, monkeypatch, (width, 844), "light", scripts=scripts, advanced=advanced)
        for page in PAGES:
            if page:
                browser.evaluate(f"document.body.classList.add('{page}'); ''")
            count[where, page] = browser.evaluate(END_BUTTONS)
            if where == "app":
                assert browser.evaluate("!document.querySelector('#top-tools #menu-reload') && document.querySelector('#menu-reload').parentElement.id === 'v3-bar-end'"), (page, count)
            if page:
                browser.evaluate(f"document.body.classList.remove('{page}'); ''")
    for page in PAGES:
        assert count["app", page] == count["browser", page] + 1, (page, count)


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
