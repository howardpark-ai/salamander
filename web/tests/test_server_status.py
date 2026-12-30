"""GET /api/server-status (docs/web-server.md): the follow's status file, read with its own key and no sign-in."""

from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from sala_web import split
from sala_web.app import create_app
from sala_web.config import Settings
from test_split import Client, caddy, certificates, door_in, free_port, running, scratch, serving_app  # noqa: F401

KEY = "status-secret-1"
PATH = "/api/server-status"
HDR = {"X-Sala-Status-Key": KEY}
STATUS = {
    "commit": "a" * 40, "result": "ok", "checked": 1700000000, "units_failed": ["x.service"],
    "failures": {"total": 2, "in_a_row": 0},
    "dirty": False, "retry": {"commit": "b" * 40}, "log": "secret log line", "path": "/srv/x",
}


@pytest.fixture
def make(tmp_path, monkeypatch):
    for k in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", "SALA_STATUS_KEY_FILE", "SALA_STATUS_FILE", "SALA_WEB_ROLE",
              "SALA_TRUSTED_PROXY_KEY_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    keyfile, status = tmp_path / "key", tmp_path / "status.json"
    keyfile.write_text(KEY + "\n")
    status.write_text(json.dumps(STATUS))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()

    def build(key_setting=True, **env):
        if key_setting:
            monkeypatch.setenv("SALA_STATUS_KEY_FILE", str(keyfile))
        monkeypatch.setenv("SALA_STATUS_FILE", str(status))
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
        return TestClient(create_app(settings), follow_redirects=False)

    build.keyfile, build.status = keyfile, status
    return build


def bare_401(r) -> bool:
    return r.status_code == 401 and r.content == b"" and "location" not in r.headers


def test_without_the_setting_there_is_no_route(make):
    client = make(key_setting=False)
    assert client.get(PATH, headers=HDR).status_code == 404
    assert client.get(PATH).status_code == 404


SIGNED_IN = {"SALA_REQUIRE_SIGNIN": "1", "SALA_OWNER_EMAILS": "o@example.org"}


@pytest.mark.parametrize("env", [{}, SIGNED_IN, {"SALA_WEB_ROLE": "screen"}],
                         ids=["open", "sign-in required", "screen role"])
def test_the_key_alone_reads_it(make, env):
    client = make(**env)
    assert bare_401(client.get(PATH))
    assert bare_401(client.get(PATH, headers={"X-Sala-Status-Key": "wrong"}))
    assert bare_401(client.post(PATH))
    r = client.get(PATH, headers=HDR)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {k: STATUS[k] for k in ("commit", "result", "checked", "units_failed", "failures")}


def test_a_refused_older_release_is_named(make):
    make.status.write_text(json.dumps({**STATUS, "result": "ref-older"}))
    assert make().get(PATH, headers=HDR).json()["result"] == "ref-older"


def test_a_keyed_write_is_refused(make):
    assert make().post(PATH, headers=HDR).status_code == 405


def test_a_repeated_key_header_is_refused(make):
    assert bare_401(make().get(PATH, headers=[("X-Sala-Status-Key", KEY), ("X-Sala-Status-Key", KEY)]))


@pytest.mark.parametrize("content", ["", None])
def test_an_unusable_key_file_refuses_everything(make, content):
    if content is None:
        make.keyfile.unlink()
    else:
        make.keyfile.write_text(content)
    client = make()
    assert bare_401(client.get(PATH, headers={"X-Sala-Status-Key": ""}))
    assert bare_401(client.get(PATH, headers=HDR))


def test_nothing_address_like_or_free_text_leaves(make):
    make.status.write_text(json.dumps({
        "commit": "/srv/checkout", "result": "failed for jane@example.org", "checked": "today",
        "units_failed": ["user@1000.service", "job@jane@example.org.service", "a\\x40example.org.service",
                         "srv-private.mount", "jane@example.org", "/etc/x.service", "plain.timer", 7],
        "failures": {"total": "many", "in_a_row": -1},
    }))
    r = make().get(PATH, headers=HDR)
    assert r.status_code == 200
    assert "example" not in r.text and "srv" not in r.text and "etc" not in r.text
    assert r.json() == {
        "commit": None, "result": "unknown", "checked": None,
        "units_failed": ["user@.service", "job@.service", "*.service", "*.mount", "unknown", "unknown", "plain.timer"],
        "failures": {"total": 0, "in_a_row": 0},
    }


@pytest.mark.parametrize("content", [None, "not json", "[1]", "x" * 100_000])
def test_no_readable_status_is_503_with_no_detail(make, content):
    if content is None:
        make.status.unlink()
    else:
        make.status.write_text(content)
    r = make().get(PATH, headers=HDR)
    assert r.status_code == 503 and r.json() == {"ok": False}


def test_the_screen_proxy_passes_this_one_path_without_its_key(make, monkeypatch):
    """The screen server's front proxy (sala_web.split) asks the proxy key of every call; a watch holds no such key."""
    door = split.Door(name="s.example", port=8443, bind="192.0.2.1", cert="/c.pem", tls_key="/k.pem", key_file="/key",
                      socket="/w.sock", session_address="192.0.2.2:443", session_name="m.example",
                      relay_address="192.0.2.3")
    without = split.caddyfile(door)
    assert "server-status" not in without
    monkeypatch.setenv("SALA_STATUS_KEY_FILE", str(make.keyfile))
    text = split.caddyfile(door)
    assert "`^/api/server-status$`" in text
    passed = text.index("reverse_proxy @status unix//w.sock")
    assert text.index("request_header -X-Sala-Door") < passed < text.index("respond @nokey 401")
    assert "header_up X-Sala-Door" not in text.split("reverse_proxy @status")[1].split("\n")[0]


def test_through_the_screen_proxy(make, caddy):
    """The real proxy and app: the path answers on the status key alone, and every other still asks the proxy key."""
    with scratch() as folder:
        certificates(folder)
        door = door_in(folder, free_port())
        client = make()   # sets the settings
        with serving_app(client.app, door.socket), running(caddy, folder, split.caddyfile(door), door.port):
            relay = Client(folder, door.port)
            assert relay.call("GET", PATH, key=None)[0] == 401
            status, _, body = relay.call("GET", PATH, headers=HDR, key=None)
            assert status == 200 and json.loads(body)["result"] == "ok"
            for key in (None, "wrong"):   # an upgrade is not the plain read: the proxy asks its own key of it
                assert relay.upgrade(PATH, key=key, extra=HDR)[0].startswith(b"HTTP/1.1 401"), key
            for other in ("/api/config", "/api/server-status/x", "/api/s/../server-status", "/API/SERVER-STATUS"):
                status, _, body = relay.call("GET", other, headers=HDR, key=None)
                assert (status, body) == (401, b""), other
