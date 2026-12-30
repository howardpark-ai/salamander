"""The Machines and Usage analysis pages and their data are an admin's (access.ADMIN, owner.Owner.is_admin).

The board server is test_signin_gate's stand-in on loopback: a synthetic admin (yes, "admin"), an ordinary member (no, "not_admin") and people whose role
is not known (no answer, an address it does not know, no identity, a yes that does not say admin). Addresses are made up. The no, the no answer and the
missing identity are refused before the admin rule, as on every route; the admin rule itself is what a yes that does not say admin meets.

What a wrong answer costs: a member who reads the machines and what was spent; the owner locked out of them on a server with no board at all.

Not covered: the Runners page's own refusal (it is the board's page and the board's rule), a real key and board server."""

from __future__ import annotations

import json
import logging

import pytest
from starlette.testclient import TestClient

from sala_web import emergency as EM
from sala_web.app import create_app
from sala_web.config import Settings
from test_signin_check import key  # noqa: F401  (key is a fixture)
from test_signin_gate import DECIDES, HEADER, BoardServer

ADMIN, MEMBER, STRANGE = "admin@example.test", "member@example.test", "nobody@example.test"
PAGES = ["/machines", "/usage", "/lane/api"]
DATA = ["/api/machines", "/api/usage", "/api/usage/digest", "/api/usage/replies",
        "/api/quota", "/api/credit", "/api/spend", "/api/bedrock-key", "/api/lanes/api"]   # last 5: lane cards, spend
CARD_TOPICS = ["quota", "credit", "spend", "bedrock", "lane"]       # the same answers, pushed on the page's stream
# what every account the server lets in keeps
KEPT = ["/", "/agents", "/jobs", "/api/sessions"]


@pytest.mark.parametrize("admin,to", [(True, "usage"), (False, "agents")], ids=["admin", "member"])
def test_the_old_overview_address_redirects_by_account_with_its_query(env, admin, to):
    r = get(env, "/overview?x=1", ADMIN if admin else let_in_without_admin(env))
    assert (r.status_code, r.headers["location"], r.headers["cache-control"]) == (302, f"{to}?x=1", "no-store")


@pytest.fixture
def server():
    s = BoardServer()
    s.answers[MEMBER] = "no"
    s.reasons[MEMBER] = "not_admin"
    yield s
    s.close()


@pytest.fixture
def env(tmp_path, monkeypatch, server, key):
    """A server with a board server named, whose answer therefore decides, and no owner list."""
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


def codes(env, who) -> set:
    return {get(env, path, who).status_code for path in PAGES + DATA}


def let_in_without_admin(env) -> str:
    """A yes that does not say admin: the board lets this account in, and only the admin rule keeps it off the three pages."""
    env["server"].reasons[STRANGE] = "member"
    return STRANGE


@pytest.mark.parametrize("listed", ["", f"{MEMBER},{STRANGE}"], ids=["no-list", "a-list-without-the-admin"])
def test_an_admin_has_the_pages_and_their_data_and_an_ordinary_member_has_neither(env, listed):
    env["mp"].setenv("SALA_OWNER_EMAILS", listed)          # not read while a board server is named: it admits and refuses no one
    assert passes(env, ADMIN) == set(PAGES + DATA)
    assert passes(env, MEMBER) == set()
    assert codes(env, MEMBER) == {403}


@pytest.mark.parametrize("answer,code", [("down", 503), ("no", 403)], ids=["no-answer", "unknown-address"])
def test_an_unknown_role_is_refused(env, answer, code):
    env["server"].answers[STRANGE] = answer
    assert codes(env, STRANGE) == {code}


def test_no_identity_is_refused(env):
    assert codes(env, None) == {401}


@pytest.mark.parametrize("deciding", ["", "1"], ids=["decides-unset", "decides-on"])
def test_a_yes_that_does_not_say_admin_is_refused(env, deciding):
    env["mp"].setenv(DECIDES, deciding)
    who = let_in_without_admin(env)
    assert passes(env, who) == set()
    assert codes(env, who) == {403}
    assert [p for p in KEPT if get(env, p, who).status_code >= 300] == []
    assert passes(env, ADMIN) == set(PAGES + DATA)


@pytest.mark.parametrize("path", PAGES + DATA)
def test_a_member_is_refused(env, path):
    assert refused(get(env, path, let_in_without_admin(env)))
    assert not refused(get(env, path, ADMIN))


def carried(env, who) -> set:
    """The lane-card topics the page's stream says it brings this account (a stopping server's stream ends at once)."""
    r = get(env, "/api/stream?lane=api&watch=rows," + ",".join(CARD_TOPICS), who)
    said = json.loads(r.text.split("event: version\ndata: ", 1)[1].split("\n", 1)[0])
    assert "rows" in said["carries"]
    return set(said["carries"]) & set(CARD_TOPICS)


def test_the_stream_brings_a_member_no_lane_card(env):
    assert carried(env, let_in_without_admin(env)) == set()
    assert carried(env, ADMIN) == set(CARD_TOPICS)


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
    who = let_in_without_admin(env)
    assert refused(get(env, "/api/usage", who))
    got = [r.getMessage() for r in caplog.records if r.getMessage().startswith("sign-in refused")]
    assert [line.partition(" time=")[0] for line in got] == ["sign-in refused: reason=not_admin route=/api/usage"]
    assert not any(who in r.getMessage() for r in caplog.records if r.name.startswith("sala_web"))


@pytest.mark.parametrize("path", ["/", "/agents", "/jobs", "/chat"])
def test_the_served_page_is_marked_for_anyone_the_rule_refuses(env, monkeypatch, path):
    monkeypatch.setenv("SALA_CHAT_SESSION", "my-chat")   # with none set, /chat only redirects
    assert ' data-admin="0"' in get(env, path, let_in_without_admin(env)).text
    assert "data-admin=" not in get(env, path, ADMIN).text.split(">", 2)[1]


def test_the_terminal_page_is_marked_too(env):
    assert '<html lang="en" data-admin="0"' in get(env, "/terminal", let_in_without_admin(env)).text
    assert '<html lang="en">' in get(env, "/terminal", ADMIN).text
