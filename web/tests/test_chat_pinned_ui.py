"""A reply the panel owes but the thread's newest page does not reach (chatthread._pins, static/chatlayer.js keepPinned), in a headless Chromium.

The transcript holds a reply that opens with the owner's mark (it is the digest of a finished agent's notice) followed by more than a page of messages, and
nothing has ever reported it drawn, so the panel lists it as written and not drawn. Held here, against the real server:
  - the chat draws the reply at the bottom of the thread (its words, with the mark and the label off) and reports it drawn, so the panel's row is gone at once;
  - the reply stays on the screen after that report (the server stops sending it, the page keeps it), also when the thread is read again;
  (The press route is held by test_chat_pinned.py.)

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import time

from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import DESKTOP, open_page
from test_chat_causal import ASK, OTHER, OWNER, task
from test_chat_press import call, shifted
from test_chat_pinned import BODY, MARKED
from test_strip_facts import assistant, say, use, user

FILLERS = 130            # question and answer each: more than the newest page (appconst.TAIL_N) holds


def long_transcript() -> list[dict]:
    lines = [user("h1", 0, ASK),
             assistant("a1", 1, use("toolu_A", "Agent", description="look", run_in_background=True), "tool_use"),
             assistant("a2", 2, say("I handed that to an agent.")),
             task("n1", 10), assistant("r1", 11, say(MARKED))]
    for i in range(FILLERS):
        lines += [user(f"q{i}", 20 + 2 * i, f"{OTHER} {i}"), assistant(f"p{i}", 21 + 2 * i, say(f"Lima {i}."))]
    return lines


def drawn_log(served) -> str:
    p = served["settings"].sala_state_dir / "chat-rendered.log"
    return p.read_text() if p.exists() else ""


THREAD = "[...document.querySelectorAll('#chat > .msg[data-uuid]')].map((n) => n.dataset.uuid)"
ROWS = "document.querySelectorAll('#chat-strip-onit-panel .wait-row').length"


def test_a_reply_behind_the_page_is_drawn_at_the_bottom_reported_and_kept(served, browser, monkeypatch):
    lines = long_transcript()
    write(served, *shifted(lines, time.time() - len(lines) - 400))
    open_page(browser, served, monkeypatch, DESKTOP, hash_="chat", layer=True)
    assert wait_for(browser, f"{THREAD}.includes('r1')", 20.0)
    assert browser.evaluate(f"{THREAD}.slice(-1)[0]") == "r1"                       # at the bottom, though it is older than the newest page
    text = browser.evaluate("document.querySelector('#chat > .msg[data-uuid=\"r1\"]').textContent")
    assert BODY in text and OWNER not in text and "pre-answer" not in text          # the owner's mark and the label are never drawn
    end = time.time() + 20
    while "r1" not in drawn_log(served) and time.time() < end:
        browser.evaluate("window.SalaChatRendered && window.SalaChatRendered.flush(); ''")
        time.sleep(0.3)
    assert "\tr1\tassistant\t" in drawn_log(served)                                   # the page reported it drawn
    assert wait_for(browser, f"{ROWS} === 0", 20.0)                                  # so the row is gone at once, not at the day's aging
    browser.evaluate("SalaThreadLayer.refresh(); ''")
    time.sleep(2.0)
    assert browser.evaluate(f"{THREAD}.slice(-1)[0]") == "r1"                       # the server no longer sends it; the screen keeps it
    assert browser.evaluate(f"{THREAD}.filter((u) => u === 'r1').length") == 1
