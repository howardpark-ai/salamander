"""The Machines and Usage analysis pages and their data are an admin's (access.ADMIN, owner.Owner.is_admin).

The board server is test_signin_gate's stand-in on loopback: a synthetic admin (yes, "admin"), an ordinary member (no, "not_admin") and people whose role
is not known (no answer, an address it does not know, no identity, a yes that does not say admin). Addresses are made up.

What a wrong answer costs: a member who reads the machines and what was spent; the owner locked out of them on a server with no board at all.

Not covered: the Runners page's own refusal (it is the board's page and the board's rule), a real key and board server."""

from __future__ import annotations

import logging

import pytest
from starlette.testclient import TestClient

from sala_web import emergency as EM
from sala_web.app import create_app
from sala_web.config import Settings
from test_signin_check import key  # noqa: F401  (key is a fixture)
from test_signin_gate import DECIDES, HEADER, BoardServer

ADMIN, MEMBER, STRANGE = "admin@example.test", "member@example.test", "nobody@example.test"
PAGES = ["/machines", "/usage"]
DATA = ["/api/machines", "/api/usage", "/api/usage/digest", "/api/usage/replies"]
# what every account the server lets in keeps
KEPT = ["/", "/overview", "/jobs", "/api/sessions", "/api/quota"]


@pytest.fixture
def server():
    s = BoardServer()
    s.answers[MEMBER] = "no"
    s.reasons[MEMBER] = "not_admin"
    yield s
    s.close()


@pytest.fixture
def env(tmp_path, monkeypatch, server, key):
    """A server with a board server named and its answer compared, not deciding, and no owner list: only the admin rule refuses anyone."""
    for name in ("SALA_OWNER_EMAILS", "SALA_ACCOUNT_SOURCE", "SALA_REQUIRE_SIGNIN", "SALA_TRUSTED_PROXY_KEY_FILE", DECIDES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", server.url)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    app.state.shutting_down.set()
    ended: list = []
    app.state.signin_gate.end_terminals = lambda: ended.append(True)      # no real process is ever hung up from a test
    return {"app": app, "client": TestClient(app, follow_redirects=False, base_url="https://testserver"), "mp": monkeypatch, "server": server, "ended": ended}


def get(env, path, who):
    return env["client"].get(path, headers={HEADER: who} if who else {})


def refused(r) -> bool:
    return r.status_code == 403 and r.text == "owner only"


def passes(env, who) -> set:
    return {path for path in PAGES + DATA if not refused(get(env, path, who))}


@pytest.mark.parametrize("listed", ["", f"{ADMIN},{MEMBER},{STRANGE}"], ids=["no-list", "on-the-list"])
def test_an_admin_has_the_pages_and_their_data_and_an_ordinary_member_has_neither(env, listed):
    env["mp"].setenv("SALA_OWNER_EMAILS", listed)
    assert passes(env, ADMIN) == set(PAGES + DATA)
    assert passes(env, MEMBER) == set()
    assert [p for p in KEPT if get(env, p, MEMBER).status_code >= 300] == []


@pytest.mark.parametrize("answer", ["down", "no"], ids=["no-answer", "unknown-address"])
def test_an_unknown_role_is_refused(env, answer):
    env["server"].answers[STRANGE] = answer
    assert passes(env, STRANGE) == set()


def test_no_identity_is_refused(env):
    assert passes(env, None) == set()


@pytest.mark.parametrize("deciding", ["", "1"], ids=["compared", "deciding"])
def test_a_yes_that_does_not_say_admin_is_refused(env, deciding):
    env["mp"].setenv(DECIDES, deciding)
    env["server"].reasons[STRANGE] = "member"
    assert passes(env, STRANGE) == set()
    assert passes(env, ADMIN) == set(PAGES + DATA)


def test_the_admin_role_never_widens_the_owner_list(env):
    env["mp"].setenv("SALA_OWNER_EMAILS", MEMBER)
    assert passes(env, ADMIN) == set()


def test_an_emergency_session_is_an_admin(env):
    r = env["client"].post("/app-signin/link", data={"code": EM.Store().issue()})
    cookie = r.headers["set-cookie"].split(";")[0]
    assert [p for p in PAGES + DATA if refused(env["client"].get(p, headers={"cookie": cookie}))] == []


def test_with_no_board_server_named_the_owner_s_rule_is_all(env):
    env["mp"].delenv("SALA_SIGNIN_CHECK_URL")
    assert passes(env, None) == set(PAGES + DATA)
    env["mp"].setenv("SALA_OWNER_EMAILS", ADMIN)
    assert passes(env, ADMIN) == set(PAGES + DATA)
    assert passes(env, MEMBER) == set()


def test_a_refusal_is_one_log_line_with_no_address(env, caplog):
    caplog.set_level(logging.DEBUG)
    assert refused(get(env, "/api/usage", MEMBER))
    got = [r.getMessage() for r in caplog.records if r.getMessage().startswith("access refused")]
    assert got == ["access refused: '/api/usage', admin only"]
    assert not any(MEMBER in r.getMessage() for r in caplog.records if r.name.startswith("sala_web"))


@pytest.mark.parametrize("path", ["/", "/overview", "/jobs", "/chat"])
def test_the_served_page_is_marked_for_anyone_the_rule_refuses(env, monkeypatch, path):
    monkeypatch.setenv("SALA_CHAT_SESSION", "my-chat")   # with none set, /chat only redirects
    assert ' data-admin="0"' in get(env, path, MEMBER).text
    assert "data-admin=" not in get(env, path, ADMIN).text.split(">", 2)[1]


def test_the_terminal_page_is_marked_too(env):
    assert '<html lang="en" data-admin="0"' in get(env, "/terminal", MEMBER).text
    assert '<html lang="en">' in get(env, "/terminal", ADMIN).text


def test_asking_with_the_gate_off_ends_no_terminal(env):
    assert not refused(get(env, "/api/usage", ADMIN))
    env["server"].answers[ADMIN] = "no"
    gate = env["app"].state.signin_gate
    before = gate.clock
    gate.clock = lambda: before() + 3600          # past the held answer's life: asked again
    assert refused(get(env, "/api/usage", ADMIN))
    assert env["ended"] == []
