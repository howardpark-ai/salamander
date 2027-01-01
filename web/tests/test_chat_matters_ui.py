"""The chat's list of matters above the input box (app.js chatDrawMatters), in a headless Chromium (skipped where
none is installed; GitHub CI runs it). api/chat is answered by the test with a `matters` of invented rows; what makes
those rows is test_chat_matters.py's."""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import open_at, steady

LOOKS = [pytest.param(PHONE, "light", id="phone-light"), pytest.param(DESKTOP, "dark", id="desktop-dark")]
ITEM = {"id": "quay#12", "label": "#12", "url": "https://example.com/12"}
LATER = "Is it wired yet?\n" + "and if not, say when it will be. " * 6

STATE = """(() => {
  const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const band = q('#chat-wait-band');
  const all = (s) => [...band.querySelectorAll(s)];
  return { band: shown(band), h: band.getBoundingClientRect().height,
    head: q('#chat-wait-band .wait-band-line').textContent,
    open: q('#chat-wait-band .wait-band-fold').getAttribute('aria-expanded'),
    rows: all('.matter-card').filter(shown).map((c) => [c.querySelector('.matter-row b').textContent,
      c.querySelector('.matter-st').textContent]),
    folds: all('.matter-fold').filter(shown).map((e) => e.textContent), old: all('.back-row').length }; })()"""


def matter(ident: str, state: str, text: str, **more) -> dict:
    return {"id": ident, "state": state, "text": text, "message": text + ", and the rest of what was asked",
            "sent": int(time.time()) - 600, "items": [], "later": [], **more}


def matters() -> dict:
    now = int(time.time())
    worked = matter("m-3", "working", "Fix the harbor lamp", item=ITEM,
                    items=[{**ITEM, "subject": "Harbor lamp", "who": "quay-lead", "next": "quay-lead: wire it"}],
                    answer={"id": "a-3", "at": now - 300, "head": "Filed it.", "interim": False},
                    later=[{"id": "m-9", "at": now - 60, "text": LATER}])
    ready = matter("m-2", "ready", "Order the lamp glass", open={"answer": "a-2", "pressable": True, "mid": "p-2"})
    return {"open": [matter("m-1", "preparing", "Check the pier light"), ready, worked,
                     matter("m-4", "undelivered", "Buy a new bulb")],
            "waiting": [matter("m-5", "waiting", "Paint the pier")], "done": [matter("m-6", "done", "Count the boats")],
            "partial": False}


def open_band(browser, served, monkeypatch, size, scheme, got=None):
    doc = api_chat(motion=[], waiting=[], matters=got or matters())
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=doc)
    drawn = "document.querySelector('#chat-wait-band.has-matters')?.getClientRects().length > 0"
    assert wait_for(browser, drawn, 15.0)
    steady(browser, "#chat-pane")
    return browser.evaluate(STATE)


def press(browser, selector: str) -> None:
    browser.evaluate(f"document.querySelector({selector!r}).click(); ''")


@pytest.mark.parametrize("size, scheme", LOOKS)
def test_the_band_is_one_line_until_opened_and_then_lists_each_matter_and_its_state(served, browser,
    monkeypatch, size, scheme):
    s = open_band(browser, served, monkeypatch, size, scheme)
    head = "Preparing 1 \u00b7 Working 1 \u00b7 Ready 1 \u00b7 Unsent 1"
    assert s["head"] == head and s["open"] == "false" and not s["rows"] and s["h"] < 100, s
    line = "document.querySelector('#chat-wait-band .wait-band-line')"
    tall = f"{line}.clientHeight - parseFloat(getComputedStyle({line}).paddingTop) * 2"
    for lang in ("ko", "en"):
        browser.evaluate(f"SalaI18n.setLang({lang!r}); ''")
        fits = f"{tall} <= 20 && {line}.scrollWidth <= {line}.clientWidth"
        assert wait_for(browser, fits, 5.0), (lang, browser.evaluate(STATE))
    press(browser, "#chat-wait-band .wait-band-fold")
    s = browser.evaluate(STATE)
    assert s["open"] == "true" and s["old"] == 0 and s["folds"] == ["Waiting 1", "Finished today 1"], s
    assert s["rows"] == [["Check the pier light", "Answer in preparation"], ["Order the lamp glass", "Reply ready"],
                         ["Fix the harbor lamp", "#12 Working"], ["Buy a new bulb", "Not delivered"]], s
    link = "document.querySelector('#chat-wait-band .matter-st a')"
    assert browser.evaluate(f"{link}.getAttribute('href')") == ITEM["url"]


@pytest.mark.parametrize("size, scheme", LOOKS)
def test_a_row_unfolds_in_place_and_the_folded_groups_open(served, browser, monkeypatch, size, scheme):
    open_band(browser, served, monkeypatch, size, scheme)
    press(browser, "#chat-wait-band .wait-band-fold")
    third = "#chat-wait-band .matter-card:nth-child(3)"
    browser.evaluate(f"const b = document.querySelector('{third} .matter-row'); b.focus(); b.click(); ''")
    got = browser.evaluate(f"""(() => {{ const c = document.querySelector('{third}');
      const texts = (s) => [...c.querySelectorAll(s)].map((e) => e.textContent), head = c.querySelector('.matter-row');
      return {{ msg: c.querySelector('.matter-msg').textContent, terms: texts('dt').map((x) => x.split(' ')[0]),
        defs: texts('dd').slice(1), later: c.querySelector('.matter-later').textContent,
        expanded: head.getAttribute('aria-expanded'), focused: document.activeElement === head }}; }})()""")
    assert got["msg"] == "Fix the harbor lamp, and the rest of what was asked", got
    assert got["terms"] == ["Sent", "Reply", "Item", "Next"], got
    assert got["defs"] == ["Filed it.", "#12 \u00b7 quay-lead", "quay-lead: wire it"], got
    assert LATER in got["later"], got
    texts = f"[...document.querySelectorAll('{third} :is(.matter-l span, .matter-row b)')]"
    assert browser.evaluate(texts + ".filter((e) => e.scrollWidth > e.clientWidth).length") == 0
    assert got["expanded"] == "true" and got["focused"], got
    press(browser, "#chat-wait-band .matter-fold")
    assert browser.evaluate(STATE)["rows"][-1] == ["Paint the pier", "Waiting"]


def test_a_ready_answer_is_opened_with_one_press(served, browser, monkeypatch):
    open_band(browser, served, monkeypatch, PHONE, "light")
    press(browser, "#chat-wait-band .wait-band-fold")
    browser.evaluate("""(() => { const real = window.fetch; window.__sent = [];
      const ok = () => new Response('{"ok":true}', { headers: { 'Content-Type': 'application/json' } });
      window.fetch = (url, opts) => { if (url !== 'api/chat/open') return real(url, opts);
        window.__sent.push(opts.body); return Promise.resolve(ok()); }; })(); ''""")
    press(browser, "#chat-wait-band button.matter-st.ready")
    assert wait_for(browser, "window.__sent.length === 1", 10.0)
    assert browser.evaluate("window.__sent") == ['{"uuid":"a-2"}']


def test_the_note_opens_on_a_press_and_closes_on_a_second_press_outside_and_on_escape(served, browser, monkeypatch):
    open_band(browser, served, monkeypatch, PHONE, "light")
    hidden = "document.querySelector('#chat-wait-band-help').hidden"
    assert browser.evaluate(hidden) is True
    again = "document.querySelector('#chat-wait-band .wait-help').click()"
    outside = "document.querySelector('#chat-pane').click()"
    escape = "document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))"
    for close in (again, outside, escape):
        press(browser, "#chat-wait-band .wait-help")
        assert browser.evaluate(hidden) is False
        note = browser.evaluate("document.querySelector('#chat-wait-band-help').textContent")
        assert "neither mentioned in an answer" in note
        browser.evaluate(close + "; ''")
        assert browser.evaluate(hidden) is True


def test_a_long_list_stays_within_400px_and_scrolls_inside(served, browser, monkeypatch):
    many = {**matters(), "open": [matter(f"m-{n}", "preparing", f"Question {n}") for n in range(30)]}
    open_band(browser, served, monkeypatch, DESKTOP, "dark", many)
    press(browser, "#chat-wait-band .wait-band-fold")
    got = browser.evaluate("""(() => { const b = document.querySelector('#chat-wait-band');
      const l = document.querySelector('#chat-strip-onit-panel');
      return { h: b.getBoundingClientRect().height, scrolls: l.scrollHeight > l.clientHeight }; })()""")
    assert got["h"] <= 400 and got["scrolls"], got
