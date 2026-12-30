"""A tap on the row of a waiting answer, in a headless Chromium against the real server (routes, store and page), at a
desktop's width and a phone's.

The answer was written when the facts were different. The chat never draws it: the tap types one prompt, the row says
"Writing..." and is ready again when that turn
ends with nothing sent, and the message the turn does send (`sala chat send --tapped N`, here chatstore.write_send)
draws last, with the view never moving up.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs
it. All names are invented."""

from __future__ import annotations

import datetime
import json
import time

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_held import call
from helpers_chat_onit_ui import old_list  # noqa: F401 - the fixture below
from helpers_chat_session_view_ui import SIZES, open_page
from sala_web import chatstore as CS
from test_chat_open import live, no_capture      # noqa: F401 - the route's server fixture

pytestmark = pytest.mark.usefixtures("old_list")

OWNER = "Rowan"
STALE, FRESH = "The build is red and nobody is on it.", "The build went green ten minutes ago."
ROW = "document.querySelector('#chat-strip-onit-panel .wait-row')"
LABEL = f"({ROW}?.querySelector('.back-state') || {{}}).textContent"
# from before the tap: whether the stored words ever stood in the thread, and the furthest any painted frame left the
# view above the bottom for two frames running (read
# after the paint: the pane grows as the row leaves the band, so the scroll offset itself may shrink with the view still
# at the bottom, a scroll event may run before the re-pin, and a task between a paint and the read sees a frame the
# re-pin has not reached yet)
WATCH = """(() => { window.__drawn = false; window.__up = 0;
  const look = () => {
    if ([...document.querySelectorAll('#chat .msg')].some((m) => m.textContent.includes(%s))) window.__drawn = true; };
  look();
  new MutationObserver(look).observe(document.querySelector('#chat'),
    { childList: true, subtree: true, characterData: true });
  const gap = () => { const p = pane(); return p.scrollHeight - p.clientHeight - p.scrollTop; };
  let before = 0;
  const seen = () => { const now = gap(); window.__up = Math.max(window.__up, Math.min(before, now)); before = now;
    painted(); };
  const painted = () => requestAnimationFrame(() => setTimeout(seen, 0));
  painted(); })(); ''"""


def seed(state) -> int:
    """A long thread, an answer that waits behind the one before it, and more news after it. The waiting line's
    number."""
    start = int(time.time() * 1000) - 3_600_000
    CS.write_input(state, NAME, "How is the build?", "hook-prompt", ts_ms=start)
    def note(label, i, at_ms, **kw):
        body = f"{label} note {i}. " + "It has a few more words than one line holds. " * 4
        CS.write_send(state, NAME, body, send="news", soon=True, owner=OWNER, ts_ms=at_ms, **kw)

    for i in range(1, 16):
        note("Earlier", i, start + i * 1000)
    draft = CS.write_send(state, NAME, STALE, send="answer", owner=OWNER, ts_ms=start + 60_000)[0]
    number = next(r["seq"] for r in CS.lines(state, NAME) if r["id"] == draft)
    for i in range(16, 24):
        note("Later", i, start + 60_000 + i * 1000, other_topic=(number,))
    return number


def read(live, prompt: str, uuid: str) -> None:
    """The session reads `prompt`: the line its transcript gets."""
    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    with open(live["path"], "a", encoding="utf-8") as fh:
        line = {"type": "user", "uuid": uuid, "timestamp": stamp, "origin": {"kind": "human"},
                "message": {"role": "user", "content": prompt}}
        fh.write(json.dumps(line) + "\n")


def outbox(live) -> list[str]:
    return [m["text"] for m in call(live["url"] + f"/api/outbox/{NAME}", method="GET")[1]["messages"]]


@pytest.mark.parametrize("size", SIZES)
def test_a_tap_on_an_old_answer_has_it_written_afresh_and_shown_last(live, browser, monkeypatch, size):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    state = live["state"]
    number = seed(state)
    open_page(browser, live, monkeypatch, size, hash_="#chat", layer=True)
    assert wait_for(browser, "document.querySelectorAll('#chat .msg').length > 10", 30.0)
    assert wait_for(browser, f"{ROW}?.classList.contains('pressable')", 30.0)
    browser.evaluate("pinToBottom(); ''")
    browser.evaluate(WATCH % json.dumps(STALE))

    browser.evaluate(f"{ROW}.click(); ''")
    assert wait_for(browser, f"window.__drawn || {LABEL} === 'Writing...'", 30.0)
    assert browser.evaluate("window.__drawn") is False, "the tap drew the stored words"
    [prompt] = outbox(live)
    assert STALE in prompt and f"--tapped {number}" in prompt

    read(live, prompt, "tap-1")
    # it failed, or its send was refused: the row is ready again, and the draft still waits
    CS.write_turn_end(state, NAME)
    assert wait_for(browser, f"{LABEL} === 'Reply ready' && {ROW}.classList.contains('pressable')", 60.0)
    browser.evaluate(f"{ROW}.click(); ''")
    assert wait_for(browser, f"{LABEL} === 'Writing...'", 30.0)
    read(live, outbox(live)[-1], "tap-2")

    CS.write_send(state, NAME, FRESH, send="answer", tapped=number, owner=OWNER, transcript=live["path"])
    # the tap's own short bubble (an arrow) is no message
    last = ("[...document.querySelectorAll('#chat .msg')].map((m) => m.textContent)"
            ".filter((t) => !t.startsWith(String.fromCharCode(0x21a9))).at(-1)")
    assert wait_for(browser, f"{last}.includes({json.dumps(FRESH)})", 60.0)
    assert wait_for(browser, f"!{ROW}", 30.0)
    assert browser.evaluate("window.__drawn") is False, "the stored words were drawn"
    assert browser.evaluate("window.__up") <= 2, "the view moved up"
