"""The old direct address sends a page request to the new one (old_address.py, config.redirect_old_address_to).

Held: with SALA_REDIRECT_OLD_ADDRESS_TO empty no request is redirected and the page's bytes are the ones the app gives; with a base set, a GET or HEAD
page request is answered 302 to <base>/sessions<path><?query> (a trailing "/" on the base is dropped, the query is kept as sent); never redirected: /api/
and /static/ and every other path that is not a page, a POST, a websocket, the app-only door (X-Sala-Door: app), the server's own port 8445 (not a Host
header), a request whose trusted-proxy key header holds the key of the key file (a wrong value is redirected); an
address that is not http or https counts as unset. All addresses are invented (example.test)."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from helpers_v3_shell import app_client, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

BASE = "https://main.example.test"
KEY_HEADER = "X-Stackshot-Proxy-Key"
FAKE_KEY = "fake-key-for-tests-0123456789"   # invented; no real key file


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_REDIRECT_OLD_ADDRESS_TO", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_TRUSTED_PROXY_KEY_HEADER", "SALA_OWNER_EMAILS", "SALA_REQUIRE_SIGNIN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    return monkeypatch


@pytest.fixture
def client(tmp_path, env) -> TestClient:
    return app_client(tmp_path)


def get(c, path, headers=None, method="GET"):
    return c.request(method, path, headers=headers or {}, follow_redirects=False)


def test_off_by_default_nothing_is_redirected_and_the_page_is_the_same_bytes(client, env):
    off = get(client, "/overview?a=1")
    assert off.status_code == 200
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", "")
    assert get(client, "/overview?a=1").content == off.content


@pytest.mark.parametrize("path,query,want", [
    ("/", "", "/sessions/"),
    ("/s/alpha", "", "/sessions/s/alpha"),
    ("/overview", "tab=a&x=%2F", "/sessions/overview?tab=a&x=%2F"),
    ("/lane/12", "", "/sessions/lane/12"),
    ("/jobs/nightly-sync", "", "/sessions/jobs/nightly-sync"),
    ("/shell", "arg=demo%20x&y=%2F", "/sessions/shell?arg=demo%20x&y=%2F"),
])
def test_on_a_page_request_goes_to_the_new_address_under_sessions(client, env, path, query, want):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE + "/")
    r = get(client, path + ("?" + query if query else ""))
    assert r.status_code == 302 and r.headers["location"] == BASE + want


def test_head_is_redirected_too(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    r = get(client, "/overview", method="HEAD")
    assert r.status_code == 302 and r.headers["location"] == BASE + "/sessions/overview"


@pytest.mark.parametrize("path", ["/api/config", "/api/account", "/static/app.js", "/static/v3-bar.css", "/sw.js", "/manifest.webmanifest", "/app-update/latest",
                                  "/app-update/apk", "/app-signin/verify", "/tty", "/tty/", "/tty/ws", "/ws", "/icon.png", "/unknown"])
def test_every_path_that_is_not_a_page_is_not_redirected(client, env, path):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    assert get(client, path).status_code != 302
    assert get(client, path, method="HEAD").status_code != 302


def test_a_request_with_an_upgrade_header_is_not_redirected(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    assert get(client, "/overview", {"Upgrade": "websocket", "Connection": "Upgrade"}).status_code != 302


def test_a_post_is_not_redirected(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    assert get(client, "/overview", method="POST").status_code != 302


def test_a_websocket_is_not_redirected(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    with pytest.raises(Exception) as e:
        with client.websocket_connect("/api/nothing"):
            pass
    assert "302" not in str(e.value)


def test_the_app_door_is_not_redirected(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    assert get(client, "/app-update/latest", {"X-Sala-Door": "app"}).status_code != 302
    assert get(client, "/overview", {"X-Sala-Door": "app"}).status_code == 200
    assert get(client, "/overview", {"X-Sala-Door": "App"}).status_code == 302   # only the exact value is the app door


def test_the_key_door_is_the_servers_own_port_8445_not_the_clients_host(tmp_path, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    on_door = TestClient(app_client(tmp_path).app, base_url="http://sala.example.test:8445")   # the server's listener is 8445
    assert get(on_door, "/overview").status_code == 200
    other = TestClient(app_client(tmp_path).app, base_url="http://sala.example.test:8444")
    assert get(other, "/overview").status_code == 302


def test_a_client_host_with_port_8445_is_not_the_key_door(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    assert get(client, "/overview", {"Host": "sala.example.test:8445"}).status_code == 302
    assert get(client, "/overview", {"Host": "sala.example.test"}).status_code == 302


def _key(env, tmp_path, header=None):
    f = tmp_path / "fake-key"
    f.write_text(FAKE_KEY + "\n")
    env.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(f))
    if header:
        env.setenv("SALA_TRUSTED_PROXY_KEY_HEADER", header)


def test_the_key_header_exempts_only_with_the_right_value(client, env, tmp_path):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    _key(env, tmp_path)
    assert get(client, "/overview", {KEY_HEADER: FAKE_KEY}).status_code != 302
    assert get(client, "/overview", {KEY_HEADER: "wrong-" + FAKE_KEY}).status_code == 302
    assert get(client, "/overview", {KEY_HEADER: ""}).status_code == 302
    assert get(client, "/overview").status_code == 302


def test_a_custom_key_header_name_is_the_one_checked(client, env, tmp_path):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    _key(env, tmp_path, "X-Test-Key")
    assert get(client, "/overview", {"X-Test-Key": FAKE_KEY}).status_code != 302
    assert get(client, "/overview", {"X-Test-Key": "nope"}).status_code == 302
    assert get(client, "/overview", {KEY_HEADER: FAKE_KEY}).status_code == 302


def test_the_key_header_exempts_nothing_without_a_key_or_with_an_empty_key_file(client, env, tmp_path):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    assert get(client, "/overview", {KEY_HEADER: "anything"}).status_code == 302   # no key file set
    (tmp_path / "empty-key").write_text("")
    env.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "empty-key"))
    assert get(client, "/overview", {KEY_HEADER: ""}).status_code == 302
    assert get(client, "/overview", {KEY_HEADER: "anything"}).status_code == 302


def test_it_comes_before_the_sign_in_guard(client, env):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", BASE)
    env.setenv("SALA_REQUIRE_SIGNIN", "1")
    assert get(client, "/overview").status_code == 302
    assert get(client, "/api/account").status_code != 302


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "main.example.test", "//main.example.test", "ftp://main.example.test"])
def test_a_base_that_is_not_http_or_https_is_off(client, env, bad):
    env.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", bad)
    assert get(client, "/overview").status_code == 200
