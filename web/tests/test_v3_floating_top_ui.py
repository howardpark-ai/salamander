"""A phone's top, in a headless Chromium (skipped when none is installed; GitHub CI runs it): no strip, floating controls over the thread instead.

The world is the chat strip's: the chat session open, api/chat answering two lines in "Your move" and one in "On it". Every case runs at a phone's width (390 x 844),
in the light and the dark scheme; the Advanced switch is on where a case needs the menu button. All names are invented.
  - no strip: no element draws a row across the top; `#shell-top` is not drawn and `#v3-bar` has no height or line, and the thread's pane starts at the top of the column;
  - the menu button: one round button at the top left, 44 x 44, 8 px under the safe area's edge, the only menu icon drawn, hit-testable (nothing over its middle), and a
    tap on it opens the drawer;
  - the pill: at the top centre, the avatar (a circle with the name's first letter, on a colour taken from the session's id) and the name, 44 px high; a tap on it opens the
    ⋯ menu where that button is drawn (Advanced on) and does nothing with it off;
  - the top right: no call button in a browser; in the Android app (window.salaApp) it is there, 44 x 44 and a tap posts the app's one message; the ⋯ button is 44 x 44;
  - nothing is covered: the first line of the thread starts under every control, also with a safe-area inset of 47 px, and the controls are 8 px under it;
  - a list the drawer opens is a card under the controls;
  - a phone held sideways (740 x 360) draws the controls, and with the soft keyboard up (html.kbd-shown) draws none of them and the pane takes its top room back.
No test reads another test's name list."""

from __future__ import annotations

import pytest

from conftest import transcript_file, transcript_line
from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import open_drawer
from helpers_chat_session_view_ui import PHONE, api_chat
from helpers_v3_bar_ui import SCHEMES, STRIP_UP, open_at, steady
from helpers_v3_menu_ui import click, IS_OPEN

BRIDGE = "window.__posts = []; window.salaApp = { postMessage: (m) => { window.__posts.push(m); } };"

BOXES = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const hit = (e) => { if (!shown(e)) return false; const b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!n && e.contains(n); };
  const bar = q('#v3-bar'), main = q('#main'), pane = q('.pane.active');
  // a row across the top: anything drawn, under 60 px from the top, at least 60 % of the window wide, that is not a container of the page
  const rows = [...document.body.querySelectorAll('*')].filter((e) => {
    if (!shown(e) || e.matches('html, body, #app, #main, .pane, #chat-pane, #chat, #sidebar, #update-banner, #v3-bar, #chat-strip, #chat-strip-wait, #v3-bar-strip, #v3-tabs')) return false;
    if (e.closest('#chat, #sidebar, #composer, #v3-tabs, #chat-strip, #chat-strip-wait')) return false;
    const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return b.top < 60 && b.bottom > 0 && b.width >= innerWidth * 0.6 && (cs.position !== 'static' || cs.backgroundColor !== 'rgba(0, 0, 0, 0)');
  }).map((e) => e.id || e.className || e.tagName);
  const open = q('#v3-rail-open'), who = q('#v3-pill'), face = q('#v3-pill .v3-pill-face'), more = q('#top-menu-btn'), call = q('#call-btn');
  // the thread's first drawn row: the first thing in #chat that has a box and is not the (empty) line that loads older messages
  const msg = [...document.querySelectorAll('#chat > *')].find((e) => !e.classList.contains('older') && !e.classList.contains('newer') && e.getBoundingClientRect().height > 0);
  return {
    top: getComputedStyle(q('#shell-top')).display, bar: box(bar), barLine: getComputedStyle(bar).borderBottomWidth, barBg: getComputedStyle(bar).backgroundColor,
    main: box(main), pane: box(pane), chat: box(q('#chat')), msg: box(msg), rows,
    inset: parseFloat(getComputedStyle(main).paddingTop) || 0, innerW: innerWidth, scrollW: document.documentElement.scrollWidth,
    open: box(open), openHit: hit(open), openShown: shown(open), sideOpenShown: shown(q('#side-open')),
    who: box(who), whoShown: shown(who), whoHit: hit(who), letter: face ? face.textContent : null,
    name: q('#v3-pill .v3-pill-name') ? q('#v3-pill .v3-pill-name').textContent : null, hue: face ? face.style.getPropertyValue('--v3-hue') : null,
    faceBg: face ? getComputedStyle(face).backgroundColor : null, title: q('#title .name').textContent.trim(),
    more: shown(more) ? box(more) : null, moreHit: hit(more), call: box(call), callHit: hit(call),
    drawer: document.body.classList.contains('side-open'),
  };
})()"""


def at(browser, served, monkeypatch, scheme, scripts=(), inset_top=None, advanced=False, size=PHONE):
    # a thread of two lines: with none the thread has no row to measure
    transcript_file(served).write_text(transcript_line("user", [{"type": "text", "text": "question one"}], "f-1", human=True)
                                       + transcript_line("assistant", [{"type": "text", "text": "an answer"}], "f-2", model="claude-opus-5-5"), encoding="utf-8")
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=api_chat(), scripts=scripts, inset_top=inset_top, advanced=advanced)
    assert wait_for(browser, STRIP_UP, 15.0)
    assert wait_for(browser, "document.querySelector('#v3-pill') && !document.querySelector('#v3-pill').hidden", 10.0), browser.evaluate(BOXES)
    steady(browser, "#chat-pane")
    return browser.evaluate(BOXES)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_no_strip_and_the_thread_starts_at_the_top(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme, advanced=True)
    assert m["top"] == "none" and m["bar"]["h"] == 0 and m["barLine"] == "0px" and m["barBg"] == "rgba(0, 0, 0, 0)", m
    assert m["rows"] == [], f"an element draws a row across the top: {m['rows']}"
    assert m["pane"]["t"] - m["main"]["t"] - m["inset"] <= 1, "nothing is stacked above the thread's pane"
    assert m["scrollW"] <= m["innerW"], "no sideways scroll"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_one_round_menu_button_at_the_top_left_opens_the_drawer(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme)
    o = m["open"]
    assert m["openShown"] and m["openHit"], m
    assert abs(o["l"] - 8) <= 1 and abs(o["t"] - m["inset"] - 8) <= 1 and abs(o["w"] - 44) <= 1 and abs(o["h"] - 44) <= 1, o
    assert not m["sideOpenShown"], "the one menu icon on the page is this one"
    assert not m["drawer"]
    click(browser, "#v3-rail-open")
    assert wait_for(browser, "document.body.classList.contains('side-open')", 5.0)
    assert browser.evaluate("document.getElementById('v3-rail-open').getAttribute('aria-expanded')") == "true"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_pill_shows_the_session_avatar_letter_and_name_and_opens_the_menu(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme, advanced=True)
    assert m["whoShown"] and m["whoHit"] and m["name"] and m["name"] == m["title"], m
    w = m["who"]
    assert abs(w["h"] - 44) <= 1 and abs(w["t"] - m["inset"] - 8) <= 1, w
    assert abs((w["l"] + w["r"]) / 2 - m["innerW"] / 2) <= 2, "centred"
    assert w["l"] >= m["open"]["r"] and w["r"] <= m["more"]["l"], "between the menu button and the ⋯ button"
    assert m["letter"] == m["name"][0].upper() and m["faceBg"] != "rgba(0, 0, 0, 0)", m
    # the colour is the session's own: the same key keeps it through a rename, another key changes it
    got = browser.evaluate("""(() => {
      const f = () => document.querySelector('#v3-pill .v3-pill-face').style.getPropertyValue('--v3-hue');
      SalaV3Rail.pill('id-one', 'Alpha'); const a = f(); SalaV3Rail.pill('id-one', 'Zed'); const b = f(); const l = document.querySelector('#v3-pill .v3-pill-face').textContent;
      SalaV3Rail.pill('id-two', 'Zed'); const c = f(); return [a, b, l, c];
    })()""")
    assert got[0] == got[1] and got[2] == "Z" and got[3] != got[0], got
    # a tap opens the same menu the ⋯ button opens
    click(browser, "#v3-pill")
    assert wait_for(browser, IS_OPEN, 5.0)
    click(browser, "#v3-pill")
    assert wait_for(browser, f"!({IS_OPEN})", 5.0), "a second tap shuts it"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_with_advanced_off_the_pill_is_a_label(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme)
    assert m["whoShown"] and m["more"] is None, m
    assert m["name"] == m["title"]
    click(browser, "#v3-pill")
    assert not browser.evaluate(IS_OPEN), "with no ⋯ button a press on the name opens nothing"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_call_button_is_the_apps_alone_and_the_more_button_is_a_tap_target(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme, advanced=True)
    assert m["call"] is None, "a browser has no call button"
    more = m["more"]
    assert m["moreHit"] and abs(more["w"] - 44) <= 1 and abs(more["h"] - 44) <= 1 and abs(m["innerW"] - 8 - more["r"]) <= 1 and abs(more["t"] - m["inset"] - 8) <= 1, more
    m = at(browser, served, monkeypatch, scheme, scripts=[BRIDGE], advanced=True)
    c, more, w = m["call"], m["more"], m["who"]
    assert c and m["callHit"] and abs(c["w"] - 44) <= 1 and abs(c["h"] - 44) <= 1 and c["r"] <= more["l"] and c["l"] >= w["r"], m
    browser.evaluate("window.__posts.length = 0; ''")   # the Notifications switch asked too, as the page opened
    click(browser, "#call-btn")
    assert wait_for(browser, "window.__posts.length === 1", 5.0)
    assert browser.evaluate("window.__posts") == ['{"type":"call"}']
    click(browser, "#top-menu-btn")
    assert wait_for(browser, IS_OPEN, 5.0)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_nothing_is_covered_by_the_controls(served, browser, monkeypatch, scheme):
    for inset in (None, 47):
        m = at(browser, served, monkeypatch, scheme, scripts=[BRIDGE], inset_top=inset, advanced=True)
        controls = [m[k] for k in ("open", "who", "more", "call")]
        floor = max(c["b"] for c in controls)
        assert m["msg"] and m["msg"]["t"] >= floor - 0.5, (f"the first line of the thread starts under a control (inset {inset})", m)
        if inset:
            assert min(c["t"] for c in controls) >= inset + 8 - 1, m


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_list_the_drawer_opens_is_a_card_under_the_controls(served, browser, monkeypatch, scheme):
    at(browser, served, monkeypatch, scheme, advanced=True)
    open_drawer(browser)   # a headless page holds the slide at its start: the helper finishes it, so the row is on the screen to press
    click(browser, "#v3-nav-onit")
    assert wait_for(browser, "(() => { const p = document.querySelector('#chat-strip-onit-panel'); return !!p && !p.hidden && p.getClientRects().length > 0; })()", 5.0)
    card = browser.evaluate("(() => { const p = document.querySelector('#chat-strip-onit-panel').getBoundingClientRect(), o = document.querySelector('#v3-rail-open').getBoundingClientRect(); return { t: p.top, l: p.left, r: p.right, ob: o.bottom, w: innerWidth }; })()")
    assert card["t"] >= card["ob"] and card["l"] >= 0 and card["r"] <= card["w"], card


LANDSCAPE = (740, 360)
LAND = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  q('#chat-pane').scrollTop = 0;   // the thread's first line, at rest
  const msg = [...document.querySelectorAll('#chat > *')].find((e) => !e.classList.contains('older') && !e.classList.contains('newer') && e.getBoundingClientRect().height > 0);
  const ctl = ['#v3-rail-open', '#v3-pill', '#top-menu-btn'].map(q).filter(shown).map((e) => e.getBoundingClientRect().bottom);
  return { bar: getComputedStyle(q('#v3-bar')).display, open: shown(q('#v3-rail-open')), pill: shown(q('#v3-pill')), more: shown(q('#top-menu-btn')),
    pad: getComputedStyle(q('.pane.active')).paddingTop, msgTop: msg.getBoundingClientRect().top, mainTop: q('#main').getBoundingClientRect().top, floor: ctl.length ? Math.max(...ctl) : 0,
    kbd: document.documentElement.classList.contains('kbd-shown') };
})()"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_landscape_phone_with_the_keyboard_up_draws_no_floating_controls(served, browser, monkeypatch, scheme):
    at(browser, served, monkeypatch, scheme, advanced=True, size=LANDSCAPE)
    m = browser.evaluate(LAND)
    assert not m["kbd"] and m["bar"] == "block" and m["open"] and m["pill"] and m["more"], ("the controls are drawn with no keyboard", m)
    assert m["msgTop"] >= m["floor"] - 0.5, f"the first line starts under a control: {m}"
    browser.evaluate("document.documentElement.classList.add('kbd-shown'); ''")
    assert wait_for(browser, "getComputedStyle(document.querySelector('#v3-bar')).display === 'none'", 5.0), browser.evaluate(LAND)
    steady(browser, "#chat-pane")
    m = browser.evaluate(LAND)
    assert not (m["open"] or m["pill"] or m["more"]), ("a control is drawn with the keyboard up", m)
    assert m["pad"] == "0px", f"the pane keeps its top room: {m}"
    browser.evaluate("document.documentElement.classList.remove('kbd-shown'); ''")
    assert wait_for(browser, "getComputedStyle(document.querySelector('#v3-bar')).display === 'block'", 5.0), "the controls are back when the keyboard goes"
