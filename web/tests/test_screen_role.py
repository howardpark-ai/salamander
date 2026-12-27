"""The screen role (SALA_WEB_ROLE=screen, screenrole.py): the app that only draws the screens, started for real with its lifespan.

Held, no browser, the routes read from the app itself and their side from sides.py, each beside the same app with the role unset:
  - every session route, the terminal and every method a screen route does not take there are refused, websockets included, the proxy's
    owner question (split.OWNER_ASK) aside;
  - no background loop is started and tmux is never run;
  - every screen route answers as it does with the role unset;
  - with the role unset or empty nothing is refused and every loop runs; any other word stops the start."""

from __future__ import annotations

import asyncio
import os
import re
from contextlib import contextmanager

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import screenrole as SR
from sala_web import sides as SD
from sala_web import signin_gate as SIG
from sala_web import split as SP
from sala_web.app import create_app
from test_signin_check import key  # noqa: F401  (key is a fixture)
from test_signin_gate import quiet, server  # noqa: F401  (server is a fixture)

METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
LOOPS = {"outbox_loop", "vouch_loop", "notify_loop", "handoff_loop", "capture_loop", "reconcile_loop", "watch_loop", "watch"}


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A machine with nothing on it: an empty HOME, no setting of sala's or stackshot's, and only a tmux that records its use."""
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
    monkeypatch.setenv("SALA_WEB_TMUX_SOCKET", "salaweb-pytest-unused")

    @contextmanager
    def serve(role: str | None):
        if role is None:
            monkeypatch.delenv("SALA_WEB_ROLE", raising=False)
        else:
            monkeypatch.setenv("SALA_WEB_ROLE", role)
        with TestClient(create_app(), base_url="https://testserver", follow_redirects=False) as client:
            yield client

    serve.ran = ran
    return serve


def concrete(path: str) -> str:
    path = path.replace("{rest:path}", "overview")
    return "/static/app.js" if path == "/static" else re.sub(r"\{\w+(:\w+)?\}", lambda m: {":int": "1", ":path": "a/b"}.get(m.group(1), "1"), path)


def refused(response) -> bool:
    """The role's own answer, which no route gives. A HEAD may carry no body, so its length is compared."""
    body = b'{"ok":false,"error":"%s"}' % SR.REFUSAL.encode()
    said = response.content == body or (response.request.method == "HEAD" and response.headers.get("content-length") == str(len(body)))
    return response.status_code == 404 and said


def running_loops(client) -> set[str]:
    async def names() -> set[str]:
        return {getattr(task.get_coro(), "__name__", "") for task in asyncio.all_tasks()}
    return client.portal.call(names) & LOOPS


def test_every_session_route_is_refused_by_every_method(machine):
    with machine("screen") as client:
        sessions = [r.path for r in client.app.routes if SD.side_of(r.path) == SD.SESSION]
        assert {"/api/sessions", "/terminal", "/api/tty-auth", "/api/s/{pid:int}/send", "/api/shell/open", "/s/{name:path}"} <= set(sessions)
        client.app.state.shutting_down.set()   # a stream that got through would end, and fail below instead of hanging
        answered = [(method, path) for path in sessions for method in METHODS if not refused(client.request(method, concrete(path)))]
    assert answered == [("GET", SP.OWNER_ASK)]   # what the proxy asks before the terminal (test_split.py)
    assert not machine.ran.exists(), machine.ran.read_text()


def test_the_terminal_and_whatever_nobody_placed_are_refused(machine):
    with machine("screen") as client:
        for path in ("/tty", "/tty/", "/tty/token", "/brand-new", "/chat/", "/Chat", "/staticx", "/api/v3/item/1/answer"):
            assert refused(client.get(path)), path
        for path in ("/tty/ws?arg=s1", "/api/stream", "/chat"):
            with pytest.raises(WebSocketDisconnect) as closed:
                with client.websocket_connect(path):
                    pass
            assert closed.value.code == SR.WS_POLICY_CLOSE, path


def test_a_screen_route_takes_only_the_methods_the_proxy_sends_it(machine):
    with machine("screen") as client:
        for path, side in SD.SIDES.items():
            if side != SD.SCREEN:
                continue
            for method in METHODS:
                serves = method in ("GET", "HEAD") or (method == "POST" and path in SP.WRITES)
                assert SP.screen_serves(method, concrete(path)) is serves, (method, path)
                if not serves:
                    assert refused(client.request(method, concrete(path))), (method, path)


def test_a_path_with_a_dot_step_is_the_sessions():
    for path in ("/static/../api/sessions", "/old/x/../../api/sessions", "/v3/./overview"):
        assert not SP.screen_serves("GET", path), path


def test_screen_routes_answer_as_with_the_role_unset(machine):
    def answers(role):
        with machine(role) as client:
            calls = [(method, path) for path, side in SD.SIDES.items() if side == SD.SCREEN
                     for method in METHODS if SP.screen_serves(method, concrete(path))]
            got = {}
            for method, path in calls:
                r = client.request(method, concrete(path))
                assert not refused(r), (method, path)
                got[method, path] = (r.status_code, r.headers.get("content-type"), r.headers.get("location"))
            return got

    screen = answers("screen")
    assert screen[("GET", "/overview")][0] == 200 and screen[("GET", "/static")][0] == 200
    assert screen == answers(None)


def test_no_loop_runs_and_tmux_is_never_asked(machine):
    with machine("screen") as client:
        assert client.get("/overview").status_code == 200
        assert running_loops(client) == set()
    assert not machine.ran.exists(), machine.ran.read_text()


@pytest.mark.parametrize("role", [None, ""])
def test_with_the_role_unset_every_loop_runs_and_nothing_is_refused(machine, role):
    with machine(role) as client:
        assert running_loops(client) == LOOPS
        assert not [m for m in client.app.user_middleware if m.cls is SR.ScreenOnly]
        assert client.get("/api/config").status_code == 200
    assert machine.ran.exists()   # the start-up asked tmux for the Shell session


def test_a_board_server_with_no_pass_is_warned_about(machine, monkeypatch, caplog):
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", "https://board.invalid")
    monkeypatch.setattr(SIG, "web_key_pass", lambda base: False)
    with machine("screen"):
        pass
    assert SIG.NO_PASS in caplog.text


def test_the_role_is_read_from_sala_s_config_file_too(machine, tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.write_text("SALA_WEB_ROLE=screen\n")
    monkeypatch.setenv("SALA_CONFIG", str(config))
    with machine(None) as client:
        assert refused(client.get("/api/sessions"))


def test_any_other_role_stops_the_start(machine):
    with pytest.raises(ValueError, match="SALA_WEB_ROLE"):
        with machine("screens"):
            pass


def test_a_screen_server_with_the_board_check_admits_only_who_the_board_says(tmp_path, monkeypatch, server, key):  # noqa: F811
    """What sala-screen-web.service starts (web/contrib): the proxy key checked and the board server deciding. The release's health
    check (lib/screen.sh) asks the manifest with neither key nor identity."""
    for name in list(os.environ):
        if name.startswith(("SALA_", "XDG_")) and not name.startswith("SALA_STACKSHOT_"):
            monkeypatch.delenv(name)
    (tmp_path / "proxy-key").write_text("fake-key-for-tests-0042\n")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SALA_WEB_ROLE", "screen")
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", server.url)
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Test-Identity")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "proxy-key"))
    server.answers.update({"owner@example.test": "yes", "stranger@example.test": "no", "unheard@example.test": "down"})
    app = create_app()
    quiet(app)   # the gate ends no real terminal of the machine that runs the test
    door = {"X-Sala-Door": "key", "X-Stackshot-Proxy-Key": "fake-key-for-tests-0042"}
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        def ask(address: str, headers: dict = door):
            return client.get("/overview", headers={**headers, "X-Test-Identity": address})

        assert client.get("/manifest.webmanifest").status_code == 200
        assert ask("owner@example.test").status_code == 200
        refusal = ask("stranger@example.test")
        assert (refusal.status_code, refusal.text) == (403, "owner only")
        assert ask("unheard@example.test").status_code == 503
        assert ask("owner@example.test", {"X-Sala-Door": "key"}).status_code == 401        # no key
        assert ask("owner@example.test", {}).status_code == 401                            # an identity without the key is nobody
