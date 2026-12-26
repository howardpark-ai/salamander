"""With an owner list sala-web answers only the owner (access.py, web/readme/046-the-owner.md).

Held, no browser, the route list read from the app itself:
  - every route is declared in access.LEVELS, and every declaration names a route; an undeclared path is the owner's;
  - with SALA_OWNER_EMAILS set, an account that is not on it, and a request with no identity, get 403 "owner only" from every route and method that is not
    declared open, and a websocket is refused; the open doors are not refused;
  - each of the owner's ways in still counts as the owner: the proxy's identity header, the gate's cookie, the app's cookie, the emergency link and the
    headers a local caller (the view door included) sends, with the sign-in guard on and off;
  - GET /api/tty-auth, which the proxy asks before /tty/: 204 for the owner, 403 for anyone else;
  - with no list nothing is refused.
All addresses are invented (example.test)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest
from starlette.routing import Route
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import access as ACS
from sala_web import account as ACC
from sala_web import appgoogle as AG
from sala_web import emergency as EM
from sala_web.app import create_app
from sala_web.config import Settings

_spec = importlib.util.spec_from_file_location("web_identity", Path(__file__).resolve().parents[2] / "lib" / "web-identity.py")
WI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(WI)

OWNER = "owner@example.test"
OTHER = "trial@example.test"
HEADER = "X-Test-Identity"
READS = ["/", "/api/sessions", "/api/chat", "/api/config", "/api/outbox/ada"]


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_REQUIRE_SIGNIN", "SALA_TRUSTED_PROXY_KEY_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))    # the emergency link's files
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    app.state.shutting_down.set()    # a stream that is answered ends at once, so a door left open fails here and does not hang
    return {"app": app, "client": TestClient(app, follow_redirects=False, base_url="https://testserver"), "mp": monkeypatch}


def configure(env):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    env["mp"].setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)


def concrete(path: str) -> str:
    return re.sub(r"\{\w+(:\w+)?\}", lambda m: {":int": "1", ":path": "a/b"}.get(m.group(1), "x"), path)


def requests_of(app, levels=(ACS.OWNER, ACS.ADMIN, ACS.APP_DOOR)):
    """(method, path) for every route of those levels, from the app's own list."""
    found = []
    for route in app.routes:
        if ACS.LEVELS.get(route.path, ACS.OWNER) not in levels:
            continue
        path = concrete(route.path)
        methods = getattr(route, "methods", None) or {"GET"}
        found += [(m, path + "/a.js" if route.path == "/static" else path) for m in sorted(methods)]
    return found


def refused(r) -> bool:
    return r.status_code == 403 and (r.request.method == "HEAD" or r.text == "owner only")


def test_every_route_has_a_declared_level_and_every_level_a_route(env):
    served = {route.path for route in env["app"].routes}
    assert served - set(ACS.LEVELS) == set(), "declare the new route in web/src/sala_web/access.py"
    assert set(ACS.LEVELS) - served == set()


def test_a_path_nobody_declared_is_the_owner_s():
    async def handler(request):
        raise AssertionError("not called")

    scope = {"type": "http", "method": "GET", "path": "/brand-new", "headers": [], "query_string": b""}
    assert ACS.level_of([Route("/brand-new", handler)], scope) == ACS.OWNER
    assert ACS.level_of([], scope) == ACS.OWNER


@pytest.mark.parametrize("headers", [{HEADER: OTHER}, {}], ids=["another-account", "no-identity"])
def test_a_request_that_is_not_the_owner_s_is_refused_on_every_route_that_is_not_open(env, headers):
    configure(env)
    asked = requests_of(env["app"])
    assert len(asked) > 100
    served = [(m, p) for m, p in asked if not refused(env["client"].request(m, p, headers=headers))]
    assert served == []


@pytest.mark.parametrize("path", ["/api/no-such-route", "/api/sessions/", "/tty/"])
def test_a_path_with_no_route_is_refused_too(env, path):
    configure(env)
    assert refused(env["client"].get(path, headers={HEADER: OTHER}))


def test_a_websocket_is_refused_on_every_path(env):
    configure(env)
    for path in sorted({p for _, p in requests_of(env["app"])}):
        with pytest.raises(WebSocketDisconnect) as stopped:
            with env["client"].websocket_connect(path, headers={HEADER: OTHER}):
                pass
        assert stopped.value.code == ACS.WS_POLICY_CLOSE, path


def test_the_open_doors_answer_an_account_that_is_not_the_owner(env):
    configure(env)
    opened = requests_of(env["app"], levels=(ACS.OPEN,))
    assert opened
    assert [(m, p) for m, p in opened if refused(env["client"].request(m, p, headers={HEADER: OTHER}))] == []


def test_the_app_s_update_is_open_on_the_app_door_alone(env):
    configure(env)
    c = env["client"]
    assert refused(c.get("/app-update/latest", headers={HEADER: OTHER}))
    assert not refused(c.get("/app-update/latest", headers={"X-Sala-Door": "app"}))


def test_every_path_the_sign_in_guard_leaves_open_is_open_to_a_non_owner_too(env):
    from sala_web import signin_guard as SG

    for path, methods in SG.ALLOWED.items():
        for method in methods:
            scope = {"type": "http", "method": method, "path": path, "headers": [], "query_string": b"", "root_path": ""}
            assert ACS.level_of(env["app"].routes, scope) == ACS.OPEN, (method, path)


def owner_is_served(client, **kwargs):
    for path in [*READS, "/api/tty-auth"]:
        r = client.get(path, **kwargs)
        assert r.status_code < 300, (path, r.status_code, r.text[:200])


@pytest.mark.parametrize("guard", ["", "1"])
def test_the_owner_by_the_proxy_s_identity_header(env, guard):
    configure(env)
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", guard)
    owner_is_served(env["client"], headers={HEADER: OWNER})


@pytest.mark.parametrize("guard", ["", "1"])
def test_the_owner_by_the_gate_s_cookie(env, guard):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", guard)
    env["mp"].setattr(ACC.Account, "email_of", lambda self, cookie: OWNER if cookie and "gate=owner" in cookie else OTHER if cookie else None)
    owner_is_served(env["client"], headers={"cookie": "gate=owner"})
    assert refused(env["client"].get("/api/sessions", headers={"cookie": "gate=trial"}))


@pytest.mark.parametrize("guard", ["", "1"])
def test_the_owner_by_the_app_s_cookie(env, guard):
    env["mp"].setenv("SALA_OWNER_EMAILS", OWNER)
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", guard)
    env["mp"].setattr(AG.AppGoogle, "email_of_cookie", lambda self, value: {"owner": OWNER, "trial": OTHER}.get(value))
    env["app"].state.app_google._configured = env["app"].state.app_google._listed = True
    owner_is_served(env["client"], headers={"cookie": f"{AG.COOKIE}=owner", "X-Sala-Door": "app"})
    assert refused(env["client"].get("/api/sessions", headers={"cookie": f"{AG.COOKIE}=trial"}))


@pytest.mark.parametrize("guard", ["", "1"])
def test_the_owner_by_the_emergency_link(env, guard):
    configure(env)
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", guard)
    c = env["client"]
    r = c.post("/app-signin/link", data={"code": EM.Store().issue()})
    assert r.status_code == 303
    session = r.headers["set-cookie"].split(";")[0]
    assert session.startswith(EM.COOKIE + "=")
    owner_is_served(c, headers={"cookie": session})


@pytest.mark.parametrize("guard", ["", "1"])
def test_a_local_caller_and_the_view_door_send_the_owner_s_identity(env, guard):
    configure(env)
    env["mp"].setenv("SALA_REQUIRE_SIGNIN", guard)
    sent = dict(WI.headers())
    assert sent == {HEADER: OWNER}
    owner_is_served(env["client"], headers=sent)
    assert not refused(env["client"].get("/api/quota", headers=sent))


def test_the_terminal_s_question_is_refused_to_anyone_but_the_owner(env):
    configure(env)
    c = env["client"]
    assert c.get("/api/tty-auth", headers={HEADER: OWNER}).status_code == 204
    assert refused(c.get("/api/tty-auth", headers={HEADER: OTHER}))
    assert refused(c.get("/api/tty-auth"))


def test_with_no_list_nothing_is_refused(env):
    c = env["client"]
    for headers in ({}, {HEADER: OTHER}):
        owner_is_served(c, headers=headers)
    assert dict(WI.headers()) == {}
    with pytest.raises(WebSocketDisconnect) as stopped:
        with c.websocket_connect("/api/sessions"):
            pass
    assert stopped.value.code != ACS.WS_POLICY_CLOSE
