"""A line of the chat session's strip does not jump under the owner's finger, on the v3 page, in a headless Chromium (the frame's own rules: test_chat_answer_ui.py).

Held here: every line of both tabs is the same two-row line (the number label 12px 400 20px before the title, the title alone on row 2 and cut with an ellipsis, a done line's mark,
result and both buttons whole and inside the line on row 1); at 390 px the number and the "new" tag (and the time) are at one height in both palettes and the number is whole on one line;
a tap on a line's arrow (on v3 a press on the title opens the item's sheet instead) changes neither its box nor its font, a frame that says there is nothing to pick (or says nothing) leaves the line as it was,
and the body of a line that opens is under the line, which keeps its box and font, at 1280 and at 390 px.

v3 keeps the old page's two-row grid (style.css `#chat-strip-wait .wait-line`: the number `.wait-id` and the "new" tag `.new` on row 1, the title alone on row 2), puts the title in a button and the
time in `.v3-facts` (v3-strip.css); test_v3_strip_ui.py holds the title's look and its ellipsis
(test_titles_are_in_the_text_colour_tall_enough_and_cut_with_an_ellipsis, both tabs), test_v3_strip_centered_ui.py the tab chips on the bar's centre line and
test_v3_strip_row_time_ui.py the time's place. Runs in a headless Chromium when one is installed (conftest.py), else is
skipped; GitHub CI runs it. Names and texts are invented."""

from __future__ import annotations

import json

import pytest

from helpers_chat_answer_ui import ROWS, STUB, frames, ready, row, talk, wait, write, own_setup  # noqa: F401  (fixtures and helpers)
from helpers_chat_onit_ui import MOVE_TAB, ONIT_TAB, change, click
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


LONG = "A title that goes on and on, much longer than a phone's strip can hold in one line, with many more words after them"
ITEM = {"id": "board#9", "url": ""}      # an item the lists do not carry: its number shows, its title is not a link
MOVE_PANEL, ONIT_PANEL = "chat-strip-wait-panel", "chat-strip-onit-panel"

# what a line of a panel is on v3: its box, fonts and where its parts stand. Row 1 holds the number label (`.wait-id`), the "new" tag, what the line says (a done line's `.wait-meta`: mark,
# result and buttons) and the time (`.v3-facts`); row 2 holds the title alone (the `.v3-title` button, or the plain `.wait-title`).
MEASURE = """(panel) => [...document.querySelectorAll('#' + panel + ' .wait-row')].map((r) => {
  const line = r.querySelector(':scope > .wait-line'), subj = line.querySelector(':scope > .wait-subj'), id = subj.querySelector('.wait-id'), chip = subj.querySelector('.new'),
    title = subj.querySelector('.wait-link, .wait-title'), box = line.getBoundingClientRect(), font = (n) => { const s = getComputedStyle(n); return [s.fontSize, s.fontWeight, s.lineHeight].join(' '); };
  const shown = (n) => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden' && n.getBoundingClientRect().width > 0;
  const mid = (n) => { const q = n.getBoundingClientRect(); return (q.top + q.bottom) / 2; };
  const meta = line.querySelector(':scope > .wait-meta'), toggle = line.querySelector(':scope > .ans-toggle'), ago = line.querySelector(':scope > .v3-facts > .v3-ago');
  const first = [id, chip, meta, ago].filter(shown), acts = meta ? [...meta.querySelectorAll('.mine-state, .mine-result, .mine-reply, .mine-confirm')].filter(shown) : [];
  const own = [...line.children].filter((n) => n.getClientRects().length), t = title.getBoundingClientRect();
  const inBox = (n) => { const q = n.getBoundingClientRect(); return q.left >= box.left - 0.5 && q.right <= box.right + 0.5 && q.top >= box.top - 0.5 && q.bottom <= box.bottom + 0.5; };
  return { text: subj.textContent, kinds: [...(meta ? meta.children : [])].map((n) => n.className), h: r.getBoundingClientRect().height, line: box.height, linked: title.matches('.v3-title'), subj: font(subj), title: font(title), id: id && font(id),
    before: !!id && id.getBoundingClientRect().right <= t.left + t.width + 0.5 && id.getBoundingClientRect().bottom <= t.top + 0.5,
    under: first.every((n) => n.getBoundingClientRect().bottom <= t.top + 0.5), flush: Math.abs(t.left - box.left) <= 1,
    inside: own.every(inBox), level: first.length ? Math.max(...first.map(mid)) - Math.min(...first.map(mid)) : 0,
    arrow: shown(toggle) ? Math.abs(mid(toggle) - (box.top + box.bottom) / 2) : null,
    acts: acts.length, actsWhole: acts.every((n) => inBox(n) && n.getBoundingClientRect().bottom <= t.top + 0.5 && n.scrollWidth <= n.clientWidth + 1),
    cut: title.scrollWidth > title.clientWidth + 1, wide: r.scrollWidth <= r.clientWidth + 0.5 }; })"""

# at a phone's width, in each palette: the number and the "new" tag are at one height (centre within 1 px), the number is whole, and a long title ends in an ellipsis
FIRST_ROW = """(panel) => [...document.querySelectorAll('#' + panel + ' .wait-row')].map((r) => {
  const id = r.querySelector('.wait-id'), chip = r.querySelector('.new'), ago = r.querySelector(':scope > .wait-line > .v3-facts > .v3-ago'),
    title = r.querySelector('.wait-link, .wait-title'), line = r.querySelector(':scope > .wait-line').getBoundingClientRect(),
    mid = (n) => { const q = n.getBoundingClientRect(); return (q.top + q.bottom) / 2; };
  const range = document.createRange(); if (id) range.selectNodeContents(id);
  return { text: r.querySelector('.wait-subj').textContent, id: id ? id.textContent : null, idMid: id ? mid(id) : null, chipMid: chip ? mid(chip) : null,
    agoMid: ago && ago.getClientRects().length ? mid(ago) : null,
    idCut: id ? id.scrollWidth > id.clientWidth : null, idRects: id ? id.getClientRects().length : null, idInside: id ? id.getBoundingClientRect().right <= line.right + 0.5 : null,
    idFull: id ? Math.abs(range.getBoundingClientRect().width - id.getBoundingClientRect().width) <= 1 : null,
    titleCut: title.scrollWidth > title.clientWidth + 1, ellipsis: getComputedStyle(title).textOverflow, titleBelow: title.getBoundingClientRect().top >= (id ? id.getBoundingClientRect().bottom : line.top) - 0.5 }; })"""


def both_tabs(browser, served, monkeypatch, frames, size) -> None:
    """The v3 chat view: three moves (the second with a long title), two done lines, two lines of the second list."""
    frames.first["1"] = None
    moves = [frames.row(1), frames.row(2, LONG), {"id": "board#3", "subject": "Not on the board's pages", "url": "https://example.com/moves/3"}]
    open_v3_answer(browser, served, monkeypatch, moves, size)
    mine = [{"text": "fixed the form", "at": 1, "done": 2, "link": "https://example.com/r", "item": ITEM},
            {"text": LONG, "at": 1, "done": 2, "item": {"id": "board#8", "url": "https://example.com/items/8"}}]
    motion = [{"text": "research on the venues", "at": 3, "item": ITEM}, {"text": LONG, "at": 4, "item": mine[1]["item"]}]
    change(browser, mine=mine, motion=motion)
    wait(browser, f"document.querySelectorAll('#{MOVE_PANEL} .wait-row').length === 5")


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_every_row_of_both_tabs_is_the_same_two_row_line_with_its_number_before_its_title(served, browser, monkeypatch, frames, size):
    both_tabs(browser, served, monkeypatch, frames, size)
    mine = browser.evaluate(f"({MEASURE})({MOVE_PANEL!r})")
    click(browser, ONIT_TAB)
    wait(browser, f"!document.querySelector('#{ONIT_PANEL}').hidden")
    onit = browser.evaluate(f"({MEASURE})({ONIT_PANEL!r})")
    rows = mine + onit
    assert len(mine) == 5 and len(onit) == 2, (mine, onit)
    assert {(r["subj"], r["title"]) for r in rows} == {("13px 600 20px", "13px 600 20px")}, rows
    assert {r["id"] for r in rows if r["id"]} == {"12px 400 20px"}, ("the number label is 12px, weight 400, line 20px (style.css .wait-id)", rows)
    # v3-strip.css: row 1 is 20px and row 2 is 20px; at a phone's width (line 83, `.wait-subj .v3-title` under #chat-strip-wait) a row whose title is the `.v3-title` button has a 44px second row.
    # That follows the title, not the kind of row: the first done line (item without a url) has a plain `.wait-title`, the second done line (item with a url) has the button. On it rows are inside the rule too
    # (#chat-strip-onit-panel is a child of #chat-strip-wait): the first On it row (item without a url) is plain, the second (item with a url) has the button.
    phone = size == PHONE
    assert [r["linked"] for r in mine] == [True, True, True, False, True], ("mine: 3 moves (linked), done line 1 (item without url: plain), done line 2 (item with url: linked)", mine)
    assert [r["linked"] for r in onit] == [False, True], ("On it: row 1 (item without url: plain), row 2 (item with url: linked, and under the same #chat-strip-wait rule)", onit)
    seen = [(i, r["linked"], r["h"], r["line"]) for i, r in enumerate(rows)]
    for i, r in enumerate(rows):
        h, line = (82, 64) if phone and r["linked"] else (58, 40)
        assert abs(r["h"] - h) <= 0.5 and r["line"] == line, (f"row {i}: h {h}, line {line}", seen)
    heights = lambda flag: {r["h"] for r in rows if r["linked"] == flag}
    assert heights(True).isdisjoint(heights(False)) == phone, ("only on a phone do linked rows differ in height from plain rows", seen)
    assert all(r["inside"] and r["wide"] and r["level"] <= 2 for r in rows), [(r["inside"], r["wide"], r["level"]) for r in rows]
    assert all(r["under"] and r["flush"] for r in rows), ("the title is alone on the second row, flush left, under everything of the first", rows)
    assert all(r["arrow"] is None or r["arrow"] <= 1.5 for r in rows) and any(r["arrow"] is not None for r in mine), ("the arrow is centred between the two rows", rows)
    labelled = [r for r in rows if r["id"]]
    assert [r["before"] for r in labelled] == [True] * len(labelled) and len(labelled) == 7, ("the number label comes before the title (on the row above it), done rows too", rows)
    assert any(r["text"].startswith("board#9") for r in mine[3:]) and any(r["text"].startswith("board#9") for r in onit), rows
    done = mine[3:]
    assert [r["kinds"][0] for r in done] == ["mine-state"] * 2 and all(r["actsWhole"] for r in done), ("a done line's mark, result and both buttons are whole, inside the line, on its first row", done)
    assert [r["acts"] for r in done] == [4, 3], ("done line 1 has mark, result link, reply and confirm (4); done line 2 has no link in its fixture: mark, reply and confirm (3)", done)
    assert [r["kinds"][-1] for r in done] == ["mine-acts"] * 2, done
    if size == PHONE:
        assert [r["cut"] for r in rows if LONG in r["text"]] == [True] * 3, ("a long title is cut with an ellipsis, never wrapped", [(r["text"], r["cut"]) for r in rows])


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
        if r["id"]:
            assert not r["idCut"] and r["idRects"] == 1 and r["idInside"] and r["idFull"], ("the number is whole, on one line", theme, r)
        assert r["titleBelow"], ("the title is on the second row", theme, r)
    assert [r["idCut"] for r in onit if r["id"]] == [False, False] and any(LONG in r["text"] and r["titleCut"] and r["ellipsis"] == "ellipsis" for r in onit), (theme, onit)
    labelled = [r for r in onit if r["idMid"] is not None]
    assert len(labelled) == 2 and all(r["agoMid"] is not None and abs(r["idMid"] - r["agoMid"]) <= 1 for r in labelled), ("the number and the time (v3's .v3-ago) stand at one height", theme, onit)
