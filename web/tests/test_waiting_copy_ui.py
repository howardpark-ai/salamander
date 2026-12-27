"""A message sent from the chat session's page while its turn runs is on the screen exactly once at every stage: held, waiting in the terminal's queue,
read by Claude; and not at all once it is cancelled. With words alone and with an image, typed and pasted, at a phone and a desktop size.

The real server takes the message: it writes the chat store's line, keeps the outbox entry and types into a made-up pane (helpers_outbox_send.Pane, no tmux);
the transcript gets the lines Claude Code writes, and what reaches the session is given to the chat store as its UserPromptSubmit hook does,
a long paste inside the tags Claude Code wraps it in. A recorder in the page counts the copies on screen at every change, so a second copy, or a gap, that shows
for one frame fails too. Runs in a headless Chromium when one is installed (conftest.py), else is skipped; names and texts are invented."""

from __future__ import annotations

import base64
import json
import os
import shutil
import time
from datetime import datetime, timezone

import pytest

import sala_web.app as AP
from sala_web import chatstore as CS
from sala_web import outbox as OB
from sala_web import tmuxio as T
from conftest import NAME, SID
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import append, write
from helpers_chat_session_view_ui import PHONE, SIZES, open_page
from helpers_outbox_send import Pane
from test_chatturns import assistant, human, tool_result
from test_composer_attach import PNG, WAIT_CHIPS, pick

TEXT = "Please also check the demo footer."
# four lines: Claude Code takes a paste of these as one chip and wraps it (helpers_outbox_send.Pane.folded)
PASTED = TEXT + "\n- the made up links\n- the made up year\n- the made up logo"
MESSAGES = pytest.mark.parametrize("message", [TEXT, PASTED], ids=["typed", "pasted"])
# the hooks that run before the store's can take this long; two lines of the same words closer than chatview.DUP_MS are drawn once, claimed or not
HOOK_AFTER_MS = 13_000
BUSY = pytest.mark.parametrize("served", [{"status": "busy"}], indirect=True)

# Before any script of the page: the thread's reads are counted as their answers arrive.
COUNT_READS = """(() => {
  if (window.__counted) return;
  window.__counted = true; window.__read = 0;
  const real = window.fetch.bind(window);
  window.fetch = (u, o) => String(u).startsWith('api/chat/thread') ? real(u, o).then((r) => { window.__read += 1; return r; }) : real(u, o);
})()"""

COPIES = """[...document.querySelectorAll('#chat > .msg.user')].filter((m) => [...m.querySelectorAll(':scope > .bubble')].some((b) => b.textContent.includes(%s)))""" % json.dumps(TEXT)
# how many copies are on screen now, and, per copy: whether it is a waiting bubble, its pictures, its buttons
SHOWN = COPIES + """.map((m) => ({ waiting: m.classList.contains('local'), images: m.querySelectorAll('img').length,
  buttons: [...m.querySelectorAll('button')].map((b) => b.textContent.trim()).filter(Boolean) }))"""
RECORD = """(() => { window.__seen = [%(n)s.length];
  new MutationObserver(() => { const n = %(n)s.length; if (window.__seen[window.__seen.length - 1] !== n) window.__seen.push(n); })
    .observe(document.querySelector('#chat'), { childList: true, subtree: true }); return true; })()""" % {"n": COPIES}


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_OWNER_NAME", "Rowan")
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)     # conftest.py's tests draw from the transcript; the app draws from the chat store
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def as_prompt(served, typed: str) -> str:
    """The prompt Claude Code makes of what was typed into it: a pasted image path is a chip, a long paste is wrapped."""
    if typed.startswith(str(served["settings"].uploads_dir)):
        return "[Image #1] " + Pane().written(typed.split(" ", 1)[1])
    return Pane().written(typed)


def queue_line(served, op: str, content: str) -> None:
    append(served, {"type": "queue-operation", "operation": op, "content": content, "timestamp": stamp(), "sessionId": SID})


@pytest.fixture
def pane(served, monkeypatch):
    """The busy session's pane: what is typed into it and entered waits in Claude Code's queue, which the transcript records."""
    pane = Pane()

    async def pane_pid(_s, _pane):
        return os.getpid()

    async def capture(_s, _pane):
        return pane.screen()

    async def paste(_s, _pane, text):
        pane.draft += text

    async def send_enter(_s, _pane):
        if pane.draft:
            typed, pane.draft = pane.draft, ""
            pane.submitted.append(typed)
            pane.queue.append(typed)
            prompt = as_prompt(served, typed)
            CS.write_input(served["settings"].sala_state_dir, NAME, prompt, "hook-prompt",     # the hook runs as the prompt is submitted
                           ts_ms=int(time.time() * 1000) + HOOK_AFTER_MS)
            queue_line(served, "enqueue", prompt)

    async def send_key(_s, _pane, key):
        pane.keys.append(key)

    async def send_edit_key(_s, _pane, key):
        if key == "C-u":
            pane.draft = ""

    async def send_take_back_key(_s, _pane, _key):     # Up: every queued message comes back into the box
        for typed in pane.queue:
            queue_line(served, "popAll", as_prompt(served, typed))
        pane.draft = "\n".join(pane.drawn(t) for t in pane.queue)
        pane.queue = []

    for name, fn in (("pane_pid", pane_pid), ("capture", capture), ("paste", paste), ("send_enter", send_enter), ("send_key", send_key),
                     ("send_edit_key", send_edit_key), ("send_take_back_key", send_take_back_key)):
        monkeypatch.setattr(T, name, fn)
    monkeypatch.setattr(AP, "OUTBOX_TICK", 0.1)
    return pane


def open_mid_turn(browser, served, monkeypatch, size) -> None:
    write(served, human("Check the demo build.", 1), assistant("Reading the build log.", 1, stop="tool_use", tool=True), tool_result(1))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": COUNT_READS})
    open_page(browser, served, monkeypatch, size, hash_="chat", layer=True)
    assert wait_for(browser, "document.body.classList.contains('chat-layer') && window.__read > 0", 20.0)


def send(browser, image: bool, message: str = TEXT) -> None:
    if image:
        pick(browser, "shot.png", "image/png", PNG)
        assert browser.evaluate(WAIT_CHIPS % 1)["uploading"] == 0
    assert browser.evaluate(RECORD)
    browser.evaluate(f"setText({json.dumps(message)}); refreshSendButton(); document.querySelector('#send').click(); ''")


def reread(browser) -> None:
    """The thread is read again and drawn: twice, since a read already on its way may have started before what is asked about."""
    for _ in range(2):
        n = browser.evaluate("window.__read")
        browser.evaluate("SalaThreadLayer.refresh(); ''")
        assert wait_for(browser, f"window.__read > {n}", 20.0)
    time.sleep(0.3)


def claude_reads(served, typed: str, image: bool) -> None:
    """The lines Claude Code writes when it takes a queued message into the running turn."""
    assert typed.startswith(str(served["settings"].uploads_dir)) == image, typed
    prompt = [{"type": "text", "text": as_prompt(served, typed)}]
    if image:     # the picture is a block of its own
        prompt.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(PNG).decode()}})
    sent = stamp()
    append(served,
           {"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "deliveryId": "demo-delivery", "timestamp": stamp(), "sessionId": SID},
           {"type": "attachment", "uuid": "00000000-0000-4000-8000-0000000000aa", "timestamp": sent,
            "attachment": {"type": "queued_command", "delivery_id": "demo-delivery", "prompt": prompt, "origin": {"kind": "human"}, "commandMode": "prompt"}})


def states(browser) -> str:
    return "state.pending.map((p) => p.state || p.status).join()"


def press(browser, label: str) -> None:
    browser.evaluate(f"[...document.querySelectorAll('#chat > .msg.local button')].find((b) => b.textContent.trim() === {json.dumps(label)}).click(); ''")


def opened_again(browser, served, monkeypatch, size) -> list:
    """The copies a page opened later shows: it has no bubble of its own to hide behind."""
    open_page(browser, served, monkeypatch, size, hash_="chat", layer=True)
    assert wait_for(browser, "window.__read > 0", 20.0)
    reread(browser)
    return browser.evaluate(SHOWN)


@BUSY
@pytest.mark.parametrize("image", [False, True], ids=["words", "image"])
@MESSAGES
@pytest.mark.parametrize("size", SIZES)
def test_a_message_sent_mid_turn_is_on_screen_once_while_it_waits_and_once_when_claude_has_read_it(served, browser, monkeypatch, pane, size, message, image):
    open_mid_turn(browser, served, monkeypatch, size)
    pane.mode = "dialog"          # nothing can be typed yet: the message is held
    send(browser, image, message)
    assert wait_for(browser, f"{states(browser)} === 'held'", 20.0), browser.evaluate(states(browser))
    reread(browser)
    held = browser.evaluate(SHOWN)
    assert [(c["waiting"], c["images"]) for c in held] == [(True, int(image))], held

    pane.mode = "idle"            # typed: it waits in the terminal's queue
    assert wait_for(browser, f"{states(browser)} === 'queued'", 20.0), browser.evaluate(states(browser))
    reread(browser)
    queued = browser.evaluate(SHOWN)
    assert [(c["waiting"], c["images"]) for c in queued] == [(True, int(image))], queued
    assert "Send now" in queued[0]["buttons"], queued

    claude_reads(served, pane.submitted[0], image)
    assert wait_for(browser, "state.pending.length === 0", 20.0), browser.evaluate(states(browser))
    reread(browser)
    sent = browser.evaluate(SHOWN)
    assert [(c["waiting"], c["images"]) for c in sent] == [(False, int(image))], sent
    assert browser.evaluate("window.__seen") == [0, 1], browser.evaluate("window.__seen")
    again = opened_again(browser, served, monkeypatch, size)
    assert [c["waiting"] for c in again] == [False], again


@BUSY
def test_a_read_of_the_thread_before_the_server_has_the_message_in_its_list_leaves_it_waiting(served, browser, monkeypatch, pane):
    """The chat store's line is written before the outbox entry: a read between the two must not draw it as sent."""
    open_mid_turn(browser, served, monkeypatch, PHONE)
    real = OB.Outbox.adopt_for

    def slow(self, s, rows=()):
        if rows:
            time.sleep(2.0)
        return real(self, s, rows)

    monkeypatch.setattr(OB.Outbox, "adopt_for", slow)
    send(browser, False)
    store = served["settings"].sala_state_dir
    end = time.time() + 20.0
    while not any(TEXT in f.read_text(encoding="utf-8") for f in store.rglob("*.jsonl")):
        assert time.time() < end, "the chat store never got the line"
        time.sleep(0.05)
    reread(browser)
    assert [c["waiting"] for c in browser.evaluate(SHOWN)] == [True], browser.evaluate(SHOWN)
    assert wait_for(browser, f"{states(browser)} === 'queued'", 30.0), browser.evaluate(states(browser))
    reread(browser)
    assert [c["waiting"] for c in browser.evaluate(SHOWN)] == [True], browser.evaluate(SHOWN)
    assert browser.evaluate("window.__seen") == [0, 1], browser.evaluate("window.__seen")


@BUSY
@pytest.mark.parametrize("size", SIZES)
def test_a_cancelled_message_is_not_drawn_as_sent(served, browser, monkeypatch, pane, size):
    open_mid_turn(browser, served, monkeypatch, size)
    pane.mode = "dialog"
    send(browser, False)
    assert wait_for(browser, f"{states(browser)} === 'held'", 20.0), browser.evaluate(states(browser))
    browser.evaluate("[...document.querySelectorAll('#chat > .msg.local button')].find((b) => b.textContent.trim() === 'Cancel').click(); ''")
    assert wait_for(browser, "state.pending.length === 0", 20.0), browser.evaluate(states(browser))
    reread(browser)
    assert browser.evaluate(SHOWN) == []
    again = opened_again(browser, served, monkeypatch, size)
    assert again == [], again


@BUSY
@pytest.mark.parametrize("button", ["Cancel", "Edit"])
@pytest.mark.parametrize("size", SIZES)
def test_a_pasted_message_taken_back_from_the_queue_leaves_no_copy(served, browser, monkeypatch, pane, size, button):
    open_mid_turn(browser, served, monkeypatch, size)
    send(browser, False, PASTED)
    assert wait_for(browser, f"{states(browser)} === 'queued'", 20.0), browser.evaluate(states(browser))
    press(browser, button)
    assert wait_for(browser, "state.pending.length === 0", 20.0), browser.evaluate(states(browser))
    reread(browser)
    assert browser.evaluate(SHOWN) == [], browser.evaluate(SHOWN)
    if button == "Edit":     # the words are back in the composer: changed, sent again and read
        browser.evaluate("setText(getText() + ' and the demo header'); refreshSendButton(); document.querySelector('#send').click(); ''")
        assert wait_for(browser, f"{states(browser)} === 'queued'", 20.0), browser.evaluate(states(browser))
        claude_reads(served, pane.submitted[-1], False)
        assert wait_for(browser, "state.pending.length === 0", 20.0), browser.evaluate(states(browser))
        reread(browser)
    once = [False] if button == "Edit" else []
    assert [c["waiting"] for c in browser.evaluate(SHOWN)] == once, browser.evaluate(SHOWN)
    again = opened_again(browser, served, monkeypatch, size)
    assert [c["waiting"] for c in again] == once, again


@BUSY
@pytest.mark.parametrize("size", SIZES)
def test_a_pasted_message_typed_again_after_another_is_cancelled_is_on_screen_once(served, browser, monkeypatch, pane, size):
    """One Up pulls the whole queue, so the message that stays is typed again and the hook gets it a second time."""
    other = "Skip this made up note.\n- one\n- two\n- three"
    open_mid_turn(browser, served, monkeypatch, size)
    send(browser, False, other)
    assert wait_for(browser, f"{states(browser)} === 'queued'", 20.0), browser.evaluate(states(browser))
    assert wait_for(browser, "!state.sending", 20.0)     # the page takes one send at a time
    send(browser, False, PASTED)
    assert wait_for(browser, f"{states(browser)} === 'queued,queued'", 20.0), browser.evaluate(states(browser))
    press(browser, "Cancel")     # the first bubble's
    assert wait_for(browser, f"{states(browser)} === 'queued'", 30.0), browser.evaluate(states(browser))
    assert len(pane.submitted) == 3, pane.submitted
    reread(browser)
    assert [c["waiting"] for c in browser.evaluate(SHOWN)] == [True], browser.evaluate(SHOWN)
    claude_reads(served, pane.submitted[-1], False)
    assert wait_for(browser, "state.pending.length === 0", 20.0), browser.evaluate(states(browser))
    reread(browser)
    assert [c["waiting"] for c in browser.evaluate(SHOWN)] == [False], browser.evaluate(SHOWN)
    again = opened_again(browser, served, monkeypatch, size)
    assert [c["waiting"] for c in again] == [False], again
    assert "Skip this made up note." not in browser.evaluate("document.querySelector('#chat').textContent")
