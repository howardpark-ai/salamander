"""The client address the per-client limits use (appsignin.client_of) behind the key door's trusted hops.

Held, no browser, in-process (starlette's TestClient), the key file in a temp folder:
  - a request on the key door with the right key: the client is the entry left of the trusted hop(s); a leftmost entry the caller forged is never read;
  - one trusted hop (the default) and two (SALA_KEY_DOOR_HOPS=2);
  - a header with no entry left of the hops, or a non-address entry there, falls back to the right-most entry, as before;
  - no header: the peer's address;
  - not the key door, or the key door without the key: the right-most entry, exactly as before;
  - end to end: two clients behind one trusted hop get their own nonce limit (5 a minute each), and a forged leftmost entry does not dodge it.
All addresses are documentation addresses (RFC 5737) and the key is invented."""

from __future__ import annotations

import pytest
from starlette.requests import Request
from starlette.testclient import TestClient

from sala_web import appsignin as AS
from sala_web import door
from sala_web.app import create_app
from sala_web.config import Settings

KEY = "fake-key-for-tests-0003"
KEY_HEADER = "X-Stackshot-Proxy-Key"
BOARD = "192.0.2.1"
CLIENT = "198.51.100.7"
OTHER = "198.51.100.8"
FORGED = "203.0.113.99"
DOOR = {"x-sala-door": "key", KEY_HEADER.lower(): KEY}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_KEY_DOOR_HOPS", "SALA_OWNER_IDENTITY_HEADER", "SALA_TRUSTED_PROXY_KEY_HEADER"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    keyfile = tmp_path / "key"
    keyfile.write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    return monkeypatch


def req(xff=None, headers=None, peer="127.0.0.9") -> Request:
    h = dict(headers or {})
    if xff is not None:
        h["x-forwarded-for"] = xff
    scope = {"type": "http", "method": "POST", "path": "/app-signin/nonce", "headers": [(k.encode(), v.encode()) for k, v in h.items()],
             "client": (peer, 1234) if peer else None}
    return Request(scope)


def test_one_trusted_hop_reads_the_entry_left_of_it(env):
    assert AS.client_of(req(f"{CLIENT}, {BOARD}", DOOR)) == CLIENT


def test_a_forged_leftmost_entry_is_never_read(env):
    assert AS.client_of(req(f"{FORGED}, {CLIENT}, {BOARD}", DOOR)) == CLIENT
    assert AS.client_of(req(f"{FORGED},{OTHER},{CLIENT},{BOARD}", DOOR)) == CLIENT


def test_two_trusted_hops_skip_two_entries(env):
    env.setenv("SALA_KEY_DOOR_HOPS", "2")
    assert AS.client_of(req(f"{FORGED}, {CLIENT}, {BOARD}, 192.0.2.2", DOOR)) == CLIENT
    assert AS.client_of(req(f"{CLIENT}, {BOARD}, 192.0.2.2", DOOR)) == CLIENT


@pytest.mark.parametrize("value", ["0", "9", "x", "-1", " "])
def test_a_bad_hop_count_is_one(env, value):
    env.setenv("SALA_KEY_DOOR_HOPS", value)
    assert AS.client_of(req(f"{FORGED}, {CLIENT}, {BOARD}", DOOR)) == CLIENT


@pytest.mark.parametrize("value", [chr(0xB2), chr(0x662)])  # superscript two (str.isdigit, int() raises), Arabic-Indic digit two (int() reads it as 2)
def test_a_non_ascii_digit_hop_count_is_one_not_an_error(env, value):
    unset = AS.client_of(req(f"{FORGED}, {CLIENT}, {BOARD}", DOOR))
    env.setenv("SALA_KEY_DOOR_HOPS", value)
    assert door.trusted_hops() == 1
    assert AS.client_of(req(f"{FORGED}, {CLIENT}, {BOARD}", DOOR)) == unset == CLIENT


def test_nothing_left_of_the_hops_reads_the_rightmost_as_before(env):
    assert AS.client_of(req(BOARD, DOOR)) == BOARD
    env.setenv("SALA_KEY_DOOR_HOPS", "2")
    assert AS.client_of(req(f"{CLIENT}, {BOARD}", DOOR)) == BOARD


def test_a_non_address_left_of_the_hop_reads_the_rightmost(env):
    assert AS.client_of(req(f"not-an-address, {BOARD}", DOOR)) == BOARD


def test_no_header_is_the_peer(env):
    assert AS.client_of(req(None, DOOR)) == "127.0.0.9"
    assert AS.client_of(req(None, DOOR, peer=None)) == "-"


@pytest.mark.parametrize("headers", [
    {},                                                                  # an ordinary request
    {"x-sala-door": "app"},                                              # another door
    {"x-sala-door": "key"},                                              # the key door, no key (the guard refuses it before any route)
    {"x-sala-door": "key", KEY_HEADER.lower(): "wrong"},                 # the key door, wrong key
    {KEY_HEADER.lower(): KEY},                                           # the key, not marked as the key door
])
def test_a_request_not_through_the_key_door_keeps_the_rightmost_entry(env, headers):
    assert AS.client_of(req(f"{FORGED}, {CLIENT}, {BOARD}", headers)) == BOARD
    assert AS.client_of(req(None, headers)) == "127.0.0.9"


@pytest.fixture
def client(env, tmp_path):
    from sala_web import appgoogle as AG
    d = tmp_path / "conf"
    d.mkdir()
    (d / "client").write_text("client-id-for-tests\n")
    (d / "allowed").write_text("user@example.test\n")
    (d / "secret").write_bytes(b"s" * 32 + b"\n")
    env.setenv(AG.CLIENT_ID_ENV, str(d / "client"))
    env.setenv(AG.ALLOWED_ENV, str(d / "allowed"))
    env.setenv(AG.SECRET_ENV, str(d / "secret"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    with TestClient(create_app(settings)) as c:
        yield c


def test_two_clients_behind_the_board_have_their_own_nonce_limit(client):
    door = {"X-Sala-Door": "key", KEY_HEADER: KEY}
    for i in range(AS.CLIENT_PER_MIN):
        # the caller forges a different leftmost entry each time to try to dodge the limit
        r = client.post("/app-signin/nonce", headers={**door, "x-forwarded-for": f"203.0.113.{i + 10}, {CLIENT}, {BOARD}"})
        assert r.status_code == 200
    assert client.post("/app-signin/nonce", headers={**door, "x-forwarded-for": f"203.0.113.50, {CLIENT}, {BOARD}"}).status_code == 429
    assert client.post("/app-signin/nonce", headers={**door, "x-forwarded-for": f"{CLIENT}, {BOARD}"}).status_code == 429
    assert client.post("/app-signin/nonce", headers={**door, "x-forwarded-for": f"{OTHER}, {BOARD}"}).status_code == 200
