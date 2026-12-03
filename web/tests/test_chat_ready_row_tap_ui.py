"""A tap on a "Reply ready" row always does something visible, in a headless Chromium at 390 x 844 (runs when one is installed, else is skipped).

The rule: the reply that follows `sala motion ready` is held out of the chat (the server keeps it out, also in a turn the owner started) until its row is tapped; the
tap makes it a bubble in the chat view and lights it. A tap that has nothing to show says so in a line under the list, and every tap is logged (no text of the row).
A line added and marked ready in one go AFTER the answer was printed holds nothing (the answer was printed before the release). Held here, for rows with no `done`
and no link:
  - a plain ready row, the reply in a turn a peer started: not in the chat before the tap, in it and lit after;
  - the same in a turn the owner started (before this rule the reply was in the chat before the tap);
  - a row added and ready in one go after the answer, the answer in a peer's turn: no reply to show, the tap says so and is logged (it used to be silent);
  - the same with the answer already in the chat (the owner's turn): no reply is tied to the row, so the tap says so too;
  - nothing at all in the transcript: the tap says so.
All names are invented."""

from __future__ import annotations

import json
import time

from conftest import transcript_file
from test_board_items_ui import wait_for
from test_chat_motion_done import filler_line, iso, write_motion
from test_chat_onit_ui import ONIT_TAB
from test_chat_reply_ready_chat_view_ui import IN_THREAD, LIT, REPLY_ID, THREAD, WHERE, open_chat_view

ROW_TEXT = "Ready line"
PRESS = ("(() => { const r = [...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].find((x) => x.textContent.includes('%s')); "
         "if (!r) return false; r.click(); return true; })()" % ROW_TEXT)
ROW_READY = ("[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].some((x) => x.textContent.includes('%s') "
             "&& x.querySelector('.back-state')?.textContent === 'Reply ready')" % ROW_TEXT)
NOTE = "document.querySelector('#chat-strip-onit-panel .wait-err')?.textContent || ''"
LOG = "ready-tap-debug.log"


def reply(ms: int) -> str:
    return json.dumps({"type": "assistant", "uuid": REPLY_ID, "timestamp": iso(ms),
                       "message": {"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
                                   "content": [{"type": "text", "text": "The long work is done."}]}}) + "\n"


def peer(ms: int) -> str:
    return json.dumps({"type": "user", "uuid": "u-peer", "timestamp": iso(ms), "isMeta": True, "origin": {"kind": "peer"},
                       "message": {"role": "user", "content": [{"type": "text", "text": "Another Claude session sent a message:\nfrom: demo-other\n\nwork done"}]}}) + "\n"


def stage(served, now: int, kind: str, ready_ago: int) -> None:
    """`kind`: "peer" (the reply is in a turn a peer started), "own" (in the owner's own turn), "none" (no reply); the reply is 30 s old, the row's ready time `ready_ago` s ago."""
    ms = lambda ago: (now - ago) * 1000   # noqa: E731
    body = {"peer": filler_line("u-ask", ms(120)) + peer(ms(60)) + reply(ms(30)),
            "own": filler_line("u-ask", ms(60)) + reply(ms(30)),
            "none": filler_line("u-ask", ms(120))}[kind]
    transcript_file(served).write_text(body)
    write_motion(served["settings"].motion_dir, served["name"], [{"text": ROW_TEXT, "at": now - 300, "ready": now - ready_ago}])


def tap(browser, served, monkeypatch) -> None:
    open_chat_view(browser, served, monkeypatch, ONIT_TAB)
    assert wait_for(browser, ROW_READY, 15.0)


def shows_and_lights(browser) -> None:
    assert wait_for(browser, LIT, 15.0), (browser.evaluate(WHERE), browser.evaluate(NOTE))
    assert browser.evaluate(WHERE) == "/v3/chat"
    got = browser.evaluate(THREAD)
    assert got["shown"] and got["reply"] and "The long work is done." in got["reply"], got


def logged(served, found: str, showed: str) -> bool:
    """Whether the tap's line is in the log (the page posts it just after the tap), with no text of the row in it."""
    path = served["settings"].state_dir / LOG
    deadline = time.time() + 10
    while time.time() < deadline:
        if path.exists():
            recs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
            if any(r.get("found") == found and r.get("showed") == showed and str(r.get("row", "")).startswith("at-") and ROW_TEXT not in json.dumps(r) for r in recs):
                return True
        time.sleep(0.3)
    return False


def test_a_tap_on_a_ready_row_makes_the_held_reply_a_lit_bubble_peers_turn(served, browser, monkeypatch):
    stage(served, int(time.time()), "peer", 50)
    tap(browser, served, monkeypatch)
    assert browser.evaluate(IN_THREAD) is False
    assert browser.evaluate(PRESS) is True
    shows_and_lights(browser)
    assert logged(served, "held", "opened")


def test_a_tap_on_a_ready_row_makes_the_held_reply_a_lit_bubble_owners_turn(served, browser, monkeypatch):
    stage(served, int(time.time()), "own", 50)
    tap(browser, served, monkeypatch)
    assert browser.evaluate(IN_THREAD) is False, "the reply after a ready line is held out of the chat also in the owner's own turn"
    assert browser.evaluate(PRESS) is True
    shows_and_lights(browser)
    assert logged(served, "held", "opened")


def test_a_row_ready_after_the_answer_was_printed_lights_it_when_it_is_in_the_chat(served, browser, monkeypatch):
    stage(served, int(time.time()), "own", 20)
    tap(browser, served, monkeypatch)
    assert browser.evaluate(IN_THREAD) is True, "printed before the line was ready: nothing held it"
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, "(" + NOTE + ").length > 0", 10.0), "no reply is tied to the row: the tap says so"
    assert logged(served, "nothing", "note")


def test_a_row_ready_after_a_peers_answer_says_there_is_nothing_to_show(served, browser, monkeypatch):
    stage(served, int(time.time()), "peer", 20)
    tap(browser, served, monkeypatch)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, "(" + NOTE + ").length > 0", 10.0), "a tap with nothing to show was silent"
    assert logged(served, "nothing", "note")


def test_a_row_with_no_reply_at_all_says_so(served, browser, monkeypatch):
    stage(served, int(time.time()), "none", 20)
    tap(browser, served, monkeypatch)
    assert browser.evaluate(PRESS) is True
    assert wait_for(browser, "(" + NOTE + ").length > 0", 10.0), "a tap with nothing to show was silent"
    assert logged(served, "nothing", "note")
