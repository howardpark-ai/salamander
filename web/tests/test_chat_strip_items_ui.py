"""A row of the "On it" list that comes from a board item (api/chat `motion`: text, state, mover, progress, item) is drawn with who holds it and the progress line,
in a headless Chromium (skipped when none is installed; GitHub CI runs it). All names are invented.

Held here, at 1280, 390 and 320 px:
  - an open item is a "Working" line whose title opens the item (a link, or on the v3 page a button that carries its address), and under it one line says who holds it and the progress, cut with an ellipsis rather
    than wrapped, inside the window and not wider than the list;
  - an item that is done is no row (it leaves the list at once), so no row says "Answered";
  - a line that came from the transcript (no mover, no progress) has no such line;
  - no explanation text is added: nothing opens on hover.
"""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import ONIT_TAB, click, open_strip, waiting

SIZES = [pytest.param((1280, 800), id="1280"), pytest.param((390, 844), id="390"), pytest.param((320, 640), id="320")]
LONG = "running the slow nightly test with the full fixture set and checking the log for the cause " * 3

ROWS = """(() => [...document.querySelectorAll('#chat-strip-onit-panel .back-row')].map((r) => {
  const head = r.querySelector('.back-head'), box = r.getBoundingClientRect(), list = document.querySelector('#chat-strip-onit-panel').getBoundingClientRect(),
        link = r.querySelector('.wait-link'), hb = head ? head.getBoundingClientRect() : null;
  return { text: (r.querySelector('.wait-subj') || {}).textContent, state: (r.querySelector('.back-state') || {}).textContent, head: head ? head.textContent : null,
           oneLine: head ? hb.height <= 20 : null, inside: box.left >= 0 && box.right <= innerWidth && (!hb || (hb.left >= box.left && hb.right <= box.right + 1)),
           href: link ? (link.getAttribute('href') || link.getAttribute('data-url')) : null, listFits: box.right <= list.right + 1 };
}))()"""


def items() -> list[dict]:
    now = int(time.time())
    return [{"text": "Check the nightly build", "state": "working", "why": "", "sent": now - 3600, "at": now - 600, "mover": "build-agent", "progress": LONG,
             "item": {"id": "demo#7", "url": "https://tracker.example.test/?item=demo/7"}},
            {"text": "Draft the release note", "state": "working", "why": "", "sent": now - 7200, "at": now - 300, "mover": "docs-agent", "progress": "the note is in the folder",
             "item": {"id": "demo#8", "url": "https://tracker.example.test/?item=demo/8"}},
            {"text": "A line from the transcript", "state": "open", "why": "", "sent": now - 60, "at": now - 60}]


@pytest.mark.parametrize("size", SIZES)
def test_item_rows_say_who_holds_them_and_the_progress_on_one_line(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size, hash_="v3/chat", motion=items())
    click(browser, ONIT_TAB)
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 3", 10.0)
    rows = browser.evaluate(ROWS)
    first, second, third = rows
    assert first["state"] == "Working" and first["href"] == "https://tracker.example.test/?item=demo/7" and "Check the nightly build" in first["text"], rows
    assert first["head"].startswith("build-agent") and "running the slow nightly test" in first["head"] and first["oneLine"] and first["inside"] and first["listFits"], rows
    assert second["state"] == "Working" and second["head"] == "docs-agent · the note is in the folder", rows
    assert third["head"] is None and third["state"] == "Working", rows
    assert all(r["inside"] and r["listFits"] for r in rows), rows


def test_no_explanation_of_an_item_row_opens_on_hover(served, browser, monkeypatch):
    open_strip(browser, served, monkeypatch, (390, 844), hash_="v3/chat", motion=items())
    click(browser, ONIT_TAB)
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 3", 10.0)
    assert browser.evaluate("document.querySelectorAll('#chat-strip-onit-panel [role=tooltip], #chat-strip-onit-panel .back-row:hover .pop').length") == 0
