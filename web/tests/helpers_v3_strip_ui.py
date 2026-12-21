"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import time

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, click, press_at
from helpers_chat_session_view_ui import api_chat, open_page

PHONE, DESKTOP = (390, 844), (1280, 800)

SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]

SCHEMES = [pytest.param(False, id="light"), pytest.param(True, id="dark")]

LONGEST = "Decide which venue the whole group books for the autumn offsite, then tell them."   # 80 characters

FRAME_ORIGIN = "http://127.0.0.1:1"          # nothing listens: the row's frame is made, and loads nothing

# api/chat (the strip) answers window.__chat, which a test changes; the rest of the page talks to the real server
STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__chat = %s;
  window.fetch = (u, o) => String(u) === 'api/chat' ? Promise.resolve(new Response(JSON.stringify(Object.assign({ count: (window.__chat.motion || []).length }, window.__chat)), { headers: { 'Content-Type': 'application/json' } })) : real(u, o); })()"""


def world(now: int) -> dict:
    """Two moves (the first can be answered: its address is a board item's page), three lines of the second list (one of them with the longest title and
    one with no board item)."""
    return api_chat(
        waiting=[{"id": "demo#5", "subject": "Approve the demo budget", "url": FRAME_ORIGIN + "/items/5"},
                 {"id": "demo#6", "subject": "Pick a venue", "url": "https://example.com/moves/6"}],
        motion=[{"text": LONGEST, "at": now - 7200, "item": {"id": "demo#7", "url": "https://example.com/moves/7"}},
                {"text": "Book the room", "at": now - 300, "item": {"id": "demo#8", "url": "https://example.com/moves/8"}},
                {"text": "Draw slide 4", "at": now - 20}])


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
    """Press a tab and wait for its list to be shown. The waiting band's list has no tab: its head folds it, so it is only waited for."""
    if tab != MOVE_TAB:
        assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden", 10.0)
        return
    click(browser, tab)
    panel = "chat-strip-wait-panel" if tab == MOVE_TAB else "chat-strip-onit-panel"
    assert wait_for(browser, f"!document.getElementById('{panel}').hidden", 10.0)


def tap_node(browser, node: str) -> None:
    """A real mouse press and release at the centre of `node` (a JS expression), scrolled into view first."""
    x, y = browser.evaluate("(() => { const b = %s; b.scrollIntoView({ block: 'center' }); const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()" % node)
    press_at(browser, x, y)


def page_link(title: str) -> str:
    """The link to the item's page in the row of the title button `title` (a JS expression); a row of a wide screen has it while it is open."""
    return f"({title}).closest('.wait-row').querySelector(':scope > .v3-more > a.v3-page')"


def open_item_of(browser, title: str) -> None:
    """The item of a title opened as a person does it: on a phone a tap on the title; on a wide screen the title opens the row (unless it is open) and the row's link the item."""
    if browser.evaluate("matchMedia('(max-width: 640px), (pointer: coarse)').matches"):
        tap_node(browser, title)
        return
    if not browser.evaluate(f"!!{page_link(title)}"):
        tap_node(browser, title)
    tap_node(browser, page_link(title))


def cap_lists(browser, vh: int = 40) -> None:
    """Gives each open list the height the strip's own rule means it to have (style.css: `#chat-strip-wait { max-height: 40vh }`). On v3 the strip is a subgrid in the bar and
    that cap does not bound its rows (a list of 11 rows is 800 px high at 844 px, the bar taller than the window and the list never scrolls), so a test of what a scrolled
    list keeps puts the cap on the panels itself."""
    browser.evaluate("(() => { const s = document.createElement('style'); s.id = 'cap-lists'; "
                     f"s.textContent = '#chat-strip-wait-panel, #chat-strip-onit-panel {{ max-height: {vh}vh !important; }}'; document.head.append(s); return ''; }})()")


def open_answer_v3(browser, served, monkeypatch, waiting: list[dict], replies=("Nothing new to report.",), size=PHONE, timing: dict | None = None, listed: bool = True) -> None:
    """open_answer (helpers_chat_answer_ui) on v3: the chat view `v3/chat` with `waiting` as the first list (opened unless `listed` is False) and `replies` in its thread."""
    from helpers_chat_answer_ui import ROWS, TIMING, talk
    from helpers_chat_layer_ui import write
    write(served, *talk(*replies))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % json.dumps(api_chat(waiting=waiting))})
    if timing:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": TIMING % json.dumps(timing)})
    open_page(browser, served, monkeypatch, size, hash_="v3/chat", layer=True)
    assert wait_for(browser, f"!document.querySelector('#chat-strip').hidden && {ROWS}.length === {len(waiting)}", 15.0)
    if waiting and listed:
        assert wait_for(browser, "!document.querySelector('#chat-strip-wait').hidden", 15.0)
        open_list(browser, MOVE_TAB)
