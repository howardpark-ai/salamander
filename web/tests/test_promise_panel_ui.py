"""The waiting band over real promise records in a headless Chromium (skipped when none is installed; GitHub CI runs it), at a phone's width and on a desktop.

The real server, store and transcript, nothing about api/chat replaced: a promised answer has a row; the row stays while the result is stored and not on the page;
it is gone once the chat draws it (the page reports what it drew, and the server closes the record). Two messages with a promise each are two rows. All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import NAME, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_kept_ui import OWNER, open_real, stamp, write
from helpers_chat_onit_ui import old_list  # noqa: F401 - the fixture below
from helpers_chat_session_view_ui import DESKTOP, PHONE
from sala_web import chatactive as CA
from sala_web import chatstore as CS
from sala_web import promises as PM
from test_chatkeep import assistant, human

pytestmark = pytest.mark.usefixtures("old_list")

ROWS = "document.querySelectorAll('#chat-strip-onit-panel .back-row')"
ASKED = "check the demo build"
PROMISE = "Looking into the demo build."
RESULT = "The demo build passes."
AFRESH = "Checked again: the demo is green."


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_row_stays_until_its_answer_is_drawn(served, browser, monkeypatch, size):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the thread as it is served: from the chat store, where a sent line is
    # as when he is not in the chat: with its page open a further answer would show at once (chatactive.py)
    monkeypatch.setattr(CA, "shows", lambda seen: False)
    root = served["settings"].sala_state_dir
    write(served, stamp([human(ASKED, 1)]))
    now = int(time.time() * 1000)
    CS.write_reply(root, NAME, "An earlier turn is done.", ts_ms=now - 60000)      # its first Stop: from here on only what it sends is in the chat
    CS.append(root, NAME, frm="user", to=NAME, body=ASKED, ts_ms=now - 11000)
    rid, _ = CS.write_send(root, NAME, PROMISE, send="answer", owner=OWNER, interim=True, ts_ms=now - 6000)
    open_real(browser, served, monkeypatch, size, layer=True)      # the chat as served: without the layer the page is the session's own, which draws the transcript whole
    assert wait_for(browser, f"{ROWS}.length === 1 && {ROWS}[0].textContent.includes('{ASKED}')", 20.0)
    in_chat = f"document.querySelector('#chat').textContent.includes('{RESULT}')"

    # the turn's final reply names the promise: it is not in the chat, so it delivers nothing
    CS.write_reply(root, NAME, f"[answer] {RESULT} <!-- kept:q:{rid} -->")
    with transcript_file(served).open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(d) + "\n" for d in stamp([assistant(RESULT, 3)])))
    time.sleep(12.0)      # past one watch tick
    assert browser.evaluate(f"{ROWS}.length") == 1 and not browser.evaluate(in_chat)
    assert [r["state"] for r in PM.all_records(root)] == [PM.OPEN]

    # sent after another message, the answer waits on the row: stored, and not on the page
    CS.write_send(root, NAME, "An unrelated note.", send="news", owner=OWNER)
    answer, _ = CS.write_send(root, NAME, RESULT, send="answer", owner=OWNER, to_id=rid)
    time.sleep(12.0)
    assert browser.evaluate(f"{ROWS}.length") == 1 and not browser.evaluate(in_chat)
    assert [r["state"] for r in PM.all_records(root)] == [PM.OPEN]

    assert wait_for(browser, f"{ROWS}.length === 1 && {ROWS}[0].classList.contains('pressable') && {ROWS}[0].textContent.includes('{RESULT}')", 40.0)
    assert not browser.evaluate(in_chat)
    number = next(r["seq"] for r in CS.lines(root, NAME) if r["id"] == answer)
    browser.evaluate(f"{ROWS}[0].click(); ''")      # the tap: the stored answer is written afresh
    assert wait_for(browser, f"{ROWS}[0].textContent.includes('Writing...')", 20.0)
    assert not browser.evaluate(in_chat)
    fresh, _ = CS.write_send(root, NAME, AFRESH, send="answer", owner=OWNER, tapped=number,
                             transcript=transcript_file(served))
    assert wait_for(browser, f"document.querySelector('#chat').textContent.includes('{AFRESH}')", 20.0)
    assert not browser.evaluate(in_chat)
    assert wait_for(browser, f"{ROWS}.length === 0", 40.0)
    (rec,) = PM.all_records(root)
    assert (rec["state"], rec["why"], rec["closed_by"]) == (PM.CLOSED, PM.SHOWN, fresh)


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_two_messages_with_a_promise_each_are_two_rows_with_their_own_words(served, browser, monkeypatch, size):
    root = served["settings"].sala_state_dir
    asks = [(ASKED, PROMISE), ("read the demo notes", "Reading the demo notes.")]
    write(served, stamp([d for i, (ask, said) in enumerate(asks) for d in (human(ask, 2 * i + 1), assistant("[pre-answer] " + said, 2 * i + 2))]))
    now = int(time.time() * 1000)
    for i, (ask, said) in enumerate(asks):
        CS.append(root, NAME, frm="user", to=NAME, body=ask, ts_ms=now - 30000 + 10000 * i)
        CS.write_reply(root, NAME, "[pre-answer] " + said, ts_ms=now - 25000 + 10000 * i)
    assert [r["state"] for r in PM.all_records(root)] == [PM.OPEN, PM.OPEN]
    for _ in range(4):      # a server may take 30 s to read new messages off the transcript: load the page again until a row is there
        open_real(browser, served, monkeypatch, size)
        if wait_for(browser, f"{ROWS}.length > 0", 15.0):
            break
    time.sleep(12.0)      # past one watch tick: what the server settles on
    got = browser.evaluate(f"[...{ROWS}].map((r) => r.textContent)")
    assert len(got) == 2 and ASKED in got[1] and asks[1][0] in got[0], got
    assert ASKED not in got[0] and asks[1][0] not in got[1], got
    assert browser.evaluate(f"[...{ROWS}].filter((r) => r.querySelector('.back-n')).length") == 0


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_chain_of_promises_is_one_row_that_its_last_answer_closes(served, browser, monkeypatch, size):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    root = served["settings"].sala_state_dir
    write(served, stamp([human(ASKED, 1)]))
    now = int(time.time() * 1000)
    CS.write_reply(root, NAME, "An earlier turn is done.", ts_ms=now - 60000)
    CS.append(root, NAME, frm="user", to=NAME, body=ASKED, ts_ms=now - 11000)
    first, _ = CS.write_send(root, NAME, PROMISE, send="answer", owner=OWNER, interim=True, ts_ms=now - 9000)
    CS.write_turn_end(root, NAME, ts_ms=now - 8500)
    # another session's turn: the second promise names no request of his
    CS.append(root, NAME, frm="other", to=NAME, body="the log is in", ts_ms=now - 8000)
    # so the second promise waits behind it
    CS.write_send(root, NAME, "An unrelated note.", send="news", owner=OWNER, ts_ms=now - 7500)
    second, _ = CS.write_send(root, NAME, "The fix comes next.", send="answer", owner=OWNER, interim=True, to_id=first,
                              ts_ms=now - 7000)
    # he typed: the waiting second promise is withdrawn
    CS.append(root, NAME, frm="user", to=NAME, body="is it done", ts_ms=now - 5000)
    open_real(browser, served, monkeypatch, size, layer=True)
    assert wait_for(browser, f"{ROWS}.length > 0", 20.0)
    time.sleep(12.0)      # past one watch tick
    assert browser.evaluate(f"{ROWS}.length") == 1
    assert browser.evaluate("document.querySelectorAll('#chat-strip-onit-panel .back-n').length") == 1
    assert [r["state"] for r in PM.all_records(root)] == [PM.OPEN, PM.OPEN]

    answer, _ = CS.write_send(root, NAME, RESULT, send="answer", owner=OWNER, to_id=second)
    assert wait_for(browser, f"document.querySelector('#chat').textContent.includes('{RESULT}')", 20.0)
    assert wait_for(browser, f"{ROWS}.length === 0", 40.0)
    assert [(r["state"], r["closed_by"]) for r in PM.all_records(root)] == [(PM.CLOSED, answer)] * 2
