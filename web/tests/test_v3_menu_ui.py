"""The /v3 page's everyday menu and the Advanced switch. The tests that need no browser (the saved setting, the files, the sheet's scope) run in every
job; the rest drive a headless Chromium at 390 x 844 and 1280 x 800, light and dark (skipped where none is installed; GitHub CI runs them). All names are
invented.

Held, no browser:
  - `v3Advanced` is a boolean setting of api/prefs: false until saved, true after a PUT, false again after the next, kept in the saved file, and anything
    but a boolean is refused; `GET` from a client that has never seen the page (another device) reads the same value;
  - the page at /v3 loads the menu's script after the bar's and before app.js, and its sheet after the bar's; `/` loads neither; both files are served;
  - every rule of the sheet sits under html[data-ui="v3"] (the rules inside a media query too); `node --check` passes; no rule of the sheet answers a hover
    alone for the tooltip; the script binds no mouseover, mouseenter, pointerenter or focus listener (a tooltip that opens on hover or on focus alone is
    what the page must not have); every word the script names is in both tables (test_i18n.py holds the rest).

Held, in a browser (the chat session open, as the bar's tests have it):
  - the rows, in order: Screens (Chat, Overview), Search with its box, View (Color mode, Thinking & tool calls), Settings (Language), Advanced, then
    the version line; the session's facts and the Chat / Terminal switch are not drawn; `/` still draws them and keeps the search box in its sidebar;
  - the menu is inside the window at 390 px, and in a window 500 px high scrolls inside itself; every row, and every control in it, is at least 44 px high;
    the colours of the tooltip and the buttons are set for each scheme;
  - the switch: a tap saves `v3Advanced` on the server, it is checked after a reload, and another client reads it; a saved value is in the page after a
    reload; the switch changes no view yet;
  - Ctrl+K (and "/") opens the menu and puts the cursor in its box; Enter opens the Search view; Escape leaves the box;
  - every tooltip: a mouse moved over its button leaves it closed; a click opens it (inside the window, the table's words); a second click, a click outside
    and Escape each close it, Escape leaving the menu open; none of its words is in the menu's text while closed;
  - Language changes the menu's words at once, with no reload; Color mode sets <html data-theme> and keeps it across a reload;
  - the menu costs no request, and opening it takes at most one frame more than at `/` (the plan's 16 ms, in the median of ten opens).
Not held here: Ctrl+K on a phone (it has no key), keyboard shortcuts in the installed app, a real device's tap."""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import time
import urllib.request

import pytest
from starlette.testclient import TestClient

from sala_web import app as A
from sala_web.app import create_app
from sala_web.config import Settings

from conftest import CHAT_READY, NAME
from test_board_items_ui import wait_for
from test_chat_session_view_ui import DESKTOP, PHONE, api_chat, stub
from test_v3_bar_ui import SCHEMES, SIZES, STRIP_UP, chat_at, key, open_at, steady
from test_v3_shell import INDEX, NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

MENU_JS = A.STATIC / "v3-menu.js"
MENU_CSS = A.STATIC / "v3-menu.css"
IS_OPEN = "document.body.classList.contains('top-menu-open')"
VERSION = "sala v1.2.3"
# api/config answers with a version, as the machine's command would (v3.js reads it from that answer)
CONFIG = """(() => { const real = window.fetch.bind(window);
  window.fetch = (url, opts) => /(^|\\/)api\\/config$/.test(String(url)) ? real(url, opts).then((r) => r.json()).then((c) =>
    new Response(JSON.stringify({ ...c, salaVersion: '%s' }), { headers: { 'Content-Type': 'application/json' } })) : real(url, opts); })()""" % VERSION


# ── the saved setting ────────────────────────────────────────────────────────
@pytest.fixture
def prefs(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings)), settings.state_dir / "prefs.json"


def test_v3_advanced_is_a_boolean_setting_off_until_saved(prefs):
    c, file = prefs
    assert "v3Advanced" in A.PREFS_BOOLS and A.PREFS_DEFAULTS["v3Advanced"] is False
    assert c.get("/api/prefs").json()["v3Advanced"] is False and not file.exists()
    assert c.put("/api/prefs", json={"v3Advanced": True}).json()["v3Advanced"] is True
    assert c.get("/api/prefs").json()["v3Advanced"] is True and json.loads(file.read_text())["v3Advanced"] is True
    assert c.put("/api/prefs", json={"showTools": True}).json()["v3Advanced"] is True, "another key leaves it as it is"
    assert c.put("/api/prefs", json={"v3Advanced": False}).json()["v3Advanced"] is False
    assert c.get("/api/prefs").json()["v3Advanced"] is False


@pytest.mark.parametrize("bad", ["true", 1, None, "on", [True]])
def test_v3_advanced_takes_nothing_but_a_boolean(prefs, bad):
    c, file = prefs
    r = c.put("/api/prefs", json={"v3Advanced": bad})
    assert r.status_code == 400 and "v3Advanced" in r.text, r.text
    assert c.get("/api/prefs").json()["v3Advanced"] is False


def test_a_saved_value_that_is_no_boolean_is_ignored_on_read(prefs):
    c, file = prefs
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"v3Advanced": "yes", "showTools": True}))
    got = c.get("/api/prefs").json()
    assert got["v3Advanced"] is False and got["showTools"] is True


# ── the files ────────────────────────────────────────────────────────────────
@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def test_the_page_at_v3_loads_the_menu_script_after_the_bars_and_before_app_js_and_the_old_page_loads_neither(client):
    page = client.get("/v3").text
    for a, b in (("static/v3-bar.js", "static/v3-menu.js"), ("static/v3-menu.js", "static/app.js")):
        assert page.index(a) < page.index(b), (a, b)
    assert page.index("static/v3-bar.css") < page.index("static/v3-menu.css")
    for path in ("/old/", "/old/s/x", "/old/overview"):
        old = client.get(path).text
        assert "v3-menu" not in old and "v3Advanced" not in old, path
    for name in ("v3-menu.js", "v3-menu.css"):
        assert client.get("/static/" + name).status_code == 200, name


def test_every_rule_of_the_sheet_sits_under_the_v3_attribute_the_media_query_s_too():
    css = re.sub(r"/\*.*?\*/", "", MENU_CSS.read_text(), flags=re.S)
    flat = re.sub(r"@media[^{]*\{", "", css)
    flat = re.sub(r"\}\s*\}", "}", flat) if "@media" in css else flat
    rules = re.findall(r"([^{}]+)\{[^{}]*\}", flat)
    assert rules and "@media" not in flat and len(rules) > 20
    for selectors in rules:
        for s in selectors.split(","):
            assert s.strip().startswith('html[data-ui="v3"]'), s.strip()
    assert not [r for r in rules if "v3-tip" in r and ":hover" in r], "nothing of the tooltip is drawn by a hover"


@needs_node
def test_the_script_passes_node_check_and_binds_no_hover_or_focus_listener():
    subprocess.run([NODE, "--check", str(MENU_JS)], check=True, capture_output=True)
    src = re.sub(r"/\*.*?\*/", "", MENU_JS.read_text(), flags=re.S)
    assert not re.search(r"mouseover|mouseenter|pointerenter|pointerover|\"focus\"|'focus'|focusin|\"title\"", src.replace("removeAttribute(\"title\")", ""))


def test_every_word_the_script_names_is_in_both_tables():
    en, ko = (A.STATIC / "i18n-en.js").read_text(), (A.STATIC / "i18n-ko.js").read_text()
    keys = set(re.findall(r"""["']((?:v3\.menu|ui\.hdr|ui\.side|common|side|ui)\.[A-Za-z0-9_.]*[A-Za-z0-9_])["']""", MENU_JS.read_text()))
    assert {"v3.menu.advanced", "v3.menu.advancedTip", "v3.menu.color", "v3.menu.colorTip", "v3.menu.pages", "v3.menu.screens", "v3.menu.settings", "ui.explain"} <= keys, keys
    for k in keys:
        assert f'"{k}"' in en and f'"{k}"' in ko, k


# ── the menu, drawn ──────────────────────────────────────────────────────────
def menu_at(browser, served, monkeypatch, size, scheme="dark", v3=True, config=True):
    """The chat session's page with the menu open."""
    open_at(browser, served, monkeypatch, ("/v3/chat" if v3 else f"/s/{NAME}"), size, scheme, doc=api_chat(), scripts=[CONFIG] if config and v3 else ())
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane")
    open_menu(browser)


def open_menu(browser) -> None:
    if not browser.evaluate(IS_OPEN):
        browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
    assert wait_for(browser, f"{IS_OPEN} && document.getElementById('top-tools').getClientRects().length > 0", 5.0)


def center(browser, selector: str) -> tuple[float, float]:
    got = browser.evaluate(f"(() => {{ const e = document.querySelector({selector!r}); if (!e) return null; const b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }})()")
    assert got, selector
    return got[0], got[1]


def mouse(browser, kind: str, x: float, y: float) -> None:
    browser.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if kind != "mouseMoved" else "none", "clickCount": 1 if kind != "mouseMoved" else 0})


def click(browser, selector: str) -> None:
    """A real press at the centre of the element: what a hand does, so a cover over it would take the tap."""
    x, y = center(browser, selector)
    mouse(browser, "mouseMoved", x, y)
    mouse(browser, "mousePressed", x, y)
    mouse(browser, "mouseReleased", x, y)


def click_at(browser, x: float, y: float) -> None:
    mouse(browser, "mouseMoved", x, y)
    mouse(browser, "mousePressed", x, y)
    mouse(browser, "mouseReleased", x, y)


def enter(browser) -> None:
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter", "text": "\r", "windowsVirtualKeyCode": 13})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13})


ROWS = r"""(() => {
  const q = (s) => document.querySelector(s), menu = q('#top-tools');
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const kids = [...menu.children].filter(shown);
  const txt = (e) => e.textContent.replace(/\s+/g, ' ').trim();
  const box = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right, h: b.height, w: b.width }; };
  const heads = [...menu.querySelectorAll('h3.menu-head')].filter(shown).map(txt);
  const rows = [...menu.querySelectorAll('.v3-row')].filter(shown).map((e) => ({ text: txt(e), id: e.id, cls: [...e.classList].find((c) => c !== 'v3-row'), ...box(e) }));
  const controls = [...menu.querySelectorAll('a, button, input, select, label')].filter(shown).filter((e) => !e.closest('#v3-tip')).map((e) => {
    const t = e.matches('input[type=checkbox]') ? (e.labels && e.labels[0]) || e : e;
    return { tag: e.tagName.toLowerCase(), id: e.id, text: txt(t).slice(0, 30), h: t.getBoundingClientRect().height, w: t.getBoundingClientRect().width };
  });
  const mb = menu.getBoundingClientRect();
  return { ids: kids.map((e) => e.id), heads, rows, controls, menu: { t: mb.top, b: mb.bottom, l: mb.left, r: mb.right, sh: menu.scrollHeight, ch: menu.clientHeight, oy: getComputedStyle(menu).overflowY },
           w: innerWidth, h: innerHeight, scrollW: document.documentElement.scrollWidth, version: [...menu.querySelectorAll('.v3-version')].map(txt),
           session: shown(q('#menu-session')), tabs: shown(q('#menu-view .tabs')), searchInMenu: !!q('#top-tools #side-search'), searchInSide: !!q('#sidebar #side-search') }; })()"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_menu_holds_five_groups_in_order_and_the_version_line_last(served, browser, monkeypatch, size, scheme):
    menu_at(browser, served, monkeypatch, size, scheme)
    m = browser.evaluate(ROWS)
    assert m["heads"] == ["Screens", "Search", "View", "Settings", "Advanced"], m["heads"]
    assert m["ids"] == ["v3-sec-screens", "v3-sec-search", "menu-view", "v3-sec-settings", "v3-sec-advanced", "v3-version"], m["ids"]
    assert [r["cls"] for r in m["rows"]] == ["v3-link"] * 3 + ["v3-search", "v3-color", "v3-tools", "v3-lang", "v3-adv"], [r["cls"] for r in m["rows"]]
    by = {r["cls"]: r["text"].replace("?", "").strip() for r in m["rows"]}
    assert [r["text"] for r in m["rows"][:3]] == ["Chat", "Overview", "Open the old page"], m["rows"]   # the last row of Screens opens the old page
    assert [r["id"] for r in m["rows"][:3]] == ["v3-go-chat", "v3-go-overview", "v3-go-old"], m["rows"]
    assert by["v3-color"].startswith("Color mode") and by["v3-tools"] == "Thinking & tool calls" and by["v3-lang"].startswith("Language") and by["v3-adv"] == "Advanced", by
    tops = [r["t"] for r in m["rows"]]
    assert tops == sorted(tops) and len(set(tops)) == len(tops), "one row under the other, in the order named"
    assert m["version"] == [VERSION] and m["rows"][-1]["b"] <= browser.evaluate("document.getElementById('v3-version').getBoundingClientRect().top") + 0.5, m
    assert m["session"] is False and m["tabs"] is False, "the session's facts and the Chat / Terminal switch are not drawn"
    assert m["searchInMenu"] is True and m["searchInSide"] is False, "the search box is the sidebar's own form, moved"
    # Chat is where the page is
    assert browser.evaluate("document.getElementById('v3-go-chat').getAttribute('aria-current')") == "page"


@pytest.mark.parametrize("size", SIZES)
def test_the_old_page_s_menu_is_as_it_was(served, browser, monkeypatch, size):
    menu_at(browser, served, monkeypatch, size, v3=False)
    m = browser.evaluate(ROWS)
    assert m["heads"] == ["Session", "View"] or m["heads"] == ["View"], m["heads"]
    assert m["tabs"] is True and m["searchInSide"] is True and m["searchInMenu"] is False, m
    assert browser.evaluate("document.querySelector('script[src*=\"v3\"]') === null && !document.getElementById('v3-advanced')")


@pytest.mark.parametrize("scheme", SCHEMES)
def test_at_390_the_menu_fits_the_window_and_every_row_and_control_is_44_px_high(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    m = browser.evaluate(ROWS)
    assert m["menu"]["l"] >= 0 and m["menu"]["r"] <= m["w"] and m["menu"]["b"] <= m["h"] and m["scrollW"] <= m["w"], m["menu"]
    short = [r for r in m["rows"] if r["h"] < 43.9]
    assert not short, short
    small = [c for c in m["controls"] if c["tag"] in ("a", "button") and c["h"] < 43.9]
    assert not small, small
    search = [c for c in m["controls"] if c["id"] in ("side-q", "side-search")]
    assert search and all(c["h"] >= 43.9 for c in search), search
    assert all(c["h"] >= 43.9 for c in m["controls"] if c["tag"] == "label"), [c for c in m["controls"] if c["tag"] == "label"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_in_a_window_500_px_high_the_menu_scrolls_inside_itself(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 500, "deviceScaleFactor": 1, "mobile": True})
    assert wait_for(browser, "innerHeight === 500", 10.0)
    time.sleep(0.3)
    m = browser.evaluate(ROWS)
    assert m["menu"]["b"] <= 500 and m["menu"]["oy"] in ("auto", "scroll") and m["menu"]["sh"] > m["menu"]["ch"], m["menu"]
    last = browser.evaluate("(() => { const m = document.getElementById('top-tools'); m.scrollTop = m.scrollHeight; const a = document.querySelector('#v3-sec-advanced .v3-adv').getBoundingClientRect(); return [a.top, a.bottom, innerHeight]; })()")
    assert 0 <= last[0] and last[1] <= last[2], last


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_colours_of_what_is_new_are_set_for_the_scheme(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    click(browser, ".v3-tip-btn")
    got = browser.evaluate("""(() => { const s = (e, p) => getComputedStyle(e)[p], t = document.getElementById('v3-tip'), q = document.querySelector('.v3-tip-q'),
      on = document.querySelector('.v3-seg-btn[aria-pressed=true]'), sw = document.getElementById('v3-advanced');
      return { tip: [s(t, 'backgroundColor'), s(t, 'color')], q: s(q, 'borderTopColor'), seg: [s(on, 'backgroundColor'), s(on, 'color')], sw: s(sw, 'backgroundColor'), menu: s(document.getElementById('top-tools'), 'backgroundColor') }; })()""")
    rgb = lambda c: [float(x) for x in re.findall(r"[\d.]+", c)[:3]]  # noqa: E731
    lum = lambda c: sum(rgb(c)) / 3  # noqa: E731
    assert all(c.startswith("rgb") and "0, 0, 0, 0" not in c for c in [got["tip"][0], got["tip"][1], got["seg"][0], got["seg"][1], got["sw"], got["q"]]), got
    # the box stands out of the menu: a light box over a dark menu and the other way round
    assert abs(lum(got["tip"][0]) - lum(got["menu"])) > 60 and abs(lum(got["tip"][0]) - lum(got["tip"][1])) > 120, got
    assert abs(lum(got["seg"][0]) - lum(got["seg"][1])) > 120, got


# ── the switch ───────────────────────────────────────────────────────────────
def prefs_of(served) -> dict:
    with urllib.request.urlopen(served["url"] + "/api/prefs", timeout=10) as r:   # a client that never saw the page: another device
        return json.loads(r.read())


@pytest.mark.parametrize("size", SIZES)
def test_the_advanced_switch_is_off_saves_on_the_server_and_is_there_after_a_reload_and_for_another_device(served, browser, monkeypatch, size):
    menu_at(browser, served, monkeypatch, size)
    assert prefs_of(served)["v3Advanced"] is False and browser.evaluate("document.getElementById('v3-advanced').checked") is False
    assert browser.evaluate("document.getElementById('v3-advanced').getAttribute('role')") == "switch"
    before = browser.evaluate(ROWS)["ids"]
    click(browser, "#v3-advanced")
    assert wait_for(browser, "document.getElementById('v3-advanced').checked === true", 5.0)
    end = time.time() + 10
    while time.time() < end and prefs_of(served)["v3Advanced"] is not True:
        time.sleep(0.1)
    assert prefs_of(served)["v3Advanced"] is True, "saved on the server"
    assert json.loads((served["settings"].state_dir / "prefs.json").read_text())["v3Advanced"] is True
    # the switch now brings back what Advanced holds (v3-advanced.js GATE): the session's facts above the groups and the Fleet tools group after Advanced; nothing else moves
    assert browser.evaluate(ROWS)["ids"] == ["menu-session", *before[:-1], "v3-sec-fleet", before[-1]], "with Advanced on the menu gains the session's facts and the Fleet tools group"
    browser.evaluate("window.__stale = true; location.reload(); ''")
    browser.wait_ready(f"{CHAT_READY} && !window.__stale")
    assert wait_for(browser, "state.prefs.v3Advanced === true", 10.0), "a saved value is in the page after the reload"
    open_menu(browser)
    assert browser.evaluate("document.getElementById('v3-advanced').checked") is True
    click(browser, "#v3-advanced")   # and off again
    end = time.time() + 10
    while time.time() < end and prefs_of(served)["v3Advanced"] is not False:
        time.sleep(0.1)
    assert prefs_of(served)["v3Advanced"] is False and browser.evaluate("document.getElementById('v3-advanced').checked") is False


def test_a_value_saved_before_the_page_opens_shows_in_the_switch(served, browser, monkeypatch):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=b'{"v3Advanced": true}', method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()
    menu_at(browser, served, monkeypatch, PHONE)
    assert wait_for(browser, "document.getElementById('v3-advanced').checked === true", 5.0), browser.evaluate("JSON.stringify(state.prefs)")


# ── search ───────────────────────────────────────────────────────────────────
def ctrl_k(browser) -> None:
    browser.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "k", "code": "KeyK", "windowsVirtualKeyCode": 75, "modifiers": 2})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "k", "code": "KeyK", "windowsVirtualKeyCode": 75, "modifiers": 2})


@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="desktop")])
def test_ctrl_k_and_slash_put_the_cursor_in_the_box_inside_the_open_menu_and_enter_opens_the_search_view(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/v3/chat", size, doc=api_chat())
    assert wait_for(browser, STRIP_UP, 15.0)
    assert not browser.evaluate(IS_OPEN)
    ctrl_k(browser)
    assert wait_for(browser, f"{IS_OPEN} && document.activeElement && document.activeElement.id === 'side-q'", 5.0), browser.evaluate("document.activeElement && document.activeElement.id")
    assert browser.evaluate("document.getElementById('top-tools').contains(document.activeElement) && !document.body.classList.contains('side-open')")
    key(browser, "Escape", "Escape", 27)   # the box lets go first, the page's own Escape then closes the menu
    assert wait_for(browser, f"!{IS_OPEN}", 5.0)
    browser.evaluate("document.activeElement && document.activeElement.blur(); ''")
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "/", "code": "Slash", "text": "/", "windowsVirtualKeyCode": 191})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "/", "code": "Slash", "windowsVirtualKeyCode": 191})
    assert wait_for(browser, f"{IS_OPEN} && document.activeElement.id === 'side-q'", 5.0)
    assert browser.evaluate("document.getElementById('side-q').value") == "", "the slash opens the box, it is not typed into it"
    browser.send("Input.insertText", {"text": "budget"})
    enter(browser)
    assert wait_for(browser, "SalaAddress.here().startsWith('#search') && location.pathname.includes('/v3/search')", 10.0), browser.evaluate("[location.href, SalaAddress.here()]")
    assert browser.evaluate("location.search.includes('budget') || decodeURIComponent(location.href).includes('budget')")
    assert wait_for(browser, f"!{IS_OPEN}", 5.0), "the menu closes behind the search"


# ── the tooltips ─────────────────────────────────────────────────────────────
TIPS = "[...document.querySelectorAll('#top-tools .v3-tip-btn')]"


def tip_state(browser) -> dict:
    return browser.evaluate("""(() => { const t = document.getElementById('v3-tip'), b = t.getBoundingClientRect(), on = [...document.querySelectorAll('.v3-tip-btn')].filter((x) => x.getAttribute('aria-expanded') === 'true');
      const shown = t.getClientRects().length > 0;
      return { shown, hidden: t.hidden, text: t.textContent, b: { l: b.left, r: b.right, t: b.top, b: b.bottom }, open: on.map((x) => x.dataset.tip), w: innerWidth, h: innerHeight,
               menu: document.body.classList.contains('top-menu-open') }; })()""")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_every_tooltip_opens_on_a_click_and_closes_on_a_second_click_a_click_outside_and_escape_and_never_on_a_hover(served, browser, monkeypatch, size, scheme):
    menu_at(browser, served, monkeypatch, size, scheme)
    keys = browser.evaluate(f"{TIPS}.map((b) => b.dataset.tip)")
    assert keys == ["ui.side.searchTip", "v3.menu.colorTip", "ui.hdr.toolsTip", "v3.menu.advancedTip"], keys
    assert browser.evaluate(f"{TIPS}.every((b) => b.getAttribute('aria-expanded') === 'false' && b.getAttribute('aria-controls') === 'v3-tip' && !!b.getAttribute('aria-label'))")
    assert not browser.evaluate("document.querySelector('#top-tools [title]')"), "no native title tip in the menu"
    for i, k in enumerate(keys):
        sel = f".v3-tip-btn[data-tip='{k}']"
        words = browser.evaluate(f"SalaI18n.t({k!r})")
        # a hover alone: the mouse over the button, the page told of it, nothing opens
        x, y = center(browser, sel)
        mouse(browser, "mouseMoved", x, y)
        browser.evaluate(f"(() => {{ const b = document.querySelector({sel!r}); for (const t of ['mouseover', 'mouseenter', 'pointerover', 'pointerenter', 'mousemove']) b.dispatchEvent(new MouseEvent(t, {{ bubbles: true }})); }})(); ''")
        time.sleep(0.3)
        s = tip_state(browser)
        assert s["shown"] is False and s["open"] == [], (k, s)
        assert words not in browser.evaluate("document.getElementById('top-tools').innerText"), "no explanation inline"
        # a click opens it, in the window, in the table's words
        click(browser, sel)
        s = tip_state(browser)
        assert s["shown"] and s["open"] == [k] and s["text"] == words and s["menu"], (k, s)
        assert 0 <= s["b"]["l"] and s["b"]["r"] <= s["w"] and 0 <= s["b"]["t"] and s["b"]["b"] <= s["h"], s
        # a second click closes it
        click(browser, sel)
        s = tip_state(browser)
        assert s["shown"] is False and s["open"] == [] and s["menu"], (k, s)
        # a click outside closes it (the menu too: that is the page's own)
        click(browser, sel)
        assert tip_state(browser)["shown"]
        click_at(browser, browser.evaluate("innerWidth / 2"), browser.evaluate("innerHeight") - 6)   # the page's foot, the composer's edge, under the menu
        s = tip_state(browser)
        assert s["shown"] is False and s["open"] == [], (k, s)
        open_menu(browser)
        # Escape closes the box and leaves the menu open
        click(browser, sel)
        assert tip_state(browser)["shown"]
        key(browser, "Escape", "Escape", 27)
        s = tip_state(browser)
        assert s["shown"] is False and s["open"] == [] and s["menu"] is True, (k, s)
        assert browser.evaluate(f"document.activeElement === document.querySelector({sel!r})"), "the focus is back on its button"
    # a second Escape is the page's own: the menu closes
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, f"!{IS_OPEN}", 5.0)


def test_opening_one_tooltip_closes_the_other_and_the_menu_closing_closes_the_box(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    click(browser, ".v3-tip-btn[data-tip='v3.menu.colorTip']")
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    s = tip_state(browser)
    assert s["open"] == ["v3.menu.advancedTip"] and s["shown"], s
    click(browser, "#top-menu-btn")
    assert wait_for(browser, f"!{IS_OPEN}", 5.0)
    s = tip_state(browser)
    assert s["shown"] is False and s["open"] == [], s


# ── language and colour ──────────────────────────────────────────────────────
def test_the_language_switch_words_the_menu_at_once_with_no_reload(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    browser.evaluate("window.__same = true; ''")
    heads = lambda: browser.evaluate("[...document.querySelectorAll('#top-tools h3.menu-head')].filter((h) => h.getClientRects().length).map((h) => h.textContent)")  # noqa: E731
    assert heads()[0] == "Screens"
    click(browser, ".side-lang [data-lang='ko']")
    assert wait_for(browser, "document.documentElement.lang === 'ko'", 5.0)
    want = browser.evaluate("['v3.menu.screens', 'common.search', 'ui.hdr.view', 'v3.menu.settings', 'v3.menu.advanced'].map((k) => SalaI18n.t(k))")
    assert heads() == want and want[0] != "Screens", want
    assert browser.evaluate("window.__same === true && document.getElementById('v3-go-overview').textContent === SalaI18n.t('common.overview')"), "no reload, the links worded again"
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    assert tip_state(browser)["text"] == browser.evaluate("SalaI18n.t('v3.menu.advancedTip')")
    click(browser, ".side-lang [data-lang='en']")
    assert wait_for(browser, "document.documentElement.lang === 'en' && document.getElementById('v3-h-screens').textContent === 'Screens'", 5.0)
    assert tip_state(browser)["text"] == "Shows the tools for running several sessions. It is saved on the server, so every device you use follows it."


def test_color_mode_sets_the_page_s_theme_and_keeps_it_across_a_reload(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE, "light")
    bg = lambda: browser.evaluate("getComputedStyle(document.body).backgroundColor")  # noqa: E731
    light = bg()
    assert browser.evaluate("document.documentElement.getAttribute('data-theme')") is None
    assert browser.evaluate("[...document.querySelectorAll('.v3-seg-btn')].map((b) => b.textContent + ':' + b.getAttribute('aria-pressed'))") == ["Auto:true", "Light:false", "Dark:false"]
    click(browser, ".v3-seg-btn[data-mode='dark']")
    assert wait_for(browser, "document.documentElement.getAttribute('data-theme') === 'dark'", 5.0)
    assert bg() != light, "the page took the dark colours in a light scheme"
    browser.evaluate("window.__stale = true; location.reload(); ''")
    browser.wait_ready(f"{CHAT_READY} && !window.__stale")
    assert browser.evaluate("document.documentElement.getAttribute('data-theme')") == "dark" and bg() != light
    open_menu(browser)
    assert browser.evaluate("document.querySelector('.v3-seg-btn[data-mode=dark]').getAttribute('aria-pressed')") == "true"
    click(browser, ".v3-seg-btn[data-mode='']")
    assert wait_for(browser, "document.documentElement.getAttribute('data-theme') === null", 5.0) and bg() == light


def test_a_screen_row_opens_its_view_in_place_and_closes_the_menu(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    browser.evaluate("window.__same = true; ''")
    click(browser, "#v3-go-overview")
    assert wait_for(browser, "document.body.classList.contains('overview-open') && location.pathname.endsWith('/v3/overview')", 10.0), browser.evaluate("location.href")
    assert wait_for(browser, f"!{IS_OPEN}", 5.0) and browser.evaluate("window.__same") is True
    open_menu(browser)
    assert browser.evaluate("document.getElementById('v3-go-overview').getAttribute('aria-current')") == "page"
    click(browser, "#v3-go-chat")
    assert wait_for(browser, "!document.body.classList.contains('overview-open') && document.getElementById('chat-pane').getClientRects().length > 0", 10.0), browser.evaluate("location.href")
    assert browser.evaluate("window.__same") is True


# ── the cost ─────────────────────────────────────────────────────────────────
OPEN_TIME = """(async () => { const frame = () => new Promise((r) => requestAnimationFrame(() => r())), out = [], btn = document.getElementById('top-menu-btn'), menu = document.getElementById('top-tools');
  for (let i = 0; i < 10; i++) {
    if (document.body.classList.contains('top-menu-open')) { setTopMenu(false); await frame(); await frame(); await new Promise((r) => setTimeout(r, 60)); }
    const t0 = performance.now(); btn.click();
    await frame(); menu.getBoundingClientRect(); await frame();
    out.push(performance.now() - t0);
  }
  return out; })()"""
COUNT = "performance.getEntriesByType('resource').length"


def median_open(browser, served, monkeypatch, size, v3) -> float:
    open_at(browser, served, monkeypatch, ("/v3/chat" if v3 else f"/s/{NAME}"), size, doc=api_chat())
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane") if v3 else time.sleep(1.5)
    times = browser.evaluate(OPEN_TIME)
    return statistics.median(times)


@pytest.mark.parametrize("size", SIZES)
def test_opening_the_menu_takes_at_most_one_frame_more_than_at_the_root_and_costs_no_request(served, browser, monkeypatch, size):
    old = median_open(browser, served, monkeypatch, size, False)
    new = median_open(browser, served, monkeypatch, size, True)
    print(f"menu open, median of 10 (ms): / {old:.1f}  /v3 {new:.1f}")
    assert new <= old + 16.7, (old, new)
    # open, open a tooltip, type in the box, close: no request goes out
    steady(browser, "#chat-pane")
    time.sleep(1.0)
    n = browser.evaluate(COUNT)
    open_menu(browser)
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    browser.evaluate("document.getElementById('side-q').focus(); ''")
    browser.send("Input.insertText", {"text": "abc"})
    key(browser, "Escape", "Escape", 27)
    key(browser, "Escape", "Escape", 27)
    time.sleep(0.5)
    assert browser.evaluate(COUNT) == n, "the menu asked for nothing"
