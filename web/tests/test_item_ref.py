"""An item reference carries its board (itemref.py), server side: the parser, where each form is read, and what the item route and the strip's rows do with it.

The defect: a line added with `--item pier#s7` showed number 7 and opened the item view of the home board's item 7, under the other board's label,
because the strip, the item route and the cache all went by the number alone. Held here, against two stand-ins for two boards' client APIs
(fake_stackshot.py, each with its own token) and a boards file (SALA_WEB_BOARDS):
  - the parser reads every form (`7`, `s7`, `harbor#7`, the older home name, `pier#s7`, any case of a name) once, into board, letter and number, and refuses
    a malformed one (no number, a leading zero, white space, a second `#`, ten digits, a non-ASCII digit, a non-text) so that nothing is asked;
  - each form is routed: a plain number and a home name to the home board, a listed board's name to that board, a bare letter id to the board that lists
    its letter, a letter id of an unlisted board to none; each route has a cache key of board and id, which no two boards share;
  - GET /api/v3/item/7 and GET /api/v3/item/7?ref=pier%23s7 answer their own boards' items (own title) from their own board, with that board's token, and
    ask the other board nothing; the same number on both boards is two items; a copy is kept per board;
  - a reference of a board that is not listed, or a letter id nobody lists, is a 404 with no request to any board (never another board's item); a
    malformed reference, or one whose number is not the key, is a 400 with none; with no `ref` the route is the one it was;
  - the strip's rows (chatpage.with_item): a reference of a listed board gets that board's own page address and `ref`; one of an unlisted board gets
    no address and no `ref` (a plain label); an item of the home board is as it was. All names are invented."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import chatpage as CP
from sala_web import itemref as IR
from sala_web.app import create_app
from sala_web.config import Settings

OLD = "board" + "#7"      # the home board's older name for item 7, spelled in two pieces
HOME_WEB = "https://home.example.test/harbor"
DEV_WEB = "https://dev.example.test/pier"


# ── the parser ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, board, letter, number", [
    ("7", "", "", 7), ("4417", "", "", 4417), ("999999999", "", "", 999999999),
    ("s7", "", "s", 7), ("harbor#7", "harbor", "", 7), (OLD, "board", "", 7),
    ("pier#s7", "pier", "s", 7), ("Harbor#12", "harbor", "", 12), ("pier-two_2#s300", "pier-two_2", "s", 300),
])
def test_every_accepted_form_is_read_once_into_board_letter_and_number(text, board, letter, number):
    r = IR.parse(text)
    assert r == IR.Ref(board, letter, number) and r.shown == (f"{board}#" if board else "") + f"{letter}{number}"


@pytest.mark.parametrize("text", ["", "0", "007", "s", "s0", "#7", "harbor#", "harbor#0", "7#", "a b", " 7", "7 ", "7\n", "1" * 10, "S7", "ss7", "x#y7z",
                                  "harbor##7", "my yard#7", "my/yard#7", "-x#7", "1x#7", "７", "harbor#７", "../7", "7;8", "7.5", None, 7, ["7"], b"7"])
def test_a_malformed_reference_is_refused(text):
    assert IR.parse(text) is None


# ── two boards ───────────────────────────────────────────────────────────────
@pytest.fixture
def world(tmp_path, monkeypatch):
    home, dev = FakeStackshot(tmp_path / "home-cfg"), FakeStackshot(tmp_path / "dev-cfg")
    boards = tmp_path / "boards.toml"
    boards.write_text(f'[boards.pier]\nurl_file = "{dev.url_file}"\ntoken_file = "{dev.token_file}"\nweb = "{DEV_WEB}"\nletters = ["s"]\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(home.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(home.url_file))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    claude = tmp_path / "boards-claude"      # not the one the `served` fixture makes
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "boards.sock", state_dir=tmp_path / "boards-state", claude_dir=claude,
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    home.items["7"] = {"key": "harbor#7", "title": "Home board seven", "state": "your-move"}
    dev.items["s7"] = {"key": "pier#s7", "title": "Dev board seven", "state": "agents"}
    dev.items["pier#7"] = {"key": "pier#7", "title": "Dev board numbered seven", "state": "agents"}
    home.items["harbor#7"] = {"key": "harbor#7", "title": "Home board named seven", "state": "your-move"}
    try:
        yield {"client": TestClient(app), "home": home, "dev": dev, "boards": boards, "app": app}
    finally:
        home.close()
        dev.close()


def asked(ss: FakeStackshot) -> list[str]:
    return [r["path"] for r in ss.requests if r["path"].startswith("/client/items/")]


def get(w, key: str, ref: str | None = None):
    return w["client"].get(f"/api/v3/item/{key}" + (f"?ref={ref}" if ref is not None else ""))


def test_each_form_is_routed_to_its_board_and_no_two_boards_share_a_cache_key(world):
    b = IR.boards(HOME_WEB)
    rt = {t: b.route(IR.parse(t)) for t in ("7", "harbor#7", OLD, "s7", "pier#s7", "pier#7", "other#s7", "other#7")}
    assert rt["other#s7"] is None
    assert [(r.board.name if r.board else "", r.id) for r in (rt[t] for t in ("7", "harbor#7", OLD))] == [("", "7"), ("", "harbor#7"), ("", OLD)]
    assert [(r.board.name, r.id) for r in (rt[t] for t in ("s7", "pier#s7", "pier#7"))] == [("pier", "s7"), ("pier", "s7"), ("pier", "pier#7")]
    assert (rt["other#7"].board, rt["other#7"].id) == (None, "other#7")      # the home board is asked by that name and refuses a name that is not its own
    assert rt["7"].key != rt["s7"].key and rt["7"].key != rt["pier#7"].key and rt["s7"].key == rt["pier#s7"].key
    assert rt["7"].page_url() == HOME_WEB + "/items/7" and rt["pier#s7"].page_url() == DEV_WEB + "/items/s7" and rt["pier#7"].page_url() == DEV_WEB + "/items/7"


def test_the_same_number_on_two_boards_opens_each_boards_own_item(world):
    h = get(world, "7")
    d = get(world, "7", "pier%23s7")
    assert (h.status_code, h.json()["title"]) == (200, "Home board seven")
    assert (d.status_code, d.json()["title"], d.json()["key"]) == (200, "Dev board seven", "pier#s7")
    assert asked(world["home"]) == ["/client/items/7"] and asked(world["dev"]) == ["/client/items/s7"]


def test_a_copy_is_kept_per_board_and_never_shared(world):
    for _ in range(3):
        assert get(world, "7").json()["title"] == "Home board seven"
        assert get(world, "7", "pier%23s7").json()["title"] == "Dev board seven"
        assert get(world, "7", "pier%237").json()["title"] == "Dev board numbered seven"
        assert get(world, "7", "harbor%237").json()["title"] == "Home board named seven"
    assert asked(world["home"]) == ["/client/items/7", "/client/items/harbor%237"] and asked(world["dev"]) == ["/client/items/s7", "/client/items/pier%237"]


def test_a_board_is_read_with_its_own_token_only(world):
    world["dev"].token, world["home"].token = world["home"].token, world["dev"].token     # each fake now refuses the token the other one's files hold
    assert get(world, "7").status_code == 502 and get(world, "7", "pier%23s7").status_code == 502


def test_a_reference_no_listed_board_owns_is_a_404_and_asks_nothing(world):
    for ref in ("other%23s7", "x%23s7"):
        r = get(world, "7", ref)
        assert r.status_code == 404 and r.json() == {"ok": False, "error": "That item was not found on this board."}, ref
    world["boards"].write_text("")                    # no board listed: a bare letter id is nobody's
    r = get(world, "7", "s7")
    assert r.status_code == 404 and r.json()["ok"] is False
    assert asked(world["home"]) == [] and asked(world["dev"]) == []


def test_a_board_that_is_not_the_home_board_answers_404_for_its_own_missing_item(world):
    r = get(world, "8", "pier%23s8")
    assert r.status_code == 404 and r.json() == {"ok": False, "error": "That item was not found on this board."}
    assert asked(world["dev"]) == ["/client/items/s8"] and asked(world["home"]) == []
    assert get(world, "8", "other%238").status_code == 404 and asked(world["home"]) == ["/client/items/other%238"]     # the home board's own refusal


@pytest.mark.parametrize("key, ref", [("7", "7x"), ("7", "pier%23"), ("7", "0"), ("7", "pier%23s8"), ("8", "7"), ("7", "a%20b"), ("7", ""), ("7", "1" * 10),
                                       ("7", "pier%23%23s7"), ("7", "%2e%2e%2f7")])
def test_a_malformed_reference_or_one_with_another_number_is_400_and_asks_nothing(world, key, ref):
    r = get(world, key, ref)
    assert r.status_code == 400 and r.json() == {"ok": False, "error": "The item reference is not valid."}, (key, ref)
    assert asked(world["home"]) == [] and asked(world["dev"]) == []


def test_without_a_reference_the_route_is_the_one_it_was(world):
    r = get(world, "7")
    assert r.status_code == 200 and r.json()["title"] == "Home board seven" and asked(world["home"]) == ["/client/items/7"] and asked(world["dev"]) == []


def test_the_boards_file_is_read_again_when_it_changes_and_a_bad_file_lists_no_board(world):
    assert get(world, "7", "pier%23s7").status_code == 200
    world["boards"].write_text("[boards\nnot toml")
    assert get(world, "7", "pier%23s7").status_code == 404
    assert IR.other_boards(world["boards"].parent / "none.toml") == {}


# ── the strip's rows ─────────────────────────────────────────────────────────
def test_a_line_of_another_board_carries_that_boards_page_and_its_reference(world):
    rows = {x: CP.with_item({"text": "t", "at": 1, "item": x}, {}, HOME_WEB).get("item") for x in ("7", "harbor#7", "pier#s7", "pier#7", "other#s7", "s7")}
    assert rows["pier#s7"] == {"id": "pier#s7", "url": DEV_WEB + "/items/s7", "ref": "pier#s7"}
    assert rows["pier#7"] == {"id": "pier#7", "url": DEV_WEB + "/items/7", "ref": "pier#7"}
    assert rows["s7"] == {"id": "s7", "url": DEV_WEB + "/items/s7", "ref": "s7"}
    assert rows["7"] == {"id": OLD, "url": HOME_WEB + "/items/7"} and rows["harbor#7"] == {"id": "harbor#7", "url": HOME_WEB + "/items/7"}
    assert rows["other#s7"] == {"id": "other#s7", "url": ""}      # no board sala reads: a plain label, no link to a page of the wrong board


def test_a_letter_id_the_home_lists_know_carries_a_home_reference_not_its_digits(world):
    row = CP.with_item({"text": "t", "at": 1, "item": "s9"}, {"s9": HOME_WEB + "/items/s9"}, HOME_WEB)["item"]
    assert row == {"id": "s9", "url": HOME_WEB + "/items/s9", "ref": "s9", "home": True}
    assert CP.with_item({"text": "t", "at": 1, "item": "harbor#9"}, {"harbor#9": HOME_WEB + "/items/9"}, HOME_WEB)["item"] == {"id": "harbor#9", "url": HOME_WEB + "/items/9"}


def test_the_home_mark_reads_the_exact_letter_id_on_this_board_though_a_listed_board_owns_the_letter(world):
    world["home"].items["s9"] = {"title": "Home letter nine"}
    world["home"].items["9"] = {"title": "Home number nine"}
    world["dev"].items["s9"] = {"title": "Dev letter nine"}
    assert get(world, "9", "s9&home=1").json()["title"] == "Home letter nine"
    assert get(world, "9", "s9").json()["title"] == "Dev letter nine"          # no home mark: the board that lists the letter
    assert get(world, "9").json()["title"] == "Home number nine"
    assert get(world, "9", "pier%23s9&home=1").json()["title"] == "Dev letter nine"     # the mark is for a plain letter id only
    assert asked(world["home"]) == ["/client/items/s9", "/client/items/9"] and asked(world["dev"]) == ["/client/items/s9"]
