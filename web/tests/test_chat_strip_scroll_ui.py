"""The chat session's strip keeps its scroll and its open card through a read of api/chat, in a headless Chromium (the rows are test_chat_answer_ui.py and
test_chat_mine_ui.py, the second tab test_chat_onit_ui.py).

The rule: a person who has scrolled inside an open list of the strip (the first list with its answer rows and done lines, or the second list of "On it" lines) and
then waits must stay where they are. The page reads api/chat every 25 seconds and when the stream says something changed; a read that brings the same lines draws
nothing, and a read that changes a line draws again with each list's scroll put back and the open answer row still open. (The cause was paintChatStrip: it drew the
lists again at every read, and while the first list was drawn the done rows were out of it for a moment, a read of the layout in that moment (the thread's scroll to
its end) cut the list's scroll to the short list's, and the scroll stayed there.) Held here at 390 x 844 and 1280 x 800, with api/chat replaced in the page:
  - the first list, open and scrolled: a read with the same data leaves its rows (the same elements), its scroll and its open row alone; a read with a changed done
    line keeps the scroll and the open row;
  - the second list, open and scrolled: the same two reads keep its scroll;
  - a read that changes a move (a new one) keeps the scroll and the open row too.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from helpers_chat_answer_ui import ROWS, Frames, frames, open_answer, row, tap, wait  # noqa: F401  (frames: the fixture)
from helpers_chat_onit_ui import MOVE_TAB, ONIT_TAB, click
from helpers_chat_session_view_ui import DESKTOP, PHONE


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def done_rows(n: int = 8) -> list[dict]:
    now = int(time.time())
    return [{"text": f"Finished line {i} " + ("with some more words " * 4), "at": now - 900 - i, "done": now - 600 - i} for i in range(n)]


def on_it(n: int = 14) -> list[dict]:
    now = int(time.time())
    return [{"text": f"Working on line {i} " + ("with some more words " * 3), "at": now - 300 - i} for i in range(n)]


def moves(frames: Frames) -> list[dict]:
    return [frames.row(1), frames.row(2, "Pick a venue"), {"id": "item#3", "subject": "A row from elsewhere", "url": "https://example.com/moves/3"}]


def read(browser, **change) -> None:
    """api/chat answers the page's doc with `change` over it, and the page reads it (the poll's own call)."""
    browser.evaluate(f"window.__chat = Object.assign({{}}, window.__chat, {json.dumps(change)}); window.__read = false; loadChatMarks().then(() => {{ window.__read = true; }}); ''")
    wait(browser, "window.__read === true")


def stamp(browser) -> None:
    """Marks every row now drawn, to tell the same elements from drawn-again ones."""
    browser.evaluate("document.querySelectorAll('#chat-strip-wait .wait-row').forEach((r) => { r.dataset.drawn = '1'; }); ''")


def panel(which: str) -> str:
    return f"document.querySelector('#chat-strip-{which}-panel')"


def scroll_to(browser, which: str) -> int:
    """Scrolls the list down into its middle (a changed last line may be taller or shorter, which would move its end)."""
    top = browser.evaluate(f"(() => {{ const w = {panel(which)}; w.style.scrollBehavior = 'auto'; const room = w.scrollHeight - w.clientHeight; w.scrollTop = Math.floor(room / 2); return [room, Math.round(w.scrollTop)]; }})()")
    assert top[0] > 80 and top[1] > 40, f"the list must scroll for this test (room, scrollTop: {top})"
    return top[1]


def top_of(browser, which: str) -> int:
    return browser.evaluate(f"Math.round({panel(which)}.scrollTop)")


def start(browser, served, monkeypatch, frames, size) -> None:
    frames.first["1"] = None
    open_answer(browser, served, monkeypatch, moves(frames), size=size)
    # more lines than the box holds: the done lines and the "On it" lines
    read(browser, mine=done_rows(), motion=on_it())
    wait(browser, f"{panel('wait')}.querySelectorAll('.wait-row').length === 11")


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_first_list_keeps_its_scroll_and_its_open_row_through_a_read_with_the_same_data_and_with_a_changed_one(served, browser, monkeypatch, frames, size):
    start(browser, served, monkeypatch, frames, size)
    tap(browser, 1)
    wait(browser, f"{row(1)}.querySelector('button.ans-toggle').getAttribute('aria-expanded') === 'true'")
    at = scroll_to(browser, "wait")
    stamp(browser)
    read(browser)                                                   # the same data
    assert top_of(browser, "wait") == at
    assert browser.evaluate(f"{ROWS}.every((r) => r.dataset.drawn === '1')"), "a read with the same data drew the rows again"
    assert browser.evaluate(f"{row(1)}.querySelector('button.ans-toggle').getAttribute('aria-expanded')") == "true"
    changed = done_rows()
    changed[-1] = dict(changed[-1], text="A done line that was reworded")
    read(browser, mine=changed)                                     # a done line changed
    assert top_of(browser, "wait") == at
    assert browser.evaluate(f"{row(1)}.querySelector('button.ans-toggle').getAttribute('aria-expanded')") == "true"
    assert browser.evaluate(f"{panel('wait')}.textContent.includes('A done line that was reworded')")
    read(browser, waiting=moves(frames) + [frames.row(4, "A new move")])    # a move came
    wait(browser, f"{ROWS}.length === 12")
    assert top_of(browser, "wait") == at
    assert browser.evaluate(f"{row(1)}.querySelector('button.ans-toggle').getAttribute('aria-expanded')") == "true"


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_second_list_keeps_its_scroll_through_a_read_with_the_same_data_and_with_a_changed_one(served, browser, monkeypatch, frames, size):
    start(browser, served, monkeypatch, frames, size)
    click(browser, ONIT_TAB)
    wait(browser, f"!{panel('onit')}.hidden")
    at = scroll_to(browser, "onit")
    browser.evaluate("document.querySelectorAll('#chat-strip-onit-panel .wait-row').forEach((r) => { r.dataset.drawn = '1'; }); ''")
    read(browser)
    assert top_of(browser, "onit") == at
    assert browser.evaluate(f"[...{panel('onit')}.querySelectorAll('.wait-row')].every((r) => r.dataset.drawn === '1')"), "a read with the same data drew the rows again"
    changed = on_it()
    changed[0] = dict(changed[0], text="Working on a changed line")
    read(browser, motion=changed)
    wait(browser, f"{panel('onit')}.textContent.includes('Working on a changed line')")
    assert top_of(browser, "onit") == at
    click(browser, MOVE_TAB)                                        # the other list is where it was left
    wait(browser, f"!{panel('wait')}.hidden")


# These tests check what only the old page (/old/) has (the chat strip, the sidebar's own list and entries, ...): v3 draws other
# markup for them, so their browser opens "/" and the view paths on the old page until stage 3 decides.
import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.old_page
