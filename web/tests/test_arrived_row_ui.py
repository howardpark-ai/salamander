"""A press on an "Arrived" row of the waiting band goes to the answer, or to its prompt when the thread does not have that answer, and a refused reply leaves a page that
was hidden, in a headless Chromium (skipped when none is installed; GitHub CI runs it), at a phone's width and on a desktop. The real server, store, transcript and chat
layer; nothing about api/chat replaced. All names and words are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import NAME, SID, register_session, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_kept_ui import OWNER, write
from helpers_chat_onit_ui import old_list  # noqa: F401 - the fixture below
from helpers_chat_session_view_ui import DESKTOP, PHONE, open_page
from sala_web import chatstore as CS
from sala_web import chatsuperseded as CSUP
from sala_web import promises as PM
from test_chatkeep import assistant, human
from test_chatturns import peer

pytestmark = pytest.mark.usefixtures("old_list")

ROWS = "[...document.querySelectorAll('#chat-strip-onit-panel .back-row')]"
ASKED = "check the demo build"
WORKING_ASK = "read the demo notes"
RESULT = "The demo build passes."
LONG = RESULT + "".join(f"\n\nStep {i} of the invented check went through." for i in range(60))      # taller than any screen: its start is what a press shows
PROGRESS = "Still building the demo."
REFUSED = "A first draft about the demo build."
DELIVERED = '<cross-session-message from-name="demo-relay">\nthe demo build finished\n</cross-session-message>'


def row(words: str) -> str:
    return f"{ROWS}.find((r) => r.textContent.includes({json.dumps(words)}))"


def lit(words: str) -> str:
    """The one outlined message is the one with `words`, and its start is inside the chat's pane, under the pinned lists."""
    return f"""(() => {{ const all = document.querySelectorAll('#chat > .msg.search-hit'); if (all.length !== 1 || !all[0].textContent.includes({json.dumps(words)})) return false;
      const pane = document.querySelector('#chat-pane'), bar = document.querySelector('#chat-strip-wait'), m = all[0].getBoundingClientRect(), p = pane.getBoundingClientRect();
      const top = bar && pane.contains(bar) ? bar.getBoundingClientRect().bottom : p.top + (parseFloat(getComputedStyle(pane).scrollPaddingTop) || 0); return m.top >= top - 4 && m.top < p.bottom - 20; }})()"""


class Chat:
    """The chat record and the transcript of one invented conversation, written line by line at rising times.
    Its session is registered, as the real chat session is: an unregistered run's transcript closes no record."""

    def __init__(self, served):
        self.served, self.root = served, served["settings"].sala_state_dir
        register_session(served, NAME, SID)
        self.at, self.said = int(time.time() * 1000) - 600_000, []

    def _copy(self, d: dict) -> None:
        t = self.at
        d["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t / 1000)) + ".%03dZ" % (t % 1000)
        self.said.append(d)

    def ask(self, text: str) -> None:
        self.at += 1000
        CS.append(self.root, NAME, frm="user", to=NAME, body=text, ts_ms=self.at)
        self._copy(human(text))

    def reply(self, text: str, copy: str | None = None) -> str:
        """A reply stored by the Stop hook; `copy`: the words the transcript has of it (None: the store alone holds it)."""
        self.at += 1000
        rid = CS.write_reply(self.root, NAME, text, ts_ms=self.at)
        if copy is not None:
            self._copy(assistant(copy))
        return rid

    def held_back(self, text: str, rid: str) -> str:
        """A kept answer to a delivered message with no mark for the owner: the store has it as a reply to him, the thread does not draw it. Its transcript uuid."""
        self.at += 1000
        CS.write_input(self.root, NAME, DELIVERED, "hook-prompt", ts_ms=self.at)
        self._copy(peer(DELIVERED))
        self.at += 1000
        CS.append(self.root, NAME, frm=NAME, to="user", body=text, label="answer", kept=[rid], src="hook-stop", ts_ms=self.at)
        self._copy(assistant(text))
        return self.said[-1]["uuid"]


def open_chat(browser, served, monkeypatch, size) -> None:
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the thread as it is served: from the chat store (the suite's default is the transcript path)
    open_page(browser, served, monkeypatch, size, None, hash_="chat", layer=True)


@pytest.mark.parametrize("size,copied,merged,later", [
    pytest.param(PHONE, False, False, 110, id="phone-answer-in-the-store-alone"),      # 110 rounds of later talk: the answer is older than the newest page (200 messages)
    pytest.param(DESKTOP, True, False, 110, id="desktop-answer-in-the-transcript"),
    pytest.param(PHONE, True, True, 110, id="phone-merged-row"),
    pytest.param(DESKTOP, True, False, 8, id="desktop-answer-already-loaded"),
    pytest.param(PHONE, False, False, 8, id="phone-answer-already-loaded"),
])
def test_a_press_on_an_arrived_row_goes_to_its_answer(served, browser, monkeypatch, size, copied, merged, later):
    chat = Chat(served)
    chat.ask(ASKED)
    rid = chat.reply("[pre-answer] Looking into the demo build.", "Looking into the demo build.")
    if merged:
        chat.reply("[pre-answer] One more look.", "One more look.")
    chat.reply(PROGRESS, PROGRESS)
    chat.reply(f"[answer] {REFUSED} <!-- kept:q:{rid} -->")
    CS.void_last(chat.root, NAME)      # a Stop hook refused it
    answer = chat.reply(f"[answer] {LONG} <!-- kept:q:{rid} -->", LONG if copied else None)
    for i in range(later):
        chat.ask(f"filler question {i}")
        chat.reply(f"filler answer {i}\n\nmore\n\nmore", f"filler answer {i}\n\nmore\n\nmore")
    for i in range(4 if size == PHONE else 0):      # more rows: the band takes its room, and the pane of the chat is under half the screen
        chat.ask(f"count the demo boxes, set {i}")
        chat.reply(f"[pre-answer] Counting set {i}.", f"Counting set {i}.")
    chat.ask(WORKING_ASK)
    chat.reply("[pre-answer] Reading the demo notes.", "Reading the demo notes.")
    write(served, chat.said)

    open_chat(browser, served, monkeypatch, size)
    assert wait_for(browser, f"!!{row(ASKED)} && !!{row(WORKING_ASK)} && {row(ASKED)}.querySelector('.back-state.arrived') !== null", 30.0)
    assert wait_for(browser, f"document.querySelector('#chat').textContent.includes('filler answer {later - 1}')", 20.0)
    assert browser.evaluate(f"document.querySelector('#chat').textContent.includes({json.dumps(RESULT)})") == (later < 100), "the answer is loaded only in the short chat"

    browser.evaluate(f"{row(ASKED)}.click(); ''")
    if merged:      # a row of several records opens into them; the entry that arrived says so
        entry = f"{row(ASKED)}.querySelector('.back-req .back-state.arrived')"
        assert wait_for(browser, f"!!{entry}", 5.0)
        browser.evaluate(f"{entry}.closest('.back-req').click(); ''")
    assert wait_for(browser, lit(RESULT), 20.0), browser.evaluate("[...document.querySelectorAll('#chat > .msg.search-hit')].map((m) => m.textContent.slice(0, 80))")

    # seen: the record closes and its row leaves with no second press
    assert wait_for(browser, f"!{ROWS}.some((r) => r.querySelector('.back-state.arrived'))", 20.0)
    rec = next(r for r in PM.all_records(chat.root) if r["id"] == rid)
    assert (rec["state"], rec["why"]) == (PM.CLOSED, PM.SHOWN)
    if not copied:
        assert rec["closed_by"] == answer

    # a row still working goes to his own message, as before
    assert wait_for(browser, "!document.querySelector('#chat > .msg.search-hit')", 10.0)      # the answer's light has gone out
    browser.evaluate(f"{row(WORKING_ASK)}.click(); ''")
    assert wait_for(browser, lit(WORKING_ASK), 20.0)


@pytest.mark.parametrize("size,replaced,later", [
    pytest.param(PHONE, True, 8, id="phone-answer-replaced-by-a-tap"),
    pytest.param(DESKTOP, False, 8, id="desktop-answer-held-back-past-a-day"),
    pytest.param(PHONE, False, 110, id="phone-older-than-the-newest-page"),      # the prompt is paged to, and no further
])
def test_a_press_on_an_arrived_row_whose_answer_the_thread_does_not_have_goes_to_its_prompt(served, browser, monkeypatch, size, replaced, later):
    monkeypatch.setenv("SALA_PROMISE_ALERT_MINUTES", "1000000")      # the old records alert nobody
    chat = Chat(served)
    chat.at -= 3 * 86_400_000
    for i in range(later):
        chat.ask(f"earlier question {i}")
        chat.reply(f"earlier answer {i}", f"earlier answer {i}")
    chat.ask(ASKED)
    rid = chat.reply("[pre-answer] Looking into the demo build.", "Looking into the demo build.")
    answer = chat.held_back(RESULT, rid)
    if replaced:
        CSUP.add(chat.root, [answer])
    for i in range(later):
        chat.ask(f"filler question {i}")
        chat.reply(f"filler answer {i}\n\nmore\n\nmore", f"filler answer {i}\n\nmore\n\nmore")
    write(served, chat.said)

    open_chat(browser, served, monkeypatch, size)
    assert wait_for(browser, f"!!{row(ASKED)} && {row(ASKED)}.querySelector('.back-state.arrived') !== null", 30.0), browser.evaluate(f"{ROWS}.map((r) => r.textContent)")
    assert wait_for(browser, f"document.querySelector('#chat').textContent.includes('filler answer {later - 1}')", 20.0)
    browser.evaluate(f"{row(ASKED)}.click(); ''")
    assert wait_for(browser, lit(ASKED), 30.0), "the note says the entry is not in this chat: %s" % browser.evaluate("document.body.textContent.includes('That entry is not in this chat')")
    assert not browser.evaluate(f"document.querySelector('#chat').textContent.includes({json.dumps(RESULT)})"), "the thread has no such answer"
    assert not browser.evaluate("document.body.textContent.includes('That entry is not in this chat')")
    if later > 100:
        assert not browser.evaluate("document.querySelector('#chat').textContent.includes('earlier question 0')"), "paged to the prompt, not to the start"


HIDE = """(() => { window.__hidden = true;
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => window.__hidden });
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (window.__hidden ? 'hidden' : 'visible') });
  document.dispatchEvent(new Event('visibilitychange')); return ''; })()"""
SHOW = "(() => { window.__hidden = false; document.dispatchEvent(new Event('visibilitychange')); return ''; })()"


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_reply_refused_while_the_page_was_hidden_leaves_it_when_it_shows(served, browser, monkeypatch, size, before_the_switch):      # only a final reply is ever refused: what is sent is not
    chat = Chat(served)
    chat.ask(ASKED)
    rid = chat.reply("[pre-answer] Looking into the demo build.", "Looking into the demo build.")
    write(served, chat.said)
    open_chat(browser, served, monkeypatch, size)
    assert wait_for(browser, f"!!{row(ASKED)}", 30.0)
    has = "document.querySelector('#chat').textContent.includes(%s)"

    chat.reply(f"[answer] {REFUSED} <!-- kept:q:{rid} -->")
    chat.ask("one more thing")      # the page hears of the transcript's new line and reads the thread: the reply is on it
    with transcript_file(served).open("a", encoding="utf-8") as f:
        f.write(json.dumps(chat.said[-1]) + "\n")
    assert wait_for(browser, has % json.dumps(REFUSED), 20.0)
    browser.evaluate(HIDE)          # a hidden page holds no stream (live.js)
    CS.void_last(chat.root, NAME)      # a Stop hook refuses it and the session writes it again: the store alone changes, no stream event
    again = chat.reply(f"[answer] {RESULT} <!-- kept:q:{rid} -->")
    time.sleep(3.0)
    assert browser.evaluate(has % json.dumps(REFUSED)), "nothing told the hidden page"

    browser.evaluate(SHOW)
    assert wait_for(browser, f"!{has % json.dumps(REFUSED)} && {has % json.dumps(RESULT)}", 15.0)
    assert wait_for(browser, f"!{row(ASKED)}", 30.0)
    (rec,) = PM.all_records(chat.root)
    assert (rec["state"], rec["why"], rec["closed_by"]) == (PM.CLOSED, PM.SHOWN, again)
