"""Waiting answers as the chat page shows them, at phone and desktop width, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Two things are held. A tap on a waiting answer goes to where it was sent, however far up that is. A replaced answer is one line that opens it again and leads to the new
one, and the panel has one row per topic. The store, the server and the page are the real ones; all words are invented."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from conftest import NAME, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from sala_web import chatactive as CA
from sala_web import chatstore as CS
from test_chatturns import human

OWNER = "Rowan"
ASKED = "Where does the release stand?"
A, B, C, D = "The release goes out at three.", "The notes are still being written.", "The release moved to five.", "The notes will name the new hour."
ROWS = "[...document.querySelectorAll('#chat-strip-onit-panel .back-row')]"
DRAWN = "(() => [...document.querySelectorAll('#chat > .msg')].map((m) => m.innerText).join(' | '))()"
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def chat(served, monkeypatch):
    """The chat session with one line of the owner's, read from the store; `chat.send(words, ...)` stores a message a second after the one before and gives its
    number."""
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    root = served["settings"].sala_state_dir
    clock = [time.time() - 120]
    said = human(ASKED, 1)
    said["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(clock[0]))
    transcript_file(served).write_text(json.dumps(said) + "\n")
    CS.write_input(root, NAME, ASKED, "web", ts_ms=int(clock[0] * 1000))

    class Chat:
        def send(self, words: str, kind: str = "answer", **declared) -> int:
            clock[0] += 1
            rid, _ = CS.write_send(root, NAME, words, send=kind, reason="writes fail" if kind == "urgent" else "", owner=OWNER, ts_ms=int(clock[0] * 1000),
                                   **declared)
            return next(r["seq"] for r in CS.lines(root, NAME) if r["id"] == rid)

    return Chat()


def on_screen(words: str) -> str:
    return (f"(() => {{ const m = [...document.querySelectorAll('#chat > .msg')].find((x) => x.innerText.includes({words!r}));"
            " if (!m) return false; const r = m.getBoundingClientRect(); return r.top >= 0 && r.top < window.innerHeight; })()")


@pytest.mark.parametrize("size", SIZES)
def test_a_tap_on_a_waiting_answer_goes_to_where_it_was_sent(served, browser, monkeypatch, chat, size):
    chat.send(A)
    b = chat.send(B)
    later = [f"Writes to host {n} fail now. " + "The disk there is full. " * 12 for n in range(8)]
    for words in later:
        chat.send(words, "urgent", other_topic=(b,))
    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, on_screen("Writes to host 7"), 15.0), browser.evaluate(DRAWN)
    assert B not in browser.evaluate(DRAWN)
    assert wait_for(browser, f"{ROWS}.length === 1", 15.0)

    browser.evaluate(f"{ROWS}[0].click(); ''")      # the tap
    assert wait_for(browser, on_screen(B), 20.0), browser.evaluate(DRAWN)
    time.sleep(2)      # and it stays: nothing that lands after the tap puts the thread back at its end
    assert browser.evaluate(on_screen(B)), browser.evaluate(DRAWN)
    drawn = browser.evaluate(DRAWN)
    assert drawn.index(A) < drawn.index(B) < drawn.index("Writes to host 0"), drawn


@pytest.mark.parametrize("size", SIZES)
def test_a_replaced_answer_is_a_line_that_leads_on_and_each_topic_has_one_row(served, browser, monkeypatch, chat, size):
    monkeypatch.setattr(CA, "shows", lambda seen: False)      # as when he is not in the chat: with its page open a further answer would show at once (chatactive.py)
    a = chat.send(A)
    b = chat.send(B)
    chat.send(C, replaces=(a,), other_topic=(b,), read_ms=0)
    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, "!!document.querySelector('#chat .msg.cl-folded .cl-changed-new')", 15.0), browser.evaluate(DRAWN)
    drawn = browser.evaluate(DRAWN)
    assert ASKED in drawn and A not in drawn and C not in drawn, drawn
    assert wait_for(browser, f"{ROWS}.length === 2", 15.0)

    browser.evaluate("document.querySelector('#chat .msg.cl-folded button.cl-changed-word').click(); ''")      # the old words open again
    assert A in browser.evaluate(DRAWN)
    browser.evaluate("document.querySelector('#chat .msg.cl-folded button.cl-changed-word').click(); ''")
    assert A not in browser.evaluate(DRAWN)

    browser.evaluate("document.querySelector('#chat .cl-changed-new').click(); ''")      # on to the new answer
    assert wait_for(browser, on_screen(C), 20.0), browser.evaluate(DRAWN)
    assert wait_for(browser, f"{ROWS}.length === 1", 20.0)
    assert browser.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    chat.send(D, same_topic=(b,))      # a second word on the notes: the same row
    assert wait_for(browser, f"{ROWS}.length === 1 && {ROWS}[0].innerText.includes({D!r})", 30.0), browser.evaluate(f"{ROWS}.map((r) => r.innerText)")
    browser.evaluate(f"{ROWS}[0].click(); ''")      # the row opens into its answers
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-onit-panel .back-req').length === 2", 10.0)
    lines = browser.evaluate("[...document.querySelectorAll('#chat-strip-onit-panel .back-req')].map((e) => e.innerText).join(' | ')")
    assert lines.index(D) < lines.index(B), lines
