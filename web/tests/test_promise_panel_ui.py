"""The waiting band over real promise records in a headless Chromium (skipped when none is installed; GitHub CI runs it), at a phone's width and on a desktop.

The real server, store and transcript, nothing about api/chat replaced: a promised answer has a row; the row stays while the result is stored and not on the page;
it is gone once the chat draws it (the page reports what it drew, and the server closes the record). All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import NAME, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_kept_ui import open_real, stamp, write
from helpers_chat_session_view_ui import DESKTOP, PHONE
from sala_web import chatstore as CS
from sala_web import promises as PM
from test_chatkeep import assistant, human

ROWS = "document.querySelectorAll('#chat-strip-onit-panel .back-row')"
ASKED = "check the demo build"
PROMISE = "Looking into the demo build."
RESULT = "The demo build passes."


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_row_stays_until_its_answer_is_drawn(served, browser, monkeypatch, size):
    root = served["settings"].sala_state_dir
    lines = stamp([human(ASKED, 1), assistant(PROMISE, 2)])
    write(served, lines)
    now = int(time.time() * 1000)
    CS.append(root, NAME, frm="user", to=NAME, body=ASKED, ts_ms=now - 11000)
    rid = CS.write_reply(root, NAME, "[pre-answer] " + PROMISE, ts_ms=now - 6000)
    open_real(browser, served, monkeypatch, size)
    assert wait_for(browser, f"{ROWS}.length === 1 && {ROWS}[0].textContent.includes('{ASKED}')", 20.0)
    CS.write_reply(root, NAME, f"[answer] {RESULT} <!-- kept:q:{rid} -->")
    time.sleep(12.0)      # past one watch tick: stored, and not on the page
    assert browser.evaluate(f"{ROWS}.length") == 1
    assert [r["state"] for r in PM.all_records(root)] == [PM.OPEN]
    with transcript_file(served).open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(d) + "\n" for d in stamp([assistant(RESULT, 3)])))
    assert wait_for(browser, f"document.body.innerText.includes('{RESULT}')", 20.0)
    assert wait_for(browser, f"{ROWS}.length === 0", 40.0)
    (rec,) = PM.all_records(root)
    assert (rec["state"], rec["why"]) == (PM.CLOSED, PM.SHOWN) and rec["closed_by"]
