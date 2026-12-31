"""/chat with a choice card pinned on top of a pane the band above the composer has shortened,
in headless Chromium: the card leaves the thread in view, and the older messages come at the
pane's top. All values are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_onit_ui import promises
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_question_card_ui import choice, serve_card
from test_chat_layer_ui import open_chat, own_setup  # noqa: F401  (own_setup: a fixture)
from test_chatturns import assistant, human

TURNS = 150      # two messages each: more than one page (appconst.TAIL_N)
MESSAGES = "document.querySelectorAll('#chat > .msg').length"
# how much of the pane is left under the card
UNDER_CARD = ("document.querySelector('#chat-pane').getBoundingClientRect().bottom"
              " - document.querySelector('#v3-choice').getBoundingClientRect().bottom")


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_older_messages_come_at_the_top_of_a_pane_with_a_choice_card(served, browser, monkeypatch, size):
    write(served, *[
        line
        for i in range(1, TURNS + 1)
        for line in (human(f"question {i}", i), assistant(f"answer {i}", i))
    ])
    serve_card(browser, choice(8))
    open_chat(browser, served, monkeypatch, size, doc=api_chat(waiting=[], motion=promises()))
    assert wait_for(
        browser,
        "!!document.querySelector('#v3-choice:not([hidden]) > .q-card')"
        " && !!document.querySelector('#chat > .cl-older')"
        f" && {MESSAGES} > 0",
        30.0,
    )
    assert browser.evaluate(MESSAGES) < 2 * TURNS
    # the top at once: the older line never passes through the view
    browser.evaluate("document.querySelector('#chat-pane').scrollTop = 0")
    assert wait_for(browser, f"{MESSAGES} === {2 * TURNS}", 30.0), "the older page was not asked for"
    assert browser.evaluate(UNDER_CARD) >= 80, "the pinned card covers the thread"
