"""The same item number on two boards, on the paths that take an item id or build an address: each resolves to its own board.

A home item 444 ("Home 444") and a dev item 444 ("Dev 444", known to its board as both `g444` and the older `s444`). Two stand-ins for the boards'
client APIs (fake_stackshot.py) and a boards file listing the dev board, as in test_same_number_item_refs.py; every name is invented. Held here:
  - GET /api/spawn/item: `demo-dev#444` and its letter form `demo-dev#s444` ask the dev board (with its own token) and answer the dev item;
    `demo#444` asks the home board (a plain `444` is refused, as before: the form only takes a shown id); the other board sees no request; a letter form of an unlisted board is refused;
  - POST /api/spawn takes the letter form of a board's item as the side conversation's --item;
  - a done line's link on another board's address is not opened in the home board's item sheet by its number (motion.board_item);
  - GET /mockup/<board>/<n> forwards a listed board's canvas to that board's own web address, and a plain /mockup/<n> still goes to the forward base;
  - GET /api/v3/item/<n>?ref=... answers an item of a listed board with that board's name in `board` (what the sheet's canvas cards build their address from)
    and an item of the home board with no such key.
"""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import motion as MO
from sala_web import spawn as SP
from sala_web.app import create_app
from sala_web.config import Settings

HOME_WEB = "https://home.example.test/harbor"
DEV_WEB = "https://dev.example.test"
SAME_HOST_DEV = "https://home.example.test/harbor/dev"


def facts(shown: str, project: str) -> dict:
    return {"status": "open", "shown": shown, "owner": "demo-builder", "mine": False, "agent": False, "project": project}


@pytest.fixture
def two(tmp_path, monkeypatch):
    home, dev = FakeStackshot(tmp_path / "home-cfg"), FakeStackshot(tmp_path / "dev-cfg")
    boards = tmp_path / "boards.toml"
    boards.write_text(f'[boards.demo-dev]\nurl_file = "{dev.url_file}"\ntoken_file = "{dev.token_file}"\nweb = "{DEV_WEB}"\nletters = ["s"]\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_TOKEN", str(home.token_file))
    monkeypatch.setenv("SALA_WEB_STACKSHOT_URL", str(home.url_file))
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv("STACKSHOT_URL", raising=False)
    monkeypatch.setenv("SALA_CANVAS_FORWARD", "on")
    monkeypatch.setenv("SALA_CANVAS_FORWARD_URL", "https://home.example.test")
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    home.item_facts = {"g444": facts("demo#444", "projects/home-project")}
    dev.item_facts = {"g444": facts("demo-dev#444", "projects/dev-project"), "s444": facts("demo-dev#s444", "projects/dev-project")}
    try:
        yield {"client": TestClient(app), "home": home, "dev": dev}
    finally:
        home.close()
        dev.close()


def asked(ss: FakeStackshot) -> list[str]:
    return [r["query"]["ids"] for r in ss.requests if r["path"] == "/client/item-facts"]


@pytest.mark.parametrize("item,ask", [("demo-dev#444", "g444"), ("demo-dev#s444", "s444"), ("Demo-Dev#444", "g444")])
def test_spawn_item_of_a_dev_form_asks_the_dev_board_and_answers_its_item(two, item, ask):
    r = two["client"].get("/api/spawn/item", params={"id": item})
    assert r.status_code == 200, r.text
    assert r.json()["project"] == "projects/dev-project" and r.json()["item"].lower().startswith("demo-dev#")
    assert asked(two["dev"]) == [ask]
    assert asked(two["home"]) == []


@pytest.mark.parametrize("item", ["demo#444"])
def test_spawn_item_of_a_home_form_asks_the_home_board_and_answers_its_item(two, item):
    r = two["client"].get("/api/spawn/item", params={"id": item})
    assert r.status_code == 200, r.text
    assert r.json()["project"] == "projects/home-project"
    assert asked(two["home"]) == ["g444"]
    assert asked(two["dev"]) == []


def test_spawn_item_of_a_plain_number_is_refused_before_any_board_is_asked(two):
    assert two["client"].get("/api/spawn/item", params={"id": "444"}).status_code == 400
    assert asked(two["home"]) == [] and asked(two["dev"]) == []


def test_spawn_item_of_a_bare_letter_id_stays_on_the_home_board_and_an_unlisted_letter_form_is_refused(two):
    two["home"].item_facts["s9"] = facts("s9", "projects/home-project")
    r = two["client"].get("/api/spawn/item", params={"id": "s9"})
    assert r.status_code == 200 and r.json()["project"] == "projects/home-project" and asked(two["home"]) == ["s9"] and asked(two["dev"]) == []
    r = two["client"].get("/api/spawn/item", params={"id": "other-board#s444"})
    assert r.status_code == 404 and asked(two["home"]) == ["s9"] and asked(two["dev"]) == []
    assert two["client"].get("/api/spawn/item", params={"id": "demo-dev#sx"}).status_code == 400


def test_spawn_item_of_a_dev_item_the_dev_board_does_not_know_is_not_the_home_item_of_that_number(two):
    two["dev"].item_facts.clear()
    r = two["client"].get("/api/spawn/item", params={"id": "demo-dev#444"})
    assert r.status_code == 404, r.text
    assert asked(two["home"]) == []


@pytest.mark.parametrize("item", ["demo-dev#444", "demo-dev#s444", "demo#444", "s9"])
def test_the_side_conversation_takes_the_item_as_written_for_the_cli(item):
    body = {"side": True, "project": "projects/demo", "item": item}
    req = SP.validate(body, ["projects"], [])
    assert not isinstance(req, tuple), req
    assert req.item == item


@pytest.mark.parametrize("link,num", [
    (HOME_WEB + "/items/444", "444"),
    ("https://home.example.test" + "/items/444", "444"),
    (DEV_WEB + "/items/444", None),                      # another host: not the home board's sheet (it was never opened there)
    (SAME_HOST_DEV + "/items/444", None),                # the same host, the dev board's path: the home sheet would read the home item 444
])
def test_a_done_links_item_sheet_number_is_the_home_boards_only(two, monkeypatch, tmp_path, link, num):
    boards = tmp_path / "boards2.toml"
    boards.write_text(f'[boards.demo-dev]\nweb = "{SAME_HOST_DEV}"\n[boards.far-dev]\nweb = "{DEV_WEB}"\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    assert MO.board_item(link, HOME_WEB) == num


@pytest.mark.parametrize("path,target", [
    ("/mockup/12", "https://home.example.test/canvas/12"),
    ("/mockup/demo-dev/12", "https://dev.example.test/canvas/12"),
    ("/mockup/Demo-Dev/12", "https://dev.example.test/canvas/12"),
])
def test_the_canvas_forward_goes_to_the_board_the_address_names(two, path, target):
    r = two["client"].get(path, follow_redirects=False)
    assert (r.status_code, r.headers.get("location")) == (302, target), r.text


@pytest.mark.parametrize("path", ["/mockup/other-board/12", "/mockup/demo-dev/", "/mockup/demo-dev/1/2", "/mockup/demo-dev/x", "/mockup/../12"])
def test_the_canvas_forward_of_an_unlisted_board_or_a_bad_number_is_a_404(two, path):
    assert two["client"].get(path, follow_redirects=False).status_code == 404


@pytest.mark.parametrize("ref,query,want", [
    ("demo-dev#444", "", "demo-dev"),
    ("demo-dev#s444", "", "demo-dev"),
    ("s444", "", "demo-dev"),            # a letter the boards file gives to the dev board
    ("demo#444", "", ""),
    (None, "", ""),
    ("s444", "&home=1", ""),             # an id the home board itself lists
])
def test_the_item_answer_names_the_board_of_another_boards_item_so_its_canvas_card_keeps_it(two, ref, query, want):
    body = {"key": "444", "title": "Item 444", "canvases": [{"number": 12, "title": "c", "url": ""}]}
    for k in ("444", "demo#444", "s444"):
        two["home"].items[k] = body
    for k in ("demo-dev#444", "s444"):
        two["dev"].items[k] = body
    url = "/api/v3/item/444" + ("" if ref is None else "?ref=" + ref.replace("#", "%23") + query)
    got = two["client"].get(url)
    assert got.status_code == 200, got.text
    assert got.json().get("board", "") == want
    assert ("board" in got.json()) == bool(want)      # the home board's answer is the eleven fields as before
    if want:      # the card's address, mockup/<board>/<n>, is the one sala forwards to that board's own canvas
        r = two["client"].get(f"/mockup/{got.json()['board']}/12", follow_redirects=False)
        assert (r.status_code, r.headers.get("location")) == (302, "https://dev.example.test/canvas/12")


def test_a_copy_from_memory_and_a_stale_copy_of_another_boards_item_name_its_board_too(two):
    clock = [1000.0]
    two["client"].app.state.item_reader._now = lambda: clock[0]
    two["dev"].items["demo-dev#444"] = {"key": "444", "title": "Dev 444"}
    url = "/api/v3/item/444?ref=demo-dev%23444"
    assert two["client"].get(url).json()["board"] == "demo-dev"
    clock[0] += 1
    assert two["client"].get(url).json()["board"] == "demo-dev"      # from memory: one request only
    assert len([r for r in two["dev"].requests if r["path"].startswith("/client/items/")]) == 1
    clock[0] += 60
    two["dev"].item_reply = (500, {"error": "down"})
    got = two["client"].get(url).json()
    assert got["stale"] is True and got["board"] == "demo-dev"
