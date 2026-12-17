"""GET /api/account for a page reached through the board's relay (owner.py, app.py api_account).

The board proxies to sala over the key door and sends the signed-in owner's address in the identity header plus the proxy key. The account answer
must carry that address (the menu's account row and the header title follow it); the address counts only with the right key, and the page has
no sign-in of its own, so the answer has no sign-out and no switch path. Every value is invented.

Not covered: the menu drawn (a browser test)."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from sala_web import account as ACC
from sala_web import owner as OW
from sala_web.app import create_app
from sala_web.config import Settings

KEY = "fake-key-for-tests-0003"
KEY_HEADER = "X-Stackshot-Proxy-Key"
IDENT = "X-Forwarded-User"
WHO = "demo@example.test"
DOOR = {"X-Sala-Door": "key"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    for k in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", ACC.SOURCE_ENV, "SALA_TRUSTED_PROXY_KEY_HEADER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    keyfile = tmp_path / "key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    OW._key_cache.clear()
    OW._key_warned.clear()
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    with TestClient(create_app(settings)) as c:
        yield c


def test_the_relay_s_identity_with_the_key_is_the_account(client):
    r = client.get("/api/account", headers={**DOOR, IDENT: WHO, KEY_HEADER: KEY})
    assert r.status_code == 200
    assert r.json() == {"email": WHO, "source": True, "name": "demo"}, "no sign-out, no switch: the board's page has none of its own"
    assert r.headers["cache-control"] == "no-store"


def test_the_identity_without_the_key_is_no_account(client):
    r = client.get("/api/account", headers={IDENT: WHO})
    assert r.status_code == 200 and r.json()["email"] is None and "name" not in r.json()


def test_the_identity_with_a_wrong_key_is_no_account(client):
    r = client.get("/api/account", headers={IDENT: WHO, KEY_HEADER: "wrong-key"})
    assert r.status_code == 200 and r.json()["email"] is None and "name" not in r.json()


def test_no_header_is_the_cookie_answer_as_before(client):
    assert client.get("/api/account").json() == {"email": None, "source": False}


def test_the_key_door_without_the_key_stays_a_bare_401(client):
    r = client.get("/api/account", headers={**DOOR, IDENT: WHO})
    assert r.status_code == 401 and r.content == b""
