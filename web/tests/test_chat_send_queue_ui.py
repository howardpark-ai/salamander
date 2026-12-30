"""What `sala chat send` stores, as the chat page draws it and the phone rings it, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

One line of the owner's, then answer A, answer B and an urgent C: A and C are in the chat and each rings, B waits behind A on an "answer ready" row, and a tap on the
row draws it without ringing. The store, the server, the page and the notifier are the real ones; the push service is a stand-in on 127.0.0.1 and all words are invented."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from conftest import NAME, SID, register_session, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import old_list  # noqa: F401 - the fixture below
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from sala_web import chatstore as CS
from sala_web import notify as NF
from sala_web import webpush as WP
from test_chatturns import human
from test_push import Browser, PushService

pytestmark = pytest.mark.usefixtures("old_list")

OWNER = "Rowan"
ASKED = "Where does the release stand?"
A, B, C = "The release is out.", "The notes are still being written.", "Writes to the release host fail now."
ROW = "document.querySelector('#chat-strip-onit-panel .back-row')"
B_AFRESH = "Half of the notes are written now."
DRAWN = "(() => [...document.querySelectorAll('#chat > .msg')].map((m) => m.innerText).join(' | '))()"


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
def test_an_answer_and_an_urgent_send_show_and_ring_and_the_second_answer_waits(served, browser, monkeypatch, tmp_path, phone, size):
    service, device = phone
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    root = served["settings"].sala_state_dir
    register_session(served, NAME, SID)      # the notifier rings a registered session only
    clock = [time.time() - 30]
    subscriptions = WP.Store(tmp_path / "push")      # a store of its own: the served app's notifier never sees this device
    subscriptions.add(device.sub)
    notifier = NF.Notifier(served["settings"], subscriptions, NF.Presence(clock=lambda: clock[0]), now=lambda: clock[0], grace=0)
    notifier.tick([])      # the first tick: what is there now is not news

    def tick() -> list[str]:
        clock[0] += 1
        before = len(service.got)
        notifier.tick([])
        return [device.read(body)["body"] for _, _, body in service.got[before:]]

    said = human(ASKED, 1)
    said["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(clock[0]))
    transcript_file(served).write_text(json.dumps(said) + "\n")
    CS.write_input(root, NAME, ASKED, "web", ts_ms=int(clock[0] * 1000))
    rung = tick()
    for body, kind in ((A, "answer"), (B, "answer"), (C, "urgent")):
        clock[0] += 1
        named = tuple(r["seq"] for r in CS.lines(root, NAME) if r.get("src") == "send")   # as other topics: one of them may wait
        CS.write_send(root, NAME, body, send=kind, reason="writes fail" if kind == "urgent" else "", owner=OWNER, ts_ms=int(clock[0] * 1000), other_topic=named)
        rung += tick()
    assert rung == [A, C]

    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, f"{DRAWN}.includes({C!r})", 15.0), browser.evaluate(DRAWN)
    drawn = browser.evaluate(DRAWN)
    assert ASKED in drawn and A in drawn and B not in drawn and drawn.index(A) < drawn.index(C), drawn
    assert wait_for(browser, f"!!{ROW}", 15.0)
    assert B in browser.evaluate(f"{ROW}.innerText")

    number = next(r["seq"] for r in CS.lines(root, NAME) if r.get("body") == B)
    browser.evaluate(f"{ROW}.click(); ''")      # the tap: the session is asked to write it afresh
    assert wait_for(browser, f"{ROW}.innerText.includes('Writing...')", 20.0)
    assert B not in browser.evaluate(DRAWN)
    clock[0] += 1
    CS.write_send(root, NAME, B_AFRESH, send="answer", tapped=number, owner=OWNER, ts_ms=int(clock[0] * 1000),
                  transcript=transcript_file(served))
    assert wait_for(browser, f"{DRAWN}.includes({B_AFRESH!r})", 20.0), browser.evaluate(DRAWN)
    assert B not in browser.evaluate(DRAWN)
    assert wait_for(browser, f"!{ROW}", 20.0)
    assert tick() == [B_AFRESH]      # the fresh writing rings as any answer does, the stored draft never
