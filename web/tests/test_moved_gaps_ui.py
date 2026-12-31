"""The page of a session that moved to a VM shows what this machine still holds for it, as not sent, to be dismissed.
All values are invented."""

from __future__ import annotations

import json

import pytest

from conftest import advanced_on
from helpers_outbox_send import NAME, SID, env  # noqa: F401  (the fixture)
from helpers_serve import serve_app
from test_moved_gaps import held
from test_moved_session import front, isolated  # noqa: F401  (fixtures)
from test_peers import ADDRESS, certificate, clean  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("chats", ["vm-a", ""], ids=["chat-host", "not-a-chat-host"])
def test_a_held_message_shows_in_the_vm_session_and_is_dismissed(front, browser, monkeypatch, chats, width):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    held(front, "from before")
    app = front.client.app
    advanced_on({"settings": app.state.settings})
    server, thread, port = serve_app(app)
    try:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.width = width
        browser.open(f"http://127.0.0.1:{port}/s/{SID}")
        browser.wait_ready()
        box = "document.querySelector('#chat .moved-unsent')"
        until(browser, f"({box}?.textContent || '').includes('from before')")
        until(browser, f"{box}.querySelector('.note.err').textContent.includes('Not sent')")
        browser.evaluate(f"{box}.querySelector('button.moved-drop').click()")
        until(browser, f"{box} === null")
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)


def test_what_the_page_held_is_still_there_after_a_reload(front, browser):
    app = front.client.app
    advanced_on({"settings": app.state.settings})
    server, thread, port = serve_app(app)
    try:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.width = 1280
        browser.open(f"http://127.0.0.1:{port}/overview")
        browser.wait_ready()
        stored = {NAME: {"op": "", "msgs": [{"text": "!ls", "at": 1, "images": []}]}}
        browser.evaluate(f"localStorage.setItem('salaweb.held', {json.dumps(json.dumps(stored))}); ''")
        for _ in range(2):
            browser.open(f"http://127.0.0.1:{port}/s/{SID}")
            browser.wait_ready()
            until(browser, "(document.querySelector('#chat .moved-unsent')?.textContent || '').includes('!ls')")
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)
