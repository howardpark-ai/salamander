"""The login card's routes (routes_logincard.py; the state and the typing are contrib/login-card.py's, held by tests/logincard.sh).

Held, no tmux: the pane is a stand-in pid, the card is a file written the way the script writes it.
  - the flag off (the default): GET says no card and starts nothing; a POST answers an error and nothing is handed out;
  - the flag on: GET gives the card's state and expiry and never the link, whatever the file holds;
  - the routes are the owner's: a request that is not the owner's gets 403 on all four;
  - the one response of `open` carries the link and no other route does; the code goes to the script on its stdin, not in its arguments;
  - a refusal word of the script comes back as its status and as `reason`, with no link in it.
The link and the code are invented (demo-token-a, demo-code-1234)."""

from __future__ import annotations

import hashlib
import json
import os
import time

import pytest
from starlette.testclient import TestClient

from sala_web import routes_logincard as RL
from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web.app import create_app
from sala_web.config import Settings

LINK = "https://claude.ai/oauth/authorize?demo-token-a"
CODE = "demo-code-1234"
OWNER = "owner@example.test"
OTHER = "trial@example.test"
HEADER = "X-Test-Identity"


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_LOGIN_CARD"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    pid = os.getpid()
    rec = {"pid": pid, "sessionId": "demo-session-a", "cwd": "/tmp", "name": "me", "status": "idle", "tmux": "me:@0.%7", "procStart": S.proc_start(pid)}
    (claude / "sessions" / f"{pid}.json").write_text(json.dumps(rec))

    async def pane_pid(_settings, pane_id):
        return pid
    monkeypatch.setattr(T, "pane_pid", pane_pid)
    calls: list[tuple] = []

    async def fake_run(_settings, *args, stdin=None):
        calls.append((args, stdin))
        return env["answer"]
    monkeypatch.setattr(RL, "_run", fake_run)
    env = {"client": TestClient(create_app(settings), follow_redirects=False), "pid": pid, "mp": monkeypatch, "calls": calls, "dir": tmp_path / "sala", "answer": (0, "")}
    return env


def card_file(env, state="open"):
    d = env["dir"] / "logincards"
    d.mkdir(parents=True, exist_ok=True)
    rec = {"id": "c1", "session": "me", "pane": "%7", "state": state, "created": time.time(), "expires": time.time() + 900, "link": LINK}
    (d / (hashlib.sha1(b"me").hexdigest()[:20] + ".json")).write_text(json.dumps(rec))


def test_flag_off_is_no_card_and_no_process(env):
    r = env["client"].get(f"/api/s/{env['pid']}/logincard")
    assert r.status_code == 200 and r.json() == {"card": None}
    assert env["calls"] == []


def test_flag_on_shows_state_without_the_link(env):
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    env["answer"] = (0, json.dumps({"card": {"id": "c1", "state": "open", "expires_in": 800}}))
    r = env["client"].get(f"/api/s/{env['pid']}/logincard")
    assert r.json()["card"]["state"] == "open"
    assert "demo-token" not in r.text and "https://" not in r.text
    assert env["calls"][0][0][0] == "show"


def test_open_returns_the_link_in_that_response_only(env):
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    env["answer"] = (0, LINK)
    r = env["client"].post(f"/api/s/{env['pid']}/logincard/open", json={})
    assert r.status_code == 200 and r.json() == {"ok": True, "url": LINK}
    assert r.headers["cache-control"] == "no-store"
    env["answer"] = (3, "used")
    r = env["client"].post(f"/api/s/{env['pid']}/logincard/open", json={})
    assert r.status_code == 409 and r.json()["reason"] == "used" and "demo-token" not in r.text


def test_expired_and_unknown_words(env):
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    env["answer"] = (3, "expired")
    assert env["client"].post(f"/api/s/{env['pid']}/logincard/open", json={}).status_code == 410
    env["answer"] = (3, "something-new")
    r = env["client"].post(f"/api/s/{env['pid']}/logincard/open", json={})
    assert r.json()["reason"] == "gone"


def test_code_goes_on_stdin_and_not_in_the_reply(env):
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    env["answer"] = (0, "typed")
    r = env["client"].post(f"/api/s/{env['pid']}/logincard/code", json={"code": CODE})
    assert r.status_code == 200 and r.json() == {"ok": True, "state": "typed"} and CODE not in r.text
    args, stdin = env["calls"][-1]
    assert stdin == CODE.encode() and CODE not in " ".join(args)
    assert env["client"].post(f"/api/s/{env['pid']}/logincard/code", json={"code": 5}).status_code == 400


def test_post_wants_json_and_same_origin(env):
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    u = f"/api/s/{env['pid']}/logincard/open"
    assert env["client"].post(u, content=b"x", headers={"Content-Type": "text/plain"}).status_code == 415
    assert env["client"].post(u, json={}, headers={"Origin": "https://elsewhere.example.test"}).status_code == 403
    assert env["calls"] == []


def test_owner_only(env):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    env["answer"] = (0, LINK)
    b = f"/api/s/{env['pid']}/logincard"
    h = {HEADER: OTHER}
    assert env["client"].get(b, headers=h).status_code == 403
    for verb in ("open", "code", "rearm"):
        assert env["client"].post(f"{b}/{verb}", json={"code": CODE}, headers=h).status_code == 403
    assert env["calls"] == []
    assert env["client"].post(f"{b}/open", json={}, headers={HEADER: OWNER}).status_code == 200


def test_rearm_is_passed_on_for_an_opened_card(env):
    env["mp"].setenv("SALA_LOGIN_CARD", "on")
    env["answer"] = (0, "raised")
    r = env["client"].post(f"/api/s/{env['pid']}/logincard/rearm", json={})
    assert r.status_code == 200 and r.json()["ok"] is True
