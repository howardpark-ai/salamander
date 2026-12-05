"""A line of the chat session's strip does not jump under the owner's finger, on the v3 page, in a headless Chromium (the frame's own rules: test_chat_answer_ui.py).

Held here: a tap on a line's arrow (on v3 a press on the title opens the item's sheet instead) changes neither its box nor its font, a frame that says there is nothing to pick (or says nothing) leaves the line as it was,
and the body of a line that opens is under the line, which keeps its box and font, at 1280 and at 390 px.

The old page's two-row line (number and since text on row 1, the title alone on row 2, the arrow centred between the rows, the number and the "new" tag at one
height) is not drawn on v3, which draws the number, the title button and the facts (`.v3-facts`); the shape, the title's look and its ellipsis are held by
test_v3_strip_ui.py, test_v3_strip_centered_ui.py and test_v3_strip_row_time_ui.py. Runs in a headless Chromium when one is installed (conftest.py), else is
skipped; GitHub CI runs it. Names and texts are invented."""

from __future__ import annotations

import json

import pytest

from helpers_chat_answer_ui import ROWS, STUB, frames, ready, row, talk, wait, write, own_setup  # noqa: F401  (fixtures and helpers)
from helpers_chat_onit_ui import MOVE_TAB, click
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat, open_page


def open_v3_answer(browser, served, monkeypatch, waiting: list[dict], size) -> None:
    """The chat view on v3 with `waiting` as its first list, opened."""
    write(served, *talk("Nothing new to report."))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % json.dumps(api_chat(waiting=waiting))})
    open_page(browser, served, monkeypatch, size, hash_="v3/chat", layer=True, ready=False)
    wait(browser, f"!document.querySelector('#chat-strip').hidden && {ROWS}.length === {len(waiting)}")
    wait(browser, "!document.querySelector('#chat-strip-wait').hidden")
    click(browser, MOVE_TAB)
    wait(browser, "!document.querySelector('#chat-strip-wait-panel').hidden")


TITLE = "button.ans-head, .wait-subj button.wait-link.v3-title, .wait-subj .wait-title"

LOOK = """(n) => { const r = %s, shown = (x) => x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden';
  const t = [...r.querySelectorAll('%s')].find(shown), l = r.querySelector('.wait-line, button.ans-head'), s = getComputedStyle(t);
  const q = r.getBoundingClientRect(), b = l.getBoundingClientRect();
  return { font: [s.fontSize, s.fontWeight, s.lineHeight].join(' '), row: [q.width, q.height], line: [b.width, b.height] }; }"""


def look(browser, n: int) -> dict:
    return browser.evaluate(f"({LOOK % (row(n), TITLE)})({n})")


def title(browser, n: int) -> None:
    """A tap on the row's arrow: on v3 a press on the title opens the item's sheet (test_v3_strip_ui), and the arrow opens the answer frame."""
    browser.evaluate(f"{row(n)}.querySelector('button.ans-toggle').click(); ''")


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_a_tap_changes_neither_the_box_nor_the_font_of_a_row_and_a_frame_that_says_closed_leaves_the_line_as_it_was(served, browser, monkeypatch, frames, size):
    frames.first["1"] = {"state": "closed", "height": 200}
    open_v3_answer(browser, served, monkeypatch, [frames.row(1), frames.row(2, "Pick a venue")], size)
    first, second = look(browser, 1), look(browser, 2)
    assert first["font"] == second["font"] == "13px 600 20px" and first["row"][1] == second["row"][1], (first, second)
    title(browser, 1)
    ready(frames, "1")
    wait(browser, f"{row(1)}.classList.contains('ans-plain')")
    assert look(browser, 1) == first, ("the frame said there is nothing to pick: the row is as it was before the tap", look(browser, 1), first)
    title(browser, 2)
    ready(frames, "2")
    wait(browser, f"{row(2)}.classList.contains('ans-open') && {row(2)}.querySelector('.ans-frame').style.height === '200px'")
    open_ = look(browser, 2)
    assert open_["font"] == second["font"] and open_["line"] == second["line"], ("the line of an open row is the line it was", open_, second)
    assert open_["row"][1] > second["row"][1] + 100, ("its body is under the line", open_, second)
    title(browser, 2)
    wait(browser, f"!{row(2)}.classList.contains('ans-open')")
    assert look(browser, 2) == second
