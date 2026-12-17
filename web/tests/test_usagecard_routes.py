"""The usage card's route (routes_usagecard.py; the reading is usagecard.py's, held by test_usagecard.py).

Held, no tmux: the session is a stand-in pid, its transcript a small file written here.
  - the flag off (the default): GET says no card and reads no file;
  - the flag on: GET gives the state and the reset time of the stop the transcript ends on, and none of its words;
  - the route is the owner's: a request that is not the owner's gets 403;
  - a session with no transcript gets no card; there is no POST.
"""

from __future__ import annotations

import json
import os
import time

import pytest
from starlette.testclient import TestClient

from sala_web import routes_usagecard as RU
from sala_web import sessions as S
from sala_web import transcript as TR
from sala_web.app import create_app
from sala_web.config import Settings

OWNER = "owner@example.test"
OTHER = "trial@example.test"
HEADER = "X-Test-Identity"


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_USAGE_CARD"):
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
    path = tmp_path / "t.jsonl"
    reads: list[tuple] = []

    def fake_path(projects_dir, cwd, session_id):
        reads.append((cwd, session_id))
        return path if path.is_file() else None
    monkeypatch.setattr(TR, "transcript_path", fake_path)
    return {"client": TestClient(create_app(settings), follow_redirects=False), "pid": pid, "mp": monkeypatch, "path": path, "reads": reads}


def write_stop(env, reset):
    rec = {"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), "isApiErrorMessage": True, "error": "rate_limit",
           "apiError": "usage_limit_reached", "quotaLimits": {"status": "rejected", "rateLimitType": "seven_day", "resetsAt": reset},
           "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "SECRET-WORDS"}]}}
    env["path"].write_text(json.dumps(rec) + "\n")


def test_flag_off_is_no_card_and_no_read(env):
    write_stop(env, int(time.time()) + 3600)
    r = env["client"].get(f"/api/s/{env['pid']}/usagecard")
    assert r.status_code == 200 and r.json() == {"card": None}
    assert env["reads"] == []


def test_flag_on_gives_the_state_and_no_words(env):
    env["mp"].setenv("SALA_USAGE_CARD", "on")
    at = int(time.time()) + 3600
    write_stop(env, at)
    r = env["client"].get(f"/api/s/{env['pid']}/usagecard")
    assert r.json() == {"card": {"state": "limit", "limit": "week", "resetsAt": at, "passed": False}}
    assert "SECRET" not in r.text and r.headers["cache-control"] == "no-store"


def test_a_session_with_no_transcript_has_no_card(env):
    env["mp"].setenv("SALA_USAGE_CARD", "on")
    assert env["client"].get(f"/api/s/{env['pid']}/usagecard").json() == {"card": None}


def test_a_pid_with_no_session_is_404_and_there_is_no_post(env):
    env["mp"].setenv("SALA_USAGE_CARD", "on")
    assert env["client"].get("/api/s/2999999/usagecard").status_code == 404
    assert env["client"].post(f"/api/s/{env['pid']}/usagecard", json={}).status_code == 405


def test_owner_only(env):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    env["mp"].setenv("SALA_USAGE_CARD", "on")
    write_stop(env, int(time.time()) + 60)
    u = f"/api/s/{env['pid']}/usagecard"
    assert env["client"].get(u, headers={HEADER: OTHER}).status_code == 403
    assert env["reads"] == []
    assert env["client"].get(u, headers={HEADER: OWNER}).json()["card"]["state"] == "limit"
