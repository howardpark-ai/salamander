"""A further answer while the owner is in the chat, in a headless Chromium (skipped when none is installed; GitHub CI
runs it), at a phone's width and on a desktop.

The real server, store and page: the open chat page is what says the chat is on a screen (chatactive.py). With it
there and a message of his just typed, a second answer is drawn; with another page on the screen it waits on its
"answer ready" row. All names and words are invented."""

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
from test_chatkeep import assistant
from test_chatturns import human

pytestmark = pytest.mark.usefixtures("old_list")

OWNER = "Rowan"
ASKED = "Where does the release stand?"
A, B = "The release is out.", "The notes are still being written."
ROW = "document.querySelector('#chat-strip-onit-panel .back-row')"
DRAWN = "(() => [...document.querySelectorAll('#chat > .msg')].map((m) => m.innerText).join(' | '))()"
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def asked_and_answered(served, monkeypatch):
    """He asked just now and answer A is in the store: the store's folder."""
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)      # the tests' default is the old path (conftest)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    root = served["settings"].sala_state_dir
    register_session(served, NAME, SID)
    said = human(ASKED, 1)
    said["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    transcript_file(served).write_text(json.dumps(said) + "\n")
    CS.write_input(root, NAME, ASKED, "web")
    CS.write_send(root, NAME, A, send="answer", owner=OWNER)
    return root


def answer_again(root) -> None:
    named = tuple(r["seq"] for r in CS.lines(root, NAME) if r.get("src") == "send")
    CS.write_send(root, NAME, B, send="answer", owner=OWNER, other_topic=named)


@pytest.mark.parametrize("size", SIZES)
def test_a_second_answer_is_drawn_while_the_chat_page_is_open(served, browser, monkeypatch, size):
    root = asked_and_answered(served, monkeypatch)
    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, f"{DRAWN}.includes({A!r})", 20.0), browser.evaluate(DRAWN)
    end = time.time() + 20.0
    while not (root / "chat-on-screen").exists() and time.time() < end:
        time.sleep(0.2)
    answer_again(root)
    # the send's own tool call writes here, which is what has the open stream read again
    with transcript_file(served).open("a", encoding="utf-8") as f:
        f.write(json.dumps(assistant("sent", 2)) + "\n")
    assert wait_for(browser, f"{DRAWN}.includes({B!r})", 20.0), browser.evaluate(DRAWN)
    assert not browser.evaluate(f"!!{ROW}")


@pytest.mark.parametrize("size", SIZES)
def test_a_second_answer_waits_when_another_page_is_on_screen(served, browser, monkeypatch, size):
    root = asked_and_answered(served, monkeypatch)
    open_at(browser, served, monkeypatch, "/v3/overview", size, chat=NAME, layer=True, ready="")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 20.0)
    time.sleep(3.0)      # its stream is open
    answer_again(root)
    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, f"!!{ROW}", 20.0), browser.evaluate(DRAWN)
    assert B in browser.evaluate(f"{ROW}.innerText") and B not in browser.evaluate(DRAWN)
