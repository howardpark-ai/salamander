"""The chat view reads no session list (static/app.js: loadSessionRows, GET api/chat/session), in a headless Chromium.

The rule: the chat view asks for the one row it draws, never `api/sessions`: not at its start, not on the stream's word or the timer, not on coming back to the page.
The list carried one more job there: a message the page holds for a sleeping session goes in once that session is back. It still does.
What a wrong answer costs: the list's wait is back on the chat, or a message the owner sent is never delivered.
Runs when a Chromium is installed (conftest.py: `served`, `browser`), else is skipped. Names and texts are invented; `sala` is a stand-in."""

from __future__ import annotations

import json
import os

import pytest

from conftest import NAME, advanced_on
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import DESKTOP, PHONE, open_page
from helpers_sleeper_transcript import SPY, open_sleeper, readable, sent  # noqa: F401  (readable: a fixture)
from helpers_sleeping_sessions import NAME as SLEEPER
from helpers_sleeping_sessions import OP, V3_READY, no_tmux_names, slept, wake  # noqa: F401  (fixtures)
from test_chatturns import assistant, human
from test_composer_editable import enter, typed
from test_sleeper_transcript import woken  # noqa: F401  (a fixture)

# every request the page makes, from before its first script; FAST: the page's timers of 10 s and more run every half second
ASKED = """(() => {
  const real = window.fetch.bind(window);
  window.__asked = [];
  window.fetch = (url, opts) => { window.__asked.push(String(url)); return real(url, opts); };
  if (%s) { const every = window.setInterval.bind(window); window.setInterval = (f, ms, ...rest) => every(f, ms >= 10000 ? 500 : ms, ...rest); }
})()"""
# a browser whose stream never answers: the page keeps its timers
NO_STREAM = "window.EventSource = class { static CLOSED = 2; get readyState() { return 0; } addEventListener() {} close() {} };"
LIST_READS = "window.__asked.filter((u) => u === 'api/sessions' || u.startsWith('api/sessions?')).length"
ROW_READS = "window.__asked.filter((u) => u.startsWith('api/chat/session?')).length"
HELD = "JSON.parse(localStorage.getItem('salaweb.held') || '{}')['%s']" % SLEEPER


def watch(browser, fast: bool = False, stream: bool = True) -> None:
    browser.send("Page.enable")
    if not stream:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NO_STREAM})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": ASKED % json.dumps(fast)})


def open_chat(browser, served, monkeypatch, size=PHONE) -> None:
    write(served, human("Please check the demo build.", 1), assistant("The demo build passed.", 2))
    open_page(browser, served, monkeypatch, size, hash_="chat", ready=False, layer=True)
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg').length === 2 && state.byName.has(%s)" % json.dumps(NAME), 20.0)


@pytest.mark.parametrize("stream", [True, False], ids=["stream", "timer"])
@pytest.mark.parametrize("size", [PHONE, DESKTOP])
def test_the_chat_view_asks_for_no_session_list_at_its_start_on_a_change_or_on_return(served, browser, monkeypatch, size, stream):
    watch(browser, fast=True, stream=stream)
    open_chat(browser, served, monkeypatch, size)
    assert browser.evaluate("state.byName.get(%s).status" % json.dumps(NAME)) == "idle"
    # the row is still followed: the session goes busy and the page learns it from the stream's word, or from the timer's read
    record = served["settings"].claude_dir / "sessions" / f"{os.getpid()}.json"
    record.write_text(json.dumps({**json.loads(record.read_text()), "status": "busy"}))
    assert wait_for(browser, "state.byName.get(%s).status === 'busy'" % json.dumps(NAME), 20.0)
    before = browser.evaluate(ROW_READS)
    browser.evaluate("document.dispatchEvent(new Event('visibilitychange')); ''")
    assert wait_for(browser, f"{ROW_READS} >= {before + (1 if stream else 3)}", 20.0)
    assert browser.evaluate(LIST_READS) == 0, browser.evaluate("window.__asked")


def test_leaving_the_chat_for_a_session_view_reads_the_list_then(readable, browser, monkeypatch):
    watch(browser)
    open_chat(browser, readable, monkeypatch, DESKTOP)
    assert browser.evaluate(LIST_READS) == 0
    browser.evaluate("go('#s=%s'); ''" % SLEEPER)
    assert wait_for(browser, "state.sleepView === %s" % json.dumps(SLEEPER), 20.0), browser.evaluate("[location.href, state.selected]")
    browser.evaluate("new Promise((r) => setTimeout(r, 2000))")
    # the view's own read, and the one its new stream asks for at the open (what changed while no stream was on it)
    assert 1 <= browser.evaluate(LIST_READS) <= 2, browser.evaluate("window.__asked")


def test_a_tab_that_counts_the_agents_reads_the_list_once_at_its_start(served, browser, monkeypatch):
    watch(browser)
    advanced_on(served)   # Machines is a view only Advanced shows
    open_page(browser, served, monkeypatch, DESKTOP, hash_="machines", ready=False, layer=True)
    assert wait_for(browser, "(document.getElementById('ov-n-agents') || {}).textContent === '1'", 20.0), browser.evaluate("[location.href, window.__asked]")
    assert browser.evaluate(LIST_READS) == 1, browser.evaluate("window.__asked")


def hold_a_message(browser, served, wake) -> None:
    """A "!" line sent to the sleeper is one the page holds itself, in salaweb.held, until the session is back."""
    wake.mode("queued")
    wake.op("queued")
    open_sleeper(browser, served, ready=V3_READY)
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg').length === 2", 15.0)
    browser.evaluate("document.querySelector('#input').focus(); ''")
    typed(browser, "! wake and answer me")
    enter(browser)
    assert wait_for(browser, f"!!{HELD} && {HELD}.op === {json.dumps(OP)}", 20.0)


def delivered_once(browser, pid: int) -> None:
    assert wait_for(browser, "window.__sent.length >= 1", 30.0), browser.evaluate("window.__asked.slice(-12)")
    assert wait_for(browser, "localStorage.getItem('salaweb.held') === null", 10.0)
    browser.evaluate("new Promise((r) => setTimeout(r, 2000))")
    got = sent(browser)
    assert len(got) == 1 and got[0]["body"]["text"] == "! wake and answer me" and got[0]["url"].endswith(f"api/s/{pid}/send"), got


def test_a_message_held_for_a_sleeper_goes_in_while_the_owner_is_on_the_chat(readable, wake, woken, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    watch(browser)
    hold_a_message(browser, readable, wake)
    browser.evaluate("go('#chat'); ''")
    assert wait_for(browser, "here() === '#chat' && state.chatOpen", 20.0)
    before = browser.evaluate(LIST_READS)
    delivered_once(browser, woken(readable))
    assert browser.evaluate(LIST_READS) == before and len(wake.wakes()) == 1


def test_a_message_held_for_a_sleeper_goes_in_after_the_page_is_loaded_on_the_chat(readable, wake, woken, browser, monkeypatch):
    watch(browser)
    hold_a_message(browser, readable, wake)
    open_chat(browser, readable, monkeypatch)
    assert browser.evaluate(SPY) is True
    assert f"also={SLEEPER}" in browser.evaluate("window.__asked.find((u) => u.startsWith('api/chat/session?'))")
    delivered_once(browser, woken(readable))
    assert browser.evaluate(LIST_READS) == 0 and len(wake.wakes()) == 1
