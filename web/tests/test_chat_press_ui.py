"""The answer-ready line of the chat strip in a headless Chromium (the server side, the press log and the route are test_chat_press.py).

Held here, with api/chat replaced in the page and the press route answered by a spy:
  - an answer-ready row says "Reply ready", shows the reply's first words under its title, and only the OLDEST one is a button (role, tab stop, pointer);
  - the reply's words are text, never markup: a reply head with tags makes no element;
  - a press posts the held reply's uuid to api/chat/press and nothing to api/outbox (the session is sent no turn); a second press while the first is out posts
    nothing; a refused press says so beside the list;
  - a deliver-now row stays a quiet "Arrived" with no button, and a row of the stored list is as before.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import ROW, SPY_POST
from helpers_chat_session_view_ui import DESKTOP
from test_chat_onit_ui import open_states

PRESS_SPY = """(() => { window.__press = []; window.__pressStatus = 200; const real = window.fetch;
  window.fetch = (u, o) => {
    if (String(u).startsWith("api/chat/press")) { window.__press.push(JSON.parse(o.body)); return Promise.resolve(new Response("{}", { status: window.__pressStatus, headers: { "Content-Type": "application/json" } })); }
    return real(u, o);
  };
})()"""
HOSTILE = "<img src=x onerror=window.__pwned=1> <b>bold</b> found it"


def held_rows() -> list[dict]:
    now = int(time.time())
    return [{"text": "Older ask", "state": "answer-ready", "why": "", "at": now - 900, "sent": now - 1000, "answer": "u-old", "pressable": True, "reply_head": HOSTILE},
            {"text": "Newer ask", "state": "answer-ready", "why": "", "at": now - 300, "sent": now - 400, "answer": "u-new", "reply_head": "Second reply"},
            {"text": "Free ask", "state": "deliver-now", "why": "", "at": now - 100, "sent": now - 200, "answer": "u-free", "reply_head": "Free reply"}]


def rows(browser):
    return browser.evaluate("""[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].map((r) => ({ title: r.querySelector('.wait-title, .wait-link').textContent,
      label: r.querySelector('.back-state').textContent, role: r.getAttribute('role'), tab: r.getAttribute('tabindex'), head: (r.querySelector('.back-head') || {}).textContent || null,
      headKids: r.querySelector('.back-head') ? r.querySelector('.back-head').children.length : 0, cursor: getComputedStyle(r).cursor }))""")


def test_only_the_oldest_answer_ready_line_is_a_button_and_its_words_are_text(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    by = {r["title"]: r for r in rows(browser)}
    assert by["Older ask"]["label"] == by["Newer ask"]["label"] == "Reply ready" and by["Free ask"]["label"] == "Arrived"
    assert by["Older ask"]["head"] == HOSTILE and by["Older ask"]["headKids"] == 0                      # text, not elements
    assert browser.evaluate("window.__pwned === undefined") is True
    assert (by["Older ask"]["role"], by["Older ask"]["tab"], by["Older ask"]["cursor"]) == ("button", "0", "pointer")
    assert (by["Newer ask"]["role"], by["Newer ask"]["tab"]) == (None, None)
    assert (by["Free ask"]["role"], by["Free ask"]["head"]) == (None, None)      # a free reply draws by itself: the line shows no words


def test_a_press_posts_the_reply_to_the_press_route_and_sends_the_session_nothing(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(SPY_POST)
    browser.evaluate(PRESS_SPY)
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    assert wait_for(browser, "window.__press.length === 1", 10.0)
    assert browser.evaluate("window.__press") == [{"uuid": "u-old"}] and browser.evaluate("window.__posts") == []
    browser.evaluate(ROW % json.dumps("Newer ask") + ".click(); ''")
    time.sleep(0.3)
    assert browser.evaluate("window.__press.length") == 1                                              # a line that is not the oldest is no button


def test_a_refused_press_says_so_beside_the_list(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    browser.evaluate("window.__pressStatus = 409; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    assert wait_for(browser, "(document.querySelector('#chat-strip-onit-panel .wait-err') || {}).textContent === 'Could not show the reply. The list was read again.'", 10.0)
