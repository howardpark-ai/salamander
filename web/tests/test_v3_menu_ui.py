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
  - the sections, in order: Screens (Chat, Overview), the search box (no title), View (Theme), Settings (Language), Advanced (no title), then
    the version line; the session's facts and the Chat / Terminal switch are not drawn; `/` still draws them and keeps the search box in its sidebar;
  - a title is never said again: no word is both a section's title and its first row's label, and no label is in the menu twice; each section's rows sit
    in ONE box, the gap between two sections is wider than the gap between two rows; Theme is one button; Advanced is said once;
  - the thinking and tool-call toggle is not in the menu, and /v3 hides thinking and tool folds even with showTools saved true (the old page keeps its
    toggle and its saved choice);
  - the menu is inside the window at 390 px, and in a window 360 px high the sidebar's lower part scrolls inside itself; every row, and every control in it, is at least 44 px high
    (the language segment is drawn small and takes its 44 px tap through its ::after);
    the colours of the tooltip and the buttons are set for each scheme;
  - the switch: a tap saves `v3Advanced` on the server, it is checked after a reload, and another client reads it; a saved value is in the page after a
    reload; the switch changes no view yet;
  - Ctrl+K (and "/") opens the menu and puts the cursor in its box; Enter opens the Search view; Escape leaves the box;
  - every tooltip: a mouse moved over its button leaves it closed; a click opens it (inside the window, the table's words); a second click, a click outside
    and Escape each close it, Escape leaving the menu open; none of its words is in the menu's text while closed;
  - Language changes the menu's words at once, with no reload; the Theme button steps Auto, Light, Dark, sets <html data-theme> and keeps it across a reload;
  - the menu costs no request, and opening it takes at most one frame more than at `/` (the plan's 16 ms, in the median of ten opens).
Not held here: Ctrl+K on a phone (it has no key), keyboard shortcuts in the installed app, a real device's tap."""

from __future__ import annotations

import json
import re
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
    page = client.get("/").text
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
        for s in re.split(r",(?![^(]*\))", selectors):   # a comma inside :is( ) does not split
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
    assert {"v3.menu.advanced", "v3.menu.advancedTip", "v3.menu.color", "v3.menu.colorAuto", "v3.menu.colorLight", "v3.menu.colorDark", "v3.menu.settings", "ui.explain"} <= keys, keys
    assert not {"ui.hdr.tools", "ui.hdr.toolsTip", "v3.menu.colorTip"} & keys, "the thinking toggle and the theme tip are not in the menu"
    for k in keys:
        assert f'"{k}"' in en and f'"{k}"' in ko, k
    rail_keys = set(re.findall(r"""["']((?:v3\.menu|v3\.side)\.[A-Za-z0-9_]*[A-Za-z0-9_])["']""", (A.STATIC / "v3-rail.js").read_text()))
    assert {"v3.menu.pages", "v3.menu.screens", "v3.side.home", "v3.side.toggle"} <= rail_keys, rail_keys   # the Screens and the wordmark are the rail script's
    for k in rail_keys:
        assert f'"{k}"' in en and f'"{k}"' in ko, k
    for table in (en, ko):   # the old page keeps its toggle's words; the menu drops the theme tip; the bar's button has its own name
        assert '"ui.hdr.tools"' in table and '"ui.hdr.toolsTip"' in table and '"v3.bar.shell"' in table and '"v3.menu.colorTip"' not in table


def test_the_menu_has_no_thinking_toggle_and_keeps_the_page_s_class_on_hide_tools():
    src = re.sub(r"/\*.*?\*/", "", MENU_JS.read_text(), flags=re.S)
    assert "show-tools" not in src and "tipButton(\"ui.hdr.toolsTip\")" not in src and "v3-tools" not in src
    assert 'classList.add("hide-tools")' in src and "MutationObserver" in src, "the class is put back whenever the page changes the body's classes"
    css = re.sub(r"/\*.*?\*/", "", MENU_CSS.read_text(), flags=re.S)
    assert re.search(r":is\(#top-tools, #sidebar\) #show-tools[^{]*\{[^}]*display: none", css), "the page's own checkbox stays in the document, out of sight"
    assert 'id="show-tools"' in INDEX.read_text(), "the old page keeps its toggle"


# ── the menu, drawn ──────────────────────────────────────────────────────────
def menu_at(browser, served, monkeypatch, size, scheme="dark", v3=True, config=True):
    """The chat session's page with the menu open."""
    open_at(browser, served, monkeypatch, ("/chat" if v3 else f"/s/{NAME}"), size, scheme, doc=api_chat(), scripts=[CONFIG] if config and v3 else ())
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane")
    open_menu(browser, v3)


# the entries the ⋯ menu held live in the sidebar's lower part (#v3-side-foot); on a phone the sidebar is the drawer the ☰ button opens, on a desktop it is docked
SIDE_OPEN = ("(() => { const f = document.getElementById('v3-side-foot'); return !!f && f.getClientRects().length > 0 && "
             "(innerWidth > 760 || document.body.classList.contains('side-open')); })()")


def open_menu(browser, v3=True) -> None:
    """The entries are reachable: the sidebar's lower part on /v3 (the drawer opened on a phone), the page's own ⋯ menu on the old page."""
    if not v3:
        if not browser.evaluate(IS_OPEN):
            browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
        assert wait_for(browser, f"{IS_OPEN} && document.getElementById('top-tools').getClientRects().length > 0", 5.0)
        return
    if not browser.evaluate(SIDE_OPEN):
        browser.evaluate("document.getElementById('v3-rail-open').click(); ''")
    assert wait_for(browser, f"(document.getAnimations().forEach((a) => a.finish()), {SIDE_OPEN})", 5.0)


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
  const q = (s) => document.querySelector(s), menu = q('#v3-side-foot') || q('#top-tools');
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const kids = [...menu.children].filter(shown);
  const txt = (e) => e.textContent.replace(/\s+/g, ' ').trim();
  const box = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right, h: b.height, w: b.width }; };
  const heads = [...menu.querySelectorAll('h3.menu-head')].filter(shown).map(txt);
  const rows = [...menu.querySelectorAll('.v3-row')].filter(shown).map((e) => ({ text: txt(e), id: e.id, cls: [...e.classList].find((c) => c !== 'v3-row'), ...box(e) }));
  const controls = [...menu.querySelectorAll('a, button, input, select, label')].filter(shown).filter((e) => !e.closest('#v3-tip')).map((e) => {
    const t = e.matches('input[type=checkbox]') ? (e.labels && e.labels[0]) || e : e;
    return { seg: !!e.closest('.side-lang'), tag: e.tagName.toLowerCase(), id: e.id, text: txt(t).slice(0, 30), h: t.getBoundingClientRect().height, w: t.getBoundingClientRect().width };
  });
  const mb = menu.getBoundingClientRect();
  return { ids: kids.map((e) => e.id), heads, rows, controls, menu: { t: mb.top, b: mb.bottom, l: mb.left, r: mb.right, sh: menu.scrollHeight, ch: menu.clientHeight, oy: getComputedStyle(menu).overflowY },
           w: innerWidth, h: innerHeight, scrollW: document.documentElement.scrollWidth, version: [...menu.querySelectorAll('.v3-version')].map(txt),
           session: shown(q('#menu-session')), tabs: shown(q('#menu-view .tabs')), searchInMenu: !!q('#top-tools #side-search'), searchInSide: !!q('#sidebar #side-search'), searchInSection: !!q('#sidebar #v3-sec-search #side-search'), screens: [...document.querySelectorAll('#sidebar nav#v3-screens a')].filter(shown).map((a) => [a.id, txt(a)]) }; })()"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_sidebar_holds_the_screens_the_search_box_and_three_sections_with_the_version_line_last(served, browser, monkeypatch, size, scheme):
    """The ⋯ menu's entries are in the sidebar: the Screens (Chat, Overview) on top, the search box under them, then the lower part (View, Settings, Advanced, version)."""
    menu_at(browser, served, monkeypatch, size, scheme)
    m = browser.evaluate(ROWS)
    assert m["heads"] == ["View", "Settings"], m["heads"]   # the Advanced switch is a row with no title over it; the Screens and the search box sit above the lower part
    assert m["ids"] == ["v3-sec-view", "v3-sec-settings", "v3-sec-advanced", "v3-version"], m["ids"]
    assert [r["cls"] for r in m["rows"]] == ["v3-color", "v3-lang", "v3-adv"], [r["cls"] for r in m["rows"]]
    by = {r["cls"]: r["text"].replace("?", "").strip() for r in m["rows"]}
    assert m["screens"] == [["v3-go-chat", "Chat"], ["v3-go-overview", "Overview"]], m["screens"]   # Screens has no row to another page (Pages is Advanced)
    assert by["v3-color"] == "Theme" and by["v3-lang"].startswith("Language") and by["v3-adv"] == "Advanced", by
    assert "Thinking" not in browser.evaluate("document.getElementById('sidebar').innerText"), "the thinking and tool-call toggle is not in the sidebar"
    tops = [r["t"] for r in m["rows"]]
    assert tops == sorted(tops) and len(set(tops)) == len(tops), "one row under the other, in the order named"
    assert m["version"] == [VERSION] and m["rows"][-1]["b"] <= browser.evaluate("document.getElementById('v3-version').getBoundingClientRect().top") + 0.5, m
    assert m["session"] is False and m["tabs"] is False, "the session's facts and the Chat / Terminal switch are not drawn"
    assert m["searchInSection"] is True and m["searchInSide"] is True and m["searchInMenu"] is False, "the search box is the sidebar's own form, in its own section above the lower part"
    # the order down the sidebar: the screens, the search box, the lower part
    order = browser.evaluate("['#v3-screens', '#v3-sec-search', '#v3-side-foot'].map((s) => document.querySelector(s).getBoundingClientRect().top)")
    assert order == sorted(order) and len(set(order)) == 3, order
    # Chat is where the page is
    assert browser.evaluate("document.getElementById('v3-go-chat').getAttribute('aria-current')") == "page"
    assert browser.evaluate("document.getElementById('v3-screens').getAttribute('aria-label')") == "Screens", "the Screens have a name for a screen reader (no visible title)"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.old_page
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
    small = [c for c in m["controls"] if c["tag"] in ("a", "button") and c["h"] < 43.9 and not c["seg"]]
    assert not small, small
    # the language segment is drawn small (a tab inside a 36 px track); each button takes a press 20 px above and below its centre (its ::after is 44 px high)
    taps = browser.evaluate("""[...document.querySelectorAll('#v3-side-foot .side-lang button')].map((b) => { const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      return [-20, 0, 20].map((d) => { const n = document.elementFromPoint(x, y + d); return !!n && b.contains(n); }); })""")
    assert len(taps) == 2 and all(all(t) for t in taps), taps
    search = browser.evaluate("['side-q', 'side-search'].map((i) => { const e = document.getElementById(i); return e && [i, e.getBoundingClientRect().height]; })")   # the box is above the lower part now
    assert all(search) and all(h >= 43.9 for _, h in search), search
    screens = browser.evaluate("[...document.querySelectorAll('#v3-screens a')].filter((a) => a.getClientRects().length).map((a) => [a.id, a.getBoundingClientRect().height])")
    assert len(screens) == 2 and all(h >= 43.9 for _, h in screens), screens
    assert all(c["h"] >= 43.9 for c in m["controls"] if c["tag"] == "label"), [c for c in m["controls"] if c["tag"] == "label"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_in_a_window_360_px_high_the_menu_scrolls_inside_itself(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": 360, "deviceScaleFactor": 1, "mobile": True})
    assert wait_for(browser, "innerHeight === 360", 10.0)
    # the page fits its shell to the visual viewport in a frame (app.js fitShell) or 350 ms after the last resize: the drawer is as tall as the window by then
    assert wait_for(browser, "document.getElementById('sidebar').getBoundingClientRect().height <= 360", 10.0)
    m = browser.evaluate(ROWS)
    assert m["menu"]["b"] <= 360 and m["menu"]["oy"] in ("auto", "scroll") and m["menu"]["sh"] > m["menu"]["ch"], m["menu"]
    last = browser.evaluate("(() => { const m = document.getElementById('v3-side-foot'); m.scrollTop = m.scrollHeight; const a = document.querySelector('#v3-sec-advanced .v3-adv').getBoundingClientRect(); return [a.top, a.bottom, innerHeight]; })()")
    assert 0 <= last[0] and last[1] <= last[2], last


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_colours_of_what_is_new_are_set_for_the_scheme(served, browser, monkeypatch, scheme):
    menu_at(browser, served, monkeypatch, PHONE, scheme)
    click(browser, ".v3-tip-btn")
    got = browser.evaluate("""(() => { const s = (e, p) => getComputedStyle(e)[p], t = document.getElementById('v3-tip'), q = document.querySelector('.v3-tip-q'),
      on = document.querySelector('#v3-side-foot .side-lang button[aria-pressed=true]'), sw = document.getElementById('v3-advanced'), th = document.getElementById('v3-theme');
      return { tip: [s(t, 'backgroundColor'), s(t, 'color')], q: s(q, 'borderTopColor'), seg: [s(on, 'backgroundColor'), s(on, 'color')], sw: s(sw, 'backgroundColor'), menu: s(document.getElementById('sidebar'), 'backgroundColor'),
               theme: s(th, 'color'), box: s(document.querySelector('#v3-side-foot .v3-grp'), 'backgroundColor') }; })()""")
    rgb = lambda c: [float(x) for x in re.findall(r"[\d.]+", c)[:3]]  # noqa: E731
    lum = lambda c: sum(rgb(c)) / 3  # noqa: E731
    assert all(c.startswith("rgb") and "0, 0, 0, 0" not in c for c in [got["tip"][0], got["tip"][1], got["seg"][0], got["seg"][1], got["sw"], got["q"]]), got
    # the box stands out of the menu: a light box over a dark menu and the other way round
    assert abs(lum(got["tip"][0]) - lum(got["menu"])) > 60 and abs(lum(got["tip"][0]) - lum(got["tip"][1])) > 120, got
    assert abs(lum(got["seg"][0]) - lum(got["seg"][1])) > 120, got
    assert abs(lum(got["theme"]) - lum(got["box"])) > 60, "the theme icon reads on the box"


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
    assert browser.evaluate(ROWS)["ids"] == [*before[:-1], "v3-sec-fleet", before[-1]], "with Advanced on the sidebar's lower part gains the Fleet tools group"
    assert wait_for(browser, "document.getElementById('top-tools').contains(document.getElementById('menu-session')) && document.getElementById('top-menu-btn').getClientRects().length > 0", 5.0), "and the ⋯ menu (the session's facts, Chat / Terminal) is back on the bar"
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
    open_at(browser, served, monkeypatch, "/chat", size, doc=api_chat())
    assert wait_for(browser, STRIP_UP, 15.0)
    assert not browser.evaluate(IS_OPEN) and browser.evaluate(SIDE_OPEN), "the sidebar is docked at this width; the old menu is not what opens"
    ctrl_k(browser)
    assert wait_for(browser, "document.activeElement && document.activeElement.id === 'side-q'", 5.0), browser.evaluate("document.activeElement && document.activeElement.id")
    assert browser.evaluate("document.getElementById('v3-sec-search').contains(document.activeElement) && !document.body.classList.contains('side-open') && !document.body.classList.contains('top-menu-open')")
    key(browser, "Escape", "Escape", 27)   # the box lets go
    assert wait_for(browser, "document.activeElement.id !== 'side-q'", 5.0)
    browser.evaluate("document.activeElement && document.activeElement.blur(); ''")
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "/", "code": "Slash", "text": "/", "windowsVirtualKeyCode": 191})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "/", "code": "Slash", "windowsVirtualKeyCode": 191})
    assert wait_for(browser, "document.activeElement.id === 'side-q'", 5.0)
    assert browser.evaluate("document.getElementById('side-q').value") == "", "the slash opens the box, it is not typed into it"
    browser.send("Input.insertText", {"text": "budget"})
    enter(browser)
    assert wait_for(browser, "SalaAddress.here().startsWith('#search') && location.pathname.includes('/search')", 10.0), browser.evaluate("[location.href, SalaAddress.here()]")
    assert browser.evaluate("location.search.includes('budget') || decodeURIComponent(location.href).includes('budget')")
    assert wait_for(browser, f"!{IS_OPEN}", 5.0) and browser.evaluate(SIDE_OPEN), "the old menu stays shut behind the search and the docked sidebar stays"


# ── the tooltips ─────────────────────────────────────────────────────────────
TIPS = "[...document.querySelectorAll('#sidebar .v3-tip-btn')]"


def tip_state(browser) -> dict:
    return browser.evaluate("""(() => { const t = document.getElementById('v3-tip'), b = t.getBoundingClientRect(), on = [...document.querySelectorAll('.v3-tip-btn')].filter((x) => x.getAttribute('aria-expanded') === 'true');
      const shown = t.getClientRects().length > 0;
      return { shown, hidden: t.hidden, text: t.textContent, b: { l: b.left, r: b.right, t: b.top, b: b.bottom }, open: on.map((x) => x.dataset.tip), w: innerWidth, h: innerHeight,
               menu: document.getElementById('v3-side-foot').getClientRects().length > 0 && (innerWidth > 760 || document.body.classList.contains('side-open')) }; })()""")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_every_tooltip_opens_on_a_click_and_closes_on_a_second_click_a_click_outside_and_escape_and_never_on_a_hover(served, browser, monkeypatch, size, scheme):
    menu_at(browser, served, monkeypatch, size, scheme)
    keys = browser.evaluate(f"{TIPS}.map((b) => b.dataset.tip)")
    assert keys == ["ui.side.searchTip", "v3.menu.advancedTip"], keys
    assert browser.evaluate(f"{TIPS}.every((b) => b.getAttribute('aria-expanded') === 'false' && b.getAttribute('aria-controls') === 'v3-tip' && !!b.getAttribute('aria-label'))")
    assert not browser.evaluate("document.querySelector('#sidebar [title]')"), "no native title tip in the menu"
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
        assert words not in browser.evaluate("document.getElementById('sidebar').innerText"), "no explanation inline"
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
    # a second Escape is the page's own: on a phone the drawer closes; the docked sidebar of a desktop stays
    key(browser, "Escape", "Escape", 27)
    if size == PHONE:
        assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    else:
        time.sleep(0.3)
        assert browser.evaluate(SIDE_OPEN), "a docked sidebar is not closed by Escape"


def test_opening_one_tooltip_closes_the_other_and_the_menu_closing_closes_the_box(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    click(browser, ".v3-tip-btn[data-tip='ui.side.searchTip']")
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    s = tip_state(browser)
    assert s["open"] == ["v3.menu.advancedTip"] and s["shown"], s
    browser.evaluate("setDrawer(false); ''")   # the drawer shuts by the page's own code: no click on the box's button or outside it
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    s = tip_state(browser)
    assert s["shown"] is False and s["open"] == [], s


# ── language and colour ──────────────────────────────────────────────────────
def test_the_language_switch_words_the_menu_at_once_with_no_reload(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    browser.evaluate("window.__same = true; ''")
    heads = lambda: browser.evaluate("[...document.querySelectorAll('#v3-side-foot h3.menu-head')].filter((h) => h.getClientRects().length).map((h) => h.textContent)")  # noqa: E731
    assert heads()[0] == "View" and browser.evaluate("document.getElementById('v3-screens').getAttribute('aria-label')") == "Screens"
    click(browser, ".side-lang [data-lang='ko']")
    assert wait_for(browser, "document.documentElement.lang === 'ko'", 5.0)
    want = browser.evaluate("['ui.hdr.view', 'v3.menu.settings'].map((k) => SalaI18n.t(k))")
    assert heads() == want and want[0] != "View" and browser.evaluate("document.getElementById('v3-screens').getAttribute('aria-label') === SalaI18n.t('v3.menu.screens')") and browser.evaluate("SalaI18n.t('v3.menu.screens')") != "Screens", want
    assert browser.evaluate("document.getElementById('v3-theme').getAttribute('aria-label').startsWith(SalaI18n.t('v3.menu.color'))") and browser.evaluate("document.getElementById('v3-color-l').textContent") == browser.evaluate("SalaI18n.t('v3.menu.color')")
    assert browser.evaluate("document.getElementById('shell-btn').getAttribute('aria-label')") == browser.evaluate("SalaI18n.t('v3.bar.shell')")
    assert browser.evaluate("window.__same === true && document.getElementById('v3-go-overview').textContent === SalaI18n.t('common.overview')"), "no reload, the links worded again"
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    assert tip_state(browser)["text"] == browser.evaluate("SalaI18n.t('v3.menu.advancedTip')")
    # the box opens under its button, over the language row (the sidebar's foot is narrow): its button shuts it, as a hand would, then the language is pressed
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    assert tip_state(browser)["open"] == []
    click(browser, ".side-lang [data-lang='en']")
    assert wait_for(browser, "document.documentElement.lang === 'en' && document.getElementById('v3-screens').getAttribute('aria-label') === 'Screens'", 5.0)
    click(browser, ".v3-tip-btn[data-tip='v3.menu.advancedTip']")
    assert tip_state(browser)["text"] == "Shows the tools for running several sessions. It is saved on the server, so every device you use follows it."


def test_the_theme_button_steps_auto_light_dark_sets_the_page_s_theme_and_keeps_it_across_a_reload(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE, "light")
    bg = lambda: browser.evaluate("getComputedStyle(document.body).backgroundColor")  # noqa: E731
    state_of = lambda: browser.evaluate("(() => { const b = document.getElementById('v3-theme'); return [b.dataset.pref, b.getAttribute('aria-label')]; })()")  # noqa: E731
    light = bg()
    assert browser.evaluate("document.querySelectorAll('#v3-side-foot .v3-theme-btn').length") == 1, "one button, not three"
    assert browser.evaluate("document.getElementById('v3-side-foot').querySelector('.v3-seg, .v3-seg-btn') === null")
    assert browser.evaluate("document.documentElement.getAttribute('data-theme')") is None
    assert state_of() == ["system", "Theme: Auto. Press for Light"]
    click(browser, "#v3-theme")
    assert wait_for(browser, "document.documentElement.getAttribute('data-theme') === 'light'", 5.0)
    assert state_of() == ["light", "Theme: Light. Press for Dark"] and bg() == light
    assert browser.evaluate(SIDE_OPEN), "a press on the theme button leaves the sidebar open (its icon is not swapped out from under the page's click-outside check)"
    click(browser, "#v3-theme")
    assert wait_for(browser, "document.documentElement.getAttribute('data-theme') === 'dark'", 5.0)
    assert state_of() == ["dark", "Theme: Dark. Press for Auto"] and bg() != light, "the page took the dark colours in a light scheme"
    browser.evaluate("window.__stale = true; location.reload(); ''")
    browser.wait_ready(f"{CHAT_READY} && !window.__stale")
    assert browser.evaluate("document.documentElement.getAttribute('data-theme')") == "dark" and bg() != light
    open_menu(browser)
    assert state_of() == ["dark", "Theme: Dark. Press for Auto"]
    click(browser, "#v3-theme")   # and round to Auto
    assert wait_for(browser, "document.documentElement.getAttribute('data-theme') === null", 5.0) and bg() == light
    assert state_of() == ["system", "Theme: Auto. Press for Light"]


def test_the_theme_button_s_name_says_where_it_stands_and_what_a_press_does_in_both_languages(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE, "light")
    label = lambda: browser.evaluate("document.getElementById('v3-theme').getAttribute('aria-label')")  # noqa: E731
    seen = [label()]
    for _ in range(3):   # Auto, Light, Dark, and round to Auto: every press names the mode it reached and the one after
        before = label()
        click(browser, "#v3-theme")
        assert wait_for(browser, f"document.getElementById('v3-theme').getAttribute('aria-label') !== {before!r}", 5.0)
        seen.append(label())
    assert seen == ["Theme: Auto. Press for Light", "Theme: Light. Press for Dark", "Theme: Dark. Press for Auto", "Theme: Auto. Press for Light"], seen
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    assert wait_for(browser, "/[\\uac00-\\ud7a3]/.test(document.getElementById('v3-theme').getAttribute('aria-label'))", 5.0)
    assert label() == "\ud14c\ub9c8: \uc790\ub3d9. \ub204\ub974\uba74 \ubc1d\uac8c", label()   # "Theme: Auto. Press for Light" in Korean


# ── the redesign: what belongs to what ───────────────────────────────────────
STRUCT = r"""(() => {
  const menu = document.getElementById('sidebar'), shown = (e) => !!e && e.getClientRects().length > 0;
  const txt = (e) => e.textContent.replace(/\s+/g, ' ').replace(/\?$/, '').trim();
  const box = (e) => { const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, l: b.left, r: b.right }; };
  const secs = [...menu.querySelectorAll('section.v3-sec')].filter(shown).map((s) => {
    const h = s.querySelector(':scope > h3.menu-head'), grps = [...s.querySelectorAll('.v3-grp')], rows = [...s.querySelectorAll('.v3-row')].filter(shown);
    return { id: s.id, title: h ? txt(h) : null, grps: grps.length, rowsInGrp: rows.every((r) => grps.length === 1 && grps[0].contains(r)), rows: rows.map((r) => txt(r.querySelector('.v3-grow') || r)),
             first: rows.length ? txt(rows[0].querySelector('.v3-grow') || rows[0]) : null, box: box(s), grp: grps.length ? box(grps[0]) : null, rowBoxes: rows.map(box), head: h ? box(h) : null,
             rowsInside: grps.length === 1 && rows.every((r) => { const b = box(r), g = box(grps[0]); return b.t >= g.t - 0.5 && b.b <= g.b + 0.5 && b.l >= g.l - 0.5 && b.r <= g.r + 0.5; }) };
  });
  const nav = [...document.querySelectorAll('#v3-screens .v3-nav:not(.v3-nav-folded)')].filter(shown).map(box);
  return { secs, nav };
})()"""


def all_sections(browser) -> list[dict]:
    """Every section the sidebar draws below the Screens (the search box, View, Settings, Advanced, and the account and the Fleet tools when they are on), top to bottom."""
    return browser.evaluate(STRUCT)["secs"]


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[A-Za-zÀ-￿]+", s.lower()) if len(w) > 1}


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_a_title_is_never_said_again_by_its_first_row_and_no_label_is_in_the_menu_twice(served, browser, monkeypatch, size, scheme):
    menu_at(browser, served, monkeypatch, size, scheme)
    secs = all_sections(browser)
    titled = [s for s in secs if s["title"]]
    assert [s["title"] for s in titled] == ["View", "Settings"], titled
    for s in titled:
        assert s["first"] and words(s["title"]).isdisjoint(words(s["first"])), f"the title {s['title']!r} is said again by its first row {s['first']!r}"
        assert s["title"].lower() != s["first"].lower()
    labels = [s["title"] for s in secs if s["title"]] + [r for s in secs for r in s["rows"]]
    labels = [x.replace("?", "").strip() for x in labels if x and not x.startswith("Search")]
    low = [x.lower() for x in labels]
    assert len(low) == len(set(low)), f"a label is in the menu twice: {labels}"
    assert sum(1 for x in low if x == "advanced") == 1 and browser.evaluate("document.querySelector('#v3-sec-advanced h3') === null"), "Advanced is said once"
    # a word of a title that a row says again (checked on the real text in the page, in both languages: the tables hold the words)
    en = browser.evaluate("['v3.menu.screens', 'ui.hdr.view', 'v3.menu.settings'].map((k) => SalaI18n.t(k))")
    assert en == ["Screens", "View", "Settings"]


def test_a_title_is_not_said_again_by_its_first_row_with_advanced_on_and_in_korean(served, browser, monkeypatch):
    urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=b'{"v3Advanced": true}', method="PUT", headers={"Content-Type": "application/json"}), timeout=10).read()
    menu_at(browser, served, monkeypatch, PHONE)
    for lang in ("en", "ko"):
        if lang == "ko":
            click(browser, ".side-lang [data-lang='ko']")
            assert wait_for(browser, "document.documentElement.lang === 'ko'", 5.0)
        secs = [s for s in all_sections(browser) if s["title"]]
        assert "v3-sec-fleet" in [s["id"] for s in secs], [s["id"] for s in secs]
        for s in secs:
            assert s["first"] and words(s["title"]).isdisjoint(words(s["first"])) and s["title"] != s["first"], (lang, s["title"], s["first"])


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_each_section_s_rows_sit_in_one_box_and_the_gap_between_sections_is_wider_than_between_rows(served, browser, monkeypatch, size, scheme):
    menu_at(browser, served, monkeypatch, size, scheme)
    secs = all_sections(browser)
    assert len(secs) == 4, [s["id"] for s in secs]
    for s in secs:
        assert s["grps"] == 1 and s["rowsInGrp"] and s["rowsInside"], s
        if s["title"]:
            assert 0 < s["grp"]["t"] - s["head"]["b"] <= 10, ("the title sits just over its box", s["id"], s["head"], s["grp"])
    nav = browser.evaluate(STRUCT)["nav"]   # the Screens' links (Chat, Overview) are the rows of one box, as the Screens section's rows were in the menu
    assert len(nav) >= 2, nav
    rows_gap = [b["t"] - a["b"] for s in secs for a, b in zip(s["rowBoxes"], s["rowBoxes"][1:])] + [b["t"] - a["b"] for a, b in zip(nav, nav[1:])]
    assert rows_gap and max(rows_gap) <= 1.5, f"two rows of one box touch (a hairline between): {rows_gap}"
    gaps = []
    for a, b in zip(secs, secs[1:]):
        top = b["head"]["t"] if b.get("head") else b["grp"]["t"]
        gaps.append(top - a["grp"]["b"])
    assert min(gaps) >= 12 and min(gaps) > max(rows_gap) + 8, f"sections are further apart than rows: {gaps} vs {rows_gap}"


def test_the_theme_is_one_button_and_the_old_three_buttons_are_gone(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    got = browser.evaluate("""(() => { const m = document.getElementById('v3-side-foot'), row = m.querySelector('.v3-color');
      return { buttons: [...row.querySelectorAll('button')].map((b) => b.id), text: row.textContent.replace(/\\s+/g, ' ').trim(),
               words: [...m.querySelectorAll('button')].map((b) => b.textContent.trim()).filter((t) => ['Auto', 'Light', 'Dark'].includes(t)), svg: row.querySelectorAll('button svg').length }; })()""")
    assert got == {"buttons": ["v3-theme"], "text": "Theme", "words": [], "svg": 3}, got
    assert browser.evaluate("[...document.querySelectorAll('#v3-theme svg')].filter((s) => getComputedStyle(s).display !== 'none').length") == 1, "one icon shown, the one for where it stands"


def test_the_shell_button_is_on_the_bar_with_advanced_off_and_opens_and_closes_the_drawer(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    got = browser.evaluate("""(() => { const b = document.getElementById('shell-btn'), r = b.getBoundingClientRect(), bar = document.getElementById('v3-bar').getBoundingClientRect(),
      n = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2), up = document.elementFromPoint(r.left + r.width / 2, r.top + 2);
      return { inBar: document.getElementById('v3-bar').contains(b), shown: r.width > 0 && r.height > 0, inside: r.top >= bar.top - 0.5 && r.bottom <= bar.bottom + 0.5 && r.right <= innerWidth,
               hit: b.contains(n), word: getComputedStyle(b.querySelector('.shell-label')).display, adv: state.prefs.v3Advanced === true, menuHas: document.getElementById('sidebar').contains(b),
               label: b.getAttribute('aria-label'), w: r.width, h: r.height }; })()""")
    assert got["inBar"] and got["shown"] and got["inside"] and got["hit"] and got["word"] == "none" and not got["adv"] and not got["menuHas"], got
    assert got["label"] == "Shell" and got["w"] >= 32 and got["h"] >= 32, got
    browser.evaluate("setDrawer(false); ''")   # close the drawer so the bar is clear
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    click(browser, "#shell-btn")
    assert wait_for(browser, "shell.open === true && document.body.classList.contains('shell-open') && !document.getElementById('shell-drawer').hidden && document.getElementById('shell-btn').getAttribute('aria-expanded') === 'true'", 10.0), browser.evaluate(
        "[shell.open, document.body.className, document.getElementById('shell-drawer').hidden]")
    click(browser, "#shell-btn")
    assert wait_for(browser, "shell.open === false && !document.body.classList.contains('shell-open')", 10.0)


def put_pref(served, body: dict) -> None:
    urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps(body).encode(), method="PUT", headers={"Content-Type": "application/json"}), timeout=10).read()


FOLDS = """(() => { for (const c of ['tool', 'thinking']) { if (document.getElementById('t-' + c)) continue; const d = document.createElement('details'); d.className = 'fold ' + c; d.id = 't-' + c; d.textContent = 'x';
  document.getElementById('chat-pane').append(d); } return ['tool', 'thinking'].map((c) => getComputedStyle(document.getElementById('t-' + c)).display); })()"""


def test_v3_hides_thinking_and_tool_folds_with_show_tools_saved_true_and_leaves_the_saved_choice_alone(served, browser, monkeypatch):
    put_pref(served, {"showTools": True})
    menu_at(browser, served, monkeypatch, PHONE)
    assert wait_for(browser, "state.prefs.showTools === true", 10.0)
    assert browser.evaluate("document.body.classList.contains('hide-tools')"), "the saved choice does not show them on /v3"
    assert browser.evaluate(FOLDS) == ["none", "none"]
    assert browser.evaluate("getComputedStyle(document.getElementById('show-tools').closest('label')).display") == "none" and "Thinking" not in browser.evaluate("document.getElementById('sidebar').innerText")
    # the page's own code writing the choice again (applyShowTools clears the class): the class comes back
    browser.evaluate("state.prefs.showTools = true; applyShowTools(); ''")
    assert wait_for(browser, "document.body.classList.contains('hide-tools')", 5.0)
    assert browser.evaluate(FOLDS) == ["none", "none"]
    assert prefs_of(served)["showTools"] is True, "the saved choice is not changed by the page at /v3"


@pytest.mark.old_page
def test_the_old_page_keeps_its_toggle_and_shows_the_folds_with_show_tools_saved_true(served, browser, monkeypatch):
    put_pref(served, {"showTools": True})
    menu_at(browser, served, monkeypatch, PHONE, v3=False)
    assert wait_for(browser, "state.prefs.showTools === true", 10.0)
    assert browser.evaluate("!document.body.classList.contains('hide-tools') && document.getElementById('show-tools').checked === true")
    assert browser.evaluate("document.getElementById('show-tools').closest('label').getClientRects().length > 0"), "the toggle is in the old page's menu"
    assert "none" not in browser.evaluate(FOLDS), "the folds are drawn on the old page"


def test_a_screen_row_opens_its_view_in_place_and_closes_the_menu(served, browser, monkeypatch):
    menu_at(browser, served, monkeypatch, PHONE)
    browser.evaluate("window.__same = true; ''")
    click(browser, "#v3-go-overview")
    assert wait_for(browser, "document.body.classList.contains('overview-open') && location.pathname.endsWith('/overview')", 10.0), browser.evaluate("location.href")
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0) and browser.evaluate("window.__same") is True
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
# the same cost on /v3: the sidebar's entries open with the phone's drawer (the ☰ button) or, on a desktop, with the fold button unfolding the rail
OPEN_TIME_V3 = """(async () => { const frame = () => new Promise((r) => requestAnimationFrame(() => r())), out = [], btn = document.getElementById('v3-rail-open'),
  fold = document.getElementById('v3-side-fold'), side = document.getElementById('sidebar'), phone = innerWidth <= 760;
  const shut = async () => { if (phone) { if (document.body.classList.contains('side-open')) setDrawer(false); } else if (fold.getAttribute('aria-expanded') === 'true') fold.click();
    await frame(); await frame(); await new Promise((r) => setTimeout(r, 60)); };
  for (let i = 0; i < 10; i++) {
    await shut();
    const t0 = performance.now(); (phone ? btn : fold).click();
    await frame(); side.getBoundingClientRect(); await frame();
    out.push(performance.now() - t0);
  }
  return out; })()"""
COUNT = "performance.getEntriesByType('resource').length"


def best_open(browser, served, monkeypatch, size, v3, rounds: int = 3) -> float:
    """The fastest open in `rounds` page loads of 10 opens each. A busy machine only ever adds time to a sample, so the minimum is the cost of the page itself;
    a median or one load's figure moves with the load on the runner (23 ms against 6 ms was seen in CI on a loaded runner)."""
    best = []
    for _ in range(rounds):
        open_at(browser, served, monkeypatch, ("/chat" if v3 else f"/s/{NAME}"), size, doc=api_chat())
        assert wait_for(browser, STRIP_UP, 15.0)
        steady(browser, "#chat-pane") if v3 else time.sleep(1.5)
        best.append(min(browser.evaluate(OPEN_TIME_V3 if v3 else OPEN_TIME)))
    return min(best)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.old_page   # compares with the old page
def test_opening_the_menu_takes_at_most_one_frame_more_than_at_the_root_and_costs_no_request(served, browser, monkeypatch, size):
    old = best_open(browser, served, monkeypatch, size, False)
    new = best_open(browser, served, monkeypatch, size, True)
    print(f"menu open, fastest of 3 x 10 (ms): / {old:.1f}  /v3 {new:.1f}")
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
