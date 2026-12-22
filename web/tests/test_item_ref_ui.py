"""A row of the first list with a letter id opens that exact item, from the strip at /v3 in a headless Chromium (skipped when none is installed; GitHub CI runs it).
The pure parts are test_item_ref.py. All names are invented.

The world: the real app (the item route and the boards file are real) with two stand-ins for two boards' client APIs (fake_stackshot.py). Held: a letter id the
home board's own lists know (`s9`) opens that exact item (heading `Home letter nine`, label `s9`, link to its page), not home item 9 and not the other board's `s9`.
Not held here: the item route itself (test_item_ref.py)."""

from __future__ import annotations

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, click
from helpers_chat_session_view_ui import api_chat
from test_item_ref import DEV_WEB, HOME_WEB, asked, world  # noqa: F401  (world: the two stand-in boards, the boards file and the app's settings)
from helpers_v3_item_ui import wait_open
from helpers_v3_strip_ui import DESKTOP, open_item_of, open_v3
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

SHEET_TITLE = "document.getElementById('v3-item-title').textContent"
SHEET_ID = "document.querySelector('#v3-item .v3-item-id').textContent"
SHEET_LINK = "document.querySelector('#v3-item .v3-item-board').href"


def tap(browser, label: str) -> None:
    """Opens the item of the row whose id label is `label` with real taps (history is pushed only for a gesture of the person)."""
    open_item_of(browser, "[...document.querySelectorAll(':is(#chat-strip-wait, #chat-wait-band) .v3-title')].find((b) => b.dataset.id === %r)" % label)


def close(browser) -> None:
    browser.evaluate("document.querySelector('#v3-item .v3-item-back').click(); ''")
    wait_open(browser, False)


def opens_home_letter_nine(world, browser) -> None:
    """The title `s9` is tapped in the open first list: the sheet shows the home board's own `s9`, and only the home board is asked, for `s9`."""
    click(browser, MOVE_TAB)
    assert wait_for(browser, "!document.getElementById('chat-strip-wait-panel').hidden", 10.0)
    tap(browser, "s9")
    wait_open(browser)
    assert wait_for(browser, f"{SHEET_TITLE} === 'Home letter nine'", 10.0), browser.evaluate(SHEET_TITLE)
    assert browser.evaluate(SHEET_ID) == "s9" and browser.evaluate(SHEET_LINK) == HOME_WEB + "/items/s9"
    assert asked(world["home"]) == ["/client/items/s9"] and asked(world["dev"]) == []
    close(browser)


def three_items(world) -> None:
    world["home"].items["s9"] = {"title": "Home letter nine"}
    world["home"].items["9"] = {"title": "Home number nine"}
    world["dev"].items["s9"] = {"title": "Dev letter nine"}


def test_a_row_of_the_first_list_with_a_letter_id_opens_that_exact_item(world, served, browser, monkeypatch):  # noqa: F811
    three_items(world)
    open_v3(browser, served, monkeypatch, DESKTOP, doc=api_chat(waiting=[{"id": "s9", "subject": "Waiting line", "url": HOME_WEB + "/items/s9"}], motion=[], mine=[]))
    opens_home_letter_nine(world, browser)
