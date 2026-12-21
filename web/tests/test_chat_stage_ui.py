"""A waiting row that stands for a board item says how far the item is, and the words follow the item (a headless Chromium; skipped where none is installed, GitHub
CI runs it). All names and texts are invented.

At a phone's width: the row's second line says "In test" with the estimate's time, then "In the release queue", then "Live · being checked" as the data of the row
changes; a row with no stage keeps its "Working" word."""

from __future__ import annotations

import json
import time

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import change
from helpers_chat_session_view_ui import PHONE, api_chat
from helpers_v3_bar_ui import open_at, steady

ITEM_URL = "https://example.com/demo-a/items/"
WORDS = "[...document.querySelectorAll('#chat-wait-band .back-row .back-state')].map((e) => e.textContent)"


def row(stage=None) -> dict:
    now = int(time.time())
    item = {"id": "demo#5", "url": ITEM_URL + "5"}
    return {"text": "Fix the sample", "state": "working", "why": "", "at": now - 60, "sent": now - 600, "item": item, **({"stage": stage} if stage else {})}


def test_the_second_line_shows_the_stage_and_changes_when_the_item_moves(served, browser, monkeypatch):
    by = int(time.time()) + 3600
    local = time.strftime("%H:%M", time.localtime(by))
    open_at(browser, served, monkeypatch, "/v3/chat", PHONE, "light", doc=api_chat(motion=[row()], waiting=[]))
    assert wait_for(browser, "document.querySelectorAll('#chat-wait-band .back-row').length === 1", 15.0)
    steady(browser, "#chat-pane")
    assert browser.evaluate(WORDS) == ["Working"]      # no stage: as before
    for stage, words in (({"kind": "test", "by": by}, f"In test \u00b7 expected {local}"), ({"kind": "test"}, "In test"), ({"kind": "queue"}, "In the release queue"),
                         ({"kind": "live"}, "Live \u00b7 being checked")):
        change(browser, motion=[row(stage)])
        assert wait_for(browser, f"{WORDS}.join('|') === {json.dumps(words)}", 10.0), browser.evaluate(WORDS)
    change(browser, motion=[row()])
    assert wait_for(browser, f"{WORDS}.join('|') === 'Working'", 10.0), browser.evaluate(WORDS)
