"""The owner's accounts only (owner.py, web/readme/046-the-owner.md): who is the owner, and the routes and the page that are theirs.

Held, no browser (the page's side is test_v3_advanced_ui.py):
  - no SALA_OWNER_EMAILS: every request is the owner's (a single-user install), whatever identity it has or lacks;
  - SALA_OWNER_EMAILS set (environment or the config file, commas or spaces, any case): a request is the owner's only when its identity is on the list;
    a request with no identity is not; an identity that is not on the list is not;
  - the identity is, in this order: the app's session cookie (its own check), the forwarded identity header when SALA_OWNER_IDENTITY_HEADER names it
    (a client-written header is ignored otherwise), the gate's cookie as the sign-in proxy answers it;
  - for a request that is not the owner's: schedules, machines, usage (the three of it) and a
    saved change of the Advanced setting answer 403 with the body `owner only`, and the handler does not run; GET api/prefs reads Advanced as off
    whatever the file holds; the other prefs stay writable; for the owner every one of them answers as before;
  - the page is served with data-owner="0" for an account that is not the owner and without it for the owner.
All addresses are invented (example.test)."""

from __future__ import annotations

import json

import pytest
from starlette.requests import Request
from starlette.testclient import TestClient

from sala_web import account as ACC
from sala_web import app as A
from sala_web import owner as OW
from sala_web.app import create_app
from sala_web.config import Settings

OWNER = "owner@example.test"
OTHER = "trial@example.test"
ADA_ID = "5b1c0a3e-2d4f-4a6b-8c7d-9e0f1a2b3c4d"   # the registry's row for the session "ada": outside Advanced a page is the session's id, never its name
HEADER = "X-Test-Identity"
GATED_GET = ["/api/schedules", "/api/schedules/some-job/runs", "/api/machines", "/api/usage", "/api/usage?week=1", "/api/usage/digest", "/api/usage/replies"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
    (settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {ADA_ID: {
        "id": ADA_ID, "name": "ada", "aliases": [], "project": "projects/demo", "role": "back", "state": "live",
        "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": []}}}))
    return {"client": TestClient(create_app(settings), follow_redirects=False), "mp": monkeypatch, "file": settings.state_dir / "prefs.json", "dir": tmp_path}


def configure(env, header=True):
    env["mp"].setenv("SALA_OWNER_EMAILS", f"{OWNER.upper()}, other-owner@example.test")
    if header:
        env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)


def as_(email):
    return {HEADER: email} if email else {}


def refused(r) -> bool:
    return r.status_code == 403 and r.text == "owner only"


@pytest.mark.parametrize("path", GATED_GET)
def test_with_no_list_every_request_is_the_owner_s_and_the_routes_answer(env, path):
    for headers in ({}, as_(OTHER)):
        assert not refused(env["client"].get(path, headers=headers)), path


@pytest.mark.parametrize("path", GATED_GET)
def test_with_a_list_the_owner_gets_the_route_a_non_owner_and_a_request_with_no_identity_get_403(env, path):
    configure(env)
    c = env["client"]
    assert not refused(c.get(path, headers=as_(OWNER))), path
    assert refused(c.get(path, headers=as_(OTHER))), path
    assert refused(c.get(path)), path


def test_a_client_written_header_counts_for_nothing_unless_the_setting_names_it(env):
    configure(env, header=False)
    assert refused(env["client"].get("/api/schedules", headers=as_(OWNER)))


def test_the_list_is_read_from_sala_s_config_file_too_and_read_on_each_request(env):
    cfg = env["dir"] / "config"
    cfg.write_text(f"SALA_OWNER_EMAILS='{OWNER}'\nSALA_OWNER_IDENTITY_HEADER={HEADER}\n")
    env["mp"].setenv("SALA_CONFIG", str(cfg))
    c = env["client"]
    assert not refused(c.get("/api/schedules", headers=as_(OWNER)))
    assert refused(c.get("/api/schedules", headers=as_(OTHER)))
    cfg.write_text(f"SALA_OWNER_EMAILS='{OTHER}'\nSALA_OWNER_IDENTITY_HEADER={HEADER}\n")
    assert refused(c.get("/api/schedules", headers=as_(OWNER)))


def test_the_gate_s_cookie_is_asked_of_the_sign_in_proxy(env):
    configure(env, header=False)

    def fake(self, cookie):
        return {"__Host-sala_signin=good-owner": OWNER, "__Host-sala_signin=good-trial": OTHER}.get((cookie or "").split(";")[0].strip())

    env["mp"].setattr(ACC.Account, "email_of", fake)
    c = env["client"]
    assert not refused(c.get("/api/schedules", headers={"cookie": "__Host-sala_signin=good-owner"}))
    assert refused(c.get("/api/schedules", headers={"cookie": "__Host-sala_signin=good-trial"}))
    assert refused(c.get("/api/schedules", headers={"cookie": "__Host-sala_signin=unknown"}))
    assert refused(c.get("/api/schedules"))


class FakeAppGoogle:
    on = True

    def email_of_cookie(self, value):
        return {"owner-cookie": OWNER, "trial-cookie": OTHER}.get(value)


class NoAccount:
    def email_of(self, cookie):
        return None


def request_with(headers: dict) -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})


def test_the_app_s_own_session_cookie_is_an_identity(env):
    configure(env, header=False)
    o = OW.Owner(NoAccount(), FakeAppGoogle())
    assert o.is_owner(request_with({"cookie": "__Host-sala_app=owner-cookie"}))
    assert not o.is_owner(request_with({"cookie": "__Host-sala_app=trial-cookie"}))
    assert not o.is_owner(request_with({"cookie": "__Host-sala_app=forged"}))
    assert not o.is_owner(request_with({}))


def test_the_app_cookie_wins_over_a_header_naming_another_account(env):
    configure(env)
    o = OW.Owner(NoAccount(), FakeAppGoogle())
    assert not o.is_owner(request_with({"cookie": "__Host-sala_app=trial-cookie", HEADER: OWNER}))


# -- the Advanced setting ----------------------------------------------------------------
def test_a_non_owner_cannot_save_advanced_and_never_reads_it_as_on(env):
    configure(env)
    c = env["client"]
    assert c.put("/api/prefs", json={"v3Advanced": True}, headers=as_(OWNER)).status_code == 200
    assert c.get("/api/prefs", headers=as_(OWNER)).json()["v3Advanced"] is True
    assert c.get("/api/prefs", headers=as_(OTHER)).json()["v3Advanced"] is False
    assert c.get("/api/prefs").json()["v3Advanced"] is False
    for headers in (as_(OTHER), {}):
        assert refused(c.put("/api/prefs", json={"v3Advanced": False}, headers=headers))
    assert json.loads(env["file"].read_text())["v3Advanced"] is True, "the owner's saved setting is untouched"
    r = c.put("/api/prefs", json={"showAll": True}, headers=as_(OTHER))
    assert r.status_code == 200 and r.json()["showAll"] is True and r.json()["v3Advanced"] is False


def test_with_no_list_advanced_saves_for_everyone(env):
    c = env["client"]
    assert c.put("/api/prefs", json={"v3Advanced": True}).status_code == 200
    assert c.get("/api/prefs").json()["v3Advanced"] is True


# -- the page ----------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/", "/overview", f"/s/{ADA_ID}"])
def test_the_page_says_data_owner_0_for_a_non_owner_only(env, path):
    configure(env)
    c = env["client"]
    assert 'data-owner="0"' in c.get(path, headers=as_(OTHER)).text
    assert 'data-owner="0"' in c.get(path).text
    assert "data-owner" not in c.get(path, headers=as_(OWNER)).text


def test_with_no_list_the_page_has_no_owner_mark(env):
    assert "data-owner" not in env["client"].get("/").text


def test_the_menu_script_keeps_the_switch_out_of_the_page_on_data_owner_0():
    src = (A.STATIC / "v3-menu.js").read_text()
    assert 'dataset.owner !== "0"' in src and "pop.append(sAdvanced)" in src


# -- the other routes behind Advanced: a lane's details, the Harness page, the Shell drawer -----------------------
GATED_GET_MORE = ["/api/harness", "/api/lanes/example-lane"]
GATED_POST_SHELL = ["/api/shell/open", "/api/shell/keys", "/api/shell/keylog"]


@pytest.mark.parametrize("path", GATED_GET_MORE)
def test_the_harness_and_a_lane_s_details_are_the_owner_s(env, path):
    configure(env)
    c = env["client"]
    assert c.get(path, headers=as_(OWNER)).status_code == 200, path
    assert refused(c.get(path, headers=as_(OTHER))), path
    assert refused(c.get(path)), path


@pytest.mark.parametrize("path", GATED_POST_SHELL)
def test_the_shell_routes_are_the_owner_s(env, path):
    configure(env)
    c = env["client"]
    # a body of the wrong type: the owner's request reaches the handler (it says 415 or 400, never 403 "owner only") and starts no shell
    odd = {"content": b"x", "headers": {"content-type": "text/plain"}}
    r = c.post(path, headers={**odd["headers"], **as_(OWNER)}, content=odd["content"])
    assert not refused(r), (path, r.status_code, r.text)
    for who in (as_(OTHER), {}):
        r = c.post(path, headers={**odd["headers"], **who}, content=odd["content"])
        assert refused(r), (path, r.status_code, r.text)


@pytest.mark.parametrize("path", GATED_GET_MORE)
def test_with_no_list_the_harness_and_a_lane_answer_everyone(env, path):
    assert env["client"].get(path, headers=as_(OTHER)).status_code == 200
