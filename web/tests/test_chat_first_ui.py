"""The chat view's messages at the start of the page (static/chatboot.js asks for the thread, chatlayer.js draws it), in a headless Chromium.

The rule: the thread waits for neither what says what the session is (the chat view's row, api/chat/session; the list on any other view) nor the message stream.
Every test here holds that answer back until it says so.
What a wrong answer costs: the owner looks at an empty chat for seconds, or sees a message twice, or loses one that is still on its way.
Runs when a Chromium is installed (conftest.py: `served`, `browser`), else is skipped. Names and texts are invented."""

from __future__ import annotations

import json
import os
import urllib.request

import pytest

from conftest import CHAT_READY, NAME
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import append, write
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

# Before any script of the page: the answer about the sessions (the row's, the list's) is held until window.__release(). __asked: every request; __streams: every stream's
# address; __emptied: a drawn thread was taken off the screen again. QUEUED: the outbox the stream is made to report right after its first reset.
# REFUSE: the read of the thread sent at the start of the page is answered 502. GATED: the answers of both thread reads also wait, the first until
# window.__first_lands() and the later ones until window.__live_lands(); the outbox then waits for window.__outbox(). PREFS: the saved settings' answer
# waits for window.__prefs_lands().
HOLD = """(() => {
  const QUEUED = %s, REFUSE = %s, GATED = %s, PREFS = %s, real = window.fetch.bind(window);
  const door = () => { let open; const shut = new Promise((r) => { open = r; }); return [shut, () => { open(); return ''; }]; };
  let release; const gate = new Promise((r) => { release = r; });
  window.__release = () => { release(); return ''; };
  const first = door(), live = door(), prefs = door();
  window.__first_lands = first[1]; window.__live_lands = live[1]; window.__prefs_lands = prefs[1];
  window.__asked = []; window.__streams = []; window.__emptied = false; window.__bubbled = false; window.__reset = false;
  window.fetch = (url, opts) => {
    const u = String(url); window.__asked.push(u);
    if (REFUSE && u === 'api/chat/thread?replies=1' && window.__asked.filter((x) => x === u).length === 1) return Promise.resolve(new Response('{}', { status: 502 }));
    if (PREFS && u === 'api/prefs' && !(opts && opts.method)) return prefs[0].then(() => real(url, opts));
    if (u === 'api/sessions' || u.startsWith('api/chat/session')) return gate.then(() => real(url, opts));
    if (GATED && u.startsWith('api/chat/thread?')) return (u.startsWith('api/chat/thread?n=') ? live : first)[0].then(() => real(url, opts));
    if (QUEUED && u.startsWith('api/chat/thread?n=')) return new Promise((r) => setTimeout(r, 500)).then(() => real(url, opts));
    return real(url, opts);
  };
  const Real = window.EventSource;
  window.EventSource = class extends Real {
    constructor(url) { super(url); window.__streams.push(String(url)); }
    addEventListener(type, f) {
      if (!QUEUED || type !== 'outbox') return super.addEventListener(type, f);
      const send = () => f({ data: JSON.stringify({ messages: QUEUED }) });
      super.addEventListener('reset', () => { window.__reset = true; if (GATED) window.__outbox = () => { send(); return ''; }; else setTimeout(send, 0); });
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


def open_held(browser, served, monkeypatch, size=PHONE, hash_="chat", queued=None, refuse=False, gated=False, thread=(), prefs_held=False) -> None:
    write(served, *(thread or (human(FIRST, 1), assistant(REPLY, 2))))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HOLD % (json.dumps(queued), json.dumps(refuse), json.dumps(gated), json.dumps(prefs_held))})
    open_page(browser, served, monkeypatch, size, hash_=hash_, ready=False, layer=True)


def thread_is(browser, want: list) -> None:
    wait_for(browser, f"JSON.stringify({THREAD}) === {json.dumps(json.dumps(want, separators=(',', ':')))}", 20.0)
    assert browser.evaluate(THREAD) == want


def release_and_take_over(browser) -> None:
    """The session's row answers, and the stream's takeover has read the thread once more."""
    before = len(browser.evaluate(THREAD_READS))
    browser.evaluate("window.__release()")
    assert wait_for(browser, f"window.__streams.length === 1 && {THREAD_READS}.length > {before}", 20.0)


def settled(browser) -> None:
    browser.evaluate("new Promise((r) => setTimeout(r, 1500))")


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_the_thread_is_asked_for_and_drawn_while_the_session_s_row_is_still_on_its_way(served, browser, monkeypatch, size):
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
    watch = "rows,chat,board,config,gone,dialog,logincard,usagecard,thread"
    assert browser.evaluate("window.__streams.map((u) => u.split('&page=')[0])") == [f"api/stream?watch={watch}&pid={os.getpid()}&backlog=0"]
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
    assert browser.evaluate("!document.querySelector('#chat > .empty[data-i18n=\"app.loadingTranscript\"]')")   # nor its loading line
    browser.evaluate("window.__release()")
    thread_is(browser, SHOWN)


def test_a_chat_session_that_is_not_running_keeps_no_thread_from_the_first_read(served, browser, monkeypatch):
    (served["settings"].claude_dir / "sessions" / f"{os.getpid()}.json").unlink()
    open_held(browser, served, monkeypatch)
    browser.evaluate("window.__release()")
    assert wait_for(browser, f"!!document.querySelector('#chat > *') && document.querySelector('#title .name').textContent.includes('Fake')", 20.0)   # the chat's display name, not the session's
    assert not browser.evaluate(f"document.querySelector('#title .name').textContent.includes({json.dumps(NAME)})")
    settled(browser)
    assert browser.evaluate("[document.querySelectorAll('#chat > .msg').length, document.body.classList.contains('chat-layer'), "
                            "document.body.classList.contains('chat-early'), window.__streams.filter((u) => u.includes('pid='))]") == [0, False, False, []]


def test_leaving_the_chat_before_the_row_answers_leaves_no_thread_behind(served, browser, monkeypatch):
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


PLACE = "[document.getElementById('chat-pane').scrollTop, document.querySelector('#chat > .msg').textContent.slice(0, 40)]"


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_the_page_is_settled_only_once_the_takeovers_read_is_in_and_that_read_keeps_the_readers_place(served, browser, monkeypatch, size):
    long = [line for n in range(15) for line in (human(f"Question {n} about the demo build.", 2 * n), assistant(f"Answer {n}.\n\n" + "A line of the report.\n\n" * 4, 2 * n + 1))]
    open_held(browser, served, monkeypatch, size, gated=True, thread=long)
    browser.evaluate("window.__first_lands()")
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg').length === 30", 20.0)
    # the reader scrolls up while the list is still on its way; a new message reaches the transcript before the takeover reads it
    assert browser.evaluate("(() => { const p = document.getElementById('chat-pane'); p.scrollTop = 200; chatScroll.pinned = false; return p.scrollTop; })()") == 200
    before = browser.evaluate(PLACE)
    browser.evaluate("window.__nodes = [...document.querySelectorAll('#chat > .msg')]; ''")
    append(served, human(LATER, 40))
    release_and_take_over(browser)
    # the drawing of the takeover's read is still to come: a test (or anything) that waits for the page must not be told it is ready
    assert wait_for(browser, "!!state.selected && !SalaThreadLayer.holds(state.selected)", 20.0)
    assert browser.evaluate(CHAT_READY) is False
    browser.evaluate("window.__live_lands()")
    assert wait_for(browser, CHAT_READY, 20.0)
    assert browser.evaluate("document.querySelectorAll('#chat > .msg').length") == 31
    # the second draw added the new message and took none of the reader's off the page: nothing under their eyes moved
    assert browser.evaluate("window.__nodes.every((n) => n.isConnected)")
    assert browser.evaluate(PLACE) == before


def test_a_first_read_that_lands_after_the_takeover_leaves_the_bubbles_to_the_read_asked_after_it(served, browser, monkeypatch):
    # the stream's takeover arrives while the first read is still out, and its outbox, which still calls the message queued, only after that read has landed
    open_held(browser, served, monkeypatch, queued=[queued(1, FIRST)], gated=True)
    browser.evaluate("window.__release()")
    assert wait_for(browser, "window.__reset === true", 20.0)
    browser.evaluate("window.__first_lands()")
    thread_is(browser, SHOWN)
    browser.evaluate("window.__outbox()")
    assert browser.evaluate(PENDING) == [FIRST]
    browser.evaluate("window.__live_lands()")
    assert wait_for(browser, f"{PENDING}.length === 0", 10.0), browser.evaluate(PENDING)
    thread_is(browser, SHOWN)


# a reply with a footer (shown only with Advanced on) whose one link runs over two lines on a phone
FOOTED = REPLY + "\n\nWrite-up: [the notes of the demo build, its checks and their results, the release and every follow-up](https://example.test/notes)"
# each footer: whether it is shown, then for each of its links whether its "wrapped" mark agrees with the lines it takes
FOOTERS = ("[...document.querySelectorAll('#chat .md.footer')].map((f) => [f.checkVisibility(), ...[...f.querySelectorAll('a')].map("
           "(a) => a.classList.contains('wrapped') === (a.getClientRects().length > 1))])")


@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_reply_footers_of_a_thread_drawn_before_the_saved_settings_answer_show_with_advanced_on(served, browser, monkeypatch, advanced, size):
    open_held(browser, served, monkeypatch, size, thread=(human(FIRST, 1), assistant(FOOTED, 2)), prefs_held=True)
    assert wait_for(browser, "!!document.querySelector('#chat .md.footer')", 20.0)
    assert browser.evaluate(FOOTERS) == [[False, True]]   # drawn on the defaults
    browser.evaluate("window.__prefs_lands()")
    assert wait_for(browser, f"JSON.stringify({FOOTERS}) === '[[true,true]]'", 20.0), browser.evaluate(FOOTERS)
    if size == PHONE:
        assert browser.evaluate("document.querySelector('#chat .md.footer a').getClientRects().length > 1")


def test_a_thread_drawn_before_the_saved_language_answers_is_worded_in_it(served, browser, monkeypatch):
    # another device changes the language after this page was served: a picture's words are plain text in the message's node, rewritten by no attribute
    dot = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    picture = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": dot}}, {"type": "text", "text": FIRST}]
    open_held(browser, served, monkeypatch, thread=(human(picture, 1), assistant(REPLY, 2)), prefs_held=True)
    assert wait_for(browser, "!!document.querySelector('#chat .thumb')", 20.0)
    english = browser.evaluate("document.querySelector('#chat .thumb').alt")
    urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": "ko"}).encode(), method="PUT",
                                                  headers={"Content-Type": "application/json"}), timeout=10).read()
    browser.evaluate("window.__prefs_lands()")
    worded = "SalaI18n.lang === 'ko' && document.querySelector('#chat .thumb').alt === tl('app.img.alt')"
    assert wait_for(browser, worded, 20.0), browser.evaluate("[SalaI18n.lang, document.querySelector('#chat .thumb').alt]")
    assert browser.evaluate("document.querySelector('#chat .thumb').alt") != english
    assert browser.evaluate("[...document.querySelectorAll('#chat > .msg')].length") == 2   # drawn again in place, not beside the first drawing
