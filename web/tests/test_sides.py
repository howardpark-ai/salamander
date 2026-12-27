"""Every route says which side of sala-web answers it, the screens or the sessions (sides.py).

Held, no browser, the route list read from the app itself:
  - every route is declared in sides.SIDES, and every declaration names a route; an undeclared path is the sessions';
  - every SCREEN route answers, by each of its methods, with an empty HOME, no sala and no tmux (a tmux that is run is recorded and fails the test);
  - the board reads answer 200 there once the board's token and address are in that HOME, and nothing else of sala's.
The board is a stand-in; its address is invented (example.test)."""

from __future__ import annotations

import os
import re

import pytest
from starlette.testclient import TestClient

from sala_web import projpick as PP
from sala_web import sides as SD
from sala_web.app import create_app

BOARD_READS = {"/api/v3/item/{key:path}": "/api/v3/item/1", "/api/v3/canvas/{n}": "/api/v3/canvas/1"}
NOT_A_PAGE = {"/find", "/mockup", "/mockup/{n:path}", "/oauth2/callback", "/.well-known/assetlinks.json"}   # 404 by design here: no root pages, no canvas forwarding, no sign-in or app link set up


@pytest.fixture
def bare(tmp_path, monkeypatch):
    """The app as it starts on a machine with nothing on it: an empty HOME, no setting of sala's or stackshot's, and only a tmux that records its use."""
    home, stubs, ran = tmp_path / "home", tmp_path / "bin", tmp_path / "tmux-ran"
    home.mkdir()
    stubs.mkdir()
    (stubs / "tmux").write_text(f'#!/bin/sh\necho "$@" >> "{ran}"\nexit 1\n')
    (stubs / "tmux").chmod(0o755)
    for name in list(os.environ):
        if name.startswith(("SALA_", "STACKSHOT_", "XDG_", "TMUX")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", str(stubs))
    monkeypatch.setenv("SALA_WEB_TMUX_SOCKET", "salaweb-pytest-unused")   # should a real tmux ever be reached, not this machine's server
    app = create_app()
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    return {"app": app, "client": client, "home": home, "ran": ran}


def concrete(path: str) -> str:
    path = path.replace("{rest:path}", "overview")   # an address of before names a page after its prefix
    return "/static/app.js" if path == "/static" else re.sub(r"\{\w+(:\w+)?\}", lambda m: {":int": "1", ":path": "a/b"}.get(m.group(1), "1"), path)


def test_every_route_has_a_declared_side_and_every_side_a_route(bare):
    served = {route.path for route in bare["app"].routes}
    assert served - set(SD.SIDES) == set(), "declare the new route in web/src/sala_web/sides.py"
    assert set(SD.SIDES) - served == set(), "web/src/sala_web/sides.py names a route the app does not have"
    assert set(SD.SIDES.values()) == {SD.SCREEN, SD.SESSION}


def test_a_path_nobody_declared_is_the_sessions():
    assert SD.side_of("/brand-new") == SD.SESSION


def test_every_screen_route_answers_with_an_empty_home_and_no_tmux(bare):
    screens = [route for route in bare["app"].routes if SD.side_of(route.path) == SD.SCREEN]
    assert screens
    for route in screens:
        for method in sorted(getattr(route, "methods", None) or {"GET"}):
            status = bare["client"].request(method, BOARD_READS.get(route.path) or concrete(route.path)).status_code   # a handler that raises fails here
            if route.path in BOARD_READS:
                assert status == 502, (method, route.path, status)   # said in words: there is no board token on this machine
            else:
                assert status < 500, (method, route.path, status)
        if "GET" in (getattr(route, "methods", None) or {"GET"}) and not route.path.startswith("/app-signin/") and route.path not in NOT_A_PAGE | BOARD_READS.keys():
            r = bare["client"].get(concrete(route.path), follow_redirects=True)
            assert r.status_code == 200, (route.path, r.status_code, str(r.url))
    assert not bare["ran"].exists(), bare["ran"].read_text()


def test_the_board_reads_need_only_the_board_s_token_and_address(bare, monkeypatch):
    files = bare["home"] / ".config" / "stackshot"
    files.mkdir(parents=True)
    (files / "client.token").write_text("stand-in\n")
    (files / "client.url").write_text("https://board.example.test\n")
    answers = {"items": {"key": 1, "title": "An item"}, "canvases": {"number": 1, "title": "A canvas", "html": "<p>drawn</p>"}}
    monkeypatch.setattr(PP, "_send", lambda url, method, bearer, data, timeout: PP.Reply(200, answers[url.split("/client/")[1].split("/")[0]]))
    for path, asked in BOARD_READS.items():
        assert SD.side_of(path) == SD.SCREEN
        r = bare["client"].get(asked)
        assert r.status_code == 200, (path, r.text[:200])
    assert not bare["ran"].exists()
    assert not (bare["home"] / ".local" / "state" / "salamander").exists()
