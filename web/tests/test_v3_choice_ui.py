"""The /v3 page's choice card in a headless Chromium (the sixth stage of the second page; test_v3_choice.py holds what needs no browser).

What is held (390 x 844 and 1280 x 800, light and dark, against the real server with api/s/<pid>/dialog and api/chat answered by a stand-in, the thread the
server's own of a transcript with a message of the owner's):
  - a session that waits on a choice has its card in a box that is the first child of the thread's pane, under the bar and above the thread, with the
    session's name over it: a button for each option, none of them under 44 px, all inside the window, no sideways scroll; the thread has no card;
  - the box stays at the top of the pane when the thread is scrolled; one tap on an option sends that option's number with the words of the question
    once, the card is gone within 4 s, the thread keeps its place and the composer its draft;
  - a card that has gone stale (the question changed under it) answers nothing and says so;
  - the card is the page's own (the same classes and the same rows as at `/`, where it stays at the end of the thread and there is no box);
  - requests: with a session waiting the dialog is read at most once in 2 s; nothing is read while the page is hidden; a session that does not wait
    is read no faster than the old page reads it.

Not held here: a card for a session that is not the open one (the page reads the open session's pane only; the card for every session waits for the
shared card work), a real Claude pane's dialog in all its shapes (the cards here are the page's own recorded shapes), the installed app, and the
request count over a full minute (tests/v3_probe.py counts it; the test counts a few seconds and holds the pace). Names and texts are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import CHAT_READY, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat, code_transcript, open_page
from helpers_question_card_ui import choice, multi

PHONE, DESKTOP = (390, 844), (1280, 800)
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
SCHEMES = [pytest.param(False, id="light"), pytest.param(True, id="dark")]
WAITING = pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
IDLE = pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)

# api/chat (the strip) answers `chat`, nothing waiting; api/chat/thread stays the server's. api/s/<pid>/dialog answers `window.__card` and a post answers
# `window.__reply` ({status, body}); a post that is taken (ok) ends the question. Every read is kept with its time in `window.__gets`, every post in
# `window.__posts`, every address asked in `window.__pids`, every stream the page opens in `window.__streams` (WORD says a topic changed on the newest one)
STUB = """(() => {
  if (window.top !== window) return;
  const real = window.fetch.bind(window), json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
  const chat = %s; chat.count = (chat.motion || []).length;
  window.__card = %s; window.__posts = []; window.__gets = []; window.__pids = new Set(); window.__reply = { status: 200, body: { ok: true, sent: [] } };
  window.fetch = (url, opts) => {
    if (String(url) === "api/chat") return Promise.resolve(json(chat));
    const m = /^api\\/s\\/(\\d+)\\/dialog/.exec(String(url));
    if (m) {
      window.__pids.add(m[1]);
      if (opts && opts.method === "POST") {
        window.__posts.push(JSON.parse(opts.body));
        if (window.__reply.body.ok) window.__card = null;
        return Promise.resolve(json(window.__reply.body, window.__reply.status));
      }
      window.__gets.push(Date.now());
      return Promise.resolve(json({ card: window.__card }));
    }
    return real(url, opts);
  };
  window.__streams = [];
  window.EventSource = class extends window.EventSource { constructor(...a) { super(...a); window.__streams.push(this); } };
})()"""
# the stream's `changed {topic: dialog}`, as the server says it
WORD = "window.__streams.at(-1).dispatchEvent(new MessageEvent('changed', { data: JSON.stringify({ topic: 'dialog' }) })); "


def open_v3(browser, served, monkeypatch, size, card, dark=False, path="v3/chat") -> None:
    """The page at `path` (`/` form: the old page) at `size`, the chat session's own layer on, its transcript a message of the owner's and a reply,
    its dialog answered by `card` (None: no question)."""
    transcript_file(served).write_text(code_transcript(), encoding="utf-8")
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % (json.dumps(api_chat(waiting=[])), json.dumps(card))})
    open_page(browser, served, monkeypatch, size, hash_=path, layer=True, ready=False)
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})


def card_up(browser) -> None:
    assert wait_for(browser, "!!document.querySelector('#v3-choice > .q-card') && !document.getElementById('v3-choice').hidden", 20.0)


def scroll_thread_up(browser) -> None:
    """Long thread, the reader scrolled up from the bottom. A draw of the thread puts #chat's children back, which drops the spacer, and scrolls to the bottom
    while the page is pinned; the phone page gets no animation frames here, so its scroll handler (which unpins) never runs and the test unpins by hand, as the
    page does when a reader scrolls up. So: wait for the thread's messages, add the spacer, scroll to 600 and unpin, and see the scroll and the spacer hold."""
    assert wait_for(browser, CHAT_READY, 20.0), browser.evaluate("document.getElementById('chat').innerHTML.slice(0, 300)")
    assert browser.evaluate("""(() => { const s = document.createElement('div'); s.id = 'spacer'; s.style.height = '3000px'; document.getElementById('chat').append(s);
      const p = document.getElementById('chat-pane'); p.scrollTop = 600; chatScroll.pinned = false; return p.scrollTop; })()""") == 600
    time.sleep(0.5)
    assert browser.evaluate("document.getElementById('chat-pane').scrollTop") == 600 and browser.evaluate("!!document.getElementById('spacer')")


LOOK = r"""(() => {
  const box = document.getElementById('v3-choice'), card = box.querySelector(':scope > .q-card'), pane = document.getElementById('chat-pane');
  const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight, r = (n) => n.getBoundingClientRect();
  const btns = [...card.querySelectorAll('button')].map((b) => ({ h: r(b).height, l: r(b).left, rt: r(b).right, t: r(b).top, b: r(b).bottom, cls: b.className }));
  const root = document.scrollingElement;
  return { first: pane.firstElementChild === box, inChat: !!document.querySelector('#chat .q-card'), vw, vh, btns, opts: card.querySelectorAll('button.q-opt').length,
           name: box.querySelector('.v3-choice-name').textContent, top: r(box).top, paneTop: r(pane).top, boxBottom: r(box).bottom, boxRight: r(box).right,
           page: [root.scrollWidth, root.clientWidth], pane: [pane.scrollWidth, pane.clientWidth], card: [card.scrollWidth, card.clientWidth],
           chatName: chatView.data.name }; })()"""


@pytest.mark.parametrize("dark", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
@WAITING
def test_a_waiting_choice_is_a_card_at_the_top_of_the_pane_with_the_sessions_name_and_buttons_inside_the_window(served, browser, monkeypatch, size, dark):
    open_v3(browser, served, monkeypatch, size, choice(3), dark)
    card_up(browser)
    m = browser.evaluate(LOOK)
    assert m["first"] and not m["inChat"], m
    assert m["opts"] == 3, m
    assert m["name"] == f"{m['chatName']} is waiting for your choice", m
    assert abs(m["top"] - m["paneTop"] - 52) <= 1, m      # the box is the top of the pane, under the floating controls (the chat session's pill, at both sizes)
    btns = [b for b in m["btns"] if "q-opt" in b["cls"]]
    assert btns and all(b["h"] >= 43.5 for b in m["btns"]), m           # every button, the options and Cancel
    assert all(b["l"] >= -0.5 and b["rt"] <= m["vw"] + 0.5 and b["t"] >= 0 and b["b"] <= m["vh"] for b in m["btns"]), m
    assert m["page"][0] <= m["page"][1] and m["pane"][0] <= m["pane"][1] and m["card"][0] <= m["card"][1], m
    assert m["boxBottom"] <= m["vh"] * 0.6 + 40, m                     # the thread keeps room


@WAITING
def test_a_multi_choice_is_the_same_card_with_its_checkboxes_and_one_send(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE, multi(3))
    card_up(browser)
    assert browser.evaluate("document.querySelectorAll('#v3-choice > .q-card input[type=checkbox]').length") == 3
    assert browser.evaluate("document.querySelectorAll('#v3-choice > .q-card .q-send').length") == 1


@WAITING
def test_the_box_stays_at_the_top_of_the_pane_when_the_thread_is_scrolled(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE, choice(3))
    card_up(browser)
    scroll_thread_up(browser)
    top = browser.evaluate("document.getElementById('v3-choice').getBoundingClientRect().top - document.getElementById('chat-pane').getBoundingClientRect().top")
    assert abs(top - 52) <= 1, top      # phone: the box sticks at the pane's padding edge, under the floating controls


@pytest.mark.parametrize("size", SIZES)
@WAITING
def test_a_tap_on_an_option_answers_once_with_the_questions_words_and_the_card_goes_while_the_thread_and_the_draft_stay(served, browser, monkeypatch, size):
    card = choice(3)
    open_v3(browser, served, monkeypatch, size, card)
    card_up(browser)
    browser.evaluate("setText('my draft'); ''")
    scroll_thread_up(browser)
    # the place of the spacer's top in the window, which is what the reader sees of the thread
    seen = "document.getElementById('spacer').getBoundingClientRect().top"
    before = browser.evaluate(seen)
    browser.evaluate("document.querySelector('#v3-choice > .q-card button.q-opt').click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert browser.evaluate("window.__posts") == [{"expect": card["text"], "key": "1"}]
    assert wait_for(browser, "!document.querySelector('.q-card') && document.getElementById('v3-choice').hidden", 4.0)
    time.sleep(0.3)
    assert browser.evaluate("window.__posts.length") == 1
    assert browser.evaluate("getText()") == "my draft"
    after = browser.evaluate(seen)
    assert abs(after - before) <= 2, (before, after)


@WAITING
def test_a_stale_card_answers_nothing_and_says_so(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE, choice(3))
    card_up(browser)
    # the pane's question changed under the card: the server refuses the answer (its words differ) and the card is not taken. The change and the
    # tap are one script: the stream's word of the dialog can come at any time, and between two it would draw the new question before the tap
    browser.evaluate("window.__reply = { status: 409, body: { ok: false, changed: true } }; window.__card = " + json.dumps({**choice(2), "text": "Another question\n1. A\n2. B"}) +
                     "; document.querySelector('#v3-choice > .q-card button.q-opt').click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert wait_for(browser, "document.getElementById('send-status').textContent === 'The question changed. Read it again.'", 5.0)
    assert browser.evaluate("window.__posts[0].expect") == choice(3)["text"]
    # the card is drawn again from what the pane shows now: the new question, two options
    assert wait_for(browser, "document.querySelectorAll('#v3-choice > .q-card button.q-opt').length === 2", 5.0)
    assert browser.evaluate("window.__posts.length") == 1


@WAITING
def test_a_waiting_session_is_not_polled_under_the_stream_and_at_most_once_in_two_seconds_without_it(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE, choice(3))
    card_up(browser)
    time.sleep(2.0)                                                  # the stream's first word of each topic is in
    browser.evaluate("window.__gets.length = 0; ''")
    time.sleep(5.0)
    assert browser.evaluate("window.__gets") == [], "the open stream says when the pane's card differs"
    browser.evaluate("state.es.close(); window.__gets.length = 0; ''")
    time.sleep(7.0)
    gets = browser.evaluate("window.__gets")
    assert 2 <= len(gets) <= 4, gets                                 # one in 2 s: at most 30 in a minute
    assert all(b - a >= 1900 for a, b in zip(gets, gets[1:])), gets
    assert browser.evaluate("[...window.__pids]") and len(browser.evaluate("[...window.__pids]")) == 1


@WAITING
def test_nothing_is_read_while_the_page_is_hidden(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE, choice(3))
    card_up(browser)
    browser.evaluate("Object.defineProperty(document, 'hidden', { get: () => true, configurable: true }); window.__gets.length = 0; ''")
    # no visibilitychange, so the stream stays open: a word on it reads nothing either
    browser.evaluate(WORD + "''")
    time.sleep(5.0)
    assert browser.evaluate("window.__gets.length") == 0


@IDLE
def test_no_question_gives_no_card_and_a_session_that_does_not_wait_is_read_no_faster_than_the_old_page_reads_it(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE, None)
    assert wait_for(browser, "document.getElementById('v3-choice') !== null && window.__gets.length >= 1", 20.0)
    assert browser.evaluate("document.getElementById('v3-choice').hidden")
    assert browser.evaluate("document.querySelectorAll('.q-card').length") == 0
    browser.evaluate("window.__gets.length = 0; ''")
    time.sleep(6.0)
    gets = browser.evaluate("window.__gets")
    assert len(gets) <= 2 and all(b - a >= 4900 for a, b in zip(gets, gets[1:])), gets     # the card's own slow pace for a session that does not wait
