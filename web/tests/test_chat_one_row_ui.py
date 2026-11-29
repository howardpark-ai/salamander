"""The chat session's strip: ONE row for both tabs, in a headless Chromium (the frame's own rules: test_chat_answer_ui.py; the done rows' buttons: test_chat_mine_ui.py).

The rule: a row of "My turn" (a move, a move that can be answered, a done line) and a row of "On it" are the same component: one line (the item's number label
before the title when the row has an item, the title cut with an ellipsis when it is too long, what the row says or does at the end of the same line, a small arrow
for a row that can open), at the done row's size (13px / 20px, title weight 600, label 12px), with about a line of room above and below. Nothing wraps to a second
line and no button is cut off, at 1280 and at 390 px. A tap on a row changes neither its box nor its font: the body of a row that opens is under the line, and a frame
that says there is nothing to pick (or says nothing) takes the arrow and the body away and leaves the line as it was.

Held here:
  - every row of both tabs has the same height, font and weight, one line, its label before its title, and everything in the line inside the line;
  - a done row has its mark and its result on the line of its title, with its two buttons, and keeps them whole at 390 px;
  - a tap on the title of a row that can open, and the frame's word that nothing is to be picked, leave the line's size and font as they were; the open body is under it.

What a wrong answer costs: a row that jumps under the owner's finger as he reads it, a button that is cut off or lies under the title, a list of rows that look
like two lists. Runs in a headless Chromium when one is installed (conftest.py), else is skipped; GitHub CI runs it. Names and texts are invented."""

from __future__ import annotations

import pytest

from test_chat_answer_ui import frames, open_answer, own_setup, ready, row, wait  # noqa: F401  (fixtures and helpers)
from test_chat_onit_ui import MOVE_TAB, ONIT_TAB, change, click
from test_chat_session_view_ui import DESKTOP, PHONE

LONG = "A title that goes on and on, much longer than a phone's strip can hold in one line, with many more words after them"
ITEM = {"id": "board#9", "url": ""}      # an item the lists do not carry: its number shows, its title is not a link

# what a row of the open panel is: its box, its line, its fonts, and whether everything on its line stands inside it
MEASURE = """(panel) => [...document.querySelectorAll('#' + panel + ' .wait-row')].map((r) => {
  const line = r.querySelector(':scope > .wait-line'), subj = line.querySelector(':scope > .wait-subj'), id = subj.querySelector('.wait-id'),
    title = subj.querySelector('.wait-link, .wait-title'), box = line.getBoundingClientRect(), font = (n) => { const s = getComputedStyle(n); return [s.fontSize, s.fontWeight, s.lineHeight].join(' '); };
  const own = [...line.children].filter((n) => n.getClientRects().length), tops = own.map((n) => { const q = n.getBoundingClientRect(); return (q.top + q.bottom) / 2; });
  return { text: subj.textContent, h: r.getBoundingClientRect().height, line: box.height, subj: font(subj), title: font(title), id: id && font(id),
    before: !!id && id.getBoundingClientRect().right <= title.getBoundingClientRect().left + 0.5,
    inside: own.every((n) => { const q = n.getBoundingClientRect(); return q.left >= box.left - 0.5 && q.right <= box.right + 0.5; }),
    level: Math.max(...tops) - Math.min(...tops), cut: title.scrollWidth > title.clientWidth + 1, wide: r.scrollWidth <= r.clientWidth + 0.5,
    kinds: [...line.children].map((n) => n.className) }; })"""


def measure(browser, panel: str) -> list[dict]:
    return browser.evaluate(f"({MEASURE})({panel!r})")


MOVE_PANEL, ONIT_PANEL = "chat-strip-wait-panel", "chat-strip-onit-panel"


def both_tabs(browser, served, monkeypatch, frames, size):
    frames.first["1"] = None
    moves = [frames.row(1), frames.row(2, LONG), {"id": "board#3", "subject": "Not on the board's pages", "url": "https://example.com/moves/3"}]
    open_answer(browser, served, monkeypatch, moves, size=size)
    mine = [{"text": "fixed the form", "at": 1, "done": 2, "link": "https://example.com/r", "item": ITEM},
            {"text": LONG, "at": 1, "done": 2, "item": {"id": "board#8", "url": "https://example.com/items/8"}}]
    motion = [{"text": "research on the venues", "at": 3, "item": ITEM}, {"text": LONG, "at": 4}]
    change(browser, mine=mine, motion=motion)
    wait(browser, f"document.querySelectorAll('#{MOVE_PANEL} .wait-row').length === 5")
    return moves


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_every_row_of_both_tabs_is_the_same_one_line_row(served, browser, monkeypatch, frames, size):
    both_tabs(browser, served, monkeypatch, frames, size)
    mine = measure(browser, MOVE_PANEL)
    click(browser, ONIT_TAB)
    wait(browser, f"!document.querySelector('#{ONIT_PANEL}').hidden")
    onit = measure(browser, ONIT_PANEL)
    rows = mine + onit
    assert len(mine) == 5 and len(onit) == 2, (mine, onit)
    assert {(r["subj"], r["title"]) for r in rows} == {("13px 600 20px", "13px 600 20px")}, rows
    assert {r["id"] for r in rows if r["id"]} == {"12px 400 20px"}, rows
    assert max(r["h"] for r in rows) - min(r["h"] for r in rows) <= 0.5 and {r["line"] for r in rows} == {20}, ("one height, one line each", rows)
    assert 36 <= rows[0]["h"] <= 40, ("a line of room above and below", rows[0]["h"])
    assert all(r["inside"] and r["wide"] and r["level"] <= 2 for r in rows), [(r["inside"], r["wide"], r["level"]) for r in rows]
    labelled = [r for r in rows if r["id"]]
    assert [r["before"] for r in labelled] == [True] * len(labelled) and len(labelled) == 6, ("the number label stands before the title, done rows too", rows)
    assert any(r["text"].startswith("board#9") for r in mine[3:]) and any(r["text"].startswith("board#9") for r in onit), rows
    if size == PHONE:
        assert [r["cut"] for r in rows if LONG in r["text"]] == [True] * 3, ("a long title is cut with an ellipsis, never wrapped", [(r["text"], r["cut"]) for r in rows])


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_a_done_row_has_its_mark_and_its_result_on_the_line_of_its_title_with_its_buttons_whole(served, browser, monkeypatch, frames, size):
    both_tabs(browser, served, monkeypatch, frames, size)
    rows = [r for r in measure(browser, MOVE_PANEL) if "wait-meta" in r["kinds"]]
    assert len(rows) == 2 and all(r["inside"] and r["level"] <= 2 and r["line"] == 20 for r in rows), rows
    got = browser.evaluate(f"""[...document.querySelectorAll('#{MOVE_PANEL} .mine-row')].map((r) => {{ const line = r.querySelector('.wait-line').getBoundingClientRect();
      return [...r.querySelectorAll('.mine-state, .mine-result, .mine-reply, .mine-confirm')].map((n) => {{ const q = n.getBoundingClientRect();
        return [n.className, q.width > 0, q.left >= line.left - 0.5, q.right <= line.right + 0.5, q.top >= line.top - 1, q.bottom <= line.bottom + 1]; }}); }})""")
    assert [len(g) for g in got] == [4, 3], got
    assert all(all(x[1:]) for g in got for x in g), ("the mark, the result and both buttons are whole and on the title's line", got)


LOOK = """(n) => { const r = %s, shown = (x) => x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden';
  const t = [...r.querySelectorAll('button.ans-head, .wait-subj a.wait-link, .wait-subj .wait-title')].find(shown), l = r.querySelector('.wait-line, button.ans-head'), s = getComputedStyle(t);
  const q = r.getBoundingClientRect(), b = l.getBoundingClientRect();
  return { font: [s.fontSize, s.fontWeight, s.lineHeight].join(' '), row: [q.width, q.height], line: [b.width, b.height] }; }"""


def look(browser, n: int) -> dict:
    return browser.evaluate(f"({LOOK % row(n)})({n})")


def title(browser, n: int) -> None:
    """A tap on the row's title."""
    browser.evaluate(f"""(() => {{ const shown = (x) => x.getClientRects().length > 0 && getComputedStyle(x).visibility !== 'hidden';
      [...{row(n)}.querySelectorAll('button.ans-head, .wait-subj a.wait-link, .wait-subj .wait-title')].find(shown).click(); return ''; }})()""")


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_a_tap_changes_neither_the_box_nor_the_font_of_a_row_and_a_frame_that_says_closed_leaves_the_line_as_it_was(served, browser, monkeypatch, frames, size):
    frames.first["1"] = {"state": "closed", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1), frames.row(2, "Pick a venue")], size=size)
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
