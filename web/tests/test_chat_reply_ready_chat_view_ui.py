"""A "Reply ready" row jumps nowhere, in a headless Chromium at 390 x 844 (the ready row's tap is test_chat_ready_row_tap_ui.py).

The rule: the owner's front view is the chat view (/v3 at "#chat"): a turn a peer started is kept back as one quiet line and a reply's `[for <owner>]` mark is taken
off. A ready row has no reply to show (the answer comes on its tap), so a press leaves the owner on the chat view, not on the chat session's plain
view ("#s=<name>": every turn, a "message from ..." notice for the peer's message, the mark as written).
Held here:
  - a "Reply ready" row: the session's own reply after the line is held out of the chat, a press leaves the page at "#chat" and lights nothing;
  - the same page opened at the plain view (Search's address) does show the notice, so the check above can fail.

What a wrong answer costs: the front view left for a log of every turn, with the peer's message and the literal mark, by a tap meant to read one reply. Runs in a
headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

from conftest import transcript_file
from sala_web import chatpage as CP
from helpers_board_items_ui import wait_for
from test_chat_motion_done import filler_line, iso, write_motion
from helpers_chat_onit_ui import ONIT_TAB, PIN, click, phone, waiting
from helpers_chat_session_view_ui import open_page

REPLY_ID = "held-reply"
SIZE = (390, 844)
IN_THREAD = "!!document.querySelector('#chat > .msg[data-uuid=\"" + REPLY_ID + "\"]')"
LIT = "document.querySelector('#chat > .msg[data-uuid=\"" + REPLY_ID + "\"]')?.classList.contains('search-hit') === true"
ROW = "document.querySelector('#chat-strip-onit-panel .wait-row')"
WHERE = "location.pathname + location.hash"


def delivered(served, now: int, rows: list[dict]) -> None:
    """The owner's turn and its quick answer, then a turn a peer started whose reply (REPLY_ID) is held back from the thread."""
    ms = lambda ago: (now - ago) * 1000   # noqa: E731
    peer = {"type": "user", "uuid": "u-peer", "timestamp": iso(ms(60)), "isMeta": True, "origin": {"kind": "peer"},
            "message": {"role": "user", "content": [{"type": "text", "text": "Another Claude session sent a message:\nfrom: demo-other\n\nwork done"}]}}
    held = {"type": "assistant", "uuid": REPLY_ID, "timestamp": iso(ms(30)),
            "message": {"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [{"type": "text", "text": "The long work is done."}]}}
    quick = {"type": "assistant", "uuid": "a-quick", "timestamp": iso(ms(110)),
             "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "Looking."}]}}
    transcript_file(served).write_text(filler_line("u-ask", ms(120)) + json.dumps(quick) + "\n" + json.dumps(peer) + "\n" + json.dumps(held) + "\n")
    write_motion(served["settings"].motion_dir, served["name"], rows)


def open_chat_view(browser, served, monkeypatch, tab: str) -> None:
    """/chat at 390 px with the chat layer, the strip open on `tab`."""
    monkeypatch.setattr(CP, "waiting", lambda board_doc, your_move=None: waiting())
    open_page(browser, served, monkeypatch, SIZE, hash_="chat", layer=True)
    assert wait_for(browser, f"!document.querySelector('#chat-strip').hidden && !{PIN}.hidden", 15.0)
    phone(browser, SIZE[0])
    click(browser, tab)


def test_a_ready_row_is_not_a_jump_the_stub_stays_out_of_the_chat_and_a_press_leaves_the_chat_view_where_it_is(served, browser, monkeypatch):
    now = int(time.time())
    delivered(served, now, [{"text": "Ready line", "at": now - 300, "ready": now - 50}])
    open_chat_view(browser, served, monkeypatch, ONIT_TAB)
    assert wait_for(browser, f"{ROW}?.querySelector('.back-state')?.textContent === 'Reply ready'", 15.0)
    assert browser.evaluate(IN_THREAD) is False, "the session's own reply after the ready line is held out of the chat while the line is open"
    browser.evaluate(ROW + ".click(); ''")        # the tap sends a turn (test_chat_ready_row_tap_ui.py); the real server has no pane here, so nothing is delivered
    time.sleep(1.0)
    assert browser.evaluate(WHERE) == "/chat" and browser.evaluate(LIT) is False and browser.evaluate(IN_THREAD) is False


def test_the_plain_view_of_the_same_chat_does_show_the_peers_notice(served, browser, monkeypatch):
    now = int(time.time())
    delivered(served, now, [{"text": "Ready line", "at": now - 300, "ready": now - 50}])
    open_page(browser, served, monkeypatch, SIZE, hash_="v3/s/" + served["name"], layer=True)
    assert wait_for(browser, "document.querySelector('#chat').innerText.includes('The long work is done.')", 15.0)
    text = browser.evaluate("document.querySelector('#chat').innerText")
    assert "message from" in text.lower(), text
