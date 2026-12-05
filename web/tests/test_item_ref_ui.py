"""Two boards' items with the same number, opened from the strip at /v3 in a headless Chromium (skipped when none is installed; GitHub CI runs it).
The pure parts are test_item_ref.py. All names are invented.

The world: the real app (the item route and the boards file are real) with two stand-ins for two boards' client APIs (fake_stackshot.py): the home board's
item 7 ("Home board seven") and the other board's item `s7` ("Dev board seven"), and a strip whose "On it" list has one line for each (the rows are what
chatpage.on_it makes of the two references, so the page gets the rows the server really builds). Held:
  - tapping the home line opens its own item: the heading `Home board seven`, the label `harbor#7`, the link "Open on the board" to the home board's page of item 7;
  - tapping the other line opens its own item: the heading `Dev board seven`, the label `pier#s7`, the link to the other board's page `items/s7`; the home board
    is asked for item 7 only and the other board for `s7` only, once each;
  - the other board's item is never the home board's item 7 (the defect: its number alone was read on the home board, under its own label);
  - a letter id the home board's own lists know (`s9`) opens that exact item (heading `Home letter nine`, label `s9`, link to its page), not home item 9 and not the other board's `s9`;
  - a line whose board sala does not know is a plain label with no link and no button; nothing is asked for it.
Not held here: the item route itself (test_item_ref.py)."""

from __future__ import annotations

import time

from sala_web import chatpage as CP
from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, ONIT_TAB, click
from helpers_chat_session_view_ui import api_chat
from test_item_ref import DEV_WEB, HOME_WEB, asked, world  # noqa: F401  (world: the two stand-in boards, the boards file and the app's settings)
from helpers_v3_item_ui import sheet_open, wait_open
from helpers_v3_strip_ui import DESKTOP, open_v3
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

SHEET_TITLE = "document.getElementById('v3-item-title').textContent"
SHEET_ID = "document.querySelector('#v3-item .v3-item-id').textContent"
SHEET_LINK = "document.querySelector('#v3-item .v3-item-board').href"


def rows(now: int) -> list[dict]:
    lines = [{"text": "Home line", "at": now - 300, "item": "harbor#7"}, {"text": "Dev line", "at": now - 200, "item": "pier#s7"},
             {"text": "Stranger line", "at": now - 100, "item": "other#s7"},
             {"text": "Letter line", "at": now - 50, "item": "s9"}]
    return CP.on_it(lines, {}, [{"id": "s9", "url": HOME_WEB + "/items/s9"}], HOME_WEB)      # the home lists know s9


def tap(browser, label: str) -> None:
    """A real tap on the title of the row whose id label is `label` (history is pushed only for a gesture of the person)."""
    sel = "[...document.querySelectorAll('#chat-strip-wait .v3-title')].find((b) => b.dataset.id === %r)" % label
    x, y = browser.evaluate("(() => { const b = %s; b.scrollIntoView({ block: 'center' }); const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()" % sel)
    for t in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": "left", "clickCount": 1})


def open_strip(browser, served, monkeypatch) -> None:
    open_v3(browser, served, monkeypatch, DESKTOP, doc=api_chat(waiting=[], motion=rows(int(time.time())), mine=[]))
    click(browser, ONIT_TAB)
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden", 10.0)


def close(browser) -> None:
    browser.evaluate("document.querySelector('#v3-item .v3-item-back').click(); ''")
    wait_open(browser, False)


def test_each_boards_item_opens_with_its_own_title_and_its_own_link_though_the_number_is_the_same(world, served, browser, monkeypatch):  # noqa: F811
    open_strip(browser, served, monkeypatch)
    tap(browser, "harbor#7")
    wait_open(browser)
    assert wait_for(browser, f"{SHEET_TITLE} === 'Home board seven'", 10.0), browser.evaluate(SHEET_TITLE)
    assert browser.evaluate(SHEET_ID) == "harbor#7" and browser.evaluate(SHEET_LINK) == HOME_WEB + "/items/7"
    close(browser)
    tap(browser, "pier#s7")
    wait_open(browser)
    assert wait_for(browser, f"{SHEET_TITLE} === 'Dev board seven'", 10.0), browser.evaluate(SHEET_TITLE)
    assert browser.evaluate(SHEET_ID) == "pier#s7" and browser.evaluate(SHEET_LINK) == DEV_WEB + "/items/s7"
    assert asked(world["home"]) == ["/client/items/7"] and asked(world["dev"]) == ["/client/items/s7"]
    close(browser)


def test_a_line_of_a_board_sala_does_not_know_is_a_plain_label_and_asks_nothing(world, served, browser, monkeypatch):  # noqa: F811
    open_strip(browser, served, monkeypatch)
    n = browser.evaluate("""[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].filter((r) => r.textContent.includes('other#s7')).map((r) => [r.querySelectorAll('button.v3-title, a').length, r.textContent.includes('Stranger line')])""")
    assert n == [[0, True]], n
    time.sleep(0.3)
    assert not sheet_open(browser) and asked(world["home"]) == [] and asked(world["dev"]) == []


def test_a_letter_id_of_this_board_opens_that_exact_item_not_the_item_of_its_digits(world, served, browser, monkeypatch):  # noqa: F811
    world["home"].items["s9"] = {"title": "Home letter nine"}
    world["home"].items["9"] = {"title": "Home number nine"}
    world["dev"].items["s9"] = {"title": "Dev letter nine"}
    open_strip(browser, served, monkeypatch)
    tap(browser, "s9")
    wait_open(browser)
    assert wait_for(browser, f"{SHEET_TITLE} === 'Home letter nine'", 10.0), browser.evaluate(SHEET_TITLE)
    assert browser.evaluate(SHEET_TITLE) == "Home letter nine", browser.evaluate(SHEET_TITLE)
    assert browser.evaluate(SHEET_ID) == "s9" and browser.evaluate(SHEET_LINK) == HOME_WEB + "/items/s9"
    assert asked(world["home"]) == ["/client/items/s9"] and asked(world["dev"]) == []
    close(browser)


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


def test_a_done_line_of_a_letter_id_is_drawn_in_no_list_and_opens_nothing_while_its_item_still_resolves_to_the_home_board(world, served, browser, monkeypatch):  # noqa: F811
    three_items(world)
    now = int(time.time())
    done = CP.with_item({"text": "Finished line", "at": now - 900, "done": now - 600, "link": "https://result.example.test/r", "item": "s9"},
                        {"s9": HOME_WEB + "/items/s9"}, HOME_WEB)
    assert done["item"]["ref"] == "s9" and done["item"]["home"] is True     # the server still resolves its item (a line leaves the panel, not the board)
    open_v3(browser, served, monkeypatch, DESKTOP, doc=api_chat(waiting=[], motion=[], mine=[done]))
    time.sleep(0.5)
    assert browser.evaluate("document.getElementById('chat-strip').textContent.includes('Finished line') || !!document.querySelector('#chat-strip [data-id=\"s9\"]')") is False
    assert not sheet_open(browser) and asked(world["home"]) == [] and asked(world["dev"]) == []


def test_a_row_of_the_first_list_with_a_letter_id_opens_that_exact_item(world, served, browser, monkeypatch):  # noqa: F811
    three_items(world)
    open_v3(browser, served, monkeypatch, DESKTOP, doc=api_chat(waiting=[{"id": "s9", "subject": "Waiting line", "url": HOME_WEB + "/items/s9"}], motion=[], mine=[]))
    opens_home_letter_nine(world, browser)
