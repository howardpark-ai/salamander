"""A working session shows ONE spinner, in every view (the page at /v3 and the old page, with and without the chat session's own layer).

What is held, in a headless Chromium (skipped where none is installed; GitHub CI runs it), at 390 and 1280 px, light and dark: for a session that is
working, the visible spinners of the page (the page's own `.spinner` in the thread, the chat layer's working mark, `/v3`'s spinner row above the
composer) number exactly one, where visible is a box with a width and a height that no `display: none` or `visibility: hidden` takes away; the count
is zero once the session is idle and one again when it works again.

Not held here: the look of the spinner (tests/test_v3_work_ui.py), the /v3/chat split (another change). Names are invented."""

from __future__ import annotations

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat, open_page
from helpers_chat_layer_ui import strip_only, write
from test_chatturns import assistant, human, tool_result
from helpers_v3_work_ui import set_status

BUSY = {"status": "busy"}
SIZES = [pytest.param((390, 844), id="phone"), pytest.param((1280, 800), id="desktop")]
SCHEMES = [pytest.param(False, id="light"), pytest.param(True, id="dark")]
VIEWS = [pytest.param("v3/s/" + NAME, True, id="v3-chat-layer"), pytest.param("v3/s/" + NAME, False, id="v3-plain"),
         pytest.param("#s=" + NAME, True, id="old-chat-layer"), pytest.param("#s=" + NAME, False, id="old-plain")]

# every spinner element that is drawn: a box with a size, not `visibility: hidden`
VISIBLE = """[...document.querySelectorAll('.spinner, .v3-work-spin')]
  .filter((e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return e.getClientRects().length > 0 && r.width > 0 && r.height > 0 && s.visibility !== 'hidden'; })
  .map((e) => (e.parentElement.className || e.parentElement.id) + '>' + e.className)"""


def scheme(browser, dark: bool) -> None:
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})


def spinners(browser) -> list:
    return browser.evaluate("(() => " + VISIBLE + ")()")


@pytest.mark.parametrize("served", [BUSY], indirect=True)
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("dark", SCHEMES)
@pytest.mark.parametrize("path,layer", VIEWS)
def test_a_working_session_has_exactly_one_visible_spinner(served, browser, monkeypatch, size, dark, path, layer):
    # an open turn (a tool call not yet answered): the thread says busy
    write(served, human("Draw the slide.", 1), assistant("Drawing it now.", 2, stop="tool_use", tool=True), tool_result(2))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": strip_only(api_chat(busy=True))})   # api/chat only; the thread is the server's
    open_page(browser, served, monkeypatch, size, hash_=path, ready=False, layer=layer)
    scheme(browser, dark)
    assert wait_for(browser, "(() => " + VISIBLE + ".length >= 1)()", 15.0), spinners(browser)
    assert wait_for(browser, "document.querySelectorAll('#chat .msg').length >= 1", 15.0)
    got = spinners(browser)
    assert len(got) == 1, got
    set_status(served, browser, "idle")
    assert wait_for(browser, "(() => " + VISIBLE + ".length === 0)()", 5.0), spinners(browser)
    set_status(served, browser, "busy")
    assert wait_for(browser, "(() => " + VISIBLE + ".length === 1)()", 5.0), spinners(browser)
    assert len(spinners(browser)) == 1
