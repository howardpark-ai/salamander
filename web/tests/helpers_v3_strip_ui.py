"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import time

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, click
from helpers_chat_session_view_ui import api_chat, open_page

PHONE, DESKTOP = (390, 844), (1280, 800)

SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]

SCHEMES = [pytest.param(False, id="light"), pytest.param(True, id="dark")]

LONGEST = "Decide which venue the whole group books for the autumn offsite, then tell them."   # 80 characters

FRAME_ORIGIN = "http://127.0.0.1:1"          # nothing listens: the row's frame is made, and loads nothing

RESULT = "https://example.com/results/4"

# api/chat (the strip) answers window.__chat, which a test changes; the rest of the page talks to the real server
STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__chat = %s;
  window.fetch = (u, o) => String(u) === 'api/chat' ? Promise.resolve(new Response(JSON.stringify(window.__chat), { headers: { 'Content-Type': 'application/json' } })) : real(u, o); })()"""


def world(now: int) -> dict:
    """Two moves (the first can be answered: its address is a board item's page), three lines of the second list (one of them with the longest title and
    one with no board item) and one done line."""
    return api_chat(
        waiting=[{"id": "demo#5", "subject": "Approve the demo budget", "url": FRAME_ORIGIN + "/items/5"},
                 {"id": "demo#6", "subject": "Pick a venue", "url": "https://example.com/moves/6"}],
        motion=[{"text": LONGEST, "at": now - 7200, "item": {"id": "demo#7", "url": "https://example.com/moves/7"}},
                {"text": "Book the room", "at": now - 300, "item": {"id": "demo#8", "url": "https://example.com/moves/8"}},
                {"text": "Draw slide 4", "at": now - 20}],
        mine=[{"text": "Compare the two venues", "at": now - 900, "done": now - 600, "link": RESULT}])


def open_v3(browser, served, monkeypatch, size, dark=False, path="v3/chat", doc=None) -> None:
    """The page at `path` at `size`, the strip drawn from `doc` (default: the world below) and the scheme light or dark."""
    # the page with the chat session's own layer (and so the board's answer frame), api/chat answered by window.__chat and the thread by the server
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % json.dumps(doc or world(int(time.time())))})
    open_page(browser, served, monkeypatch, size, hash_=path, layer=True, ready=False)   # no thread is needed: the strip is what is waited for
    scheme(browser, dark)
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden && !document.querySelector('#chat-strip-wait').hidden", 15.0)


def scheme(browser, dark: bool) -> None:
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})


def open_list(browser, tab: str) -> None:
    """Press a tab and wait for its list to be shown."""
    click(browser, tab)
    panel = "chat-strip-wait-panel" if tab == MOVE_TAB else "chat-strip-onit-panel"
    assert wait_for(browser, f"!document.getElementById('{panel}').hidden", 10.0)
