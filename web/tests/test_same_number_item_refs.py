"""The same item number on two boards, in every form a line can store it: which board the strip row, the item sheet's read and the sheet's link name.

The case: a home item 77 ("Home 77") and a dev item 77 ("Dev 77"), where the dev board numbers its items both `s77` (today) and `77` (after
its letter is dropped). A line stored with `--item` is kept as given (motion.py), and what each stored form opens must be that form's board, never the
other board's item of the same digits. Held, against two stand-ins for the boards' client APIs (fake_stackshot.py) and a boards file, by the real app:
  - the strip's row (chatpage.with_item) of each stored form (`demo-dev#s77`, `s77`, `demo-dev#77`, `demo#77`, and a bare `77`, which is the home board by
    design: a bare number is the home board's item, in its older `board` form) names the right board's page address and carries the reference the sheet reads by;
  - the sheet's read (GET /api/v3/item/77?ref=...) with the reference the row carries answers that board's own item, and the other board's stand-in sees no request;
  - the sheet's "Open on the board" address (the row's url, and the route's page address) is under the matching board's web address;
  - a line of a dev reference whose `ref` is not passed to the sheet is read on the home board (the documented fallback: the number alone is the home board's), and
    the page address built from the home web address alone drops the board name (`demo-dev#77` is `/items/77`); both are written down here, not changed.
All names are invented (`demo` is the home board, `demo-dev` the other one)."""

from __future__ import annotations

import urllib.parse

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import board as B
from sala_web import chatpage as CP
from sala_web import itemref as IR
from sala_web.app import create_app
from sala_web.config import Settings

HOME_WEB = "https://home.example.test/harbor"
DEV_WEB = "https://dev.example.test/pier"

# stored form -> (which board, the id the sheet's read asks that board for, the page address's last part, the reference the row carries (None: none))
FORMS = {
    "demo-dev#s77": ("dev", "s77", "s77", "demo-dev#s77"),
    "s77": ("dev", "s77", "s77", "s77"),
    "demo-dev#77": ("dev", "demo-dev#77", "77", "demo-dev#77"),
    "demo#77": ("home", "77", "77", None),      # the row carries no reference, so the sheet reads the number on the home board
    "77": ("home", "77", "77", None),      # a bare number is the home board's, by design (shown in the older `board` form)
}
WEB = {"home": HOME_WEB, "dev": DEV_WEB}
TITLE = {"home": "Home 77", "dev": "Dev 77"}


@pytest.fixture
def two(tmp_path, monkeypatch):
    home, dev = FakeStackshot(tmp_path / "home-cfg"), FakeStackshot(tmp_path / "dev-cfg")
    boards = tmp_path / "boards.toml"
    boards.write_text(f'[boards.demo-dev]\nurl_file = "{dev.url_file}"\ntoken_file = "{dev.token_file}"\nweb = "{DEV_WEB}"\nletters = ["s"]\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(home.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(home.url_file))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    claude = tmp_path / "same-claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "same.sock", state_dir=tmp_path / "same-state", claude_dir=claude,
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    for k in ("77", "demo#77"):
        home.items[k] = {"key": "demo#77", "title": "Home 77", "state": "your-move"}
    for k in ("s77", "demo-dev#77"):
        dev.items[k] = {"key": "demo-dev#77", "title": "Dev 77", "state": "agents"}
    try:
        yield {"client": TestClient(app), "home": home, "dev": dev, "boards": boards}
    finally:
        home.close()
        dev.close()


def asked(ss: FakeStackshot) -> list[str]:
    return [r["path"] for r in ss.requests if r["path"].startswith("/client/items/")]


def read(w, ref: str | None):
    q = "" if ref is None else "?ref=" + urllib.parse.quote(ref, safe="")
    return w["client"].get("/api/v3/item/77" + q)


def row(form: str) -> dict:
    return CP.with_item({"text": "t", "at": 1, "item": form}, {}, HOME_WEB)["item"]


@pytest.mark.parametrize("form", FORMS)
def test_the_strip_row_of_each_stored_form_names_its_boards_page_and_reference(two, form):
    which, _id, page, ref = FORMS[form]
    r = row(form)
    assert r["url"] == f"{WEB[which]}/items/{page}", r
    assert r.get("ref") == ref, r
    assert ("ref" in r) == (which == "dev")      # the home board's rows carry no reference: the sheet reads the number there


@pytest.mark.parametrize("form", FORMS)
def test_the_sheet_reads_the_item_of_the_matching_board_and_the_other_board_sees_no_request(two, form):
    which, ask, _page, _ref = FORMS[form]
    r = row(form)
    got = read(two, r.get("ref"))          # the sheet passes the row's reference on (bare 77: none)
    assert (got.status_code, got.json()["title"]) == (200, TITLE[which]), got.text
    other = "dev" if which == "home" else "home"
    assert asked(two[which]) == ["/client/items/" + urllib.parse.quote(ask, safe="")]
    assert asked(two[other]) == []


@pytest.mark.parametrize("form", FORMS)
def test_the_route_links_each_form_under_the_matching_boards_web_address(two, form):
    which, _id, page, _ref = FORMS[form]
    ref = IR.parse(B.shown_id(form))
    route = IR.boards(HOME_WEB).route(ref)
    assert route is not None and route.page_url() == f"{WEB[which]}/items/{page}"
    assert (route.board.name if route.board else "home") == ("demo-dev" if which == "dev" else "home")


def test_the_same_digits_on_both_boards_are_two_items_and_a_bare_77_is_the_home_board(two):
    titles = {f: read(two, row(f).get("ref")).json()["title"] for f in FORMS}
    assert titles == {"demo-dev#s77": "Dev 77", "s77": "Dev 77", "demo-dev#77": "Dev 77", "demo#77": "Home 77", "77": "Home 77"}
    # one read per distinct id on each board (`demo-dev#s77` and `s77` are one dev id, `demo#77` and `77` one home id); the repeats come from the copy
    assert asked(two["home"]) == ["/client/items/77"] and sorted(asked(two["dev"])) == ["/client/items/demo-dev%2377", "/client/items/s77"]


def test_a_dev_line_with_no_reference_passed_to_the_sheet_falls_back_to_the_home_board(two):
    # documented: the sheet reads by the number alone unless it is given the reference (itempanel.ItemReader.read: no ref is the home route; board.item_url:
    # every board name is /items/<number>). The strip always passes the reference of a dev line on, so this is only a page that lost it.
    got = read(two, None)
    assert (got.status_code, got.json()["title"]) == (200, "Home 77")
    assert asked(two["home"]) == ["/client/items/77"] and asked(two["dev"]) == []
    assert B.item_url(HOME_WEB, "demo-dev#77") == HOME_WEB + "/items/77"


def test_a_dev_form_without_the_letter_is_routed_to_the_dev_board_by_its_name():
    # the board name routes it, not the letter: after the dev board drops the `s`, `demo-dev#77` still reads and links the dev board
    boards = IR.Boards({"demo-dev": IR.Board("demo-dev", web=DEV_WEB, letters=("s",))}, HOME_WEB)
    r = boards.route(IR.parse("demo-dev#77"))
    assert r is not None and r.board is not None and r.board.name == "demo-dev" and r.id == "demo-dev#77" and r.page_url() == DEV_WEB + "/items/77"
    assert boards.route(IR.parse("77")).board is None


def test_a_row_with_only_the_board_id_opens_its_own_board_when_the_page_sends_that_id_as_the_reference(two):
    # the page (app.js chatWaitRow) uses a first-list row's id `<board>#<n>` as its reference when the server sent none: a dev card reads the dev board's
    # item, the home board's own card (`demo#77`, its own name) reads the home board's, each on its own board only
    dev = read(two, "demo-dev#77")
    assert (dev.status_code, dev.json()["title"]) == (200, "Dev 77")
    assert asked(two["dev"]) == ["/client/items/demo-dev%2377"] and asked(two["home"]) == []
    home = read(two, "demo#77")
    assert (home.status_code, home.json()["title"]) == (200, "Home 77")
    assert asked(two["home"]) == ["/client/items/demo%2377"] and len(asked(two["dev"])) == 1


FEED = {"sessions": {"chat": {"items": [
    {"id": "demo#77", "subject": "Home 77", "url": HOME_WEB + "/items/77", "waiting": True, "board": "demo"},
    {"id": "demo-dev#77", "subject": "Dev 77", "url": DEV_WEB + "/items/77", "waiting": True, "board": "demo-dev"},
]}}}


def test_the_fallback_list_row_of_another_board_carries_its_id_as_the_reference_and_a_home_row_none(two):
    # the board feed's rows (your_move is None) have the same shape the Your move list's rows have: a row of another board carries `ref` = its id
    got = CP.waiting(FEED)
    assert got == [{"id": "demo#77", "subject": "Home 77", "url": HOME_WEB + "/items/77"},
                   {"id": "demo-dev#77", "subject": "Dev 77", "url": DEV_WEB + "/items/77", "ref": "demo-dev#77"}]


def test_a_known_item_of_another_board_in_the_second_list_carries_the_reference_and_a_home_item_keeps_its_shape(two):
    known = {"demo#77": HOME_WEB + "/items/77", "demo-dev#77": DEV_WEB + "/items/77", "demo-dev#s5": DEV_WEB + "/items/s5", "s9": HOME_WEB + "/items/s9"}
    item = lambda form: CP.with_item({"text": "t", "at": 1, "item": form}, known, HOME_WEB)["item"]
    assert item("demo-dev#77") == {"id": "demo-dev#77", "url": DEV_WEB + "/items/77", "ref": "demo-dev#77"}
    assert item("demo-dev#s5") == {"id": "demo-dev#s5", "url": DEV_WEB + "/items/s5", "ref": "demo-dev#s5"}
    assert item("demo#77") == {"id": "demo#77", "url": HOME_WEB + "/items/77"}
    assert item("s9") == {"id": "s9", "url": HOME_WEB + "/items/s9", "ref": "s9", "home": True}   # a home letter id: unchanged
