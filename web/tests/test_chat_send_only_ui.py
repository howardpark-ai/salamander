"""The chat session's chat is what `sala chat send` wrote, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

After two lines of before the switch (one of them voided), a turn another session started ends in a plain reply, one with the owner's mark, and the owner's own turn
says words on the way to a tool and at its end. None of those words is a chat line, rings or counts; one send adds exactly one line, rings once and counts once, and
what was shown before stays. The store, the server, the page and the notifier are the real ones; the push service is a stand-in on 127.0.0.1, all words invented."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from conftest import NAME, SID, register_session, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from sala_web import chatstore as CS
from sala_web import chatunread as CU
from sala_web import notify as NF
from sala_web import webpush as WP
from test_chat_thread import queued_peer
from test_chatturns import assistant, human, peer
from test_push import Browser, PushService

OWNER = "Rowan"
RELAY = "Another Claude session sent a message:\nfrom: beta-dev\n\n"
OLD, VOIDED = "The old report is in the folder.", "A draft that was refused."
PLAIN, MARKED = "The migration needs two steps.", f"[for {OWNER}] The nightly job is green."
ASKED, MIDWAY, FINAL = "Where does the release stand?", "Reading the release notes now.", "The release notes are read."
SENT = "The release is out."
DRAWN = "(() => [...document.querySelectorAll('#chat > .msg')].map((m) => m.innerText).join(' | '))()"
UNSEEN = (VOIDED, PLAIN, "The nightly job is green.", MIDWAY, FINAL)


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture
def phone(tmp_path):
    """A subscribed phone: its stand-in push service, closed as the test ends."""
    service = PushService()
    try:
        yield service, Browser(f"http://127.0.0.1:{service.server.server_port}/send/demo-endpoint")
    finally:
        service.close()


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_only_what_was_sent_is_a_new_chat_line(served, browser, monkeypatch, tmp_path, phone, size):
    service, device = phone
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    root = served["settings"].sala_state_dir
    register_session(served, NAME, SID)      # the notifier rings a registered session only
    now = int(time.time())
    clock = [now - 60]
    transcript = []

    def stamped(entry: dict, at: int) -> None:
        entry["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at))
        transcript.append(entry)
        transcript_file(served).write_text("".join(json.dumps(e) + "\n" for e in transcript))

    def step() -> int:
        clock[0] += 2
        return clock[0]

    # before the switch: a reply shown, and one a Stop hook refused
    before = now - 3 * 86400
    stamped(human("Where is the old report?", 1), before)
    CS.write_input(root, NAME, "Where is the old report?", "hook-prompt", ts_ms=before * 1000)
    for n, body in ((1, OLD), (2, VOIDED)):
        stamped(assistant(body, 2), before + n)
        CS.append(root, NAME, frm=NAME, to="user", body=body, src="hook-stop", ts_ms=(before + n) * 1000)
    CS.void_last(root, NAME)

    subscriptions = WP.Store(tmp_path / "push")      # a store of its own: the served app's notifier never sees this device
    subscriptions.add(device.sub)
    notifier = NF.Notifier(served["settings"], subscriptions, NF.Presence(clock=lambda: clock[0]), now=lambda: clock[0], grace=0)
    notifier.tick([])      # the first tick: what is there now is not news
    rung = []

    def tick() -> None:
        clock[0] += 1
        had = len(service.got)
        notifier.tick([])
        rung.extend(device.read(body)["body"] for _, _, body in service.got[had:])

    def turn(entry: dict, heard: str, src: str = "hook-prompt") -> None:
        at = step()
        stamped(entry, at)
        CS.write_input(root, NAME, heard, src, ts_ms=at * 1000)

    def stop(body: str) -> None:
        at = step()
        stamped(assistant(body), at)
        CS.write_reply(root, NAME, body, ts_ms=at * 1000)
        tick()

    # a turn another session started, its reply plain, then marked for the owner
    for asked, reply in (("how many steps?", PLAIN), ("is the job green?", MARKED)):
        turn(peer(RELAY + asked), RELAY + asked)
        stop(reply)
    # the owner's own turn: words on the way to a tool, and a final reply
    turn(human(ASKED), ASKED)
    stamped(assistant(MIDWAY, tool=True, stop="tool_use"), step())
    stop(FINAL)
    since_ms = (now - 120) * 1000
    assert rung == [] and CU.store_count_since(root, NAME, since_ms, owner=OWNER) == 0

    # the same words, sent: one line
    turn(peer(RELAY + "tell him"), RELAY + "tell him")
    CS.write_send(root, NAME, SENT, send="answer", owner=OWNER, ts_ms=step() * 1000)
    tick()
    stop(SENT)
    assert rung == [SENT]
    assert CU.store_count_since(root, NAME, since_ms, owner=OWNER) == 1
    mine = [r for r in CS.lines(root, NAME) if r["from"] == NAME and r["kind"] == "text" and r["ts"] >= since_ms]
    assert [(r["src"], r["to"]) for r in mine] == [("hook-stop", "sessions")] * 3 + [("send", "user"), ("hook-stop", "sessions")]

    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, f"{DRAWN}.includes({SENT!r})", 15.0), browser.evaluate(DRAWN)
    drawn = browser.evaluate(DRAWN)
    assert OLD in drawn and ASKED in drawn and drawn.count(SENT) == 1, drawn
    assert [w for w in UNSEEN if w in drawn] == [], drawn


CLOSING = "No response requested."      # what a turn says when it has nothing left to say
NOTE = RELAY + "FYI, the build is green."


@pytest.mark.parametrize("path", ["interim", "answer_then_peer"])
def test_a_turn_that_sent_and_then_closes_shows_only_the_send_live_and_reloaded(served, browser, monkeypatch, path):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    root = served["settings"].sala_state_dir
    clock = [int(time.time()) - 60]
    transcript = []

    def step() -> int:
        clock[0] += 2
        return clock[0]

    def stamped(entry: dict, at: int) -> None:
        entry["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(at))
        transcript.append(entry)
        transcript_file(served).write_text("".join(json.dumps(e) + "\n" for e in transcript))

    def turn(entry: dict, heard: str) -> None:
        at = step()
        stamped(entry, at)
        CS.write_input(root, NAME, heard, "hook-prompt", ts_ms=at * 1000)

    def stop(body: str) -> None:
        at = step()
        stamped(assistant(body), at)
        CS.write_reply(root, NAME, body, ts_ms=at * 1000)

    turn(human("Hello"), "Hello")
    stop("Hi.")      # the first Stop: from here on only sent lines are the session's words
    open_at(browser, served, monkeypatch, "/chat", DESKTOP, chat=NAME, layer=True)
    assert wait_for(browser, f"{DRAWN}.includes('Hello')", 15.0), browser.evaluate(DRAWN)

    turn(human(ASKED), ASKED)
    CS.write_send(root, NAME, SENT, send="answer", owner=OWNER, interim=path == "interim", ts_ms=step() * 1000)
    if path == "answer_then_peer":      # a message of another session arrives while the turn is still open
        at = step()
        stamped(queued_peer(NOTE), at)
        CS.write_input(root, NAME, NOTE, "hook-prompt", ts_ms=at * 1000)
    stop(CLOSING)
    turn(human("Next thing?"), "Next thing?")      # once this is drawn, the page has read past the closing line

    for when in ("live", "reloaded"):
        if when == "reloaded":
            open_at(browser, served, monkeypatch, "/chat", DESKTOP, chat=NAME, layer=True)
        assert wait_for(browser, f"{DRAWN}.includes('Next thing?') && {DRAWN}.includes({SENT!r})", 20.0), (when, browser.evaluate(DRAWN))
        drawn = browser.evaluate(DRAWN)
        assert drawn.count(SENT) == 1 and CLOSING not in drawn, (when, drawn)


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_search_result_for_a_sent_line_opens_the_chat_at_that_line(served, browser, monkeypatch, size):
    """A line the chat session sent is found by a search and, pressed, is paged back to in its chat view and lit."""
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    root = served["settings"].sala_state_dir
    at = int(time.time()) - 3600
    transcript_file(served).write_text("")
    sent, _ = CS.write_send(root, NAME, SENT, send="answer", owner=OWNER, ts_ms=at * 1000)
    for n in range(260):     # more newer lines than the page first read, so the sent one has to be paged back to
        CS.write_input(root, NAME, f"Note {n}.", "hook-prompt", ts_ms=(at + 10 + n) * 1000)
    hit = f"#chat > .msg.search-hit[data-uuid='{sent}']"

    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True, advanced=True)      # with Advanced on, "#s=<chat>" is its plain view
    browser.evaluate("location.hash = '#search?q=release&front=1&back=1&unknown=1&messages=1'")
    assert wait_for(browser, "document.querySelectorAll('#se-hits .se-link').length === 1", 15.0)
    browser.evaluate("document.querySelector('#se-hits .se-link').click()")
    assert wait_for(browser, f"!!document.querySelector(\"{hit}\")", 15.0), browser.evaluate(DRAWN)
    assert SENT in browser.evaluate(f"document.querySelector(\"{hit}\").innerText")
