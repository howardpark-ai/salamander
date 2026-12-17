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


def _make_client(tmp_path, monkeypatch, key_file):
    """key_file: None (no key setting), "" (a file with no secret in it) or "missing" (a path that cannot be read), else the key written to the file."""
    for k in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", ACC.SOURCE_ENV, "SALA_TRUSTED_PROXY_KEY_HEADER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
    if key_file is not None:
        keyfile = tmp_path / ("nokey" if key_file == "missing" else "key")
        if key_file != "missing":
            keyfile.write_text(key_file + "\n")
        monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    OW._key_cache.clear()
    OW._key_warned.clear()
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    return TestClient(create_app(settings))


@pytest.fixture
def client(tmp_path, monkeypatch):
    with _make_client(tmp_path, monkeypatch, KEY) as c:
        yield c


@pytest.fixture(params=[None, "", "missing"], ids=["no-key-setting", "empty-key-file", "unreadable-key-file"])
def keyless(request, tmp_path, monkeypatch):
    with _make_client(tmp_path, monkeypatch, request.param) as c:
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


def _put(client, headers):
    return client.put("/api/account/name", json={"name": "Demo Owner"}, headers=headers)


def test_the_owner_through_the_relay_can_save_a_name(client):
    ok = {**DOOR, IDENT: WHO, KEY_HEADER: KEY}
    assert _put(client, ok).status_code == 200
    assert client.get("/api/account", headers=ok).json()["name"] == "Demo Owner"


def test_saving_a_name_with_the_identity_but_no_key_is_refused(client):
    assert _put(client, {IDENT: WHO}).status_code == 403


def test_saving_a_name_with_a_wrong_key_is_refused(client):
    assert _put(client, {IDENT: WHO, KEY_HEADER: "wrong-key"}).status_code == 403


def test_with_no_usable_key_the_identity_header_is_no_account(keyless):
    forged = {IDENT: "forged@example.test", KEY_HEADER: KEY}
    r = keyless.get("/api/account", headers=forged)
    assert r.status_code == 200 and r.json()["email"] is None and "name" not in r.json()


def test_with_no_usable_key_a_name_is_not_saved_under_the_header_address(keyless):
    forged = {IDENT: "forged@example.test", KEY_HEADER: KEY}
    assert _put(keyless, forged).status_code == 403
    assert _put(keyless, {IDENT: "forged@example.test"}).status_code == 403
