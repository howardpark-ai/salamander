"""The side menu's Chat row shows one number, in a headless Chromium (skipped when none is installed). Invented data.

The number is what waits for the owner in the chat: every row of the "Answer in preparation" panel, and the unread replies no row stands for (api/chat
`unreadLoose`, test_chat_menu_count.py), so each answer counts once."""

from __future__ import annotations

import json
import time

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_rail_ui import SHOWN, UNREAD, open_drawer, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)

SIZES = [pytest.param(DESKTOP, id="1280"), pytest.param(PHONE, id="390")]

# every number drawn on the Chat row: the leaves of the top block (the row and the button over it) whose text is a count
NUMBERS = f"""[...document.querySelectorAll('#v3-screens-top *')].filter((e) => !e.childElementCount && /^\\d+\\+?$/.test(e.textContent.trim()) && {SHOWN}(e)).map((e) => e.textContent.trim())"""
TAB = f"(() => {{ const c = document.getElementById('v3-tab-unread'); return {SHOWN}(c) ? c.textContent : null; }})()"
BAND = "(() => { const b = document.getElementById('chat-wait-band'); return !!b && !b.hidden && b.getClientRects().length > 0 ? b.textContent : ''; })()"


def rows(working: int = 0, ready: int = 0, arrived: int = 0) -> list[dict]:
    now = int(time.time())
    states = ["working"] * working + ["answer-ready"] * ready + ["arrived"] * arrived
    return [{"text": f"Ask {i}", "state": s, "sent": now - 60 * i, **({"answer": f"u-{i}", "pressable": True} if s == "answer-ready" else {}),
             **({"answer_mid": f"m-{i}"} if s == "arrived" else {})} for i, s in enumerate(states, 1)]


def topic_row() -> dict:
    """One row of one topic: an answer ready that two of its entries stand for, another answer ready, and one being prepared (three answers)."""
    now = int(time.time())
    reqs = [{"id": f"r-{i}", "text": f"Ask {i}", "sent": now - 60 * i, "state": "answer-ready" if answer else "working", **({"answer": answer} if answer else {})}
            for i, answer in enumerate(("u-1", "u-1", "u-2", None), 1)]
    return {"id": "u-1", "text": "Ask 1", "state": "answer-ready", "answer": "u-1", "sent": now - 60, "topic": True, "n": len(reqs), "reqs": reqs}


def set_state(browser, unread: int, loose: int | None, motion: list[dict]) -> None:
    """The chat session's unread count and api/chat's rows and `unreadLoose` changed in the page, and both drawn again."""
    browser.evaluate("(() => { const s = state.byName.get(%r); s.unread_count = %d; s.unread = %s; renderSidebar(); const d = Object.assign({}, chatView.data, { motion: %s }); delete d.unreadLoose; chatMarks(Object.assign(d, %s)); })(); ''"
                     % (NAME, unread, "true" if unread else "false", json.dumps(motion), json.dumps({} if loose is None else {"unreadLoose": loose})))


def check(browser, size, want: str | None) -> None:
    numbers = [] if want is None else [want]
    assert wait_for(browser, f"JSON.stringify({NUMBERS}) === JSON.stringify({json.dumps(numbers)})", 10.0), (want, browser.evaluate(NUMBERS))
    if size == PHONE:
        assert browser.evaluate(TAB) == want, "the bar's Chat tab says the same number"


@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
@pytest.mark.parametrize("size", SIZES)
def test_the_chat_row_shows_one_number_of_what_waits_in_chat(served, browser, monkeypatch, size, advanced):
    mixed = rows(working=2, ready=2, arrived=1)
    doc = {**api_chat(motion=mixed, waiting=[]), "unreadLoose": 1}
    rail_at(browser, served, monkeypatch, size, path="/v3/sessions", on=advanced, doc=doc, ready="!!document.getElementById('v3-tabs')")
    assert browser.evaluate("document.documentElement.hasAttribute('data-v3-advanced')") is advanced
    assert wait_for(browser, "!!chatView.data && document.getElementById('v3-nav-onit').hidden === false", 20.0)
    if size == PHONE:
        open_drawer(browser)
    check(browser, size, "6")                    # 5 rows and 1 reply that is in no row; the other 3 of the 4 unread are the rows' own
    set_state(browser, UNREAD, 0, mixed)
    check(browser, size, "5")                    # rows only: an unread reply that is a row's is counted once
    set_state(browser, UNREAD, 2, mixed)
    check(browser, size, "7")                    # replies straight in the chat are added
    set_state(browser, 0, 2, mixed)
    check(browser, size, "5")                    # the chat was read since api/chat answered
    set_state(browser, 2, 2, [])
    check(browser, size, "2")
    set_state(browser, 0, 0, rows(working=1))
    check(browser, size, "1")
    set_state(browser, 1, 0, rows(ready=1))
    check(browser, size, "1")                    # the row went from being prepared to ready: its unread reply adds no second
    set_state(browser, 3, None, rows(ready=2))
    check(browser, size, "3")                    # a server that does not tell them apart: the larger, so none counts twice
    set_state(browser, 0, 0, [topic_row(), *rows(working=1)])
    check(browser, size, "4")                    # a topic's one row counts its answers, the one being prepared too
    set_state(browser, 7, 7, rows(ready=4))
    check(browser, size, "9+")
    set_state(browser, 0, 0, [])
    check(browser, size, None)
    set_state(browser, 2, 2, mixed)
    check(browser, size, "7")
    press(browser, "#v3-nav-onit")               # the way to the On it list: on the chat nothing is unread, so the number is the band's own
    assert wait_for(browser, f"{BAND}.includes('· 5')", 10.0), browser.evaluate(BAND)
    if size == PHONE:
        assert wait_for(browser, "!document.body.classList.contains('side-open')", 10.0), "the drawer closes under the tap"
        open_drawer(browser)                     # a closed drawer hides its numbers .18 s later (style.css): they are read with it open again
    check(browser, size, "5")
