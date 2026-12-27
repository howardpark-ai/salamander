"""Answering a waiting item from the chat session's page (static/chatanswer.js) in a headless Chromium; test_chat_answer.py holds what needs no browser.

The board's frame is stood in for by a small server of this file's own, on another origin than the page: its page counts its loads, says what a test tells it
to say, in the board's message shape, and records what the page posts to it.

The rule: a row of the strip that names a board item opens to the item's frame by a tap, and an item has one card in the thread, under the newest reply
that asks for it (a line `[card: <id>]` or `[card: [<label>](<item url>)]`, of an item on the first list); a plain mention or link makes no card; an action
in one place shows in the other; a live frame is never moved or made again; with no word from the frame the plain link is there as before; NO SIDEWAYS SCROLL.

Held here:
  - a row opens and closes, one at a time, its frame made at the first opening and kept; a row without a board address is as before;
  - strip repaints (a re-ordered list, a new row, both tabs, a language change, the list shut and opened) and a growing thread load no frame again;
  - one card an item, under the newest reply with a card line for it: three such replies give one card, an older card goes with its frame as soon as the newer
    one is made, and one whose frame is sending is kept, unseen, until the send is over;
  - a card comes only from a marker line: a plain mention, a link, a marker in code or a quote, and a marked item not on the list make no card, and no marker text shows;
  - a card is only for an item on the first list: a card seen open goes with its frame when its item leaves the list (answered elsewhere), the card the owner sent
    from stays with its frame as his receipt, as the only card, and a newer reply that marks an item off the list makes no new card;
  - a message from another origin, another window or about another item, or not of the board's shape, changes nothing; a height is held to a range;
  - markup a reply writes makes no frame, takes no card's look and does not cover a card;
  - where scrollbars take room, a frame stays at its page's full height with no scrollbar inside it, and neither height changes by itself; a page taller than
    that range scrolls inside its frame;
  - a frame that says nothing leaves the plain link, and a late message brings the frame back;
  - a frame whose first word is "answered" (no question shown before) makes its item plain in every place; an open question after that shows normally; an
    answer after a sign-out is the same as a fresh one; a newer reply's such frame leaves the row's mark; a frame is hidden until its first word;
  - answered and sending show in the strip and under the replies; a closed item is the plain link;
  - a changed question loads its frame once more, and not in a loop; the list's changes and the theme are posted to the frames;
  - with the keyboard up the open list takes the room, the thread keeps about three lines, and the open item's title stays in view;
  - on a touch screen, under the bar of tabs, a plain row's title link, a card's title and its link to the board each give a finger 44 px, a plain row is no
    taller (the list case of the cut 4 px below the tab underline is held on v3; the keyboard case is not, see cap_lists), where the open title stays at the list top;
  - a running command's live block stays under the cards, and neither it nor a reconnect moves or remakes a frame;
  - no sideways scroll at 1280, 390, 360 and 320 px;
  - off, and on another session's page, nothing of this is there.

What a wrong answer costs: an answer typed into a frame is lost when the page repaints, another page's message moves the owner's buttons, a link he could use
disappears behind a frame that never comes, a keyboard that hides what he types about. Runs in a headless Chromium when one is installed (conftest.py), else
is skipped; GitHub CI runs it. Names and texts are invented; the stand-in server stops and every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import shutil
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import CDP, NAME, chromium_binary, no_browser
from helpers_board_items_ui import wait_for
from test_chat_layer import OTHER, OTHER_SID, add_session
from helpers_chat_layer_ui import LIVE_LAST, WAITING, append, live, write
from helpers_chat_onit_ui import CUT, MOVE_TAB, change, click, open_list, press_at, promises
from helpers_chat_session_view_ui import DESKTOP, MEASURE, PHONE, api_chat, check, open_page
from test_chatturns import assistant, human
from helpers_v3_strip_ui import cap_lists, open_answer_v3 as open_answer
from helpers_chat_answer_ui import (
    Frames,
    frames,
    own_setup,
    ready,
    row,
    ROWS,
    tap,
    until,
    wait,
)


@pytest.fixture
def other():
    """A second stand-in on an origin of its own: not the board's."""
    f = Frames()
    yield f
    f.close()


CARDS = "[...document.querySelectorAll('#chat > .ans-under')]"
KBD = "document.body.classList.contains('ans-kbd')"
SHOWN = "((n) => !!n && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden')"
SEEN = f"{CARDS}.filter((c) => {SHOWN}(c.querySelector('.ans-card')))"     # the cards a person sees


def row_frame(n: int) -> str:
    return f"{row(n)}.querySelector('.ans-frame')"


def card(i: int) -> str:
    """The i-th card under the replies, from the top; -1 the last."""
    return f"{CARDS}.at({i})"


def card_frame(i: int) -> str:
    return f"{card(i)}.querySelector('.ans-frame')"


def say(browser, frame: str, **data) -> None:
    """The frame at `frame` posts a message of the board's shape to the page, with `data` over it."""
    browser.evaluate(f"{frame}.contentWindow.postMessage({{ test: 'say', data: {json.dumps(data)} }}, '*'); ''")


def line(browser, node: str) -> str | None:
    """The words of a place's own line, None when it shows none."""
    return browser.evaluate(f"(() => {{ const n = {node}.querySelector('.ans-line'); return n && {SHOWN}(n) ? n.textContent : null; }})()")


def open_row(browser, frames: Frames, n: int, height: int = 200) -> None:
    before = frames.count(str(n))
    tap(browser, n)
    ready(frames, str(n), before + 1)
    wait(browser, f"{row_frame(n)}.style.height === '{height}px'")


# ── the strip's rows ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_a_row_opens_to_its_frame_by_a_tap_one_at_a_time_and_keeps_it(served, browser, monkeypatch, frames, size):
    plain = {"id": "item#3", "subject": "A row from elsewhere", "url": "https://example.com/moves/3"}
    frames.first["1"] = None
    open_answer(browser, served, monkeypatch, [frames.row(1), frames.row(2, "Pick a venue"), plain], size=size)
    assert frames.loads == [], "no frame is made before a row is opened"
    old = browser.evaluate(f"(() => {{ const r = {row(3)}; return [r.querySelectorAll('button:not(.v3-title), iframe').length, r.querySelector('button.v3-title').dataset.url, r.className]; }})()")
    assert old == [0, "https://example.com/moves/3", "wait-row"], old
    assert browser.evaluate(f"{row(1)}.querySelector('button.ans-toggle').getAttribute('aria-expanded')") == "false"
    assert browser.evaluate(f"{row(1)}.querySelector(':scope > .wait-line > .wait-subj').textContent.includes('Approve the demo budget')")
    tap(browser, 1)
    ready(frames, "1")
    assert frames.loads == [("1", {"lang": "en", "theme": "dark", "surface": "sala-progress"})], frames.loads
    assert browser.evaluate(f"{row_frame(1)}.style.height") == "160px"
    assert browser.evaluate(f"{row_frame(1)}.getAttribute('src').startsWith({json.dumps(frames.url(1) + '/answer-frame?')})")
    assert browser.evaluate(f"!{row_frame(1)}.hasAttribute('sandbox') && {row_frame(1)}.title === 'Answer item#1'")
    say(browser, row_frame(1), height=230)
    wait(browser, f"{row_frame(1)}.style.height === '230px'")
    opened = browser.evaluate(f"""(() => {{ const r = {row(1)}, a = r.querySelector('a.ans-board');
      return [r.querySelector('button.ans-toggle').getAttribute('aria-expanded'), {SHOWN}({row_frame(1)}), {SHOWN}(a), a.href, a.target, {SHOWN}(r.querySelector(':scope > .wait-line > .wait-subj'))]; }})()""")
    assert opened == ["true", True, True, frames.url(1), "_blank", True], opened
    browser.evaluate(f"window.__f = {row_frame(1)}; window.__w = window.__f.contentWindow; ''")
    tap(browser, 1)
    closed = browser.evaluate(f"[{row(1)}.querySelector('button.ans-toggle').getAttribute('aria-expanded'), {SHOWN}(window.__f), window.__f.isConnected]")
    assert closed == ["false", False, True], closed
    open_row(browser, frames, 2)
    tap(browser, 1)
    expanded = browser.evaluate(f"{ROWS}.map((r) => r.querySelector('button.ans-toggle')?.getAttribute('aria-expanded') ?? null)")
    assert expanded == ["true", "false", None], expanded
    assert browser.evaluate(f"{row_frame(1)} === window.__f && window.__f.contentWindow === window.__w")
    assert frames.count("1") == 1 and frames.count("2") == 1, frames.loads


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_list_holds_the_moves_in_the_order_given_and_a_done_line_of_an_old_server_draws_nothing(served, browser, monkeypatch, frames, size):
    rows = [frames.row(1), frames.row(2, "Pick a venue")]
    open_answer(browser, served, monkeypatch, rows, size=size)
    seen = f"{ROWS}.map((r) => [r.getBoundingClientRect().top, r.querySelector('.wait-id').textContent]).sort((a, b) => a[0] - b[0]).map((x) => x[1])"
    change(browser, mine=[{"text": "Draw slide 4", "at": 1, "done": 2}])
    assert browser.evaluate(f"{ROWS}.length") == 2 and browser.evaluate(seen) == ["item#1", "item#2"], browser.evaluate(seen)
    change(browser, waiting=[rows[1], rows[0], frames.row(3, "Name the demo")])
    wait(browser, f"{ROWS}.length === 3")
    assert browser.evaluate(seen) == ["item#2", "item#1", "item#3"], browser.evaluate(seen)


def test_no_repaint_and_no_growing_thread_moves_or_remakes_a_live_frame(served, browser, monkeypatch, frames):
    rows = [frames.row(1), frames.row(2, "Pick a venue"), frames.row(3, "Name the demo")]
    open_answer(browser, served, monkeypatch, rows, replies=("item#1 is ready for your pick.\n[card: item#1]",))
    ready(frames, "1")
    open_row(browser, frames, 1)
    open_row(browser, frames, 2)
    assert browser.evaluate(f"new URL({card_frame(0)}.src).searchParams.get('surface')") == "sala-chat-card"
    browser.evaluate(f"window.__f = [{row_frame(1)}, {row_frame(2)}, {card_frame(0)}]; window.__w = window.__f.map((f) => f.contentWindow); "
                     "window.__moved = 0; new MutationObserver((rs) => { for (const r of rs) for (const n of r.removedNodes) "
                     "if (n.nodeType === 1 && window.__f.some((f) => n.contains(f))) window.__moved++; }).observe(document.body, { childList: true, subtree: true }); ''")

    def order() -> list[str]:
        return browser.evaluate(f"{ROWS}.map((r) => [r.getBoundingClientRect().top, r.querySelector('.wait-id').textContent]).sort((a, b) => a[0] - b[0]).map((x) => x[1])")

    def same(where: str) -> None:
        got = browser.evaluate("[window.__moved, window.__f.every((f) => f.isConnected), window.__f.every((f, i) => f.contentWindow === window.__w[i])]")
        assert got == [0, True, True], (where, got)
        assert frames.count("1") == 2, (where, frames.loads)

    change(browser, waiting=[rows[2], rows[1], rows[0]])
    wait(browser, f"{row(3)}.getBoundingClientRect().top < {row(1)}.getBoundingClientRect().top")
    assert order() == ["item#3", "item#2", "item#1"]
    same("a re-ordered list")
    change(browser, waiting=[frames.row(4, "A new one"), rows[2], frames.row(2, "Pick a bigger venue"), rows[0]], motion=promises())
    wait(browser, f"{ROWS}.length === 4 && {row(2)}.querySelector('.wait-subj').textContent.includes('bigger')")
    assert order() == ["item#4", "item#3", "item#2", "item#1"]
    same("a new row and new words")
    wait(browser, "!document.querySelector('#chat-strip-onit-panel').hidden")
    wait(browser, "!document.querySelector('#chat-strip-wait-panel').hidden")
    same("both tabs")
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    wait(browser, f"{row(1)}.querySelector('a.ans-board').textContent === SalaI18n.t('chat.answer.open') && {row_frame(1)}.title === SalaI18n.t('chat.answer.frame', {{ id: 'item#1' }})")
    browser.evaluate("SalaI18n.setLang('en'); ''")
    same("a language change")
    append(served, human("Anything else?", 5), assistant("Only item#2 is new in this one.\n[card: item#2]", 5))
    wait(browser, f"{CARDS}.length === 2")
    ready(frames, "2", 2)
    same("a growing thread")
    change(browser, waiting=[rows[1], rows[0]])
    wait(browser, f"{ROWS}.length === 2")
    assert order() == ["item#2", "item#1"]
    same("rows that left")


def test_a_newer_marked_reply_takes_the_card_and_the_older_one_goes_at_once(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [], replies=("item#1 is ready for your pick.\n[card: item#1]",))
    assert browser.evaluate(f"{CARDS}.length") == 0
    change(browser, waiting=[frames.row(1)])   # the list is read after the thread was drawn: the card comes with no new line
    wait(browser, f"{CARDS}.length === 1")
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    under = browser.evaluate(f"(() => {{ const c = {card(0)}; return [c.previousElementSibling.className, c.previousElementSibling.textContent.includes('ready for your pick'), "
                             "c.querySelector('a.wait-link').textContent, c.querySelector('.wait-id').textContent, !c.closest('.msg')]; })()")
    assert "assistant" in under[0] and under[1:] == [True, "Approve the demo budget", "item#1", True], under
    frames.first["1"] = None   # the new frame says nothing: the older card does not wait for it
    browser.evaluate(f"window.__old = {card_frame(0)}; ''")
    append(served, human("And now?", 3), assistant(f"Still open.\n[card: [item#1]({frames.url(1)})]", 3))
    wait(browser, "!window.__old.isConnected")
    ready(frames, "1", 2)
    got = browser.evaluate(f"[{CARDS}.length, document.querySelectorAll('#chat iframe').length, {card(0)}.previousElementSibling.textContent.includes('Still open')]")
    assert got == [1, 1, True], got
    assert line(browser, card(0)) is None
    say(browser, card_frame(0), height=210)
    wait(browser, f"{card_frame(0)}.style.height === '210px'")
    assert frames.count("1") == 2, frames.loads


def test_three_marked_replies_naming_one_item_give_one_card_under_the_last(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=("First look.\n[card: item#1]", f"Second look.\n[card: [item#1]({frames.url(1)})]", "Third look.\n[card: item#1]"))
    ready(frames, "1")
    wait(browser, f"{CARDS}.length === 1 && {card_frame(0)}.style.height === '200px'")
    browser.settle("document.querySelector('#chat')")
    got = browser.evaluate(f"""(() => {{ const c = {card(0)}, replies = [...document.querySelectorAll('#chat > .msg')].filter((m) => m.textContent.includes(' look.'));
      return [{CARDS}.length, {SEEN}.length, document.querySelectorAll('#chat iframe').length, replies.length, c.previousElementSibling === replies.at(-1),
        c.previousElementSibling.textContent.includes('Third look.')]; }})()""")
    assert got == [1, 1, 1, 3, True, True], got
    assert line(browser, card(0)) is None
    assert frames.count("1") == 1, frames.loads


def send_and_mark_again(browser, served, monkeypatch, frames) -> None:
    """A card whose frame is sending (window.__old), and then a newer reply that marks its item; the newer frame says nothing."""
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    browser.evaluate(f"window.__old = {card_frame(0)}; window.__w = window.__old.contentWindow; ''")
    say(browser, card_frame(0), state="sending")
    wait(browser, f"{row(1)}.querySelector('.ans-line').textContent === SalaI18n.t('chat.answer.sending')")
    frames.first["1"] = None
    append(served, human("And now?", 3), assistant("item#1 again.\n[card: item#1]", 3))
    wait(browser, f"{CARDS}.length === 2")
    ready(frames, "1", 2)


@pytest.mark.parametrize("end", ["answered", "open"], ids=["sent", "not-sent"])
def test_an_earlier_card_still_sending_is_kept_unseen_and_goes_once_the_send_is_over(served, browser, monkeypatch, frames, end):
    send_and_mark_again(browser, served, monkeypatch, frames)
    got = browser.evaluate(f"[window.__old.isConnected, window.__old.contentWindow === window.__w, {SEEN}.length, {SEEN}[0] === {card(1)}, "
                           f"{SHOWN}(window.__old), {card(0)}.getBoundingClientRect().height]")
    assert got == [True, True, 1, True, False, 0], got
    say(browser, card_frame(0), state=end)
    wait(browser, "!window.__old.isConnected")
    got = browser.evaluate(f"[{CARDS}.length, document.querySelectorAll('#chat iframe').length, {card(0)}.previousElementSibling.textContent.includes('item#1 again')]")
    assert got == [1, 1, True], got
    assert frames.count("1") == 2, frames.loads


def test_when_the_item_leaves_the_list_the_card_still_sending_is_the_one_that_stays(served, browser, monkeypatch, frames):
    send_and_mark_again(browser, served, monkeypatch, frames)
    change(browser, waiting=[])
    wait(browser, f"{ROWS}.length === 0 && {CARDS}.length === 1")
    got = browser.evaluate(f"[{card_frame(0)} === window.__old, window.__old.contentWindow === window.__w, {SEEN}.length, {SHOWN}(window.__old), "
                           f"document.querySelectorAll('#chat iframe').length, {card(0)}.previousElementSibling.textContent.includes('item#1 is ready')]")
    assert got == [True, True, 1, True, 1, True], got
    say(browser, card_frame(0), state="answered")
    wait(browser, f"{card(0)}.classList.contains('ans-done')")
    assert browser.evaluate(f"[{CARDS}.length, {card_frame(0)} === window.__old, {SHOWN}(window.__old)]") == [1, True, True]
    assert frames.count("1") == 2, frames.loads


# ── a frame that never showed a question ─────────────────────────────────────
def plain_looks(browser, n: int) -> list:
    """[row plain, row done, card plain, card done, card line] of the item `n`'s row and its newest card."""
    return browser.evaluate(f"""(() => {{ const r = {row(n)}, c = {CARDS}.filter((x) => x.classList.contains('ans-newest')).at(-1) ?? {card(-1)};
      return [r.classList.contains('ans-plain'), r.classList.contains('ans-done'), c.classList.contains('ans-plain'), c.classList.contains('ans-done'),
        c.querySelector('.ans-line').hidden ? null : c.querySelector('.ans-line').textContent]; }})()""")


def test_a_frames_first_word_of_an_answer_shows_the_item_plain_in_every_place(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "answered", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]", "item#1 again.\n[card: item#1]"))
    ready(frames, "1")
    wait(browser, f"{row(1)}.classList.contains('ans-plain') && {CARDS}.every((c) => c.classList.contains('ans-plain'))")
    got = browser.evaluate(f"""(() => {{ const r = {row(1)}, cs = {CARDS};
      return [r.classList.contains('ans-done'), cs.map((c) => [c.classList.contains('ans-done'), c.querySelector('.ans-line').hidden, c.querySelectorAll('iframe').length]),
        {SHOWN}(r.querySelector('button.ans-toggle')), {SHOWN}(r.querySelector(':scope > .wait-line > .wait-subj button.v3-title')), {SHOWN}({card_frame(-1)})]; }})()""")
    assert got == [False, [[False, True, 1]], False, True, False], got
    assert frames.count("1") == 1, frames.loads


def test_an_item_that_showed_a_question_then_answers_shows_the_answer_in_every_place(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    say(browser, card_frame(0), state="answered")
    wait(browser, f"{row(1)}.classList.contains('ans-done') && {card(0)}.classList.contains('ans-done')")
    assert plain_looks(browser, 1) == [False, True, False, True, None], plain_looks(browser, 1)
    assert line(browser, row(1)) == browser.evaluate("SalaI18n.t('chat.answer.answered')")


def test_a_newer_reply_whose_frame_first_says_answered_is_plain_and_the_row_keeps_the_mark(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    say(browser, card_frame(0), state="answered")
    wait(browser, f"{card(0)}.classList.contains('ans-done')")
    browser.evaluate(f"window.__old = {card_frame(0)}; ''")
    frames.first["1"] = {"state": "answered", "height": 200}
    append(served, human("And now?", 3), assistant("item#1 again.\n[card: item#1]", 3))
    wait(browser, "!window.__old.isConnected")
    ready(frames, "1", 2)
    wait(browser, f"{CARDS}.length === 1 && {card(0)}.classList.contains('ans-plain')")
    got = browser.evaluate(f"[{card(0)}.classList.contains('ans-done'), {SHOWN}({card(0)}.querySelector('iframe')), "
                           f"{row(1)}.classList.contains('ans-done'), {row(1)}.classList.contains('ans-plain')]")
    assert got == [False, False, True, False], got
    assert line(browser, card(0)) is None and line(browser, row(1)) == browser.evaluate("SalaI18n.t('chat.answer.answered')")


def test_after_a_plain_answer_a_real_question_shows_normally(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "answered", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{row(1)}.classList.contains('ans-plain') && {card(0)}.classList.contains('ans-plain')")
    frames.first["1"] = {"state": "open", "height": 200}
    append(served, human("And now?", 3), assistant("item#1 needs you.\n[card: item#1]", 3))
    wait(browser, f"{CARDS}.length === 1 && {card(0)}.previousElementSibling.textContent.includes('needs you')")
    ready(frames, "1", 2)
    wait(browser, f"{SHOWN}({card_frame(0)}) && {card_frame(0)}.style.height === '200px' && !{card(0)}.classList.contains('ans-plain')")
    assert browser.evaluate(f"[!{row(1)}.classList.contains('ans-plain'), {SHOWN}({row(1)}.querySelector('button.ans-toggle'))]") == [True, True]


def test_signed_out_then_an_answer_shows_the_item_plain_as_a_fresh_answer_does(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    say(browser, card_frame(0), state="answered")
    wait(browser, f"{row(1)}.classList.contains('ans-plain') && {card(0)}.classList.contains('ans-plain')")
    assert plain_looks(browser, 1) == [True, False, True, False, None], plain_looks(browser, 1)
    assert browser.evaluate(f"{SHOWN}({card_frame(0)})") is False


SLOT = "((c) => c.querySelector('.ans-slot').getBoundingClientRect().height)"


def test_a_card_whose_frame_says_signed_out_is_the_plain_title_link_with_no_slot(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",), size=PHONE)
    ready(frames, "1")
    wait(browser, f"{card(0)}.classList.contains('ans-plain') && {SLOT}({card(0)}) === 0", timeout=1.0)
    assert browser.evaluate(f"[{SHOWN}({card_frame(0)}), {SHOWN}({card(0)}.querySelector('.wait-title, .wait-link')), document.documentElement.scrollWidth <= innerWidth]") == [False, True, True]


def test_a_card_whose_frame_says_open_keeps_its_frame_shown(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "open", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",), size=PHONE)
    ready(frames, "1")
    wait(browser, f"{SHOWN}({card_frame(0)}) && {card_frame(0)}.style.height === '200px' && !{card(0)}.classList.contains('ans-plain')")
    assert browser.evaluate(f"{SLOT}({card(0)})") >= 200


def test_a_frame_that_has_not_spoken_is_hidden_until_its_first_word(served, browser, monkeypatch, frames):
    frames.first["1"] = None
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    assert browser.evaluate(f"getComputedStyle({card_frame(0)}).visibility") == "hidden"
    say(browser, card_frame(0), state="open", height=200)
    wait(browser, f"getComputedStyle({card_frame(0)}).visibility === 'visible'")


# ── a frame's height ─────────────────────────────────────────────────────────
# every message from a frame from the page's first script on, as [item, height, room]
SAID = """(() => { if (window.top !== window) return; window.__said = [];
  addEventListener('message', (e) => { const d = e.data; if (d && d.source === 'stackshot') __said.push([d.item, d.height, d.room]); }); })()"""


@pytest.fixture
def desktop_browser():
    """A Chromium of its own whose scrollbars are drawn and take room (the shared one hides them)."""
    binary = chromium_binary()
    if not binary:
        no_browser("no headless Chromium (chromium / google-chrome on PATH, or playwright's chrome-headless-shell)")
    try:
        c = CDP(binary, *DESKTOP, scrollbars=True)
    except RuntimeError as e:
        no_browser(f"{binary} did not start headless here: {e}")
    yield c
    c.close()


def open_sized(browser, served, monkeypatch, frames: Frames, height: int) -> None:
    """A reply that names item 1, whose page says its own height (`height` above its last line), with scrollbars that take room."""
    frames.sized["1"] = height
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SAID})
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",), size=DESKTOP, listed=False)
    taken = browser.evaluate("(() => { const d = document.createElement('div'); d.style.cssText = 'width:100px;height:100px;overflow:scroll';"
                             " document.body.append(d); const n = d.offsetWidth - d.clientWidth; d.remove(); return n; })()")
    assert taken >= 8, f"this Chromium's scrollbars take {taken} px: the test needs ones that take room"
    wait(browser, f"{card_frame(0)}.style.visibility === '' && __said.some((m) => m[1] >= {height} + 20)")   # it has taken its full size


def test_a_frame_keeps_its_pages_full_height_beside_scrollbars_that_take_room(served, desktop_browser, monkeypatch, frames):
    browser = desktop_browser
    open_sized(browser, served, monkeypatch, frames, 340)
    time.sleep(0.5)   # to settle
    browser.evaluate(f"""(() => {{ window.__set = []; __said.length = 0;
      new MutationObserver(() => __set.push({card_frame(0)}.style.height)).observe({card_frame(0)}, {{ attributes: true, attributeFilter: ['style'] }}); }})()""")
    time.sleep(1.0)   # heights that take turns do so many times in this long
    got = browser.evaluate(f"({{ height: {card_frame(0)}.style.height, set: __set.slice(0, 8), said: __said.slice(0, 8) }})")
    assert got == {"height": "360px", "set": [], "said": []}, got


def test_a_page_taller_than_a_frame_is_held_to_scrolls_inside_it(served, desktop_browser, monkeypatch, frames):
    browser = desktop_browser
    open_sized(browser, served, monkeypatch, frames, 2400)
    wait(browser, f"{card_frame(0)}.style.height === '2000px' && __said.length > 0 && __said.at(-1)[2] >= 8")   # a scrollbar takes room inside the frame
    n = browser.evaluate("__said.length")
    time.sleep(0.5)
    assert browser.evaluate(f"[{card_frame(0)}.style.height, __said.length]") == ["2000px", n]


# ── messages ─────────────────────────────────────────────────────────────────
def test_only_the_boards_own_message_from_a_frame_of_the_pages_own_changes_anything(served, browser, monkeypatch, frames, other):
    open_answer(browser, served, monkeypatch, [frames.row(1)])
    open_row(browser, frames, 1)
    browser.evaluate("window.__got = 0; addEventListener('message', () => window.__got++); ''")
    frame = row_frame(1)
    state = f"[{frame}.style.height, {row(1)}.className]"
    start = browser.evaluate(state)

    def heard(n: int) -> None:
        wait(browser, f"window.__got >= {n}")

    wrong = [{"item": "2"}, {"item": 1}, {"source": "other"}, {"kind": "other"}, {"v": 2}, {"state": "gone"}]
    for w in wrong:
        say(browser, frame, **{"height": 500, "state": "answered", **w})
    heard(len(wrong))
    # the page's own window posts the right words
    browser.evaluate("window.postMessage({ source: 'stackshot', kind: 'answer-frame', v: 1, item: '1', height: 500, state: 'answered' }, '*'); ''")
    heard(len(wrong) + 1)
    # a frame the page did not make, on another origin, says them
    browser.evaluate(f"window.__x = document.createElement('iframe'); window.__x.src = {json.dumps(other.url(1) + '/answer-frame')}; document.body.append(window.__x); ''")
    ready(other, "1")
    heard(len(wrong) + 2)
    say(browser, "window.__x", height=500, state="answered")
    heard(len(wrong) + 3)
    assert browser.evaluate(state) == start, browser.evaluate(state)
    browser.evaluate("window.__x.remove(); ''")
    for sent, want in ((99999, "2000px"), (10, "40px"), (200.4, "201px"), (300, "300px")):
        say(browser, frame, height=sent)
        wait(browser, f"{frame}.style.height === '{want}'")
    n = browser.evaluate("window.__got")
    for sent in (-5, 0, "700", None):
        say(browser, frame, height=sent)
    heard(n + 4)
    assert browser.evaluate(f"{frame}.style.height") == "300px"
    # the page's own frame taken to another origin: its window is the right one, its origin is not
    other.first["1"] = {"state": "closed", "height": 600}
    n = browser.evaluate("window.__got")
    browser.evaluate(f"{frame}.src = {json.dumps(other.url(1) + '/answer-frame?again')}; ''")
    ready(other, "1", 2)
    heard(n + 1)
    assert browser.evaluate(state) == ["300px", start[1]], browser.evaluate(state)


def test_markup_in_a_reply_makes_no_frame_takes_no_look_and_covers_no_card(served, browser, monkeypatch, frames, other):
    fake = (f'<div class="ans-under ans-newest"><div class="ans-card"><div class="ans-slot"><iframe class="ans-frame" src="{other.url(1)}/answer-frame"></iframe>'
            '</div></div></div>')
    cover = '<div style="position:fixed;left:0;top:0;width:100vw;height:100vh;z-index:2147483647;background:#900">cover</div>'
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]", f"Look here.\n\n{fake}\n\n{cover}"), listed=False)
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    browser.evaluate(f"{card_frame(0)}.scrollIntoView({{ block: 'center' }}); ''")
    browser.settle("document.querySelector('#chat')")
    # a reply keeps no class (the reply box's sanitizer), so the look-alike card has none of the page's classes and no look at all
    got = browser.evaluate(f"""(() => {{ const f = {card_frame(0)}, r = f.getBoundingClientRect(), fakeCard = document.querySelector('#chat .md [class*="ans-"]');
      return {{ cards: {CARDS}.length, inMd: document.querySelectorAll('#chat .md iframe').length, frames: document.querySelectorAll('#chat iframe').length,
        fake: !!fakeCard, border: fakeCard && getComputedStyle(fakeCard).borderLeftWidth, plain: document.querySelectorAll('#chat .md .ans-card, #chat .md .ans-slot, #chat .md .ans-under').length, top: document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === f }}; }})()""")
    assert got == {"cards": 1, "inMd": 0, "frames": 1, "fake": False, "border": None, "plain": 0, "top": True}, got
    assert other.loads == [], other.loads


def test_a_plain_mention_or_link_makes_no_card_and_an_item_off_the_list_makes_none_either(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=(f"item#1 is ready, see {frames.url(1)}.", "Also item#9 is ready.\n[card: item#9]",
                         f"And these.\n[card: [item#9]({frames.url(9)})]\n[card: [item#1]({frames.origin}/elsewhere/items/1)]"))
    browser.settle("document.querySelector('#chat')")
    got = browser.evaluate(f"""({{ cards: {CARDS}.length, frames: document.querySelectorAll('#chat iframe').length,
      marks: document.querySelector('#chat').textContent.includes('[card:') }})""")
    assert got == {"cards": 0, "frames": 0, "marks": False}, got


def test_a_card_line_inside_code_makes_no_card_and_a_linked_card_line_does(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=("Form:\n```\n[card: item#1]\n```", f"Ready.\n[card: [item#1]({frames.url(1)})]"))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    got = browser.evaluate(f"""({{ cards: {CARDS}.length, code: document.querySelectorAll('#chat .md pre').length,
      under: {card(0)}.previousElementSibling.textContent.includes('Ready.'), id: {card(0)}.querySelector('.wait-id').textContent,
      marks: document.querySelector('#chat').textContent.includes('[card:') }})""")
    assert got == {"cards": 1, "code": 1, "under": True, "id": "item#1", "marks": True}, got


def test_with_no_word_from_a_frame_the_plain_link_is_there_and_a_late_word_brings_the_frame_back(served, browser, monkeypatch, frames):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        nobody = f"http://127.0.0.1:{s.getsockname()[1]}"     # an origin nothing answers on once the socket is closed
    dead = nobody + "/items/2"
    frames.first["1"] = None
    rows = [frames.row(1), {"id": "item#2", "subject": "Nobody answers here", "url": dead}]
    open_answer(browser, served, monkeypatch, rows, replies=("item#1 and item#2 both wait.\n[card: item#1]\n[card: item#2]",), timing={"silent": 700})
    wait(browser, f"{CARDS}.length === 2 && {CARDS}.every((c) => c.classList.contains('ans-plain'))")
    cards = browser.evaluate(f"{CARDS}.map((c) => [{SHOWN}(c.querySelector('a.wait-link')), c.querySelector('a.wait-link').href, {SHOWN}(c.querySelector('iframe'))])")
    assert cards == [[True, frames.url(1), False], [True, dead, False]], cards
    tap(browser, 1)
    ready(frames, "1", 2)
    wait(browser, f"{row(1)}.classList.contains('ans-plain')")
    tap(browser, 2)
    wait(browser, f"{row(2)}.classList.contains('ans-plain')")
    for n, url in ((1, frames.url(1)), (2, dead)):
        plain = browser.evaluate(f"""(() => {{ const r = {row(n)}, a = r.querySelector(':scope > .wait-line > .wait-subj button.v3-title'), box = a.getBoundingClientRect();
          return [{SHOWN}(a), a.dataset.url, a.tagName, document.elementFromPoint(box.left + 4, box.top + box.height / 2) === a,
            {SHOWN}(r.querySelector('button.ans-toggle')), {SHOWN}(r.querySelector('iframe'))]; }})()""")
        assert plain == [True, url, "BUTTON", True, False, False], (n, plain)
    # the late word: the row's frame and the card's come back
    say(browser, row_frame(1), height=220)
    wait(browser, f"!{row(1)}.classList.contains('ans-plain') && {SHOWN}({row(1)}.querySelector('button.ans-toggle'))")
    assert browser.evaluate(f"{SHOWN}({row(1)}.querySelector(':scope > .wait-line > .wait-subj'))") is True
    tap(browser, 1)
    wait(browser, f"{SHOWN}({row_frame(1)}) && {row_frame(1)}.style.height === '220px'")
    say(browser, card_frame(0), height=220)
    wait(browser, f"!{card(0)}.classList.contains('ans-plain') && {SHOWN}({card_frame(0)})")


# ── one action, every place ──────────────────────────────────────────────────
def test_sending_and_answered_show_in_the_strip_and_under_the_replies_and_a_closed_item_is_its_link(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1), frames.row(2, "Pick a venue")],
                replies=("item#1 is ready.\n[card: item#1]", "item#1 again, and item#2 too.\n[card: item#1]\n[card: item#2]"))
    ready(frames, "1")
    ready(frames, "2")
    wait(browser, f"{CARDS}.length === 2")   # one an item, both under the newer reply
    one, two = card(0), card(1)
    open_row(browser, frames, 1)
    tap(browser, 1)   # shut again
    t = lambda key: browser.evaluate(f"SalaI18n.t('{key}')")
    assert line(browser, row(1)) is None
    say(browser, f"{one}.querySelector('iframe')", state="sending")
    wait(browser, f"{row(1)}.querySelector('.ans-line').textContent === SalaI18n.t('chat.answer.sending')")
    assert line(browser, row(1)) == t("chat.answer.sending")
    say(browser, f"{one}.querySelector('iframe')", state="answered")
    wait(browser, f"{row(1)}.classList.contains('ans-done')")
    assert line(browser, row(1)) == t("chat.answer.answered")
    assert browser.evaluate(f"[{one}.classList.contains('ans-done'), {two}.classList.contains('ans-done')]") == [True, False]
    # a row that was never opened shows it too, with no frame of its own
    say(browser, f"{two}.querySelector('iframe')", state="answered")
    wait(browser, f"{row(2)}.classList.contains('ans-done')")
    assert line(browser, row(2)) == t("chat.answer.answered") and browser.evaluate(f"!{row_frame(2)}") and frames.count("2") == 1
    say(browser, f"{two}.querySelector('iframe')", state="closed")
    wait(browser, f"{row(2)}.classList.contains('ans-plain')")
    closed = browser.evaluate(f"(() => {{ const r = {row(2)}, c = {two}; return [{SHOWN}(r.querySelector(':scope > .wait-line > .wait-subj button.v3-title')), {SHOWN}(r.querySelector('button.ans-toggle')), "
                              f"{SHOWN}(c.querySelector('a.wait-link')), {SHOWN}(c.querySelector('iframe'))]; }})()")
    assert closed == [True, False, True, False], closed
    assert line(browser, row(2)) is None


def test_a_changed_question_loads_its_frame_once_more_and_not_in_a_loop(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], timing={"again": 400})
    open_row(browser, frames, 1)
    browser.evaluate(f"window.__f = {row_frame(1)}; window.__h = history.length; ''")
    frames.first["1"] = {"state": "changed", "height": 120}
    say(browser, row_frame(1), state="changed", height=120)
    ready(frames, "1", 2)
    time.sleep(1.5)
    assert frames.count("1") == 2, frames.loads
    assert browser.evaluate(f"[{row_frame(1)} === window.__f, history.length === window.__h]") == [True, True]
    assert line(browser, row(1)) == browser.evaluate("SalaI18n.t('chat.answer.changedShort')")
    assert browser.evaluate(f"[{SHOWN}({row(1)}.querySelector('.ans-note')), {row(1)}.querySelector('.ans-note').textContent]") == [True, browser.evaluate("SalaI18n.t('chat.answer.changed')")]
    say(browser, row_frame(1), state="open")
    wait(browser, f"{row(1)}.querySelector('.ans-line').hidden")
    time.sleep(0.6)
    say(browser, row_frame(1), state="changed", height=120)
    ready(frames, "1", 3)
    time.sleep(1.5)
    assert frames.count("1") == 3, frames.loads


def test_the_lists_changes_and_the_theme_are_posted_to_the_frames_at_the_boards_origin(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    open_row(browser, frames, 1)
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    assert frames.heard == [], frames.heard
    page = served["url"]

    def told(**what) -> list[dict]:
        want = {"source": "sala", "kind": "answer-frame", "v": 1, **what}
        return [h for h in frames.heard if h["data"] == want and h["origin"] == page]

    change(browser, waiting=[frames.row(1, "Approve the new budget")])
    until(lambda: len({h["load"] for h in told(do="refresh")}) == 2, f"both frames told to read again: {frames.heard}")
    browser.evaluate("document.documentElement.setAttribute('data-theme', 'light'); ''")
    until(lambda: len({h["load"] for h in told(do="theme", theme="light")}) == 2, f"both frames told the theme: {frames.heard}")
    del frames.heard[:]
    change(browser, waiting=[])
    wait(browser, f"{ROWS}.length === 0 && {CARDS}.length === 0")
    assert not told(do="refresh"), f"the card was seen open, so it and its frame go with the item: {frames.heard}"
    assert frames.count("1") == 2, frames.loads


def test_a_card_seen_open_goes_with_its_frame_when_its_item_is_answered_elsewhere_and_leaves_the_list(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    browser.evaluate(f"window.__old = {card_frame(0)}; ''")
    say(browser, card_frame(0), state="answered")
    wait(browser, f"{card(0)}.classList.contains('ans-done')")
    change(browser, waiting=[])
    wait(browser, f"{CARDS}.length === 0 && {ROWS}.length === 0")
    assert browser.evaluate(f"[{CARDS}.length, document.querySelectorAll('#chat iframe').length, !window.__old.isConnected]") == [0, 0, True]


def test_a_card_the_owner_sent_from_stays_with_its_frame_when_its_item_leaves_the_list(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    browser.evaluate(f"window.__old = {card_frame(0)}; ''")
    say(browser, card_frame(0), state="sending")
    wait(browser, f"{row(1)}.querySelector('.ans-line').textContent === SalaI18n.t('chat.answer.sending')")
    change(browser, waiting=[])
    wait(browser, f"{ROWS}.length === 0")
    assert browser.evaluate(f"[{CARDS}.length, {card_frame(0)} === window.__old, window.__old.isConnected]") == [1, True, True]
    append(served, human("And now?", 3), assistant("item#1 again.\n[card: item#1]", 3))
    wait(browser, "[...document.querySelectorAll('#chat .md')].some((m) => m.textContent.includes('item#1 again'))")
    got = browser.evaluate(f"[{CARDS}.length, {SEEN}.length, {card_frame(0)} === window.__old, {card(0)}.previousElementSibling.textContent.includes('item#1 is ready')]")
    assert got == [1, 1, True, True], got
    assert frames.count("1") == 1, frames.loads


def test_a_newer_reply_that_marks_an_item_off_the_list_makes_no_card(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    change(browser, waiting=[])
    wait(browser, f"{CARDS}.length === 0 && {ROWS}.length === 0")
    append(served, human("And now?", 3), assistant("item#1 again.\n[card: item#1]", 3))
    wait(browser, "[...document.querySelectorAll('#chat .md')].some((m) => m.textContent.includes('item#1 again'))")
    assert browser.evaluate(f"[{CARDS}.length, document.querySelectorAll('#chat iframe').length, {ROWS}.length]") == [0, 0, 0]
    assert frames.count("1") == 1, frames.loads


# ── the keyboard ─────────────────────────────────────────────────────────────


def height(browser, h: int) -> None:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 390, "height": h, "deviceScaleFactor": 1, "mobile": True})
    wait(browser, f"window.innerHeight === {h}")


def test_a_shorter_window_with_a_mouse_is_no_keyboard(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)])
    browser.touch(False)
    open_row(browser, frames, 1)
    browser.evaluate("document.querySelector('#composer .cm-content').focus(); ''")
    height(browser, 460)
    time.sleep(0.5)
    assert not browser.evaluate(KBD)


def test_a_plain_row_is_drawn_as_the_items_card_is(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "answered", "height": 200}
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{row(1)}.classList.contains('ans-plain')")
    got = browser.evaluate(f"""(() => {{ const r = {row(1)}, s = r.querySelector(':scope > .wait-line > .wait-subj'), c = getComputedStyle(r);
      return [getComputedStyle(s).fontSize, getComputedStyle(s).fontWeight, c.borderLeftWidth, c.borderTopLeftRadius, getComputedStyle(r, '::before').content,
        getComputedStyle(s.querySelector('button.v3-title')).textDecorationLine, r.getBoundingClientRect().height]; }})()""")
    assert got[:6] == ["13px", "600", "3px", "8px", "none", "none"] and got[6] <= 84, ("the card's size, weight, bar and corners; no dot; the title one button with no underline; a v3 row is the id line and a 44 px title high (82 on a phone), not 72", got)


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_card_under_a_reply_is_as_wide_as_the_replys_text_and_its_id_and_title_are_drawn_as_the_strips_row_draws_them(served, browser, monkeypatch, frames, size):
    open_answer(browser, served, monkeypatch, [], replies=("item#1 is ready.\n[card: item#1]",), size=size)
    change(browser, waiting=[frames.row(1)])
    wait(browser, f"{CARDS}.length === 1")
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    got = browser.evaluate(f"""(() => {{ const c = {card(0)}, a = c.previousElementSibling.querySelector('.md'), id = c.querySelector('.wait-id'), t = c.querySelector('a.wait-link'),
      look = (n) => {{ const s = getComputedStyle(n); return [s.fontSize, s.fontWeight, s.color]; }};
      return {{ label: window.SalaAnswerFrame.itemIdLabel('item#1'), shown: id.textContent, head: c.querySelector('.wait-subj').textContent, card: c.querySelector('.ans-card').getBoundingClientRect().width, text: a.getBoundingClientRect().width, id: look(id), title: look(t) }}; }})()""")
    assert abs(got["card"] - got["text"]) <= 1, ("the card is as wide as the reply's text column", got)
    assert got["shown"] == got["label"] == "item#1", ("the id text is what itemIdLabel gives", got)
    assert got["head"].startswith("item#1Approve the demo budget"), ("the header is the id and the title (then the row's new tag), no owner name", got)
    assert got["id"][:2] == ["12px", "400"] and got["title"][:2] == ["13px", "600"], ("the id and title are drawn as the strip's row draws them", got)


# ── beside the strip's own tap and cut rules, and a running command ──────────
# Every target of the open first list under a finger: the title link of a plain row, a card's own title (a button) and its link to the board. Each is scrolled
# to the middle of the list, and at five places across it the run of pixels that elementFromPoint gives to it is counted upwards and downwards (`short`: the
# places with under 44). `flat`: the heights of the plain rows.
FINGER = """(() => { const w = document.getElementById('chat-strip-wait-panel'); w.style.scrollBehavior = 'auto';
  const shown = (n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== 'hidden', kinds = {}, short = [];
  for (const a of [...w.querySelectorAll('.wait-row > .wait-line > .wait-subj button.v3-title, .wait-row button.ans-toggle, .wait-row a.ans-board')].filter(shown)) {
    const kind = a.classList.contains('wait-link') ? 'link' : a.classList.contains('ans-toggle') ? 'head' : 'board';
    kinds[kind] = (kinds[kind] || 0) + 1;
    let q = a.getBoundingClientRect(); const b = w.getBoundingClientRect(); w.scrollTop += Math.round((q.top + q.bottom - b.top - b.bottom) / 2); q = a.getClientRects()[0];
    const own = (x, y) => { const n = document.elementFromPoint(x, y); return !!n && a.contains(n); };
    for (const t of [0, 0.25, 0.5, 0.75, 1]) { const x = q.left + 6 + (q.width - 12) * t, mid = Math.floor((q.top + q.bottom) / 2); let up = mid, down = mid, high = 0;   // 6 px in from the edges: the v3 title has 4 px rounded corners, which a hit test skips
      if (own(x, mid)) { while (own(x, up - 1)) up--; while (own(x, down + 1)) down++; high = down - up + 1; }
      if (high < 44) short.push([a.closest('.wait-row').querySelector('.wait-id').textContent, kind, t, high]); } }
  const flat = [...w.querySelectorAll('.wait-row')].filter((r) => !r.classList.contains('ans') || r.classList.contains('ans-plain')).map((r) => r.getBoundingClientRect().height);
  return { kinds, short, flat, wide: [w.scrollWidth, w.clientWidth] }; })()"""


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_under_the_bar_of_tabs_every_target_gives_a_finger_44px(served, browser, monkeypatch, frames, size):
    def elsewhere(n: int) -> dict:
        return {"id": f"item#{n}", "subject": f"Elsewhere {n}", "url": f"https://example.com/moves/{n}"}

    # a card, two plain rows, a card, a row whose frame says nothing (the plain link again), and plain rows enough for the list to scroll
    rows = [frames.row(1), elsewhere(2), elsewhere(3), frames.row(4, "Pick a venue"), frames.row(5, "Nobody speaks")] + [elsewhere(n) for n in range(6, 21)]
    frames.first["5"] = None
    open_answer(browser, served, monkeypatch, rows, size=size, timing={"silent": 4000})
    cap_lists(browser)   # v3 does not cut the open list at 40vh by itself: the rows below the window are reached by scrolling this list
    change(browser, motion=promises())
    wait(browser, f"!!{MOVE_TAB}")
    if browser.evaluate("document.querySelector('#chat-strip-wait-panel').hidden"):
        open_list(browser, "move")   # a phone's strip has no tab: the drawer's Your move row opens the list
    wait(browser, "document.querySelector('#chat-strip-wait-panel').getClientRects().length > 0")
    browser.touch(True)
    wait(browser, "matchMedia('(pointer: coarse)').matches")
    tap(browser, 5)
    wait(browser, f"{row(5)}.classList.contains('ans-plain')")
    open_row(browser, frames, 1)
    browser.settle("document.querySelector('#chat-strip-wait')")
    got = browser.evaluate(FINGER)
    assert got["kinds"] == {"link": 20, "head": 2, "board": 1}, got
    assert got["short"] == [], ("under 44 px of the target's own at these places (item, kind, how far across, px)", got)
    assert len(got["flat"]) == 18 and max(got["flat"]) <= 84, got
    assert got["wide"][0] <= got["wide"][1], got
    # the list scrolled to its end is cut 4 px under the selected tab's underline, not on it (style.css `#chat-strip-wait .wait[role="tabpanel"] { margin-top: 4px; padding-top: 2px }`);
    # the keyboard case of this cut and the `stuck` check (the open row's head at the top of the list) are not ported: chatanswer.js `layout()` sets `body.ans-kbd` and `--ans-max` on v3 too (chatanswer.css:57-61 has no data-ui scope), but v3's open list is unbounded (see cap_lists), so that layout cannot be measured here (a product gap)
    cut = browser.evaluate(CUT.replace("__PANEL__", "chat-strip-wait-panel"))
    assert cut["scrolled"] > 0 and cut["gap"] >= 3.5 and cut["inside"] == [] and cut["below"] == 3, cut
    assert 3.5 <= cut["rest"] <= 7.5, ("at rest the list starts about where it did", cut)


def test_a_running_commands_live_block_stays_under_the_cards_and_moves_no_frame(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    browser.evaluate(f"window.__f = {card_frame(0)}; window.__w = window.__f.contentWindow; window.__moved = 0; new MutationObserver((rs) => {{ for (const r of rs) "
                     "for (const n of r.removedNodes) if (n.nodeType === 1 && n.contains(window.__f)) window.__moved++; }).observe(document.body, { childList: true, subtree: true }); ''")

    def same(where: str) -> None:
        got = browser.evaluate("[window.__moved, window.__f.isConnected, window.__f.contentWindow === window.__w]")
        assert got == [0, True, True] and frames.count("1") == 1, (where, got, frames.loads)

    live(browser, WAITING)
    assert browser.evaluate(LIVE_LAST)
    same("a command starting")
    append(served, human("typed in the pane", 3), assistant("Nothing about it.", 4))
    wait(browser, f"document.querySelector('#chat').textContent.includes('Nothing about it.') && {LIVE_LAST}")
    live(browser, {**WAITING, "text": "still waiting"})
    same("a thread growing above the block")
    browser.evaluate("window.__s = state.current; state.es.close(); openStream(window.__s, { resume: true }); ''")
    wait(browser, "!document.querySelector('#live-bang')")
    same("a reconnect")
    live(browser, WAITING)
    wait(browser, LIVE_LAST)
    live(browser, {"running": False})
    assert browser.evaluate("!document.querySelector('#live-bang')")
    same("a command ending")


# ── widths ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("width", [1280, 390, 360, 320])
def test_no_sideways_scroll_with_frames_open(served, browser, monkeypatch, frames, width):
    word = "w" * 200
    rows = [frames.row(n, f"[demo] a subject that keeps going and going {word}") for n in (1, 2, 3)]
    frames.first = {n: {"state": "open", "height": 400} for n in ("1", "2", "3")}
    open_answer(browser, served, monkeypatch, rows, replies=(f"item#1 and item#2: {word}\n[card: item#1]\n[card: item#2]", f"item#1 again {word}\n[card: item#1]"),
                size=DESKTOP if width > 700 else (width, 844))
    if width < 700:
        browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": True})
        wait(browser, f"document.documentElement.clientWidth === {width}")
        browser.touch(True)
    wait(browser, f"{CARDS}.length === 2 && {card_frame(-1)}.style.height === '400px'")
    open_row(browser, frames, 1, 400)
    say(browser, card_frame(-1), state="answered", height=400)
    browser.touch(True)     # the typing word is a soft keyboard on a touch screen only; the desktop width is measured with one too
    wait(browser, f"{row(1)}.classList.contains('ans-done')")
    for where in ("open", "keyboard"):
        browser.settle("document.querySelector('#chat')")
        check(browser.evaluate(MEASURE), f"{width}px {where}")
        wide = browser.evaluate(f"""[...document.querySelectorAll('.ans-frame')].filter({SHOWN}).map((f) => {{ const r = f.getBoundingClientRect();
          return [r.left >= 0, r.right <= document.documentElement.clientWidth + 0.5, r.width > 200]; }})""")
        assert wide and all(w == [True, True, True] for w in wide), (width, where, wide)
        panel = browser.evaluate("(() => { const p = document.querySelector('#chat-strip-wait-panel'); return [p.scrollWidth, p.clientWidth]; })()")
        assert panel[1] > 0 and panel[0] <= panel[1], (width, where, "the open list scrolls sideways", panel)
        say(browser, row_frame(1), height=400, typing=True)
        wait(browser, KBD)


# ── where nothing of this is ─────────────────────────────────────────────────
def test_another_sessions_page_has_nothing_of_it_also_after_the_chat(served, browser, monkeypatch, frames):
    add_session(served, OTHER, OTHER_SID, [human("What waits?", 1), assistant("item#1 is named here too.", 2)])
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    open_row(browser, frames, 1)
    browser.touch(True)
    say(browser, row_frame(1), typing=True)
    wait(browser, KBD)
    browser.evaluate(f"location.hash = '#s={OTHER}'; ''")
    wait(browser, "document.querySelector('#chat').textContent.includes('named here too')")
    # the strip is the shell's and stays on this page: its open list (and the keyboard layout it holds) goes when the owner closes it
    browser.evaluate("document.getElementById('chat-strip-tab-move').click(); ''")
    wait(browser, f"!{KBD}")
    got = browser.evaluate("[document.querySelectorAll('#chat .ans-under, #chat iframe').length, document.body.classList.contains('chat-session'), "
                           "getComputedStyle(document.querySelector('#chat > .msg')).isolation, document.querySelector('#chat-strip-wait').hidden]")
    assert got[:3] == [0, False, "auto"] and got[3] is False, got   # the bar's lists are the shell's: drawn on this page too
    loads = len(frames.loads)
    browser.evaluate("location.hash = '#chat'; ''")   # v3: the chat view is at #chat (#s=<name> is a plain session there)
    wait(browser, f"{CARDS}.length === 1 && !!{card_frame(0)}")
    until(lambda: len(frames.loads) == loads + 1, f"the thread opened again makes its card's frame again, and the strip keeps its own: {frames.loads}")
    time.sleep(0.5)
    assert len(frames.loads) == loads + 1, frames.loads


# ── a step's words in the card and in the open row ─────────────────────────────
# api/v3/item/<key> answered from this table ({} for a key it does not hold: 502); each read is counted in window.__steps
STEP_STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__steps = []; window.__words = %s;
  window.fetch = (u, o) => { const m = /^api\\/v3\\/item\\/(\\d+)(\\?.*)?$/.exec(String(u)); if (!m) return real(u, o); window.__steps.push(m[1]);
    const w = window.__words[m[1]];
    return Promise.resolve(w === undefined ? new Response('{}', { status: 502 }) : new Response(JSON.stringify(typeof w === 'string' ? { step: w } : w), { headers: { 'Content-Type': 'application/json' } })); }; })()"""


def open_steps(browser, served, monkeypatch, frames, words: dict, size, replies=()) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STEP_STUB % json.dumps(words)})
    steps = [{**frames.row(1, "Move the sample file"), "kind": "step"}, {**frames.row(2, "Pick a venue"), "kind": "decision"},
             {**frames.row(3, "Check the nightly run"), "kind": "step"}]
    open_answer(browser, served, monkeypatch, steps, replies=replies or ("Two are yours.\n[card: item#1]\n[card: item#2]\n[card: item#3]",), size=size)


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_a_card_is_the_strips_row_and_shows_its_step_open_a_decision_its_frame_and_an_unread_item_only_its_line(served, browser, monkeypatch, frames, size):
    open_steps(browser, served, monkeypatch, frames, {"1": "Copy [the file](https://files.example/a) to /srv/u/alpha/in"}, size)
    wait(browser, f"{CARDS}.length === 3")
    wait(browser, f"{card(0)}.querySelector('.ans-step') && !{card(0)}.querySelector('.ans-step').hidden")
    got = browser.evaluate(f"""(() => {{ const c = {card(0)}, r = c.querySelector('li.wait-row'), id = r.querySelector('.wait-line .wait-subj .wait-id'), t = r.querySelector('.wait-line .wait-subj a.wait-link'),
      st = c.querySelector('.ans-step'), cs = (n) => getComputedStyle(n);
      return {{ above: id.getBoundingClientRect().bottom <= t.getBoundingClientRect().top + 1, weight: cs(t).fontWeight, text: st.textContent, link: st.querySelector('a').href,
        under: st.getBoundingClientRect().top >= t.getBoundingClientRect().bottom - 1, frames: c.querySelectorAll('iframe').length, bar: cs(r).borderLeftWidth,
        wide: document.documentElement.scrollWidth <= window.innerWidth }}; }})()""")
    assert got == {"above": True, "weight": "600", "text": "Copy the file to /srv/u/alpha/in", "link": "https://files.example/a", "under": True, "frames": 0, "bar": "3px", "wide": True}, got
    assert browser.evaluate(f"{card(1)}.querySelectorAll('iframe').length") == 1, "a decision's card holds the board's frame"
    assert browser.evaluate(f"!!{card(1)}.querySelector('.wait-subj') && {card(1)}.querySelector('.ans-step').hidden")
    # an item the board cannot read: the row's two lines, no box, no error
    assert browser.evaluate(f"{card(2)}.querySelector('.ans-step').hidden && !{card(2)}.querySelector('.ans-line:not([hidden])')")
    assert browser.evaluate("window.__steps.join(',')") == "1,3", "one read for each step item, none for the decision"


def test_the_open_row_of_a_step_shows_its_words_above_the_link_and_asks_once(served, browser, monkeypatch, frames):
    open_steps(browser, served, monkeypatch, frames, {"1": "Run the check in /srv/u/alpha"}, DESKTOP, replies=("Nothing new to report.",))
    assert browser.evaluate(f"{SHOWN}({row(1)}.querySelector('.ans-step'))") is False, "a shut row shows no words"
    click(browser, f"{row(1)}.querySelector('button.v3-title')")
    wait(browser, f"{row(1)}.querySelector('.ans-step') && !{row(1)}.querySelector('.ans-step').hidden")
    got = browser.evaluate(f"""(() => {{ const r = {row(1)}, s = r.querySelector('.ans-step'), a = r.querySelector('a.v3-page'), cs = getComputedStyle(s);
      return {{ text: s.textContent, above: s.getBoundingClientRect().bottom <= a.getBoundingClientRect().top + 1, shown: {SHOWN}(s), color: cs.color }}; }})()""")
    assert got["text"] == "Run the check in /srv/u/alpha" and got["above"] and got["shown"], got
    assert browser.evaluate("window.__steps.length") == 1
    click(browser, f"{row(1)}.querySelector('button.v3-title')")
    assert browser.evaluate(f"{SHOWN}({row(1)}.querySelector('.ans-step'))") is False


@pytest.mark.parametrize("where", ["card", "row"])
def test_a_reworded_step_shows_its_new_words_when_the_chat_data_brings_its_new_revision(served, browser, monkeypatch, frames, where):
    """The same title, new words: the chat data's row for the item carries its revision, and a card or an open row on screen reads the item again, the stream up."""
    step = {**frames.row(1, "Move the sample file"), "kind": "step", "rev": 1}
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STEP_STUB % json.dumps({"1": "Run the old check"})})
    replies = ("One is yours.\n[card: item#1]",) if where == "card" else ("Nothing new to report.",)
    open_answer(browser, served, monkeypatch, [step], replies=replies, size=DESKTOP)
    if where == "row":
        click(browser, f"{row(1)}.querySelector('button.v3-title')")
    words = f"(({card(0) if where == 'card' else row(1)}).querySelector('.ans-step') || {{}}).textContent"
    wait(browser, f"{words} === 'Run the old check'")
    wait(browser, "SalaLive.serving()")
    browser.evaluate("window.__words['1'] = 'Run the new check'; ''")
    change(browser, waiting=[{**step, "rev": 2}])
    wait(browser, f"{words} === 'Run the new check'")


@pytest.mark.parametrize("where", ["card", "row"])
def test_a_stale_copy_of_a_new_revision_is_read_again_without_another_revision(served, browser, monkeypatch, frames, where):
    """The server could not read the item and answered its last good copy, `stale`: those are not the new revision's words, so a later repaint asks again."""
    step = {**frames.row(1, "Move the sample file"), "kind": "step", "rev": 1}
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STEP_STUB % json.dumps({"1": "Run the old check"})})
    replies = ("One is yours.\n[card: item#1]",) if where == "card" else ("Nothing new to report.",)
    open_answer(browser, served, monkeypatch, [step], replies=replies, size=DESKTOP)
    if where == "row":
        click(browser, f"{row(1)}.querySelector('button.v3-title')")
    words = f"(({card(0) if where == 'card' else row(1)}).querySelector('.ans-step') || {{}}).textContent"
    wait(browser, f"{words} === 'Run the old check'")
    wait(browser, "SalaLive.serving()")
    browser.evaluate("window.__words['1'] = { step: 'Run the old check', stale: true }; ''")
    change(browser, waiting=[{**step, "rev": 2}])
    wait(browser, "window.__steps.length === 2")
    # the board answers again, and the server's copy is old enough to be asked for once more: the same revision, another repaint
    browser.evaluate("window.__words['1'] = 'Run the new check'; const real = Date.now.bind(Date); Date.now = () => real() + 16000; ''")
    change(browser, waiting=[{**step, "subject": "Move the sample file today", "rev": 2}])
    wait(browser, f"{words} === 'Run the new check'")


def test_opening_a_row_again_reads_its_step_again(served, browser, monkeypatch, frames):
    """The owner's own tap reads the item, whatever the stream has said."""
    open_steps(browser, served, monkeypatch, frames, {"1": "Run the old check"}, DESKTOP, replies=("Nothing new to report.",))
    title = f"{row(1)}.querySelector('button.v3-title')"
    words = f"(({row(1)}).querySelector('.ans-step') || {{}}).textContent"
    click(browser, title)
    wait(browser, f"{words} === 'Run the old check'")
    wait(browser, "SalaLive.serving()")
    click(browser, title)
    browser.evaluate("window.__words['1'] = 'Run the new check'; ''")
    click(browser, title)
    wait(browser, f"{words} === 'Run the new check'")


# ── a decision card whose frame shows nothing: the question and a link to the board ────────────────────────────
# api/v3/item/<key> answered from this table ({} for a key it does not hold: 502); each read is counted in window.__reads
ASK_STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__reads = []; window.__asks = %s;
  window.fetch = (u, o) => { const m = /^api\\/v3\\/item\\/(\\d+)$/.exec(String(u)); if (!m) return real(u, o); window.__reads.push(m[1]);
    const a = window.__asks[m[1]];
    return Promise.resolve(a === undefined ? new Response('{}', { status: 502 }) : new Response(JSON.stringify({ ask: a, step: '' }), { headers: { 'Content-Type': 'application/json' } })); }; })()"""
QUESTION = "Which venue should host the demo?"
ASK = "c => c.querySelector('.ans-ask')"


def open_decision(browser, served, monkeypatch, frames, asks: dict, theme: str = "dark", timing: dict | None = None, after_stub: str = "") -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": ASK_STUB % json.dumps(asks)})
    if after_stub:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": after_stub})
    rows = [{**frames.row(1, "Pick a venue"), "kind": "decision"}, {**frames.row(2, "Move the sample file"), "kind": "step"}]
    open_answer(browser, served, monkeypatch, rows, replies=("Two are yours.\n[card: item#1]\n[card: item#2]",), size=PHONE, timing=timing)
    # after the load: the page's own menu code sets or clears the theme as it loads
    browser.evaluate(f"document.documentElement.setAttribute('data-theme', '{theme}'); ''")


def ask_looks(browser, i: int = 0) -> dict:
    """What a card shows of the question and the link, and how tall the card is."""
    return browser.evaluate(f"""(() => {{ const c = {card(i)}, a = ({ASK})(c), t = a.querySelector('.ans-ask-text'), l = a.querySelector('a.ans-ask-link'), cs = getComputedStyle,
      lh = l.getBoundingClientRect(), th = t && t.getBoundingClientRect();
      return {{ shown: {SHOWN}(a), text: t && t.textContent, link: l.textContent, href: l.href, target: l.target, linkShown: {SHOWN}(l), frame: {SHOWN}(c.querySelector('iframe')),
        height: c.getBoundingClientRect().height, wide: document.documentElement.scrollWidth <= innerWidth && a.scrollWidth <= a.clientWidth,
        order: !t || th.bottom <= lh.top + 1, ink: cs(l).color !== cs(c.querySelector('li.wait-row')).backgroundColor, inkText: !t || cs(t).color !== cs(c.querySelector('li.wait-row')).backgroundColor }}; }})()""")


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_decision_card_whose_frame_says_signed_out_shows_the_question_and_the_link_to_the_board(served, browser, monkeypatch, frames, theme):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION}, theme)
    ready(frames, "1")
    wait(browser, f"{card(0)}.classList.contains('ans-plain') && {SHOWN}(({ASK})({card(0)}))")
    wait(browser, f"!!({ASK})({card(0)}).querySelector('.ans-ask-text')")
    got = ask_looks(browser)
    assert got["text"] == QUESTION and got["link"] == "Open the board item to answer" and got["href"] == frames.url(1), got
    assert got["linkShown"] and got["target"] == "_blank" and got["frame"] is False and got["wide"] and got["order"] and got["ink"] and got["inkText"], got
    assert got["height"] < 200, got
    assert browser.evaluate("window.__reads.filter((k) => k === '1').length") == 1, "one read for the decision"


def test_a_decision_card_whose_frame_stays_silent_shows_the_question_and_the_link_to_the_board(served, browser, monkeypatch, frames):
    frames.first["1"] = None
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION}, timing={"silent": 700})
    wait(browser, f"{card(0)}.classList.contains('ans-plain') && !!({ASK})({card(0)}).querySelector('.ans-ask-text')")
    got = ask_looks(browser)
    assert got["text"] == QUESTION and got["href"] == frames.url(1) and got["linkShown"] and got["frame"] is False and got["height"] < 200, got


RAW_ASK = "Decide: Which venue, per [the plan](https://x.example/plan)? \u00b7 Recommend: Hall A \u00b7 Stakes: the demo slips \u00b7 By: 2030-01-02"


def test_a_decision_card_draws_the_raw_ask_in_plain_words_with_the_label_as_a_link(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": RAW_ASK})
    ready(frames, "1")
    wait(browser, f"{card(0)}.classList.contains('ans-plain') && !!({ASK})({card(0)}).querySelector('.ans-ask-text')")
    got = browser.evaluate(f"""(() => {{ const a = ({ASK})({card(0)}), l = a.querySelector('.ans-ask-text a');
      return {{ text: a.textContent, label: l.textContent, href: l.href, target: l.target, rel: l.rel, cls: l.className, lines: [...a.querySelectorAll('p')].map((p) => p.textContent) }}; }})()""")
    assert got["label"] == "the plan" and got["href"] == "https://x.example/plan" and got["target"] == "_blank" and "noopener" in got["rel"] and "ans-step-link" in got["cls"], got
    assert got["lines"] == ["Which venue, per the plan?", "Recommended: Hall A", "Stakes: the demo slips", "By 2030-01-02"], got
    for raw in ("Decide:", "Recommend:", "](", "[the plan]", "\u00b7"):
        assert raw not in got["text"], (raw, got)
    link = f"({ASK})({card(0)}).querySelector('a.ans-ask-link')"
    assert browser.evaluate(f"{link}.href") == frames.url(1)
    x, y = browser.evaluate(f"(() => {{ const n = {link}; n.scrollIntoView({{ block: 'center' }}); const r = n.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()")
    press_at(browser, x, y)                                 # a real tap, followed: the new window holds the item's one address
    opened = lambda: [i["url"] for i in browser.call("Target.getTargets")["targetInfos"] if i["type"] == "page" and i["url"].startswith(frames.url(1))]
    until(lambda: opened() == [frames.url(1)], str(opened()))


def test_a_decision_card_with_no_date_draws_no_due_line(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": "Decide: Pick one \u00b7 By: no date"})
    ready(frames, "1")
    wait(browser, f"!!({ASK})({card(0)}).querySelector('.ans-ask-text')")
    assert browser.evaluate(f"[...({ASK})({card(0)}).querySelectorAll('p')].map((p) => p.textContent)") == ["Pick one"]


def test_a_decision_card_whose_frame_is_open_shows_its_frame_and_no_second_copy_of_the_question(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "open", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION})
    ready(frames, "1")
    wait(browser, f"{SHOWN}({card_frame(0)}) && {card_frame(0)}.style.height === '200px' && !{card(0)}.classList.contains('ans-plain')")
    assert browser.evaluate(f"[{SHOWN}(({ASK})({card(0)})), ({ASK})({card(0)}).childElementCount, window.__reads.includes('1')]") == [False, 0, False]


def test_a_later_open_word_from_the_frame_takes_the_question_and_the_link_away_again(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION})
    ready(frames, "1")
    wait(browser, f"{SHOWN}(({ASK})({card(0)}))")
    say(browser, card_frame(0), state="open", height=200)
    wait(browser, f"!{card(0)}.classList.contains('ans-plain') && {SHOWN}({card_frame(0)}) && !{SHOWN}(({ASK})({card(0)}))")
    assert browser.evaluate(f"({ASK})({card(0)}).childElementCount") == 0
    say(browser, card_frame(0), state="signed_out", height=200)
    wait(browser, f"{SHOWN}(({ASK})({card(0)}))")
    assert browser.evaluate("window.__reads.filter((k) => k === '1').length") == 1, "the second showing is from the copy already read"


def test_a_step_card_shows_its_step_and_no_question_block(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION, "2": "Ignored for a step"})
    wait(browser, f"{CARDS}.length === 2 && {SHOWN}(({ASK})({card(0)}))")
    assert browser.evaluate(f"[{SHOWN}(({ASK})({card(1)})), ({ASK})({card(1)}).childElementCount, {card(1)}.querySelectorAll('iframe').length]") == [False, 0, 0]
    assert browser.evaluate("window.__reads.sort().join(',')") == "1,2", "the step is read as before, the decision once for its question"


def test_a_decision_with_no_question_text_shows_only_the_link(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": ""})
    ready(frames, "1")
    wait(browser, f"{SHOWN}(({ASK})({card(0)}))")
    wait(browser, "window.__reads.length >= 1")
    got = browser.evaluate(f"(() => {{ const a = ({ASK})({card(0)}); return [a.querySelector('.ans-ask-text'), [...a.children].map((n) => n.tagName), a.querySelector('a').href]; }})()")
    assert got == [None, ["A"], frames.url(1)], got



# a question and a link only while the decision can still be answered: a closed or answered item is the plain title link, as before
@pytest.mark.parametrize("word", ["closed", "answered"])
def test_a_closed_or_answered_decision_card_shows_no_question_block_and_no_board_link(served, browser, monkeypatch, frames, word):
    frames.first["1"] = {"state": word, "height": 200}   # "answered" as a first word is a quiet answer: nothing was asked
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION})
    ready(frames, "1")
    wait(browser, f"{CARDS}.length === 2 && {card(0)}.classList.contains('ans-plain')")
    time.sleep(1.0)   # a question block, if one were coming, has had its read
    assert browser.evaluate(f"[{SHOWN}(({ASK})({card(0)})), ({ASK})({card(0)}).childElementCount, !!{card(0)}.querySelector('a.ans-ask-link')]") == [False, 0, False]
    assert "1" not in browser.evaluate("window.__reads"), "no read for a question nobody shows"


def test_a_question_block_goes_when_the_item_closes(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION})
    ready(frames, "1")
    wait(browser, f"{SHOWN}(({ASK})({card(0)}))")
    say(browser, card_frame(0), state="closed", height=200)
    wait(browser, f"!{SHOWN}(({ASK})({card(0)})) && ({ASK})({card(0)}).childElementCount === 0")
    assert browser.evaluate(f"!!{card(0)}.querySelector('a.ans-ask-link')") is False


def test_a_question_that_is_read_after_the_first_paint_is_drawn_when_it_arrives(served, browser, monkeypatch, frames):
    frames.first["1"] = {"state": "signed_out", "height": 200}
    hold = """(() => { if (window.top !== window) return; const f = window.fetch.bind(window);
      window.__gate = new Promise((r) => { window.__release = r; });
      window.fetch = (u, o) => /^api\\/v3\\/item\\/\\d+$/.test(String(u)) ? window.__gate.then(() => f(u, o)) : f(u, o); })()"""
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION}, after_stub=hold)
    ready(frames, "1")
    wait(browser, f"{card(0)}.classList.contains('ans-plain') && {SHOWN}(({ASK})({card(0)}))")
    assert browser.evaluate(f"!!({ASK})({card(0)}).querySelector('.ans-ask-text')") is False, "first paint: the link, the read not yet in"
    browser.evaluate("window.__release(); ''")
    wait(browser, f"!!({ASK})({card(0)}).querySelector('.ans-ask-text')")
    got = ask_looks(browser)
    assert got["text"] == QUESTION and got["linkShown"] and got["order"], got


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_card_whose_frame_stays_silent_is_drawn_whole_at_390_px_in_each_palette(served, browser, monkeypatch, frames, theme):
    frames.first["1"] = None
    open_decision(browser, served, monkeypatch, frames, {"1": QUESTION}, theme, timing={"silent": 700})
    wait(browser, f"{card(0)}.classList.contains('ans-plain') && !!({ASK})({card(0)}).querySelector('.ans-ask-text')")
    assert browser.evaluate("[innerWidth, document.documentElement.getAttribute('data-theme')]") == [390, theme]
    got = ask_looks(browser)
    assert got["text"] == QUESTION and got["linkShown"] and got["wide"] and got["order"] and got["ink"] and got["inkText"] and got["frame"] is False, got
    box = browser.evaluate(f"(() => {{ const r = {card(0)}.getBoundingClientRect(); return [r.left >= 0, r.right <= innerWidth]; }})()")
    assert box == [True, True], box


# An item read as the server answers it: kept, and the kept copy given back unless the read says fresh=1. `__hold` keeps an answer on its way until
# __release(); the words are those of the moment it was asked
KEPT_STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__steps = []; window.__words = %s;
  const kept = {}; const held = []; window.__hold = false; window.__release = () => held.splice(0).forEach((f) => f());
  window.fetch = (u, o) => { const m = /^api\\/v3\\/item\\/(\\d+)(\\?.*)?$/.exec(String(u)); if (!m) return real(u, o); window.__steps.push(m[1]);
    if (String(u).includes('fresh=1') || kept[m[1]] === undefined) kept[m[1]] = window.__words[m[1]];
    const res = new Response(JSON.stringify({ step: kept[m[1]] }), { headers: { 'Content-Type': 'application/json' } });
    return window.__hold ? new Promise((done) => held.push(() => done(res))) : Promise.resolve(res); }; })()"""
# what the page hangs on the stream's topics, kept so a test can say "changed" itself
TOPICS = """(() => { if (window.top !== window) return; window.__topics = {};
  Object.defineProperty(window, 'SalaLive', { configurable: true, get() {}, set(v) { const on = v.on;
    v.on = (t, f) => { (window.__topics[t] ||= []).push(f); on(t, f); };
    Object.defineProperty(window, 'SalaLive', { configurable: true, writable: true, value: v }); } }); })()"""
SAY_CHANGED = "window.__topics.chat.forEach((f) => f()); ''"


def open_unrevised(browser, served, monkeypatch, waiting, replies=("Nothing new to report.",)) -> None:
    """The page over a board that sends no revision: only the stream's word says an item changed."""
    browser.send("Page.enable")
    for script in (TOPICS, KEPT_STUB % json.dumps({"1": "Run the old check"})):
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": script})
    open_answer(browser, served, monkeypatch, waiting, replies=replies, size=DESKTOP)


ROW_WORDS = f"(({row(1)}).querySelector('.ans-step') || {{}}).textContent"


def test_a_change_said_while_an_items_read_is_under_way_is_not_lost(served, browser, monkeypatch, frames):
    step = {**frames.row(1, "Move the sample file"), "kind": "step"}
    open_unrevised(browser, served, monkeypatch, [step])
    wait(browser, "SalaLive.serving()")
    browser.evaluate("window.__hold = true; ''")
    click(browser, f"{row(1)}.querySelector('button.v3-title')")
    wait(browser, "window.__steps.length === 1")
    browser.evaluate("window.__words['1'] = 'Run the new check'; " + SAY_CHANGED)
    browser.evaluate("window.__hold = false; window.__release(); ''")
    wait(browser, f"{ROW_WORDS} === 'Run the old check'")
    # a later draw, the server's copy old enough to be asked for once more
    browser.evaluate("const real = Date.now.bind(Date); Date.now = () => real() + 16000; SalaAnswerFrame.show('item#1'); ''")
    wait(browser, f"{ROW_WORDS} === 'Run the new check'")


def test_the_read_after_a_change_does_not_take_the_servers_kept_copy(served, browser, monkeypatch, frames):
    step = {**frames.row(1, "Move the sample file"), "kind": "step"}
    open_unrevised(browser, served, monkeypatch, [step])
    title = f"{row(1)}.querySelector('button.v3-title')"
    click(browser, title)
    wait(browser, f"{ROW_WORDS} === 'Run the old check'")
    wait(browser, "SalaLive.serving()")
    browser.evaluate("window.__words['1'] = 'Run the new check'; " + SAY_CHANGED)
    click(browser, title)
    click(browser, title)   # opened again at once, inside the time the server keeps its copy
    wait(browser, f"{ROW_WORDS} === 'Run the new check'")


@pytest.mark.parametrize("rev", [{}, {"rev": 2}], ids=["no-revision", "revision"])
def test_the_first_read_after_a_change_does_not_take_the_servers_kept_copy(served, browser, monkeypatch, frames, rev):
    """Another reader left a copy on the server just before the change (the item's sheet, another page): a row not yet read must not take it."""
    step = {**frames.row(1, "Move the sample file"), "kind": "step", **rev}
    open_unrevised(browser, served, monkeypatch, [step])
    wait(browser, "SalaLive.serving()")
    browser.evaluate("fetch('api/v3/item/1'); ''")
    browser.evaluate("window.__words['1'] = 'Run the new check'; " + SAY_CHANGED)
    click(browser, f"{row(1)}.querySelector('button.v3-title')")
    wait(browser, f"{ROW_WORDS} === 'Run the new check'")

