"""The chat session's message that begins with "/" is a message like any other on the page: the server's outbox holds
it, it offers Edit and Cancel while it waits, and a refused one says it was not sent and offers Retry. It is never a
bubble that waits with no button. Another session's command is as it was.

Runs in a headless Chromium at a phone's width (conftest.py: `served`, `browser`); skipped where none is installed.
All words are invented."""

from __future__ import annotations

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_waiting_ui import msg, opened, show
from test_waiting_ui import bubbles, send


def test_a_slash_message_to_the_chat_session_goes_to_the_outbox_with_edit_and_cancel(served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    opened(browser, served, stub=False)
    send(browser, "/demo words")
    held = f"fetch('api/outbox/{NAME}').then((r) => r.json()).then((d) => d.messages.map((m) => m.text).join('|'))"
    assert wait_for(browser, f"{held}.then((t) => t === '/demo words')", 15.0), bubbles(browser)
    edit = ("[...document.querySelectorAll('#chat > .msg.local .note-actions button')]"
            ".some((b) => b.textContent === 'Edit')")
    assert wait_for(browser, edit, 15.0), bubbles(browser)
    got = bubbles(browser)
    assert [b["text"] for b in got] == ["/demo words"] and got[0]["buttons"] == ["Edit", "Cancel"], got


def test_a_queued_slash_message_of_the_chat_session_can_be_edited_and_cancelled(served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    opened(browser, served)
    show(browser, msg(1, "/demo words"))
    assert [b["buttons"] for b in bubbles(browser)] == [["Send now", "Edit", "Cancel"]]


def test_a_refused_slash_message_says_it_was_not_sent_and_offers_retry(served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    opened(browser, served)
    show(browser, msg(1, "/demo words", "failed", error="Claude Code read it as a command and did not take it"))
    got = bubbles(browser)
    assert got[0]["buttons"] == ["Retry", "Edit", "Dismiss"] and "did not take it" in got[0]["note"], got
