"""The chat's "waiting for an answer" band says one row for the session's open prompts, with a count, and can be folded (a headless Chromium; skipped where none is
installed, GitHub CI runs it). All names and texts are invented.

At a phone's width (390 x 844):
  - rows the server sent with a count (`n`) draw ONE row with the number before its title, and the head counts the open prompts (the sum of `n`), not the rows;
  - the head holds a real button (aria-expanded, aria-controls, at least 44 px high) that hides the rows and keeps the head and its count;
  - the fold is kept on the device: it survives a reload;
  - a row arriving while the band is folded does not unfold it;
  - the folded band is a small part of the window (under 20%), and with no row the band is not drawn.
"""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import PHONE, api_chat
from helpers_v3_bar_ui import open_at, steady

STATE = """(() => {
  const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const band = q('#chat-wait-band'), fold = q('#chat-wait-band .wait-band-fold'), list = q('#chat-strip-onit-panel');
  const r = (e) => e ? e.getBoundingClientRect() : null;
  return { band: shown(band), h: band ? r(band).height : 0, innerH: innerHeight, head: q('#chat-wait-band .wait-band-line') ? q('#chat-wait-band .wait-band-line').textContent : null,
    rows: [...document.querySelectorAll('#chat-wait-band .wait-row')].filter(shown).length, list: shown(list),
    expanded: fold ? fold.getAttribute('aria-expanded') : null, controls: fold ? fold.getAttribute('aria-controls') : null, tag: fold ? fold.tagName : null, foldH: fold ? r(fold).height : 0,
    badges: [...document.querySelectorAll('#chat-wait-band .back-n')].map((b) => b.textContent), stored: localStorage.getItem('sala.chat.wait-folded') };
})()"""


def motion(extra: int = 0) -> list[dict]:
    now = int(time.time())
    rows = [{"text": "Check the demo build", "state": "working", "why": "", "at": now - 60, "sent": now - 600, "mid": "demo-p3", "n": 3}]
    rows += [{"text": f"Other ask {i}", "state": "answer-ready", "why": "", "at": now - 30 * i, "sent": now - 40 * i, "answer": f"u-{i}"} for i in range(extra)]
    return rows


def open_band(browser, served, monkeypatch, rows):
    open_at(browser, served, monkeypatch, "/v3/chat", PHONE, "light", doc=api_chat(motion=rows, waiting=[]))
    assert wait_for(browser, "!!document.querySelector('#chat-wait-band .wait-band-fold') && document.querySelector('#chat-wait-band').getClientRects().length > 0", 15.0)
    steady(browser, "#chat-pane")
    return browser.evaluate(STATE)


def test_three_prompts_are_one_row_with_a_count_and_the_head_counts_prompts(served, browser, monkeypatch):
    s = open_band(browser, served, monkeypatch, motion())
    assert s["rows"] == 1 and s["badges"] == ["3"], s
    assert s["head"] == "Waiting for an answer \u00b7 3", s["head"]


def test_the_fold_button_hides_the_rows_and_keeps_the_head_and_the_count(served, browser, monkeypatch):
    s = open_band(browser, served, monkeypatch, motion())
    assert s["tag"] == "BUTTON" and s["controls"] == "chat-strip-onit-panel" and s["expanded"] == "true" and s["foldH"] >= 44 and s["list"], s
    browser.evaluate("document.querySelector('#chat-wait-band .wait-band-fold').click(); ''")
    assert wait_for(browser, "document.querySelector('#chat-wait-band .wait-band-fold').getAttribute('aria-expanded') === 'false'", 10.0)
    s = browser.evaluate(STATE)
    assert s["band"] and not s["list"] and s["rows"] == 0 and s["head"] == "Waiting for an answer \u00b7 3" and s["stored"] == "1", s
    assert s["h"] < s["innerH"] * 0.2, f"a folded band is small: {s['h']} of {s['innerH']}"
    browser.evaluate("document.querySelector('#chat-wait-band .wait-band-fold').click(); ''")
    assert wait_for(browser, "document.querySelector('#chat-wait-band .wait-band-fold').getAttribute('aria-expanded') === 'true'", 10.0)
    s = browser.evaluate(STATE)
    assert s["list"] and s["rows"] == 1 and s["stored"] is None, s


def test_the_fold_survives_a_reload_and_a_new_row_does_not_unfold_it(served, browser, monkeypatch):
    open_band(browser, served, monkeypatch, motion())
    browser.evaluate("document.querySelector('#chat-wait-band .wait-band-fold').click(); ''")
    assert wait_for(browser, "localStorage.getItem('sala.chat.wait-folded') === '1'", 10.0)
    browser.send("Page.reload")
    assert wait_for(browser, "!!document.querySelector('#chat-wait-band .wait-band-fold') && document.querySelector('#chat-wait-band').getClientRects().length > 0", 20.0)
    steady(browser, "#chat-pane")
    s = browser.evaluate(STATE)
    assert s["expanded"] == "false" and not s["list"] and s["rows"] == 0, s
    now = int(time.time())
    browser.evaluate(f"""(() => {{ const m = window.__chat.motion.concat([{{ text: "A new ask", state: "working", why: "", at: {now}, sent: {now}, mid: "demo-p9" }}]);
      window.__chat = Object.assign({{}}, window.__chat, {{ motion: m }}); loadChatMarks(); return ''; }})()""")
    assert wait_for(browser, "document.querySelector('#chat-wait-band .wait-band-line').textContent.endsWith('4')", 10.0)
    s = browser.evaluate(STATE)
    assert s["expanded"] == "false" and not s["list"] and s["rows"] == 0 and s["head"] == "Waiting for an answer \u00b7 4", s
    assert s["h"] < s["innerH"] * 0.2, s


def test_no_row_draws_no_band(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/v3/chat", PHONE, "light", doc=api_chat(motion=[], waiting=[]))
    assert wait_for(browser, "!!document.querySelector('#chat-pane')", 15.0)
    steady(browser, "#chat-pane")
    assert not browser.evaluate(STATE)["band"]
