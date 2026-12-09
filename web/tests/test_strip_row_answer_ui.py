"""A row of the strip's Your move list can be answered in the row itself, on every page and at every phone width (a headless Chromium; skipped when none is
installed, GitHub CI runs it). All names are invented.

The rule: a row of the first list that names a board item has an arrow at the end of its line; a tap on it opens the board's answer frame under the row, where
the question's options and the note box are. The board writes the link of an item as `<site root>/?item=<board name>/<id>` (the home page with the item
open), and the item's frame is then `<site root>/<board name>/items/<id>/answer-frame`. A row whose address is of no such shape stays a plain row.

Held here:
  - on the overview, the search page and the chat view, at 320, 360, 390, 412 and 1280 px, light and dark, a row with the board's link has an arrow that is drawn
    (its chevron is not hidden, at 360 px and below too), inside the window and not covered; a row of another address has none;
  - a tap on the arrow opens the row's frame, whose address is the item's page under the board's name, and a second tap shuts it.

What a wrong answer costs: the owner sees only an item's number and title in the panel and has to open the item to pick an option, as when the arrow was missing."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, api_chat
from helpers_v3_bar_ui import STRIP_UP, open_at

BOARD_LINK = "http://127.0.0.1:1/?item=demo/5"      # nothing listens: the frame is made and loads nothing
FRAME = "http://127.0.0.1:1/demo/items/5/answer-frame?"

SIZES = [pytest.param((320, 640), id="320"), pytest.param((360, 740), id="360"), pytest.param((390, 844), id="390"), pytest.param((412, 915), id="412"), pytest.param(DESKTOP, id="1280")]
PAGES = [pytest.param("/overview", "overview-open", id="overview"), pytest.param("/search", "search-open", id="search"), pytest.param(None, "chat-session", id="chat")]

ARROW = """(() => {
  const rows = [...document.querySelectorAll('#chat-strip-wait-panel .wait-row')];
  const t = rows[0] && rows[0].querySelector(':scope > .wait-line > button.ans-toggle');
  if (!t) return { rows: rows.length, arrow: null, other: rows.slice(1).map((r) => !!r.querySelector('button.ans-toggle')) };
  const b = t.getBoundingClientRect(), c = t.querySelector('.chev').getBoundingClientRect(), hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
  return { rows: rows.length, other: rows.slice(1).map((r) => !!r.querySelector('button.ans-toggle')),
    arrow: { w: b.width, h: b.height, chev: c.width, inside: b.left >= 0 && b.right <= innerWidth, top: hit === t || t.contains(hit), shown: getComputedStyle(t.querySelector('.chev')).display !== 'none' } };
})()"""


def doc() -> dict:
    return api_chat(waiting=[{"id": "demo#5", "subject": "Approve the demo budget", "url": BOARD_LINK},
                             {"id": "demo#6", "subject": "A row from elsewhere", "url": "https://example.com/moves/6"}])


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("path, mark", PAGES)
@pytest.mark.parametrize("size", SIZES)
def test_a_row_with_the_boards_link_has_an_arrow_that_opens_its_frame(served, browser, monkeypatch, size, path, mark, dark):
    open_at(browser, served, monkeypatch, path or "/chat", size, "dark" if dark else "light", doc=doc(), ready="", layer=True)
    assert wait_for(browser, f"document.body.classList.contains('{mark}') && ({STRIP_UP})", 20.0), browser.evaluate("[document.body.className, location.href]")
    browser.evaluate("document.getElementById('chat-strip-tab-move').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-wait-panel').hidden && document.querySelectorAll('#chat-strip-wait-panel .wait-row').length === 2", 10.0)
    seen = browser.evaluate(ARROW)
    assert seen["arrow"] and seen["other"] == [False], seen
    a = seen["arrow"]
    assert a["shown"] and a["chev"] > 0 and a["w"] >= 20 and a["h"] >= 20 and a["inside"] and a["top"], seen
    browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row button.ans-toggle').click(); ''")
    assert wait_for(browser, "document.querySelector('#chat-strip-wait-panel .wait-row iframe.ans-frame') !== null", 10.0)
    assert browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row iframe.ans-frame').getAttribute('src')").startswith(FRAME)
    assert browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row button.ans-toggle').getAttribute('aria-expanded')") == "true"
    browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row button.ans-toggle').click(); ''")
    assert wait_for(browser, "document.querySelector('#chat-strip-wait-panel .wait-row button.ans-toggle').getAttribute('aria-expanded') === 'false'", 5.0)
