"""A card's frame does not move on the screen (static/chatanswer.js, keepPlace): a finger may be on a button in it.
In a headless Chromium, with the stand-in board of helpers_chat_answer_ui.py.

Held here:
  - at the thread's end, a frame in view that grows or shrinks stays where it is, and so does one under another card
    that changes;
  - of two frames in view, the one being pressed for the first time or last tapped stays put while the other grows;
  - a frame that says it was pressed stays put from the first touch, though another is more in view or was tapped
    before; a mouse on another frame takes over;
  - a card's own link under a finger stays put while a frame above it grows;
  - while a frame that said it was pressed may still be under the finger, another frame's new height waits and is
    applied after; the pressed frame's own applies at once;
  - a frame made again for an item (a newer reply takes the card) starts at the height the last one said, not at the
    first guess;
  - a frame that says its question changed keeps its room until the new question says its own height;
  - the room a shrunk card keeps goes with a frame that closes, and once the card is out of view;
  - a new reply still takes the thread to its end after a card there has grown.
"""

from __future__ import annotations

import pytest

from helpers_chat_answer_ui import Frames, frames, own_setup, ready, until, wait  # noqa: F401  (fixtures)
from helpers_chat_layer_ui import append
from helpers_v3_strip_ui import open_answer_v3
from test_chat_answer_ui import CARDS, card_frame, say
from test_chatturns import assistant, human

LONG = "\n\n".join(f"Line {n} of the notes." for n in range(40))
TOP = "((f) => Math.round(f.getBoundingClientRect().top))"


def open_answer(browser, served, monkeypatch, rows, **kw) -> None:
    """The page with the strip's waiting list shut: open, it lies over the thread."""
    open_answer_v3(browser, served, monkeypatch, rows, listed=False, **kw)


def settle(browser) -> None:
    browser.evaluate("new Promise((done) => setTimeout(done, 700))")   # past the 400 ms app.js leaves the view after


def top(browser, i: int) -> int:
    return browser.evaluate(f"{TOP}({card_frame(i)})")


def grow(browser, i: int, height: int) -> None:
    say(browser, card_frame(i), height=height)
    wait(browser, f"{card_frame(i)}.style.height === '{height}px'")
    settle(browser)


def test_the_last_cards_frame_stays_put_as_it_grows_and_shrinks(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    settle(browser)
    at = top(browser, 0)
    grow(browser, 0, 420)
    assert abs(top(browser, 0) - at) <= 1, (at, top(browser, 0))
    grow(browser, 0, 120)
    assert abs(top(browser, 0) - at) <= 1, (at, top(browser, 0))


def test_a_frame_in_view_stays_put_while_another_cards_frame_changes(served, browser, monkeypatch, frames):
    rows = [frames.row(1), frames.row(2, "Pick a venue")]
    open_answer(browser, served, monkeypatch, rows,
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]", "item#2 too.\n[card: item#2]"))
    ready(frames, "1")
    ready(frames, "2")
    wait(browser, f"{card_frame(0)}.style.height === '200px' && {card_frame(1)}.style.height === '200px'")
    browser.evaluate(f"{card_frame(0)}.scrollIntoView({{ block: 'start' }});"
                     " document.querySelector('#chat-pane').scrollTop -= 40; ''")
    settle(browser)
    at = top(browser, 0)
    for height in (380, 100):
        grow(browser, 1, height)
        assert abs(top(browser, 0) - at) <= 1, (height, at, top(browser, 0))


def test_a_frame_made_again_starts_at_the_height_the_last_one_said(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)], replies=("item#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    grow(browser, 0, 430)
    browser.evaluate("window.__first = []; new MutationObserver((rs) => {"
                     " for (const r of rs) for (const n of r.addedNodes)"
                     " for (const f of n.querySelectorAll ? n.querySelectorAll('.ans-frame') : [])"
                     " window.__first.push(f.style.height); })"
                     ".observe(document.querySelector('#chat'), { childList: true, subtree: true }); ''")
    frames.first["1"] = None   # the new frame says nothing, so it keeps the height it was made with
    append(served, human("And now?", 3), assistant("item#1 again.\n[card: item#1]", 3))
    ready(frames, "1", 2)
    wait(browser, f"{CARDS}.length === 1 && window.__first.length === 1")
    assert browser.evaluate("window.__first") == ["430px"]


def test_a_changed_question_keeps_the_frames_room_until_the_new_one_says_its_own(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=("item#1 is ready.\n[card: item#1]",), timing={"again": 0})
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    grow(browser, 0, 430)
    frames.first["1"] = None
    browser.evaluate("window.__low = 9999; new MutationObserver(() => {"
                     f" window.__low = Math.min(window.__low, parseFloat({card_frame(0)}.style.height)); }})"
                     f".observe({card_frame(0)}, {{ attributes: true, attributeFilter: ['style'] }}); ''")
    say(browser, card_frame(0), state="changed", height=60)
    ready(frames, "1", 2)
    assert browser.evaluate(f"[{card_frame(0)}.style.height, window.__low >= 430]") == ["430px", True]
    say(browser, card_frame(0), state="open", height=260)
    wait(browser, f"{card_frame(0)}.style.height === '260px'")


def pressed(browser, x: int, y: int) -> list:
    """What a press at (x, y) would land on: the card (from the top) whose frame is there and the point's place in that
    frame; None off every frame."""
    return browser.evaluate(f"(() => {{ const f = document.elementFromPoint({x}, {y}), r = f.getBoundingClientRect(); "
                            f"return f.classList.contains('ans-frame') ? [{CARDS}.findIndex((c) => c.contains(f)), "
                            f"Math.round({x} - r.left), Math.round({y} - r.top)] : null; }})()")


def test_a_press_lands_on_the_same_spot_while_frames_above_and_below_load_late_and_resize(served, browser,
                                                                                          monkeypatch, frames):
    rows = [frames.row(1), frames.row(2, "Pick a venue"), frames.row(3, "Name the demo")]
    frames.first["1"] = None   # the frame above says nothing yet: it loads late
    open_answer(browser, served, monkeypatch, rows,
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]", "item#2 too.\n[card: item#2]",
                         "item#3 too.\n[card: item#3]"))
    for n in "123":
        ready(frames, n)
    wait(browser, f"{card_frame(1)}.style.height === '200px' && {card_frame(2)}.style.height === '200px'")
    browser.evaluate(f"{card_frame(1)}.scrollIntoView({{ block: 'center' }});"
                     " document.querySelector('#chat-pane').scrollTop += 60; ''")
    settle(browser)
    x, y = browser.evaluate(f"(() => {{ const r = {card_frame(1)}.getBoundingClientRect(); "
                            "return [Math.round(r.left + 30), Math.round(r.top + 100)]; })()")
    was = pressed(browser, x, y)
    assert was and was[0] == 1, was
    for i, height in ((0, 520), (2, 440), (0, 90), (2, 60)):
        grow(browser, i, height)
        assert pressed(browser, x, y) == was, (i, height, was, pressed(browser, x, y))


def touch(browser, kind: str, at: list | None = None) -> None:
    browser.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": at[0], "y": at[1]}] if at else []})


def taps(frames) -> list:
    return [d["item"] for d in frames.heard if d.get("tapped")]


def two_frames(browser, served, monkeypatch, frames, upper_top: int) -> list:
    """Two cards' frames in view, the upper one's top `upper_top` px under the pane's; a point on the lower one."""
    open_answer(browser, served, monkeypatch, [frames.row(1), frames.row(2, "Pick a venue")],
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]", "item#2 too.\n[card: item#2]", LONG))
    ready(frames, "1")
    ready(frames, "2")
    wait(browser, f"{card_frame(0)}.style.height === '200px' && {card_frame(1)}.style.height === '200px'")
    settle(browser)
    browser.evaluate(f"(() => {{ const p = document.querySelector('#chat-pane'); p.scrollTop += {card_frame(0)}"
                     f".getBoundingClientRect().top - p.getBoundingClientRect().top - ({upper_top}); }})()")
    settle(browser)
    return browser.evaluate(f"(() => {{ const r = {card_frame(1)}.getBoundingClientRect(); "
                            "return [Math.round(r.left + 30), Math.round(r.top + 20)]; })()")


def test_a_first_press_on_the_lower_frame_lands_while_the_upper_one_grows(served, browser, monkeypatch, frames):
    point = two_frames(browser, served, monkeypatch, frames, -83)
    at = top(browser, 1)
    touch(browser, "touchStart", point)
    grow(browser, 0, 420)
    touch(browser, "touchEnd")
    until(lambda: taps(frames) == ["2"], "the tap in the lower frame", 5)
    assert abs(top(browser, 1) - at) <= 1, (at, top(browser, 1))


def test_the_frame_last_tapped_stays_put_though_another_is_more_in_view(served, browser, monkeypatch, frames):
    two_frames(browser, served, monkeypatch, frames, 0)
    browser.evaluate(f"(() => {{ const p = document.querySelector('#chat-pane'); p.scrollTop += {card_frame(1)}"
                     ".getBoundingClientRect().bottom - p.getBoundingClientRect().bottom - 80; })()")
    settle(browser)
    assert browser.evaluate(f"{card_frame(0)}.getBoundingClientRect().bottom > "
                            "document.querySelector('#chat-pane').getBoundingClientRect().top")
    point = browser.evaluate(f"(() => {{ const r = {card_frame(1)}.getBoundingClientRect(); "
                             "return [Math.round(r.left + 30), Math.round(r.top + 20)]; })()")
    touch(browser, "touchStart", point)
    touch(browser, "touchEnd")
    until(lambda: taps(frames) == ["2"], "the tap in the lower frame", 5)
    settle(browser)
    at = top(browser, 1)
    for height in (420, 120):
        grow(browser, 0, height)
        assert abs(top(browser, 1) - at) <= 1, (height, at, top(browser, 1))


def lower_frame_partly_out(browser, served, monkeypatch, frames) -> list:
    """The upper frame all in view, the lower one by its top 80 px; a point on the lower one."""
    two_frames(browser, served, monkeypatch, frames, 0)
    browser.evaluate(f"(() => {{ const p = document.querySelector('#chat-pane'); p.scrollTop += {card_frame(1)}"
                     ".getBoundingClientRect().top - p.getBoundingClientRect().bottom + 80; })()")
    settle(browser)
    assert browser.evaluate(f"{card_frame(0)}.getBoundingClientRect().bottom > "
                            "document.querySelector('#chat-pane').getBoundingClientRect().top + 100")
    return browser.evaluate(f"(() => {{ const r = {card_frame(1)}.getBoundingClientRect(); "
                            "return [Math.round(r.left + 30), Math.round(r.top + 20)]; })()")


@pytest.mark.parametrize("tapped_before", [False, True])
def test_a_frame_that_says_it_was_pressed_stays_put_from_the_first_touch(served, browser, monkeypatch, frames,
                                                                         tapped_before):
    frames.presses = {"1", "2"}
    point = lower_frame_partly_out(browser, served, monkeypatch, frames)
    if tapped_before:   # the upper card keeps :hover and the focus until the next finger lifts
        upper = browser.evaluate(f"(() => {{ const r = {card_frame(0)}.getBoundingClientRect(); "
                                 "return [Math.round(r.left + 30), Math.round(r.bottom - 20)]; })()")
        touch(browser, "touchStart", upper)
        touch(browser, "touchEnd")
        until(lambda: taps(frames) == ["1"], "the tap in the upper frame", 5)
        settle(browser)
    at = top(browser, 1)
    touch(browser, "touchStart", point)
    settle(browser)
    for height in (420, 120):
        grow(browser, 0, height)
        assert abs(top(browser, 1) - at) <= 1, (height, at, top(browser, 1))
    touch(browser, "touchCancel")


def test_a_mouse_on_another_frame_takes_over_from_the_pressed_one(served, browser, monkeypatch, frames):
    frames.presses = {"1", "2"}
    point = lower_frame_partly_out(browser, served, monkeypatch, frames)
    touch(browser, "touchStart", point)
    touch(browser, "touchEnd")
    until(lambda: taps(frames) == ["2"], "the tap in the lower frame", 5)
    settle(browser)
    x, y = browser.evaluate(f"(() => {{ const r = {card_frame(0)}.getBoundingClientRect(); "
                            "return [Math.round(r.left + 30), Math.round(r.bottom - 20)]; })()")
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
    settle(browser)
    at = browser.evaluate(f"Math.round({card_frame(0)}.getBoundingClientRect().bottom)")
    grow(browser, 0, 420)
    assert abs(top(browser, 0) + 200 - at) <= 1, (at, top(browser, 0))


def test_a_press_on_a_cards_own_link_lands_while_the_frame_above_grows(served, browser, monkeypatch, frames):
    frames.first["2"] = {"state": "signed_out", "height": 100}   # the lower card shows the page's own link, no frame
    open_answer(browser, served, monkeypatch, [frames.row(1), frames.row(2, "Pick a venue")],
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]", "item#2 too.\n[card: item#2]", LONG))
    ready(frames, "1")
    ready(frames, "2")
    link = f"{CARDS}[1].querySelector('.ans-ask-link')"
    wait(browser, f"{card_frame(0)}.style.height === '200px' && !!{link}")
    settle(browser)
    browser.evaluate(f"(() => {{ const p = document.querySelector('#chat-pane'); p.scrollTop += {card_frame(0)}"
                     ".getBoundingClientRect().top - p.getBoundingClientRect().top; })()")
    settle(browser)
    browser.evaluate(f"window.__hit = 0; {link}.addEventListener('click', (e) => {{ e.preventDefault(); "
                     "window.__hit++; }); ''")
    point = browser.evaluate(f"(() => {{ const r = {link}.getBoundingClientRect(); "
                             "return [Math.round(r.left + 10), Math.round(r.top + r.height / 2)]; })()")
    at = browser.evaluate(f"Math.round({link}.getBoundingClientRect().top)")
    touch(browser, "touchStart", point)
    grow(browser, 0, 420)
    touch(browser, "touchEnd")
    settle(browser)
    now = browser.evaluate(f"Math.round({link}.getBoundingClientRect().top)")
    assert browser.evaluate("window.__hit") == 1 and abs(now - at) <= 1, (at, now)


def test_another_frames_new_height_waits_while_a_frame_is_pressed(served, browser, monkeypatch, frames):
    frames.presses = {"2"}
    point = two_frames(browser, served, monkeypatch, frames, -83)
    height = "((f) => f.style.height)"
    browser.evaluate("window.__pressed = 0; addEventListener('message', (e) => {"
                     " if (e.data && e.data.event === 'pressed') window.__pressed = performance.now();"
                     " if (e.data && e.data.height === 420) window.__told = true; });"
                     f" new MutationObserver(() => {{ if (!window.__grew && {card_frame(0)}.style.height === '420px')"
                     " window.__grew = performance.now(); })"
                     f".observe({card_frame(0)}, {{ attributes: true, attributeFilter: ['style'] }}); ''")
    at = top(browser, 1)
    touch(browser, "touchStart", point)
    wait(browser, "window.__pressed > 0")
    say(browser, card_frame(0), height=420)
    say(browser, card_frame(1), height=240)
    wait(browser, f"window.__told === true && {height}({card_frame(1)}) === '240px'")
    assert browser.evaluate(f"{height}({card_frame(0)})") == "200px", "the upper frame grew during the press"
    touch(browser, "touchEnd")
    wait(browser, f"{height}({card_frame(0)}) === '420px'")
    waited = browser.evaluate("window.__grew - window.__pressed")
    assert waited >= browser.evaluate("SalaAnswerFrame.timing.press") - 50, waited
    settle(browser)
    assert abs(top(browser, 1) - at) <= 1, (at, top(browser, 1))


def test_the_jump_button_never_lies_over_a_cards_frame(served, browser, monkeypatch, frames):
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]", LONG))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    grow(browser, 0, 600)
    covered = ("(() => { const b = document.querySelector('#jump'), f = document.querySelector('#chat .ans-frame'); "
               "if (b.hidden) return false; const a = b.getBoundingClientRect(), r = f.getBoundingClientRect(); "
               "return a.bottom > r.top && a.top < r.bottom && a.right > r.left && a.left < r.right; })()")
    seen = []
    for under in (-300, 0, 200):   # where the frame's top stands, from the pane's bottom up
        browser.evaluate(f"(() => {{ const p = document.querySelector('#chat-pane'), f = {card_frame(0)}; "
                         "p.scrollTop += f.getBoundingClientRect().top - p.getBoundingClientRect().bottom"
                         f" + {-under if under < 0 else under + 100}; }})()")
        settle(browser)
        assert browser.evaluate(covered) is False, under
        seen.append(browser.evaluate("document.querySelector('#jump').hidden"))
    browser.evaluate("document.querySelector('#chat-pane').scrollTop = 0; ''")
    settle(browser)
    assert browser.evaluate("document.querySelector('#jump').hidden") is False, seen   # back once no frame is under it


ROOM = "((f) => f.parentElement.style.minHeight)"
FROM_END = "((p) => p.scrollHeight - p.scrollTop - p.clientHeight)(document.querySelector('#chat-pane'))"


def open_at_end(browser, served, monkeypatch, frames) -> None:
    """One card at the end of a long thread, its frame 420 px high."""
    open_answer(browser, served, monkeypatch, [frames.row(1)],
                replies=(LONG + "\n\nitem#1 is ready.\n[card: item#1]",))
    ready(frames, "1")
    wait(browser, f"{card_frame(0)}.style.height === '200px'")
    settle(browser)
    grow(browser, 0, 420)


def test_a_closed_frames_card_keeps_no_room(served, browser, monkeypatch, frames):
    open_at_end(browser, served, monkeypatch, frames)
    say(browser, card_frame(0), state="closed")
    wait(browser, f"{CARDS}[0].offsetHeight < 150")


def test_the_room_a_shrunk_card_keeps_goes_once_it_is_out_of_view(served, browser, monkeypatch, frames):
    open_at_end(browser, served, monkeypatch, frames)
    grow(browser, 0, 60)
    assert browser.evaluate(f"{ROOM}({card_frame(0)})") != ""
    browser.evaluate("document.querySelector('#chat-pane').scrollTop = 0; ''")
    settle(browser)
    assert browser.evaluate(f"{ROOM}({card_frame(0)})") == ""


def test_a_new_reply_takes_the_end_after_a_card_there_grew(served, browser, monkeypatch, frames):
    open_at_end(browser, served, monkeypatch, frames)
    assert browser.evaluate(FROM_END) > 80
    append(served, assistant("Noted, the venue is booked.", 3))
    wait(browser, "document.querySelector('#chat').textContent.includes('the venue is booked')")
    settle(browser)
    assert browser.evaluate(FROM_END) <= 2
