"""The Board link in the bar (static/v3-bar.css #v3-board, app.py _page, config.board_url).

Held: with SALA_BOARD_URL empty the page's bytes are the page without the link and its markers; with an https address set the link is in the page once,
with that address (escaped), opens in the same tab and has no title (no hover-only tip); an address that is not http or https, or has a space, counts as
unset; the label is in both string files; the setting is read on each request. All addresses are invented (example.test)."""

from __future__ import annotations

import re

import pytest

from sala_web import config as C
from helpers_v3_shell import app_client, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

BOARD = "https://board.example.test"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    return app_client(tmp_path)


def link(page: str):
    return re.findall(r'<a id="v3-board"[^>]*>.*?</a>', page, flags=re.S)


@pytest.mark.parametrize("path", ["/", "/overview", "/new"])
def test_off_by_default_the_page_has_no_link_and_no_marker(client, path):
    page = client.get(path).text
    assert "v3-board" not in page and "board-->" not in page and "{{boardUrl}}" not in page
    assert '<div id="v3-bar-end" class="v3-bar-end"></div>' in page


def test_on_the_link_is_in_the_bar_once_with_the_address_in_the_same_tab(client, monkeypatch):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD + "/")
    page = client.get("/").text
    [a] = link(page)
    assert f'href="{BOARD}"' in a and "target" not in a and "title" not in a and ">Board<" in a
    assert page.index('id="v3-bar-end"') < page.index('id="v3-board"') < page.index("</div></div>", page.index('id="v3-board"'))
    assert "board-->" not in page


def test_the_page_is_unchanged_but_for_the_link(client, monkeypatch):
    off = client.get("/").text
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    on = client.get("/").text
    assert on.replace(link(on)[0], "") == off


def test_the_address_is_escaped(client, monkeypatch):
    monkeypatch.setenv("SALA_BOARD_URL", 'https://board.example.test/a"b&c')
    [a] = link(client.get("/").text)
    assert 'href="https://board.example.test/a&quot;b&amp;c"' in a


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "board.example.test", "//board.example.test", "https://", "https://a b.example.test", "ftp://board.example.test"])
def test_an_address_that_is_not_http_or_https_is_off(client, monkeypatch, bad):
    monkeypatch.setenv("SALA_BOARD_URL", bad)
    assert C.board_url() == ""
    assert "v3-board" not in client.get("/").text


def test_the_setting_is_read_from_the_config_file_and_on_each_request(client, monkeypatch, tmp_path):
    cfg = tmp_path / "config"
    cfg.write_text(f"SALA_BOARD_URL={BOARD}  # the board\n")
    monkeypatch.setenv("SALA_CONFIG", str(cfg))
    assert "v3-board" in client.get("/").text
    cfg.write_text("")
    assert "v3-board" not in client.get("/").text


def test_the_label_is_in_both_string_files():
    for name, word in (("i18n-en.js", '"Board"'), ("i18n-ko.js", '"\\ubcf4\\ub4dc"')):
        text = (C.Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static" / name).read_text(encoding="utf-8")
        assert f'"v3.bar.board": {word},' in text


def test_the_link_is_in_the_page_at_the_app_door_too(client, monkeypatch):
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    for headers in ({}, {"X-Sala-Door": "app"}):
        r = client.get("/", headers=headers)
        assert r.status_code == 200
        [a] = link(r.text)
        assert f'href="{BOARD}"' in a


def test_the_page_names_the_origins_its_board_links_may_be_paths_of_and_the_rail_script_writes_no_address_of_its_own(client, monkeypatch):
    """The board's address stays in the page as configured, with the origins on which a link is made a path (data-origins: the board's own and SALA_BOARD_ORIGINS);
    the rail script holds no absolute address, so every board link it draws comes from that anchor."""
    from pathlib import Path
    monkeypatch.setenv("SALA_BOARD_URL", BOARD + "/home")
    monkeypatch.setenv("SALA_BOARD_ORIGINS", "https://app.example.test, javascript:x, http://relay.example.test:8080")
    [a] = link(client.get("/").text)
    assert f'href="{BOARD}/home"' in a and 'data-origins="https://board.example.test https://app.example.test http://relay.example.test:8080"' in a, a
    rail = (Path(C.__file__).parent / "static" / "v3-rail.js").read_text()
    assert not re.search(r"https?://", re.sub(r"/\*.*?\*/", "", rail, flags=re.S)), "v3-rail.js names an absolute address"
