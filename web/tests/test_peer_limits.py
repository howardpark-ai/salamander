"""Limits on the peer key (peer_guard.py): a machine may hold it to requests that come from itself, and every accepted
request is logged. All values are invented."""

from __future__ import annotations

import logging

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import peer_guard as PG
from sala_web import vmhosts as VM
from test_peer_key import CHAT_HEAD, HEAD, OWNER, PEER, RELAY, env  # noqa: F401  (env is a fixture)

LOCAL = {**HEAD, VM.FROM_HEADER: "127.0.0.1"}
SECOND = "fake-second-peer-key-for-tests"


@pytest.fixture(autouse=True)
def unset(monkeypatch):
    monkeypatch.delenv("SALA_PEER_LOCAL_ONLY", raising=False)
    monkeypatch.delenv("SALA_PEER_KEY_FILE_2", raising=False)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="sala_web.peer_guard")
    return lambda: [r.getMessage() for r in caplog.records if r.getMessage().startswith("peer accepted")]


# --- only from this machine -------------------------------------------------------------------------------------------


def test_off_by_default_the_key_is_served_from_anywhere(env):
    assert env["client"].get("/api/sessions", headers={**HEAD, VM.FROM_HEADER: "192.0.2.7"}).status_code == 200


@pytest.mark.parametrize("how", ["env", "config"])
def test_on_a_request_from_this_machine_is_served(env, how):
    if how == "env":
        env["mp"].setenv("SALA_PEER_LOCAL_ONLY", "on")
    else:
        config = env["tmp"] / "config"
        config.write_text("SALA_PEER_LOCAL_ONLY=on\n")
        env["mp"].setenv("SALA_CONFIG", str(config))
    assert env["client"].get("/api/sessions", headers=LOCAL).status_code == 200
    assert env["client"].get("/api/sessions", headers=HEAD).status_code == 403


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {VM.FROM_HEADER: "192.0.2.7"},
        {VM.FROM_HEADER: "localhost"},
        {VM.FROM_HEADER: "192.0.2.7, 127.0.0.1"},
        {"X-Forwarded-For": "127.0.0.1"},
        {"X-Forwarded-For": "127.0.0.1", VM.FROM_HEADER: "192.0.2.7"},
        {"Forwarded": "for=127.0.0.1", "X-Real-IP": "127.0.0.1"},
    ],
)
@pytest.mark.parametrize("path", ["/api/sessions", "/api/chat/thread"])
def test_on_nothing_else_is_served(env, extra, path):
    env["mp"].setenv("SALA_PEER_LOCAL_ONLY", "on")
    assert env["client"].get(path, headers={**HEAD, **extra}).status_code == 403


def test_on_a_second_from_header_or_a_far_connection_is_refused(env):
    env["mp"].setenv("SALA_PEER_LOCAL_ONLY", "on")
    twice = [*HEAD.items(), (VM.FROM_HEADER, "127.0.0.1"), (VM.FROM_HEADER, "127.0.0.1")]
    assert env["client"].get("/api/sessions", headers=twice).status_code == 403
    far = TestClient(env["app"], base_url="https://testserver", client=("192.0.2.7", 40000))
    assert far.get("/api/sessions", headers=LOCAL).status_code == 403


def test_on_a_chat_read_and_the_terminal_follow_the_same_rule(env):
    env["mp"].setenv("SALA_PEER_LOCAL_ONLY", "on")
    env["mp"].setenv("SALA_PEER_CHAT", "on")
    env["mp"].setenv("SALA_PEER_OWNER_EMAILS", OWNER)
    path = f"/api/s/{env['pid']}/transcript"
    assert env["client"].get(path, headers=CHAT_HEAD).status_code == 200
    assert env["client"].get(path, headers={**CHAT_HEAD, VM.FROM_HEADER: "192.0.2.7"}).status_code == 403
    far = {**CHAT_HEAD, VM.FROM_HEADER: "192.0.2.7"}
    with pytest.raises(WebSocketDisconnect) as closed:
        with env["client"].websocket_connect(f"/api/s/{env['pid']}/tty", headers=far):
            pass
    assert closed.value.code == PG.WS_POLICY_CLOSE


# Python takes any text after "%" in an IPv6 address
ZONED = [b"::1%anything", b"::1%\x85forged line", b"::ffff:127.0.0.1%x"]


@pytest.mark.parametrize("sent", ZONED)
def test_on_an_address_with_a_zone_is_not_this_machine(env, sent):
    env["mp"].setenv("SALA_PEER_LOCAL_ONLY", "on")
    headers = [*HEAD.items(), (VM.FROM_HEADER, sent)]
    assert env["client"].get("/api/sessions", headers=headers).status_code == 403


@pytest.mark.parametrize("sent", ZONED)
def test_an_address_with_a_zone_is_logged_as_unknown_and_throttled_as_one(env, lines, sent):
    for value in (sent, sent + b"1", sent + b"2"):
        assert env["client"].get("/api/sessions", headers=[*HEAD.items(), (VM.FROM_HEADER, value)]).status_code == 200
    assert lines() == ["peer accepted 'GET' '/api/sessions' from unknown with SALA_PEER_KEY_FILE"]

# --- the log ----------------------------------------------------------------------------------------------------------


def test_an_accepted_request_is_logged_without_query_header_or_key(env, lines, caplog):
    env["mp"].setenv("SALA_PEER_CHAT", "on")
    env["mp"].setenv("SALA_PEER_OWNER_EMAILS", OWNER)
    path = f"/api/s/{env['pid']}/transcript"
    for _ in range(2):
        assert env["client"].get(path + "?n=5&q=secretword", headers=CHAT_HEAD).status_code == 200
    assert lines() == [f"peer accepted 'GET' '{path}' from 127.0.0.1 with SALA_PEER_KEY_FILE"] * 2
    assert not any(x in caplog.text for x in (PEER, OWNER, "secretword", "?"))


def test_a_refused_request_is_not_logged_as_accepted(env, lines):
    env["client"].get("/api/prefs", headers=HEAD)
    env["client"].get("/api/sessions", headers={"X-Sala-Peer-Key": "another"})
    env["client"].get("/api/sessions")
    assert lines() == []


def test_a_source_that_is_no_address_is_not_copied(env, lines, caplog):
    env["client"].get("/api/chat/thread", headers={**HEAD, VM.FROM_HEADER: "words\tof a caller"})
    assert lines() == ["peer accepted 'GET' '/api/chat/thread' from unknown with SALA_PEER_KEY_FILE"]
    assert "words" not in caplog.text


def test_the_session_list_is_logged_once_per_source_in_a_while(env, lines):
    now = [1000.0]
    env["mp"].setattr(PG, "monotonic", lambda: now[0])
    other = {**HEAD, VM.FROM_HEADER: "192.0.2.7"}

    def ask(headers):
        assert env["client"].get("/api/sessions", headers=headers).status_code == 200

    for _ in range(3):
        ask(LOCAL)
        ask(other)
        now[0] += 10
    assert lines() == [
        f"peer accepted 'GET' '/api/sessions' from {x} with SALA_PEER_KEY_FILE" for x in ("127.0.0.1", "192.0.2.7")
    ]
    now[0] += PG.LIST_LOG_EVERY_S
    ask(LOCAL)
    assert len(lines()) == 3


# --- a second key -----------------------------------------------------------------------------------------------------


def second(env, content=SECOND):
    path = env["tmp"] / "peer-key-2"
    path.write_text(content + "\n")
    env["mp"].setenv("SALA_PEER_KEY_FILE_2", str(path))
    return path


def status(env, key):
    return env["client"].get("/api/sessions", headers={"X-Sala-Peer-Key": key}).status_code


def test_either_of_two_keys_is_served_and_each_is_switched_off_alone(env):
    assert status(env, SECOND) == 401
    path = second(env)
    assert (status(env, PEER), status(env, SECOND), status(env, "another")) == (200, 200, 401)
    env["peer"].write_text("")
    assert (status(env, PEER), status(env, SECOND), status(env, "")) == (401, 200, 401)
    env["mp"].delenv("SALA_PEER_KEY_FILE")
    assert status(env, SECOND) == 200
    path.unlink()
    assert status(env, SECOND) == 401


def test_neither_key_may_be_the_proxy_s(env):
    second(env, RELAY)
    assert (status(env, RELAY), status(env, PEER)) == (401, 200)
    second(env).touch()
    env["peer"].write_text(RELAY + "\n")
    env["mp"].setenv("SALA_PEER_KEY_FILE", str(env["peer"]))
    PG.OW._key_cache.clear()
    assert (status(env, RELAY), status(env, SECOND)) == (401, 200)


def test_the_log_says_which_key_and_counts_the_list_per_key(env, lines, caplog):
    second(env)
    for key in (PEER, SECOND, PEER, SECOND):
        assert status(env, key) == 200
    assert [x.rsplit(" ", 1)[1] for x in lines()] == ["SALA_PEER_KEY_FILE", "SALA_PEER_KEY_FILE_2"]
    assert PEER not in caplog.text and SECOND not in caplog.text
