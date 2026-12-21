"""A big chat stays cheap to lay out: each message of the thread skips layout and paint while it is off screen (`content-visibility: auto`, style.css), in a headless Chromium.

Held here against the real server, with a transcript of more than a page of messages:
  - an old message of the thread computes `content-visibility: auto`, the newest ones stay `visible` (a just-added node is measured at its real height, as the live `!` block's swap needs);
  - the thread opens at its end (the last message is in view);
  - a jump to a message far up the list (focusEntry, which the address fragment's jump calls) puts that message in view.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import time

from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import DESKTOP, open_page
from helpers_chat_held import shifted
from test_strip_facts import assistant, say, user

COUNT = 150

THREAD = "[...document.querySelectorAll('#chat > .msg[data-uuid]')].map((n) => n.dataset.uuid)"


def in_view(uuid: str) -> str:
    return f"""(() => {{ const m = document.querySelector('#chat > .msg[data-uuid="{uuid}"]'), p = document.querySelector('#chat-pane');
      if (!m) return false; const r = m.getBoundingClientRect(), b = p.getBoundingClientRect();
      return r.height > 0 && r.bottom > b.top && r.top < b.bottom; }})()"""


def test_thread_messages_skip_layout_off_screen_and_the_end_and_a_jump_still_land(served, browser, monkeypatch):
    lines = []
    for i in range(COUNT):
        lines += [user(f"u{i}", 2 * i, f"Question {i} " + "about the plan " * 6), assistant(f"a{i}", 2 * i + 1, say(f"Answer {i}. " + "Some words of a reply. " * 12))]
    write(served, *shifted(lines, time.time() - len(lines) - 400))
    open_page(browser, served, monkeypatch, DESKTOP, hash_="chat", layer=True)
    assert wait_for(browser, f"{THREAD}.includes('a{COUNT - 1}')", 20.0)
    assert browser.evaluate("getComputedStyle(document.querySelector('#chat > .msg')).contentVisibility") == "auto"
    assert browser.evaluate("getComputedStyle([...document.querySelectorAll('#chat > .msg')].at(-1)).contentVisibility") == "visible"
    end = time.time() + 20
    while not browser.evaluate("scrollToBottom(), " + in_view(f"a{COUNT - 1}")) and time.time() < end:
        time.sleep(0.2)
    assert browser.evaluate(in_view(f"a{COUNT - 1}"))                                    # the thread is at its end
    first = browser.evaluate(f"{THREAD}[0]")
    assert not browser.evaluate(in_view(first))                                          # the top is far off screen
    browser.evaluate(f"state.focusAt = {{ name: state.selected, uuid: '{first}', pos: null, session: null }}; focusEntry(document.querySelector('#chat')); ''")
    end = time.time() + 20
    while not browser.evaluate(in_view(first)) and time.time() < end:
        time.sleep(0.2)
    assert browser.evaluate(in_view(first))                                              # the jump lands it in view
