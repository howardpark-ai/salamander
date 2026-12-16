"""The key door guard (key_door_guard.py, door.py `is_key_door`, owner.proxy_key_matches).

Held, no browser:
  - a request marked `X-Sala-Door: key` with no key header gets a bare 401 with an empty body on pages, API routes and a websocket path;
  - a wrong key is refused the same way; the right key (from a temp key file) reaches the routes;
  - an unset key setting, an empty file and a missing file refuse every request on the key door;
  - the key file is re-read when its mtime changes;
  - no door header, `app`, `Key`, ` key` and a repeated header are not the key door: behavior is unchanged with no key.
All values are invented."""

from __future__ import annotations

import os

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import door
from sala_web.app import create_app
from sala_web.config import Settings

KEY = "fake-key-for-tests-0002"
KEY_HEADER = "X-Stackshot-Proxy-Key"
DOOR = {"X-Sala-Door": "key"}
PATHS = ["/", "/api/sessions", "/api/chat/thread", "/api/prefs", "/api/config"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_TRUSTED_PROXY_KEY_HEADER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    keyfile = tmp_path / "key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    return {"client": TestClient(app, follow_redirects=False), "keyfile": keyfile, "mp": monkeypatch}


def bare_401(r) -> bool:
    return r.status_code == 401 and r.content == b"" and "location" not in r.headers


@pytest.mark.parametrize("path", PATHS)
def test_keyless_on_the_key_door_is_a_bare_401(env, path):
    assert bare_401(env["client"].get(path, headers=DOOR))


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE"])
def test_keyless_other_methods_are_refused(env, method):
    assert bare_401(env["client"].request(method, "/api/prefs", headers=DOOR))


@pytest.mark.parametrize("path", PATHS)
def test_wrong_key_is_a_bare_401(env, path):
    assert bare_401(env["client"].get(path, headers={**DOOR, KEY_HEADER: "wrong-key"}))


@pytest.mark.parametrize("path", PATHS)
def test_right_key_is_served(env, path):
    r = env["client"].get(path, headers={**DOOR, KEY_HEADER: KEY})
    assert r.status_code == 200, path


def test_websocket_without_key_is_closed_before_accept(env):
    with pytest.raises(WebSocketDisconnect) as e:
        with env["client"].websocket_connect("/api/anything/ws", headers=DOOR):
            pass
    assert e.value.code == 1008


@pytest.mark.parametrize("setup", ["unset", "empty", "missing"])
def test_no_usable_key_refuses_everything_even_with_a_header(env, setup):
    if setup == "unset":
        env["mp"].delenv("SALA_TRUSTED_PROXY_KEY_FILE")
    elif setup == "empty":
        env["keyfile"].write_text("")
    else:
        env["keyfile"].unlink()
    for sent in ({}, {KEY_HEADER: KEY}, {KEY_HEADER: ""}):
        assert bare_401(env["client"].get("/api/prefs", headers={**DOOR, **sent}))


def test_the_key_file_is_re_read_on_an_mtime_change(env):
    h = {**DOOR, KEY_HEADER: "rotated-key"}
    assert bare_401(env["client"].get("/api/prefs", headers=h))
    st = os.stat(env["keyfile"])
    env["keyfile"].write_text("rotated-key\n")
    os.utime(env["keyfile"], ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert env["client"].get("/api/prefs", headers=h).status_code == 200


@pytest.mark.parametrize("value", [None, "app", "Key", " key", "KEY", "key,x", ""])
def test_other_door_values_are_not_the_key_door(env, value):
    headers = {} if value is None else {"X-Sala-Door": value}
    assert env["client"].get("/api/prefs", headers=headers).status_code == 200
    assert env["client"].get("/", headers=headers).status_code != 401


def test_a_repeated_door_header_is_not_the_key_door(env):
    r = env["client"].get("/api/prefs", headers=[("X-Sala-Door", "key"), ("X-Sala-Door", "key")])
    assert r.status_code == 200


def test_is_key_door_is_strict():
    assert door.is_key_door({"x-sala-door": "key"})
    assert not door.is_key_door({"x-sala-door": "app"})
    assert not door.is_key_door({"x-sala-door": "Key"})
    assert not door.is_key_door({})
    assert not door.is_app_door({"x-sala-door": "key"})
