"""The page's top, in a headless Chromium (skipped when none is installed; GitHub CI runs it): no top row, floating controls over the thread instead.

The world is the chat strip's: the chat session open, api/chat answering two lines in "Your move" and one in "On it", the Board link set. Each case runs in a
phone's width (390 x 844) and a desktop's (1280 x 800), in the light and the dark scheme. All names are invented.
  - no bar: no element draws a row across the top of the page; `#top` is not drawn, `#v3-bar` has no height, and the thread's pane starts at the top of the
    column, with room for the controls (the first line of the thread is under none of them at rest);
  - the menu button: one round button at the top left, 8 px in and 8 px under the safe area's edge (also with an inset of 47 px), the only menu icon drawn, and a
    tap on it opens the menu (a phone's drawer, a desktop's docked sidebar folds or opens);
  - the pill: at the top centre, the avatar (a circle with the name's first letter, on a colour taken from the session's id, so a rename keeps it) and the name;
  - the top right: no call button in a browser; in the Android app (window.salaApp) it is there, left of the ⋯ button, and a tap posts the app's one message;
  - the ⋯ menu: Your move and On it with their counts, Shell and Reload (no Board link: the left menu's Board group is the way in), each in the window and each doing what its old control did; a dot on the button
    while a move waits.
No test reads another test's name list."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import SCHEMES, SIZES, chat_at, open_at, steady, STRIP_UP
from helpers_v3_menu_ui import click, IS_OPEN

BOARD = "https://board.example.test"
BRIDGE = "window.__posts = []; window.salaApp = { postMessage: (m) => { window.__posts.push(m); } };"

BOXES = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const hit = (e) => { if (!shown(e)) return false; const b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!n && e.contains(n); };
  const bar = q('#v3-bar'), main = q('#main'), pane = q('.pane.active');
  // a row across the top: anything drawn, under 60 px from the top, at least 60 % of the window wide, that is not a container of the page
  const rows = [...document.body.querySelectorAll('*')].filter((e) => {
    if (!shown(e) || e.matches('html, body, #app, #main, .pane, #chat-pane, #chat, #sidebar, #update-banner, #v3-bar')) return false;
    const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return b.top < 60 && b.bottom > 0 && b.width >= innerWidth * 0.6 && cs.position !== 'static' || (b.top < 40 && b.height > 0 && b.height < 60 && b.width >= innerWidth * 0.6 && cs.backgroundColor !== 'rgba(0, 0, 0, 0)');
  }).map((e) => e.id || e.className || e.tagName);
  const open = q('#v3-rail-open'), who = q('#v3-who'), face = q('#v3-who .v3-who-face'), more = q('#top-menu-btn'), call = q('#call-btn');
  return {
    top: getComputedStyle(q('#top')).display, bar: box(bar), main: box(main), pane: box(pane), chat: box(q('#chat')), rows,
    inset: parseFloat(getComputedStyle(main).paddingTop) || 0, innerW: innerWidth, scrollW: document.documentElement.scrollWidth,
    open: box(open), openHit: hit(open), openShown: shown(open), sideOpenShown: shown(q('#side-open')), foldShown: shown(q('#v3-side-fold')),
    who: box(who), whoShown: shown(who), letter: face ? face.textContent : null, name: q('#v3-who .v3-who-name') ? q('#v3-who .v3-who-name').textContent : null,
    hue: face ? face.style.getPropertyValue('--v3-hue') : null, faceBg: face ? getComputedStyle(face).backgroundColor : null,
    title: q('#title .name').textContent.trim(),
    more: box(more), moreHit: hit(more), call: box(call), callHit: hit(call), dot: more.hasAttribute('data-dot'), dotShown: getComputedStyle(more, '::before').content !== 'none',
    expanded: open ? open.getAttribute('aria-expanded') : null, side: document.documentElement.getAttribute('data-v3-side'), drawer: document.body.classList.contains('side-open'),
  };
})()"""

MENU = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom }; };
  const ids = ['menu-move', 'menu-onit', 'shell-btn', 'menu-reload'];
  const rows = {};
  for (const id of ids) { const e = q('#' + id); rows[id] = { shown: shown(e), box: e && shown(e) ? box(e) : null, inMenu: !!e && q('#top-tools').contains(e), text: e ? e.textContent.trim() : null }; }
  return { open: document.body.classList.contains('top-menu-open'), menu: shown(q('#top-tools')) ? box(q('#top-tools')) : null, rows, innerW: innerWidth, innerH: innerHeight };
})()"""


def at(browser, served, monkeypatch, size, scheme, scripts=(), inset_top=None):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=api_chat(), scripts=scripts, inset_top=inset_top)
    assert wait_for(browser, STRIP_UP, 15.0)
    assert wait_for(browser, "document.querySelector('#v3-who') && !document.querySelector('#v3-who').hidden", 10.0), browser.evaluate(BOXES)
    steady(browser, "#chat-pane")
    return browser.evaluate(BOXES)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_no_top_row_and_the_thread_has_room_under_the_controls(served, browser, monkeypatch, size, scheme):
    m = at(browser, served, monkeypatch, size, scheme)
    assert m["top"] == "none" and m["bar"]["h"] == 0, m
    assert m["rows"] == [], f"an element draws a row across the top: {m['rows']}"
    assert m["pane"]["t"] - m["main"]["t"] - m["inset"] <= 1, "nothing is stacked above the thread's pane"
    controls = [m[k] for k in ("open", "who", "more") if m[k]]
    assert m["chat"]["t"] >= max(c["b"] for c in controls), "the first line of the thread starts under the controls"
    assert m["scrollW"] <= m["innerW"], "no sideways scroll"


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_one_round_menu_button_at_the_top_left_opens_the_menu(served, browser, monkeypatch, size, scheme):
    m = at(browser, served, monkeypatch, size, scheme)
    o = m["open"]
    assert m["openShown"] and m["openHit"], m
    assert abs(o["l"] - 8) <= 1 and abs(o["t"] - 8) <= 1 and 32 <= o["w"] <= 44 and abs(o["w"] - o["h"]) <= 1, o
    assert not m["sideOpenShown"] and not m["foldShown"], "the one menu icon on the page is this one"
    phone = size == PHONE
    if phone:
        assert not m["drawer"]
        click(browser, "#v3-rail-open")
        assert wait_for(browser, "document.body.classList.contains('side-open')", 5.0)
        assert browser.evaluate("document.getElementById('v3-rail-open').getAttribute('aria-expanded')") == "true"
    else:
        before = m["side"]
        click(browser, "#v3-rail-open")
        assert wait_for(browser, f"document.documentElement.getAttribute('data-v3-side') !== {before!r}", 5.0)
        click(browser, "#v3-rail-open")
        assert wait_for(browser, f"document.documentElement.getAttribute('data-v3-side') === {before!r}", 5.0)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_pill_shows_the_session_avatar_letter_and_name(served, browser, monkeypatch, size, scheme):
    m = at(browser, served, monkeypatch, size, scheme)
    assert m["whoShown"] and m["name"] and m["name"] == m["title"], m
    assert m["letter"] == m["name"][0].upper(), m
    assert m["hue"] != "" and m["faceBg"].startswith("rgb"), m
    w, main = m["who"], m["main"]
    assert abs((w["l"] + w["r"]) / 2 - (main["l"] + main["r"]) / 2) <= 2, "centred over the column"
    assert abs(w["t"] - 8) <= 1 and w["h"] <= 40
    assert w["l"] >= m["open"]["r"] and w["r"] <= m["more"]["l"], "between the menu button and the right-hand ones"
    # the colour is a function of the id the page keys the session on, not of its name
    r = browser.evaluate("""(() => { const a = SalaV3Bar.hueOf('id-one'), b = SalaV3Bar.hueOf('id-one'), c = SalaV3Bar.hueOf('id-two');
      SalaV3Bar.who('id-one', 'Alpha'); const h1 = document.querySelector('#v3-who .v3-who-face').style.getPropertyValue('--v3-hue');
      SalaV3Bar.who('id-one', 'Zed'); const h2 = document.querySelector('#v3-who .v3-who-face').style.getPropertyValue('--v3-hue');
      const l = document.querySelector('#v3-who .v3-who-face').textContent;
      return { same: a === b, differ: a !== c, h1, h2, l }; })()""")
    assert r["same"] and r["differ"] and r["h1"] == r["h2"] and r["l"] == "Z", r
    key = browser.evaluate("(() => { const s = state.current; return s ? sessKey(s) : null; })()")
    assert key, "the page keys the open session"
    assert browser.evaluate(f"SalaV3Bar.hueOf({key!r})") == browser.evaluate("(() => { SalaV3Bar.who(sessKey(state.current), 'x'); return +document.querySelector('#v3-who .v3-who-face').style.getPropertyValue('--v3-hue'); })()")


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_call_button_is_the_apps_alone(served, browser, monkeypatch, size, scheme):
    m = at(browser, served, monkeypatch, size, scheme)
    assert m["call"] is None, "a browser has no call button"
    m = at(browser, served, monkeypatch, size, scheme, scripts=[BRIDGE])
    c, more = m["call"], m["more"]
    assert c and m["callHit"] and c["r"] <= more["l"] and c["l"] > m["who"]["r"] - 1, m
    assert abs(c["t"] - 8) <= 1 and abs(more["t"] - 8) <= 1 and 32 <= c["w"] <= 44
    browser.evaluate("window.__posts.length = 0; ''")   # the Notifications switch asked too, as the page opened
    click(browser, "#call-btn")
    assert wait_for(browser, "window.__posts.length === 1", 5.0)
    assert browser.evaluate("window.__posts") == ['{"type":"call"}']


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_more_button_opens_a_menu_with_what_the_strip_held(served, browser, monkeypatch, size, scheme):
    m = at(browser, served, monkeypatch, size, scheme)
    more = m["more"]
    assert m["moreHit"] and abs(more["t"] - 8) <= 1 and abs(m["innerW"] - 8 - more["r"]) <= 1, more
    assert m["dot"] and m["dotShown"], "a move waits for the owner: a dot on the button"
    click(browser, "#top-menu-btn")
    assert wait_for(browser, IS_OPEN, 5.0)
    menu = browser.evaluate(MENU)
    box = menu["menu"]
    assert box and box["l"] >= 0 and box["r"] <= menu["innerW"] and box["t"] >= more["b"] and box["b"] <= menu["innerH"], menu
    for id in ("menu-move", "menu-onit", "shell-btn", "menu-reload"):
        r = menu["rows"][id]
        assert r["shown"] and r["inMenu"], (id, menu)
        assert box["l"] <= r["box"]["l"] and r["box"]["r"] <= box["r"] and r["box"]["t"] >= box["t"] - 1, (id, menu)
    assert menu["rows"]["menu-move"]["text"].endswith("2") and menu["rows"]["menu-onit"]["text"].endswith("1"), menu["rows"]


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_each_row_of_the_menu_does_what_its_old_control_did(served, browser, monkeypatch, size, scheme):
    at(browser, served, monkeypatch, size, scheme)
    list_open = "(() => { const p = document.querySelector('%s'); return !!p && !p.hidden && p.getClientRects().length > 0; })()"
    # Your move and On it: the list opens, in a card under the controls, and the menu shuts
    for row, panel in (("#menu-move", "#chat-strip-wait-panel"), ("#menu-onit", "#chat-strip-onit-panel")):
        click(browser, "#top-menu-btn")
        assert wait_for(browser, IS_OPEN, 5.0)
        click(browser, row)
        assert wait_for(browser, list_open % panel, 5.0), row
        assert not browser.evaluate(IS_OPEN)
        card = browser.evaluate("(() => { const b = document.querySelector('#chat-strip-wait').getBoundingClientRect(), m = document.querySelector('#top-menu-btn').getBoundingClientRect(); return { t: b.top, l: b.left, r: b.right, mb: m.bottom, w: innerWidth }; })()")
        assert card["t"] >= card["mb"] and card["l"] >= 0 and card["r"] <= card["w"], card
    # the same lists shut by a press on the open one's tab
    click(browser, '#chat-strip-wait .wait-tab[data-list="onit"]')
    assert wait_for(browser, "!document.querySelector('#v3-bar-strip').getClientRects().length", 5.0)
    # Shell: the drawer's button is pressed
    click(browser, "#top-menu-btn")
    assert wait_for(browser, IS_OPEN, 5.0)
    click(browser, "#shell-btn")
    assert wait_for(browser, "document.getElementById('shell-btn').getAttribute('aria-expanded') === 'true'", 5.0)
    browser.evaluate("document.getElementById('shell-btn').click(); ''")
    # Board: no link in the top controls; the left menu's Board group (read from the page's link) is the way in
    assert not browser.evaluate("(() => { const a = document.getElementById('v3-board'); return !!a && a.getClientRects().length > 0; })()")
    # Reload: the page goes (a marker set on it is gone) and comes back with the bar
    click(browser, "#top-menu-btn") if not browser.evaluate(IS_OPEN) else None
    browser.evaluate("window.__marker = 1; ''")
    click(browser, "#menu-reload")
    assert wait_for(browser, "window.__marker === undefined && !!document.querySelector('#v3-who')", 20.0)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_controls_clear_the_safe_area(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, PHONE, scheme, inset_top=47)
    for k in ("open", "who", "more"):
        assert m[k]["t"] >= 47 + 8 - 1, (k, m[k])
    assert m["chat"]["t"] >= max(m[k]["b"] for k in ("open", "who", "more"))


def test_a_page_that_is_not_the_chat_draws_no_pill(served, browser, monkeypatch):
    monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    open_at(browser, served, monkeypatch, "/overview", DESKTOP, "dark", doc=api_chat(), ready="")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 10.0), browser.evaluate("location.href + ' ' + document.body.className")
    assert browser.evaluate("(() => { const w = document.querySelector('#v3-who'); return !w || w.hidden || !w.getClientRects().length; })()")
    assert browser.evaluate("getComputedStyle(document.querySelector('#top')).display") == "none"
