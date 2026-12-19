"""A request refused at the key door leaves one WARNING line (key_door_guard.py), rate limited globally per (reason, answer).

Held, no browser:
  - no key header: one line with the method, the path, the reason `no key header` and the status 401;
  - a wrong key: reason `key header does not match`; the line holds neither the wrong key nor the query string;
  - a second identical refusal inside 60 seconds writes no line; after the window the next line carries the count it stood for;
  - a forged newline in the path gives one log line; many distinct paths give a bounded number of lines and the suppressed total shows;
  - the line says how long ago the last call was accepted, or `never`;
  - the right key, and a request that is not on the key door, log nothing.
All values are invented."""

from __future__ import annotations

import logging

import pytest
from starlette.testclient import TestClient

from sala_web import key_door_guard
from sala_web.app import create_app
from sala_web.config import Settings

KEY = "fake-key-for-tests-0031"
WRONG = "fake-wrong-key-0032"
KEY_HEADER = "X-Stackshot-Proxy-Key"
DOOR = {"X-Sala-Door": "key"}
LOGGER = "sala_web.key_door_guard"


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
    clock = {"now": 1000.0}
    monkeypatch.setattr(key_door_guard.time, "monotonic", lambda: clock["now"])
    key_door_guard._seen.clear()
    key_door_guard._last_accepted[0] = None
    return {"client": TestClient(create_app(settings), follow_redirects=False), "clock": clock}


def lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == LOGGER and r.levelno == logging.WARNING]


def test_no_key_header_logs_one_line(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    assert env["client"].get("/api/prefs", headers=DOOR).status_code == 401
    got = lines(caplog)
    assert len(got) == 1
    assert "GET" in got[0] and "/api/prefs" in got[0] and "no key header" in got[0] and "401" in got[0]


def test_wrong_key_logs_reason_and_leaks_nothing(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    r = env["client"].get("/api/prefs?token=secretquery0033", headers={**DOOR, KEY_HEADER: WRONG, "Cookie": "c=cookieval0034"})
    assert r.status_code == 401
    got = lines(caplog)
    assert len(got) == 1 and "key header does not match" in got[0]
    text = "\n".join(got)
    for bad in (WRONG, "secretquery0033", "token", "cookieval0034", KEY):
        assert bad not in text
    assert all(bad not in r.getMessage() and bad not in str(r.args) for r in caplog.records for bad in (WRONG, "secretquery0033"))


def test_second_identical_refusal_is_quiet_then_the_count_shows(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    c, clock = env["client"], env["clock"]
    c.get("/api/prefs", headers=DOOR)
    clock["now"] += 30
    c.get("/api/prefs?x=1", headers=DOOR)
    c.get("/api/prefs", headers=DOOR)
    assert len(lines(caplog)) == 1
    clock["now"] += 31
    c.get("/api/prefs", headers=DOOR)
    got = lines(caplog)
    assert len(got) == 2
    assert "3" in got[1] and "refus" in got[1]


def test_a_different_reason_has_its_own_line_a_different_path_does_not(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    c = env["client"]
    c.get("/api/prefs", headers=DOOR)
    c.get("/api/prefs", headers={**DOOR, KEY_HEADER: WRONG})
    c.get("/api/config", headers=DOOR)
    assert len(lines(caplog)) == 2


def test_a_newline_in_the_path_cannot_forge_a_log_line(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    assert env["client"].get("/x%0AWARNING fake line%0D%0Aanother", headers=DOOR).status_code == 401
    got = lines(caplog)
    assert len(got) == 1
    assert "\n" not in got[0] and "\r" not in got[0]
    assert "WARNING fake line" in got[0]   # the text is kept, as an escaped, quoted value


def test_many_distinct_paths_give_a_bounded_number_of_lines_and_the_total_shows(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    c, clock = env["client"], env["clock"]
    for i in range(200):
        c.get(f"/p{i}", headers=DOOR)
    assert len(lines(caplog)) == 1
    assert len(key_door_guard._seen) <= 4
    clock["now"] += 61
    c.get("/after", headers=DOOR)
    got = lines(caplog)
    assert len(got) == 2
    assert "200 refusals" in got[1]   # 199 suppressed plus the one that opens the line


def test_the_line_says_how_long_ago_a_call_was_accepted(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    c, clock = env["client"], env["clock"]
    c.get("/api/prefs", headers=DOOR)
    assert "last accepted call never" in lines(caplog)[0]
    c.get("/api/prefs", headers={**DOOR, KEY_HEADER: KEY})
    clock["now"] += 90
    c.get("/api/prefs", headers=DOOR)
    assert "last accepted call 90s ago" in lines(caplog)[1]


def test_right_key_logs_nothing(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    env["client"].get("/api/prefs", headers={**DOOR, KEY_HEADER: KEY})
    assert lines(caplog) == []


def test_not_the_key_door_logs_nothing(env, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    env["client"].get("/api/prefs")
    env["client"].get("/api/prefs", headers={"X-Sala-Door": "app"})
    assert lines(caplog) == []
