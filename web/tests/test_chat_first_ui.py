"""The chat view's messages at the start of the page (static/chatboot.js asks for the thread, chatlayer.js draws it), in a headless Chromium.

The rule: the thread waits for neither the session list nor the message stream. Every test here holds the list's answer back until it says so.
What a wrong answer costs: the owner looks at an empty chat for seconds, or sees a message twice, or loses one that is still on its way.
Runs when a Chromium is installed (conftest.py: `served`, `browser`), else is skipped. Names and texts are invented."""

from __future__ import annotations

import json
import os

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import DESKTOP, PHONE, open_page
from test_chatturns import assistant, human

FIRST, REPLY, LATER = "Please check the demo build.", "The demo build passed.", "And the tests?"
SHOWN = [["me", FIRST], ["reply", REPLY]]

THREAD = """[...document.querySelectorAll('#chat > .msg:not(.local)')].map((m) => [m.classList.contains('user') ? 'me' : 'reply',
  [...m.querySelectorAll(':scope > .bubble, :scope > .md')].map((n) => n.textContent.trim()).join(' / ')])"""
PENDING = "[...document.querySelectorAll('#chat > .msg.local .bubble')].map((n) => n.textContent)"
THREAD_READS = "window.__asked.filter((u) => u.startsWith('api/chat/thread'))"
# the thread on screen: visible, in the chat view's layout
VISIBLE = """document.body.classList.contains('chat-layer') && [...document.querySelectorAll('#chat > .msg')].every(
  (n) => n.checkVisibility({ checkVisibilityCSS: true, visibilityProperty: true }) && n.getBoundingClientRect().height > 0)"""

# Before any script of the page: the session list's answer is held until window.__release(). __asked: every request; __streams: every stream's
# address; __emptied: a drawn thread was taken off the screen again. QUEUED: the outbox the stream is made to report right after its first reset.
# REFUSE: the read of the thread sent at the start of the page is answered 502.
HOLD = """(() => {
  const QUEUED = %s, REFUSE = %s, real = window.fetch.bind(window);
  let release; const gate = new Promise((r) => { release = r; });
  window.__release = () => { release(); return ''; };
  window.__asked = []; window.__streams = []; window.__emptied = false; window.__bubbled = false;
  window.fetch = (url, opts) => {
    const u = String(url); window.__asked.push(u);
    if (REFUSE && u === 'api/chat/thread?replies=1' && window.__asked.filter((x) => x === u).length === 1) return Promise.resolve(new Response('{}', { status: 502 }));
    if (u === 'api/sessions') return gate.then(() => real(url, opts));
    if (QUEUED && u.startsWith('api/chat/thread?n=')) return new Promise((r) => setTimeout(r, 500)).then(() => real(url, opts));
    return real(url, opts);
  };
  const Real = window.EventSource;
  window.EventSource = class extends Real {
    constructor(url) { super(url); window.__streams.push(String(url)); }
    addEventListener(type, f) {
      if (!QUEUED || type !== 'outbox') return super.addEventListener(type, f);
      super.addEventListener('reset', () => setTimeout(() => f({ data: JSON.stringify({ messages: QUEUED }) }), 0));
    }
  };
  let drawn = false;
  new MutationObserver(() => {
    const n = document.querySelectorAll('#chat > .msg').length;
    if (drawn && !n) window.__emptied = true;
    drawn = drawn || !!n;
    if (document.querySelector('#chat > .msg.local')) window.__bubbled = true;
  }).observe(document, { childList: true, subtree: true });
})()"""


def open_held(browser, served, monkeypatch, size=PHONE, hash_="chat", queued=None, refuse=False) -> None:
    write(served, human(FIRST, 1), assistant(REPLY, 2))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HOLD % (json.dumps(queued), json.dumps(refuse))})
    open_page(browser, served, monkeypatch, size, hash_=hash_, ready=False, layer=True)


def thread_is(browser, want: list) -> None:
    wait_for(browser, f"JSON.stringify({THREAD}) === {json.dumps(json.dumps(want, separators=(',', ':')))}", 20.0)
    assert browser.evaluate(THREAD) == want


def release_and_take_over(browser) -> None:
    """The list answers, and the stream's takeover has read the thread once more."""
    before = len(browser.evaluate(THREAD_READS))
    browser.evaluate("window.__release()")
    assert wait_for(browser, f"window.__streams.length === 1 && {THREAD_READS}.length > {before}", 20.0)


def settled(browser) -> None:
    browser.evaluate("new Promise((r) => setTimeout(r, 1500))")


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_the_thread_is_asked_for_and_drawn_while_the_session_list_is_still_on_its_way(served, browser, monkeypatch, size):
    open_held(browser, served, monkeypatch, size)
    thread_is(browser, SHOWN)
    assert browser.evaluate(VISIBLE)
    assert browser.evaluate("[window.__streams, " + THREAD_READS + "]") == [[], ["api/chat/thread?replies=1"]]
    browser.evaluate("window.__first = document.querySelector('#chat > .msg'); ''")
    # no session is selected yet to send to: a press of send does nothing, and the words stay in the box
    typed = "setText('hello'); refreshSendButton(); send(); [getText(), document.querySelector('#send').disabled, " + PENDING + "]"
    assert browser.evaluate(typed) == ["hello", True, []]
    release_and_take_over(browser)
    settled(browser)
    thread_is(browser, SHOWN)   # nothing twice, nothing lost
    assert browser.evaluate("[getText(), document.querySelector('#send').disabled]") == ["hello", False]
    assert browser.evaluate("window.__streams") == [f"api/s/{os.getpid()}/stream?backlog=0"]
    # the stream's takeover kept what was on screen: the same nodes, never an empty or a loading chat between
    assert browser.evaluate("[window.__first === document.querySelector('#chat > .msg'), window.__emptied]") == [True, False]


def queued(n: int, text: str) -> dict:
    return {"id": f"m{n}", "cid": f"c{n}", "text": text, "uploads": [], "state": "queued", "reason": None, "created": 0, "updated": n}


def test_messages_still_on_their_way_are_neither_doubled_nor_lost_when_the_stream_takes_over(served, browser, monkeypatch):
    # the outbox still calls the first message queued although the transcript has it; the second has not reached the transcript
    open_held(browser, served, monkeypatch, queued=[queued(1, FIRST), queued(2, LATER)])
    thread_is(browser, SHOWN)
    release_and_take_over(browser)
    assert wait_for(browser, f"window.__bubbled && JSON.stringify({PENDING}) === {json.dumps(json.dumps([LATER], separators=(',', ':')))}", 20.0), browser.evaluate(PENDING)
    settled(browser)
    assert browser.evaluate(PENDING) == [LATER]
    thread_is(browser, SHOWN)


def test_a_refused_first_read_leaves_the_page_to_open_the_chat_as_before(served, browser, monkeypatch):
    open_held(browser, served, monkeypatch, refuse=True)
    assert wait_for(browser, "window.__asked.includes('api/chat/thread?replies=1') && !document.body.classList.contains('chat-early')", 20.0)
    assert browser.evaluate("[document.querySelectorAll('#chat > .msg, #chat > .cl-fail').length, document.body.classList.contains('chat-layer')]") == [0, False]
    browser.evaluate("window.__release()")
    thread_is(browser, SHOWN)


def test_a_chat_session_that_is_not_running_keeps_no_thread_from_the_first_read(served, browser, monkeypatch):
    (served["settings"].claude_dir / "sessions" / f"{os.getpid()}.json").unlink()
    open_held(browser, served, monkeypatch)
    browser.evaluate("window.__release()")
    assert wait_for(browser, f"!!document.querySelector('#chat > *') && document.querySelector('#title .name').textContent.includes({json.dumps(NAME)})", 20.0)
    settled(browser)
    assert browser.evaluate("[document.querySelectorAll('#chat > .msg').length, document.body.classList.contains('chat-layer'), "
                            "document.body.classList.contains('chat-early'), window.__streams]") == [0, False, False, []]


def test_leaving_the_chat_before_the_list_answers_leaves_no_thread_behind(served, browser, monkeypatch):
    open_held(browser, served, monkeypatch)
    thread_is(browser, SHOWN)
    browser.evaluate("go('#jobs'); ''")
    assert wait_for(browser, "document.body.classList.contains('jobs-open')", 10.0)
    gone = "[document.querySelectorAll('#chat > .msg').length, ...['chat-layer', 'chat-early', 'chat-session'].map((c) => document.body.classList.contains(c))]"
    assert browser.evaluate(gone) == [0, False, False, False]
    browser.evaluate("window.__release()")
    assert wait_for(browser, "state.listRead === true", 20.0)
    settled(browser)
    assert browser.evaluate(gone) == [0, False, False, False]
    browser.evaluate("go('#chat'); ''")
    thread_is(browser, SHOWN)


@pytest.mark.parametrize("view,cls,read", [("jobs", "jobs-open", "api/jobs"), ("harness", "harness-open", "api/harness")])
def test_a_page_that_reads_nothing_of_the_session_list_is_drawn_without_it(served, browser, monkeypatch, view, cls, read):
    open_held(browser, served, monkeypatch, DESKTOP, hash_=view)
    assert wait_for(browser, f"document.body.classList.contains('{cls}') && window.__asked.some((u) => u.startsWith('{read}'))", 20.0)
    assert browser.evaluate("state.listRead !== true")
