"""The answer-ready line of the chat strip in a headless Chromium (the server side, the press log is test_chat_press.py, the open route test_chat_open.py).

Held here, with api/chat replaced in the page and the press route answered by a spy:
  - an answer-ready row says "Reply ready", shows the reply's first words under its title, and only the OLDEST one is a button (role, tab stop, pointer);
  - the reply's words are text, never markup: a reply head with tags makes no element;
  - a press posts the held reply's uuid to api/chat/open (the server types the one prompt; the page itself posts nothing to api/outbox); the row then says "Writing..." and is
    no button; a second press while the first is out posts nothing; a refused press (an older reply first, a reply no longer held, any other refusal) says so beside the list;
  - with no session running (the server answers session:false) nothing is "Writing": the original messages are drawn as text under the second list, with a note and a close button;
  - a deliver-now row stays a quiet "Arrived" with no button, and a row of the stored list is as before.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import ROW, SPY_POST
from helpers_chat_session_view_ui import DESKTOP
from test_chat_onit_ui import open_states

PRESS_SPY = """(() => { window.__press = []; window.__pressStatus = 200; window.__pressBody = { ok: true, again: false, opened: "u-old", message: { state: "queued", id: "m1" } }; const real = window.fetch;
  window.fetch = (u, o) => {
    if (String(u).startsWith("api/chat/open")) { window.__press.push(JSON.parse(o.body)); return Promise.resolve(new Response(JSON.stringify(window.__pressBody), { status: window.__pressStatus, headers: { "Content-Type": "application/json" } })); }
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


def test_a_press_posts_the_reply_to_the_open_route_and_the_row_says_writing(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(SPY_POST)
    browser.evaluate(PRESS_SPY)
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    assert wait_for(browser, "window.__press.length === 1", 10.0)
    assert browser.evaluate("window.__press") == [{"uuid": "u-old"}] and browser.evaluate("window.__posts") == []
    assert wait_for(browser, "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].some((r) => r.querySelector('.back-state').textContent === 'Writing...')", 10.0)
    by = {r["title"]: r for r in rows(browser)}
    assert by["Older ask"]["label"] == "Writing..." and by["Older ask"]["role"] is None, "no button while it is written"
    assert by["Newer ask"]["label"] == "Reply ready"
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    browser.evaluate(ROW % json.dumps("Newer ask") + ".click(); ''")
    time.sleep(0.3)
    assert browser.evaluate("window.__press.length") == 1                                              # a row that is being written, and a line that is not the oldest, are no button


def test_an_older_reply_first_says_so_beside_the_list(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    browser.evaluate("window.__pressStatus = 409; window.__pressBody = { ok: false, error: 'an older reply is held first', oldest: 'u-x' }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    note = "(document.querySelector('#chat-strip-onit-panel .wait-err') || {}).textContent"
    assert wait_for(browser, note + " === 'An older reply is waiting first. The list was read again.'", 10.0)
    assert [r["label"] for r in rows(browser)][:2] == ["Reply ready", "Reply ready"], "a refused press writes nothing"


def test_a_reply_no_longer_held_has_its_own_note_and_another_refusal_the_generic_one(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    note = "(document.querySelector('#chat-strip-onit-panel .wait-err') || {}).textContent"
    browser.evaluate("window.__pressStatus = 404; window.__pressBody = { ok: false, error: 'not held' }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    assert wait_for(browser, note + " === 'That reply is already shown or no longer waiting. The list was read again.'", 10.0)
    browser.evaluate("window.__pressStatus = 500; window.__pressBody = { ok: false, error: 'boom' }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    assert wait_for(browser, note + " === 'Could not open the reply. The list was read again.'", 10.0)


def test_with_no_session_the_original_messages_are_drawn_as_text_and_nothing_is_written(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    browser.evaluate("window.__pressBody = { uuid: 'u-old', session: false, no_addresses: false, items: [{ id: 'i1', text: %s, ts: %d, src: '', frm: '' }] }; ''" % (json.dumps(HOSTILE), int(time.time() * 1000)))
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    box = "document.querySelector('#chat-strip-onit-panel .open-orig')"
    assert wait_for(browser, "!!" + box + " && !" + box + ".hidden && " + box + ".querySelector('.open-orig-text') !== null", 10.0)
    got = browser.evaluate("({ text: %s.querySelector('.open-orig-text').textContent, kids: %s.querySelector('.open-orig-text').children.length, note: %s.querySelector('.open-orig-note').textContent, when: %s.querySelector('.open-orig-when').textContent })" % (box, box, box, box))
    assert got["text"] == HOSTILE and got["kids"] == 0, "text, never markup"
    assert got["note"].startswith("No session is running, so nothing was sent.") and got["when"].startswith("Received ")
    assert browser.evaluate("window.__pwned === undefined") is True
    assert [r["label"] for r in rows(browser)][:2] == ["Reply ready", "Reply ready"], "no row says Writing"
    browser.evaluate(box + ".querySelector('.open-orig-close').click(); ''")
    assert browser.evaluate(box + ".hidden") is True


def test_a_reply_with_no_original_on_record_says_so(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    browser.evaluate("window.__pressBody = { uuid: 'u-old', session: false, no_addresses: true, items: [] }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    box = "document.querySelector('#chat-strip-onit-panel .open-orig')"
    assert wait_for(browser, "!!" + box + " && !" + box + ".hidden && " + box + ".querySelector('.open-orig-note').textContent.includes('no original message')", 10.0)
    assert browser.evaluate(box + ".querySelectorAll('.open-orig-text').length") == 0


def test_a_live_session_with_no_original_on_record_says_so_without_a_failure_note(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    browser.evaluate("window.__pressBody = { uuid: 'u-old', session: true, no_addresses: true, items: [] }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    box = "document.querySelector('#chat-strip-onit-panel .open-orig')"
    assert wait_for(browser, "!!" + box + " && !" + box + ".hidden && " + box + ".querySelector('.open-orig-note') !== null", 10.0)
    note = browser.evaluate(box + ".querySelector('.open-orig-note').textContent")
    assert note.startswith("Nothing was sent") and "No session is running" not in note
    assert not browser.evaluate("(document.querySelector('#chat-strip-onit-panel .wait-err') || {}).textContent"), "no failure note"
    assert [r["label"] for r in rows(browser)][:2] == ["Reply ready", "Reply ready"], "no row says Writing"
    browser.evaluate(box + ".querySelector('.open-orig-close').click(); ''")
    assert browser.evaluate(box + ".hidden") is True
    assert browser.evaluate("document.activeElement !== document.body"), "focus stays in the strip after Close"


def test_a_taken_open_clears_an_earlier_originals_block(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP, motion=held_rows())
    browser.evaluate(PRESS_SPY)
    browser.evaluate("window.__pressBody = { uuid: 'u-old', session: false, no_addresses: true, items: [] }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    box = "document.querySelector('#chat-strip-onit-panel .open-orig')"
    assert wait_for(browser, "!!" + box + " && !" + box + ".hidden", 10.0)
    browser.evaluate("window.__pressBody = { ok: true, again: false, opened: 'u-old', message: { state: 'queued', id: 'm1' } }; ''")
    browser.evaluate(ROW % json.dumps("Older ask") + ".click(); ''")
    assert wait_for(browser, box + ".hidden === true && " + box + ".children.length === 0", 10.0)
