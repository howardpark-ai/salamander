"""The bars under the chat thread (the band of messages waiting for an answer, the model line) are there in the frame that first shows the newest message, so that
message never moves while the rest of the page loads (static/chatboot.js, chatlayer.js early, app.js selectSession), in a headless Chromium.

What a wrong answer costs: on a phone the newest message jumps up, once for each bar that turns up after it.
The answers the page waits for after the thread are held back by a fixed time each, the way a busy server gives them. Every frame is measured.
Runs when a Chromium is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

from conftest import CHAT_READY
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import PHONE, api_chat, open_page
from test_chat_newest_first_ui import thread

NEWEST = "a99"

# api/chat answers after the thread, the chat session's row after that, and the stream's read of the thread last. CHAT: api/chat's answer, or null: it fails
SLOW = """(() => {
  const CHAT = %s, real = window.fetch.bind(window), after = (ms) => new Promise((r) => setTimeout(r, ms));
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u === 'api/chat') return after(600).then(() => CHAT ? new Response(JSON.stringify(CHAT), { headers: { 'Content-Type': 'application/json' } }) : Promise.reject(new TypeError('staged')));
    if (u.startsWith('api/chat/session')) return after(900).then(() => real(url, opts));
    return real(url, opts);
  };
  const Real = window.EventSource;
  window.EventSource = class {
    static CLOSED = 2;
    constructor(url) { this.on = []; this.es = null; this.shut = false;
      setTimeout(() => { if (this.shut) return; this.es = new Real(url); for (const [t, f] of this.on) this.es.addEventListener(t, f); }, 900); }
    addEventListener(t, f) { if (this.es) this.es.addEventListener(t, f); else this.on.push([t, f]); }
    close() { this.shut = true; if (this.es) this.es.close(); }
    get readyState() { return this.es ? this.es.readyState : this.shut ? 2 : 0; }
  };
})()"""

# each frame that shows the newest message: where it stands, and which bars are under the thread. `UP`: the reader scrolls up in the first such frame, and the
# message then at the top of the view is followed instead
FRAMES = """(() => {
  const UP = %s, frames = window.__frames = [];
  let follow = null;
  const read = () => {
    const newest = document.querySelector('#chat > .msg[data-uuid="%s"]'), pane = document.querySelector('#chat-pane');
    if (newest && newest.getClientRects().length) {
      if (!follow) {
        follow = '%s';
        if (UP) {
          pane.scrollTop -= 500;
          pane.dispatchEvent(new Event('scroll'));
          const top = pane.getBoundingClientRect().top;
          follow = [...document.querySelectorAll('#chat > .msg[data-uuid]')].find((n) => n.getBoundingClientRect().bottom > top).dataset.uuid;
        }
      }
      const at = document.querySelector('#chat > .msg[data-uuid="' + follow + '"]'), shown = (s) => !!document.querySelector(s)?.getClientRects().length;
      if (at) frames.push({ top: at.getBoundingClientRect().top, band: shown('#chat-wait-band'), model: shown('#model-line') });
    }
    requestAnimationFrame(() => setTimeout(read));   // after the frame is laid out and the size observers have run: what was painted
  };
  requestAnimationFrame(() => setTimeout(read));
})()"""


def load(served, browser, monkeypatch, chat, up=False) -> list[dict]:
    lines = thread()
    for line in lines:
        if line["type"] == "assistant":
            line["message"]["model"] = "claude-opus-5-5"   # the model line names a Claude model only
    write(served, *lines)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SLOW % json.dumps(chat)})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": FRAMES % (json.dumps(up), NEWEST, NEWEST)})
    open_page(browser, served, monkeypatch, PHONE, hash_="chat", ready=False, layer=True)
    assert wait_for(browser, CHAT_READY, 30.0)
    assert wait_for(browser, "!!state.es && document.querySelectorAll('#chat > .msg[data-uuid]').length === 200", 30.0)
    time.sleep(1.5)   # the late answers are all in, and the frames after them
    return browser.evaluate("window.__frames")


def waiting_doc() -> dict:
    now = int(time.time())
    return api_chat(motion=[{"text": f"Ask {i}", "state": "working", "why": "", "at": now - 60 * i, "sent": now - 70 * i} for i in (1, 2)], waiting=[])


def moved(frames: list[dict]) -> list[float]:
    return sorted({round(f["top"] - frames[0]["top"]) for f in frames})


def test_the_newest_message_stays_where_it_was_first_shown(served, browser, monkeypatch):
    frames = load(served, browser, monkeypatch, waiting_doc())
    assert frames[-1]["band"] and frames[-1]["model"], frames[-1]   # both bars came up, or this test says nothing
    assert moved(frames) == [0], (moved(frames), frames[0])
    assert frames[0]["band"] and frames[0]["model"], frames[0]


def test_a_reader_scrolled_up_is_not_moved(served, browser, monkeypatch):
    frames = load(served, browser, monkeypatch, waiting_doc(), up=True)
    assert frames[-1]["band"] and frames[-1]["model"], frames[-1]
    assert moved(frames) == [0], (moved(frames), frames[0])


def test_the_thread_is_drawn_when_the_chats_own_read_fails(served, browser, monkeypatch):
    frames = load(served, browser, monkeypatch, None)
    assert frames and frames[-1]["model"] and not frames[-1]["band"], frames[-1:]
    assert moved(frames) == [0], (moved(frames), frames[0])
    assert browser.evaluate("document.querySelector('#chat-wait-band').hidden")
