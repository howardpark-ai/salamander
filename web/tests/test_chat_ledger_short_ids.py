"""A request row's item is the id as the person typed it (`a7`, `b7`), the board's feed names it `amber#7`: the two are one item (itemref.resolve), so a finished item
closes its rows (chatledger.sync_items), a delivery that names it answers them, and the panel draws no second row for it. Made-up boards and words."""

from __future__ import annotations

from zoneinfo import ZoneInfo

import pytest

from sala_web import chatledger as LG
from sala_web import itemref as IR
from sala_web import panelrows as PR
from test_chat_ledger import MIN, NOW, SESSION, ZONE, delivery, item, opened, prompt, rec, state


@pytest.fixture(autouse=True)
def _boards_file(monkeypatch, tmp_path):
    """The boards that own the letters the tests type (`a7`, `b7`, `c7`): a bare letter id links only when a board owns its letter."""
    f = tmp_path / "boards.toml"
    f.write_text("".join(f'[boards.{n}]\nurl = "https://{n}.example.test"\n' for n in ("amber", "birch", "cedar")))
    monkeypatch.setenv("SALA_WEB_BOARDS", str(f))


def row_typed(root, text: str) -> None:
    LG.open_web(root, "ab12", text, NOW, SESSION, ZONE)
    assert [r["item"] for r in LG.open_rows(root, NOW + MIN, ZONE)] == [text.split()[-1].lower()]


@pytest.mark.parametrize("typed, feed", [("a7", "amber#7"), ("b7", "birch#7"), ("c7", "cedar#7"),
                                         ("amber#s7", "amber#7"), ("amber#7", "amber#s7")])
def test_a_finished_item_closes_the_row_whichever_form_each_side_uses(tmp_path, typed, feed):
    row_typed(tmp_path, "please look at " + typed)
    assert LG.sync_items(tmp_path, [], [], [item(feed, "m-1f2e3d4c", "done")], NOW + 5 * MIN, ZONE) == 1
    assert state(tmp_path, NOW + 6 * MIN) == {"o:ab12": ("closed", "item_done")}


def test_an_open_item_leaves_the_row_and_another_boards_item_of_the_same_number_does_not_close_it(tmp_path):
    row_typed(tmp_path, "please look at a7")
    assert LG.sync_items(tmp_path, [], [], [item("amber#7", "m-1", "open"), item("birch#7", "m-2", "done")], NOW + 5 * MIN, ZONE) == 0
    assert state(tmp_path, NOW + 6 * MIN) == {"o:ab12": ("open", "")}


def test_two_boards_that_fit_one_letter_close_nothing(tmp_path):
    row_typed(tmp_path, "please look at a7")
    assert LG.sync_items(tmp_path, [], [], [item("amber#7", "m-1", "done"), item("acorn#7", "m-2", "done")], NOW + 5 * MIN, ZONE) == 0


def test_a_listed_letter_names_its_board(tmp_path, monkeypatch):
    f = tmp_path / "boards.toml"
    f.write_text('[boards.pier]\nurl = "https://pier.example.test"\nletters = ["x"]\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(f))
    assert IR.resolve("x7", {"pier#7", "birch#7"}) == "pier#7"


def test_the_panel_ties_a_short_row_to_its_item_and_draws_no_second_row_for_an_answered_one():
    row = {"id": "o:ab12", "aliases": [], "pts": NOW, "item": "a7", "t": "made up words", "session": SESSION}
    items = [{"id": "amber#7", "state": "open", "title": "a made up item", "message_id": "", "phase": "agents", "url": "", "mover": "", "progress": "", "asked_at": None, "done_at": None, "progress_at": None}]
    got = PR.compute([], [], items, [row], {}, frozenset())
    assert [r.get("item", {}).get("id") for r in got] == ["amber#7"]       # the item's row stands in for the request row: one row
    assert PR.compute([], [], items, [], {}, frozenset({"a7"})) == []             # the answer reached the person: no row of the item's own
    assert PR.compute([], [], [{**items[0], "state": "done"}], [row], {}, frozenset()) == []


def test_a_delivery_that_names_the_item_answers_a_short_row(tmp_path):
    row_typed(tmp_path, "please look at a7")
    d = delivery("r1", NOW + 2 * MIN)
    d["text"] = "amber#7 is filed"
    rec(tmp_path, d)
    assert [r["id"] for r in LG.open_rows(tmp_path, NOW + 3 * MIN, ZONE)] == ["o:ab12"]
    assert LG.answers(LG._record(tmp_path, NOW + 3 * MIN, ZONE), LG.open_rows(tmp_path, NOW + 3 * MIN, ZONE)) == {"d:r1": ["o:ab12"]}
