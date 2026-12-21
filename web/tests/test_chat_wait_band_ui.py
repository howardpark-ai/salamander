"""The chat's "waiting for an answer" band, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

The panel that lists the messages the owner sent that still wait for an answer (the rows of api/chat `motion`) is a BAND directly above the input, not a tab of the top bar:
  - while a row waits the band is drawn above the input, its head says "Waiting for an answer" and the count, and the bar has no second tab for it any more;
  - with no waiting row the band is not drawn at all and takes no room, and it goes when the last row leaves;
  - a tall list is capped at 40% of the window and scrolls inside the band, the head and the input staying in view;
  - a tap on a ready row asks the server to open that answer (the press route of the rows is unchanged);
  - the sidebar's Chat entry carries the count, on a phone's drawer and on a wide screen.
The cases at a phone's width (390 x 844) run in the light and the dark scheme; the count on a wide screen runs once. The Korean words are held in the language file. All names are invented."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import SCHEMES, open_at, steady

STATIC = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "static"
WORDS_KO = "\\ub2f5 \\uae30\\ub2e4\\ub9ac\\ub294 \\uc911"   # the catalog file writes every character as an escape

PRESS_SPY = """(() => { window.__press = []; const real = window.fetch;
  window.fetch = (u, o) => {
    if (String(u).startsWith("api/chat/open")) { window.__press.push(JSON.parse(o.body)); return Promise.resolve(new Response(JSON.stringify({ ok: true, again: false, opened: "u-ready", message: { state: "queued", id: "m1" } }), { status: 200, headers: { "Content-Type": "application/json" } })); }
    return real(u, o);
  }; return ''; })()"""

MEASURE = r"""(() => {
  const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return { t: b.top, b: b.bottom, h: b.height, l: b.left, r: b.right }; };
  const band = q('#chat-wait-band'), list = q('#chat-strip-onit-panel'), head = q('#chat-wait-band .wait-band-line');
  const rgb = (c) => c.match(/[\d.]+/g).slice(0, 3).map(Number), lum = (c) => { const [r, g, b] = rgb(c).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  return {
    shown: shown(band), band: box(band), input: box(q('#input')), composer: box(q('#composer')), head: head ? head.textContent : null, headBox: box(head), innerH: innerHeight, innerW: innerWidth,
    scrollW: document.documentElement.scrollWidth, tabs: [...document.querySelectorAll('#chat-strip-wait .wait-tab')].map((t) => t.id), onitTab: !!q('#chat-strip-tab-onit'),
    list: list ? { shown: shown(list), overflowY: getComputedStyle(list).overflowY, sh: list.scrollHeight, ch: list.clientHeight, top: list.scrollTop } : null,
    rows: [...document.querySelectorAll('#chat-wait-band .wait-row')].length,
    headContrast: head ? ratio(getComputedStyle(head).color, getComputedStyle(band).backgroundColor) : null,
    bandBg: band ? getComputedStyle(band).backgroundColor : null,
  };
})()"""


def held(n: int) -> list[dict]:
    now = int(time.time())
    out = [{"text": "Ask 1", "state": "answer-ready", "why": "", "at": now - 300, "sent": now - 400, "answer": "u-ready", "pressable": True, "reply_head": "First reply"}]
    out += [{"text": f"Ask {i}", "state": "working", "why": "", "at": now - 60 * i, "sent": now - 70 * i} for i in range(2, n + 1)]
    return out


def at(browser, served, monkeypatch, scheme, motion, size=PHONE):
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=api_chat(motion=motion, waiting=[]))
    assert wait_for(browser, "!!document.querySelector('#chat-strip-wait') && !document.querySelector('#chat-strip-wait').hidden", 15.0)
    steady(browser, "#chat-pane")
    return browser.evaluate(MEASURE)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_band_is_above_the_input_and_says_waiting_for_an_answer(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme, held(2))
    assert m["shown"] and m["rows"] == 2, m
    assert m["head"] == "Waiting for an answer \u00b7 2", m["head"]
    assert m["band"]["b"] <= m["input"]["t"] + 1, "the band sits above the input"
    assert m["band"]["l"] >= 0 and m["band"]["r"] <= m["innerW"] and m["scrollW"] <= m["innerW"], "no sideways scroll"
    assert m["tabs"] == ["chat-strip-tab-move"] and not m["onitTab"], "the bar keeps Your move only"
    assert m["headContrast"] >= 4.5, m["headContrast"]


@pytest.mark.parametrize("scheme", SCHEMES)
def test_no_waiting_row_draws_no_band_and_the_last_row_leaving_takes_it_away(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme, held(1))
    assert m["shown"]
    browser.evaluate("(() => { window.__chat = Object.assign({}, window.__chat, { motion: [] }); loadChatMarks(); return ''; })()")
    assert wait_for(browser, "document.querySelector('#chat-wait-band').getClientRects().length === 0", 10.0)
    m = browser.evaluate(MEASURE)
    assert not m["shown"] and m["rows"] == 0, m
    m = at(browser, served, monkeypatch, scheme, [])
    assert not m["shown"], "a chat with nothing waiting has no band"


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_tall_list_is_capped_and_scrolls_inside_the_band(served, browser, monkeypatch, scheme):
    m = at(browser, served, monkeypatch, scheme, held(14))
    assert m["shown"] and m["rows"] == 14, m
    assert m["band"]["h"] <= m["innerH"] * 0.4 + 1, f"the band is at most 40% of the window: {m['band']['h']} of {m['innerH']}"
    assert m["list"]["overflowY"] in ("auto", "scroll") and m["list"]["sh"] > m["list"]["ch"] + 8, m["list"]
    assert m["input"]["b"] <= m["innerH"] + 1, "the input is still on screen"
    browser.evaluate("(() => { const w = document.querySelector('#chat-strip-onit-panel'); w.style.scrollBehavior = 'auto'; w.scrollTop = w.scrollHeight; return ''; })()")
    after = browser.evaluate(MEASURE)
    assert after["list"]["top"] > 0 and abs(after["band"]["h"] - m["band"]["h"]) <= 1 and abs(after["headBox"]["t"] - m["headBox"]["t"]) <= 1, (m["list"], after["list"])


def test_a_tap_on_a_ready_row_asks_the_server_to_open_that_answer(served, browser, monkeypatch):
    m = at(browser, served, monkeypatch, "light", held(2))
    assert m["shown"]
    browser.evaluate(PRESS_SPY)
    browser.evaluate("[...document.querySelectorAll('#chat-wait-band .wait-row')].find((r) => r.textContent.includes('Ask 1')).click(); ''")
    assert wait_for(browser, "window.__press.length === 1", 10.0)
    assert browser.evaluate("window.__press[0].uuid") == "u-ready"


def count_in_sidebar(browser):
    return browser.evaluate("(() => { const n = document.querySelector('#v3-nav-onit'), c = n && n.querySelector('.v3-nav-count'), b = n && n.getBoundingClientRect();"
                            " return { text: c ? c.textContent : null, shown: !!n && b.width > 0 && b.height > 0, label: n ? n.getAttribute('aria-label') : null }; })()")


def test_the_question_mark_in_the_band_shows_its_help_line_and_a_second_press_or_escape_shuts_it(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "light", held(2))
    pop = "(() => { const p = document.getElementById('chat-wait-band-help'); return !!p && !p.hidden && p.getClientRects().length > 0 && p.textContent.length > 20; })()"
    assert browser.evaluate(pop) is False, "the help line is not drawn on its own"
    browser.evaluate("document.querySelector('#chat-wait-band .wait-help').click(); ''")
    assert wait_for(browser, pop, 5.0)
    assert browser.evaluate("document.querySelector('#chat-wait-band .wait-help').getAttribute('aria-expanded')") == "true"
    browser.evaluate("document.querySelector('#chat-wait-band .wait-help').click(); ''")
    assert wait_for(browser, "!" + pop, 5.0)
    browser.evaluate("document.querySelector('#chat-wait-band .wait-help').click(); ''")
    assert wait_for(browser, pop, 5.0)
    browser.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); ''")
    assert wait_for(browser, "!" + pop, 5.0)


def test_the_count_is_on_the_sidebars_chat_entry_in_the_drawer(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "dark", held(3))
    browser.evaluate("document.getElementById('v3-rail-open').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('side-open')", 10.0)
    assert wait_for(browser, "(document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) {} }), document.getElementById('sidebar').getBoundingClientRect().left === 0)", 10.0)
    got = count_in_sidebar(browser)
    assert got["shown"] and got["text"] == "3" and got["label"] == "Waiting for an answer, 3", got


def test_the_count_is_on_the_sidebars_chat_entry_on_a_wide_screen(served, browser, monkeypatch):
    at(browser, served, monkeypatch, "light", held(3), size=DESKTOP)
    assert wait_for(browser, "(() => { const n = document.querySelector('#v3-nav-onit'); return !!n && n.getBoundingClientRect().width > 0; })()", 10.0), browser.evaluate("document.documentElement.dataset.v3Side")
    got = count_in_sidebar(browser)
    assert got["text"] == "3" and got["label"] == "Waiting for an answer, 3", got


def test_the_korean_words_and_their_english_twin_are_in_the_catalogs():
    ko, en = (STATIC / "i18n-ko.js").read_text(encoding="utf-8"), (STATIC / "i18n-en.js").read_text(encoding="utf-8")
    assert f'"chat.onit.line": "{WORDS_KO} \\u00b7 {{n}}"' in ko and f'"v3.side.onit": "{WORDS_KO}"' in ko
    assert '"chat.onit.line": "Waiting for an answer \u00b7 {n}"' in en and '"v3.side.onit": "Waiting for an answer"' in en
    assert "chat.onit.none" not in ko and "chat.onit.none" not in en, "the empty line of the old tab is gone: a band with no row is not drawn"
