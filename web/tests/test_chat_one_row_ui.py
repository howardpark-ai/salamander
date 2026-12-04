"""The chat session's strip: TWO ROWS for every line of both tabs, in a headless Chromium (the frame's own rules: test_chat_answer_ui.py; the done rows' buttons: test_chat_mine_ui.py).

The rule: a line of "Your move" (a move, a move that can be answered, a done line) and a line of "On it" are the same component, two rows high, at the done row's size
(13px / 20px, title weight 600, label 12px). Row 1 is, left to right on one baseline, the item's number label (never cut, never wrapped), the "new" tag when the line has
one, and what the line says or does (the since text, a done line's mark, result and buttons, the state word). Row 2 is the title alone, left-aligned, on one line, cut
with an ellipsis when it is too long. The arrow of a line that can open stands at the right end, centred between the two rows. Nothing wraps to a third line and no
button is cut off, at 1280 and at 390 px. A tap on a line changes neither its box nor its font: the body of a line that opens is under the two rows, and a frame that
says there is nothing to pick (or says nothing) takes the arrow and the body away and leaves the rows as they were.

Held here:
  - every line of both tabs has the same height, font and weight, its label before its title (the title on the second row, under everything of the first), and
    everything in the line inside the line;
  - a done line has its mark and its result on its first row, with its two buttons, and keeps them whole at 390 px;
  - at 390 px the number and the "new" tag (and the since text) are at one height, in the light and the dark palette, the number is not cut and a long title ends in an ellipsis;
  - a tap on the title of a line that can open, and the frame's word that nothing is to be picked, leave the line's size and font as they were; the open body is under it.

What a wrong answer costs: a number cut off a phone's strip, a tag and a number at different heights, a line that jumps under the owner's finger as he reads it, a button that
is cut off or lies under the title. Runs in a headless Chromium when one is installed (conftest.py), else is skipped; GitHub CI runs it. Names and texts are invented."""

from __future__ import annotations

import json

import pytest

from helpers_chat_answer_ui import frames, open_answer, own_setup, ready, row, wait  # noqa: F401  (fixtures and helpers)
from helpers_chat_onit_ui import MOVE_TAB, ONIT_TAB, change, click
from helpers_chat_session_view_ui import DESKTOP, PHONE

LONG = "A title that goes on and on, much longer than a phone's strip can hold in one line, with many more words after them"
ITEM = {"id": "board#9", "url": ""}      # an item the lists do not carry: its number shows, its title is not a link

# what a line of the open panel is: its box, its two rows, its fonts, and whether everything on it stands inside it. Row 1 holds the number label, the tag and what the line
# says (the since text, the done mark, result and buttons, the state word); row 2 holds the title alone.
MEASURE = """(panel) => [...document.querySelectorAll('#' + panel + ' .wait-row')].map((r) => {
  const line = r.querySelector(':scope > .wait-line'), subj = line.querySelector(':scope > .wait-subj'), id = subj.querySelector('.wait-id'), chip = subj.querySelector('.new'),
    title = subj.querySelector('.wait-link, .wait-title'), box = line.getBoundingClientRect(), font = (n) => { const s = getComputedStyle(n); return [s.fontSize, s.fontWeight, s.lineHeight].join(' '); };
  const shown = (n) => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden', mid = (n) => { const q = n.getBoundingClientRect(); return (q.top + q.bottom) / 2; };
  const first = [id, chip, line.querySelector(':scope > .wait-meta'), line.querySelector(':scope > .ans-line')].filter(shown), toggle = line.querySelector(':scope > .ans-toggle');
  const own = [...line.children].filter((n) => n.getClientRects().length), t = title.getBoundingClientRect();
  return { text: subj.textContent, h: r.getBoundingClientRect().height, line: box.height, subj: font(subj), title: font(title), id: id && font(id),
    before: !!id && id.getBoundingClientRect().right <= t.left + t.width + 0.5 && id.getBoundingClientRect().bottom <= t.top + 0.5,
    under: first.every((n) => n.getBoundingClientRect().bottom <= t.top + 0.5), flush: Math.abs(t.left - box.left) <= 1,
    inside: own.every((n) => { const q = n.getBoundingClientRect(); return q.left >= box.left - 0.5 && q.right <= box.right + 0.5; }),
    level: first.length ? Math.max(...first.map(mid)) - Math.min(...first.map(mid)) : 0, arrow: shown(toggle) ? Math.abs(mid(toggle) - (box.top + box.bottom) / 2) : null,
    cut: title.scrollWidth > title.clientWidth + 1, wide: r.scrollWidth <= r.clientWidth + 0.5, kinds: [...line.children].map((n) => n.className) }; })"""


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
def test_every_row_of_both_tabs_is_the_same_two_row_line(served, browser, monkeypatch, frames, size):
    both_tabs(browser, served, monkeypatch, frames, size)
    mine = measure(browser, MOVE_PANEL)
    click(browser, ONIT_TAB)
    wait(browser, f"!document.querySelector('#{ONIT_PANEL}').hidden")
    onit = measure(browser, ONIT_PANEL)
    rows = mine + onit
    assert len(mine) == 5 and len(onit) == 2, (mine, onit)
    assert {(r["subj"], r["title"]) for r in rows} == {("13px 600 20px", "13px 600 20px")}, rows
    assert {r["id"] for r in rows if r["id"]} == {"12px 400 20px"}, rows
    assert max(r["h"] for r in rows) - min(r["h"] for r in rows) <= 0.5 and {r["line"] for r in rows} == {40}, ("one height, two rows each", rows)
    assert 56 <= rows[0]["h"] <= 60, ("a line of room above and below the two rows", rows[0]["h"])
    assert all(r["inside"] and r["wide"] and r["level"] <= 2 for r in rows), [(r["inside"], r["wide"], r["level"]) for r in rows]
    assert all(r["under"] and r["flush"] for r in rows), ("the title is alone on the second row, flush left, under everything of the first", rows)
    assert all(r["arrow"] is None or r["arrow"] <= 1.5 for r in rows) and any(r["arrow"] is not None for r in mine), ("the arrow is centred between the two rows", rows)
    labelled = [r for r in rows if r["id"]]
    assert [r["before"] for r in labelled] == [True] * len(labelled) and len(labelled) == 6, ("the number label comes before the title, done rows too", rows)
    assert any(r["text"].startswith("board#9") for r in mine[3:]) and any(r["text"].startswith("board#9") for r in onit), rows
    if size == PHONE:
        assert [r["cut"] for r in rows if LONG in r["text"]] == [True] * 3, ("a long title is cut with an ellipsis, never wrapped", [(r["text"], r["cut"]) for r in rows])


# at a phone's width, in each palette: the number and the "new" tag are at one height (centre within 1 px), the number is whole, and a long title ends in an ellipsis
FIRST_ROW = """(panel) => [...document.querySelectorAll('#' + panel + ' .wait-row')].map((r) => {
  const id = r.querySelector('.wait-id'), chip = r.querySelector('.new'), meta = r.querySelector(':scope > .wait-line > .wait-meta > span, :scope > .wait-line > .wait-meta'),
    title = r.querySelector('.wait-link, .wait-title'), line = r.querySelector(':scope > .wait-line').getBoundingClientRect(),
    mid = (n) => { const q = n.getBoundingClientRect(); return (q.top + q.bottom) / 2; };
  const range = document.createRange(); if (id) range.selectNodeContents(id);
  return { text: r.querySelector('.wait-subj').textContent, id: id ? id.textContent : null, idMid: id ? mid(id) : null, chipMid: chip ? mid(chip) : null, metaMid: meta ? mid(meta) : null,
    idCut: id ? id.scrollWidth > id.clientWidth : null, idRects: id ? id.getClientRects().length : null, idInside: id ? id.getBoundingClientRect().right <= line.right + 0.5 : null,
    idFull: id ? Math.abs(range.getBoundingClientRect().width - id.getBoundingClientRect().width) <= 1 : null,
    titleCut: title.scrollWidth > title.clientWidth + 1, ellipsis: getComputedStyle(title).textOverflow, titleBelow: title.getBoundingClientRect().top >= (id ? id.getBoundingClientRect().bottom : line.top) - 0.5 }; })"""


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_at_390_px_the_number_and_the_new_tag_share_a_height_the_number_is_whole_and_the_title_ends_in_an_ellipsis(served, browser, monkeypatch, frames, theme):
    both_tabs(browser, served, monkeypatch, frames, PHONE)
    assert browser.evaluate("document.documentElement.clientWidth") == 390
    browser.evaluate("document.documentElement.setAttribute('data-theme', %s); ''" % json.dumps(theme))
    browser.evaluate("(() => { chatView.fresh.add('item#1'); chatView.fresh.add('item#2'); paintChatStrip(); return ''; })()")
    wait(browser, f"document.querySelectorAll('#{MOVE_PANEL} .new').length === 2")
    moves = browser.evaluate(f"({FIRST_ROW})({MOVE_PANEL!r})")
    tagged = [r for r in moves if r["chipMid"] is not None]
    assert [r["id"] for r in tagged] == ["item#1", "item#2"], moves
    for r in tagged:
        assert abs(r["idMid"] - r["chipMid"]) <= 1, ("the number and the tag stand at one height", theme, r)
    for r in moves:
        if r["id"]:
            assert not r["idCut"] and r["idRects"] == 1 and r["idInside"] and r["idFull"], ("the number is whole, on one line", theme, r)
        assert r["titleBelow"], ("the title is on the second row", theme, r)
    long_move = next(r for r in moves if LONG in r["text"])
    assert long_move["titleCut"] and long_move["ellipsis"] == "ellipsis", ("a long title is cut with an ellipsis", theme, long_move)
    click(browser, ONIT_TAB)
    wait(browser, f"!document.querySelector('#{ONIT_PANEL}').hidden")
    onit = browser.evaluate(f"({FIRST_ROW})({ONIT_PANEL!r})")
    for r in onit:
        assert r["metaMid"] is not None and (r["idMid"] is None or abs(r["idMid"] - r["metaMid"]) <= 1), ("the number and the time stand at one height", theme, r)
        assert r["titleBelow"], ("the title is on the second row", theme, r)
    assert [r["idCut"] for r in onit if r["id"]] == [False] and any(LONG in r["text"] and r["titleCut"] and r["ellipsis"] == "ellipsis" for r in onit), (theme, onit)


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_a_done_row_has_its_mark_and_its_result_on_its_first_row_with_its_buttons_whole(served, browser, monkeypatch, frames, size):
    both_tabs(browser, served, monkeypatch, frames, size)
    rows = [r for r in measure(browser, MOVE_PANEL) if "wait-meta" in r["kinds"]]
    assert len(rows) == 2 and all(r["inside"] and r["level"] <= 2 and r["line"] == 40 for r in rows), rows
    got = browser.evaluate(f"""[...document.querySelectorAll('#{MOVE_PANEL} .mine-row')].map((r) => {{ const line = r.querySelector('.wait-line').getBoundingClientRect();
      return [...r.querySelectorAll('.mine-state, .mine-result, .mine-reply, .mine-confirm')].map((n) => {{ const q = n.getBoundingClientRect();
        return [n.className, q.width > 0, q.left >= line.left - 0.5, q.right <= line.right + 0.5, q.top >= line.top - 1, q.bottom <= line.top + 21]; }}); }})""")
    assert [len(g) for g in got] == [4, 3], got
    assert all(all(x[1:]) for g in got for x in g), ("the mark, the result and both buttons are whole and on the first row, above the title", got)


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


# These tests check what only the old page (/old/) has (the chat strip, the sidebar's own list and entries, ...): v3 draws other
# markup for them, so their browser opens "/" and the view paths on the old page until stage 3 decides.
import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.old_page
