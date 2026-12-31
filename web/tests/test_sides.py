"""Every route says which side of sala-web answers it, the screens or the sessions (sides.py).

Held, no browser, the route list read from the app itself:
  - every route is declared in sides.SIDES, and every declaration names a route; an undeclared path is the sessions';
  - every SCREEN route answers, by each of its methods, with an empty HOME, no board token, no sala and no tmux (a tmux that is run is recorded
    and fails the test)."""

from __future__ import annotations

import os
import re

import pytest
from starlette.testclient import TestClient

from sala_web import sides as SD
from sala_web.app import create_app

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


def test_a_linked_machine_s_shell_is_on_the_side_of_its_sessions_terminals():
    assert SD.SIDES["/api/shell/tty"] == SD.SIDES["/api/s/{pid:int}/tty"] == SD.SESSION


def test_a_path_nobody_declared_is_the_sessions():
    assert SD.side_of("/brand-new") == SD.SESSION


def test_every_screen_route_answers_with_an_empty_home_and_no_tmux(bare):
    screens = [route for route in bare["app"].routes if SD.side_of(route.path) == SD.SCREEN]
    assert screens
    for route in screens:
        for method in sorted(getattr(route, "methods", None) or {"GET"}):
            status = bare["client"].request(method, concrete(route.path)).status_code   # a handler that raises fails here
            assert status < 500, (method, route.path, status)
        if "GET" in (getattr(route, "methods", None) or {"GET"}) and not route.path.startswith("/app-signin/") and route.path not in NOT_A_PAGE:
            r = bare["client"].get(concrete(route.path), follow_redirects=True)
            assert r.status_code == 200, (route.path, r.status_code, str(r.url))
    assert not bare["ran"].exists(), bare["ran"].read_text()
