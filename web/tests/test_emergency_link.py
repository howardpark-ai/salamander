"""The emergency sign-in link (emergency.py, routes_emergency.py, `sala sign-in-link`; web/readme/218-the-emergency-link.md): a one-time link issued in a shell on
the web server's machine signs one browser in as the owner with no board server.

Every file is under a temporary state folder, the clock is a fake the test moves, and the command line runs against an isolated HOME.

What a wrong answer costs: a link that works twice or after its ten minutes, a code or a cookie on disk or in a log, a request over the network that issues
one, a way in that needs the board server after all.

Not covered: a real browser running the page's script, the sign-in proxy in front."""

from __future__ import annotations

import logging
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest
from starlette.routing import WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import emergency as EM
from sala_web.app import create_app
from sala_web.config import Settings

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://testserver"
ROSTER = "/api/harness"          # one of the owner's routes (403 for anyone else)
OWNER = "owner@example.test"
OTHER = "other@example.test"
IDENT = "X-Forwarded-User"


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path, clock):
    return EM.Store(tmp_path / "links", clock=clock)


def files_of(store) -> str:
    return "".join(p.read_text() for p in store.directory.iterdir() if p.is_file())


def cookie(session: str) -> str:
    return f"theme=dark; {EM.COOKIE}={session}"


# --- what is kept ------------------------------------------------------------------------------------------------------------------------------

def test_a_link_works_once_and_only_hashes_are_kept(store):
    code = store.issue()
    assert EM.TOKEN_RE.fullmatch(code) and code not in files_of(store)
    session = store.redeem(code)
    assert session and session != code
    assert store.redeem(code) is None
    assert store.signed_in(cookie(session))
    kept = files_of(store)
    assert code not in kept and session not in kept
    assert stat.S_IMODE(store.directory.stat().st_mode) == 0o700
    assert {stat.S_IMODE(p.stat().st_mode) for p in store.directory.iterdir()} == {0o600}
    events = (store.directory / EM.EVENTS).read_text()
    assert [line.split(" ", 1)[1] for line in events.splitlines()] == ["issued: one link, 600 s", "used: one browser signed in, 3600 s",
                                                                      "use refused: no such live link"]


def test_the_link_ends_after_ten_minutes_and_the_session_after_an_hour(store, clock):
    code = store.issue()
    clock.now += EM.LINK_S
    assert store.redeem(code) is None
    session = store.redeem(store.issue())
    clock.now += EM.SESSION_S - 1
    assert store.signed_in(cookie(session))
    clock.now += 2
    assert not store.signed_in(cookie(session))


def test_a_new_link_replaces_the_one_before_and_a_new_session_the_one_before(store):
    first = store.issue()
    second = store.issue()
    assert store.redeem(first) is None
    a = store.redeem(second)
    b = store.redeem(store.issue())
    assert not store.signed_in(cookie(a)) and store.signed_in(cookie(b))


def test_issues_are_limited(store, clock):
    for _ in range(EM.ISSUE_MAX):
        store.issue()
    with pytest.raises(EM.TooMany):
        store.issue()
    assert "issue refused: too many" in (store.directory / EM.EVENTS).read_text()
    clock.now += EM.ISSUE_WINDOW_S
    assert store.issue()


@pytest.mark.parametrize("value", ["", "a", "a" * 43, "a" * 44, "../" * 15, "\u00e9" * 43])
def test_anything_else_signs_nobody_in(store, value):
    store.redeem(store.issue())
    assert store.redeem(value) is None
    assert not store.signed_in(cookie(value)) and not store.signed_in(None)


def test_a_state_file_others_can_read_signs_nobody_in(store):
    session = store.redeem(store.issue())
    os.chmod(store.directory / EM.STATE, 0o644)
    assert not store.signed_in(cookie(session))


def test_sign_out_ends_the_session_it_is_given_and_no_other(store):
    session = store.redeem(store.issue())
    store.sign_out(cookie("b" * 43))
    assert store.signed_in(cookie(session))
    store.sign_out(cookie(session))
    assert not store.signed_in(cookie(session))


def events_of(store) -> list[str]:
    return [line.split(" ", 1)[1] for line in (store.directory / EM.EVENTS).read_text().splitlines()]


def full(*_):
    raise OSError(28, "No space left on device")


def test_a_save_that_fails_hands_out_nothing_and_is_logged_as_failed(store, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(EM.os, "fsync", full)
        with pytest.raises(OSError):
            store.issue()
    assert not (store.directory / EM.STATE).exists()
    code = store.issue()
    with monkeypatch.context() as m:
        m.setattr(EM.os, "fsync", full)
        with pytest.raises(OSError):
            store.redeem(code)
    session = store.redeem(code)                  # the failed use left the link as it was
    assert session
    with monkeypatch.context() as m:
        m.setattr(EM.os, "fsync", full)
        store.sign_out(cookie(session))
    assert store.signed_in(cookie(session))
    assert events_of(store) == ["issue failed: the state could not be saved", "issued: one link, 600 s", "use failed: the state could not be saved",
                                "used: one browser signed in, 3600 s", "sign-out failed: the state could not be saved"]


# --- the command -------------------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def shell(tmp_path):
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home"), "XDG_STATE_HOME": str(tmp_path / "state-home"),
           "XDG_CONFIG_HOME": str(tmp_path / "config-home"), "SALA_CONFIG": str(tmp_path / "no-config"), "SALA_LOG_DIR": str(tmp_path / "logs"),
           "SALA_STATE_DIR": str(tmp_path / "salastate")}
    (tmp_path / "home").mkdir()

    def run(*args, **extra):
        return subprocess.run(["bash", str(ROOT / "bin" / "salamander"), "sign-in-link", *args], env={**env, **extra}, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=60)
    run.directory = tmp_path / "state-home" / "salamander" / "web-signin-link"
    return run


def test_the_command_prints_one_link_that_the_web_app_takes(shell):
    r = shell("--url", "https://web.example.test/")
    assert r.returncode == 0, r.stderr
    m = re.fullmatch(r"https://web\.example\.test/app-signin/link#([A-Za-z0-9_-]{43})\n", r.stdout)
    assert m, r.stdout
    assert m.group(1) not in r.stderr and m.group(1) not in files_of(EM.Store(shell.directory))
    assert EM.Store(shell.directory).redeem(m.group(1))


def test_the_commands_address_comes_from_the_session_link_setting_or_is_left_out(shell):
    r = shell(SALA_SESSION_URL="https://web.example.test/sessions/s/{id}")
    assert r.stdout.startswith("https://web.example.test/sessions/app-signin/link#"), r.stdout
    r = shell()
    assert r.returncode == 0 and r.stdout.startswith("/app-signin/link#") and "in front of it" in r.stderr


def test_the_links_own_address_setting_wins_over_the_session_link_one(shell, tmp_path):
    """Where session links name another server (the board's), the link names sala-web's own address: from the config file or the environment."""
    session = "https://board.example.test/s/{id}"
    (tmp_path / "config").write_text(f"SALA_SESSION_URL='{session}'\nSALA_SIGNIN_LINK_URL=https://web.example.test/\n")
    for r in (shell(SALA_CONFIG=str(tmp_path / "config")), shell(SALA_SESSION_URL=session, SALA_SIGNIN_LINK_URL="https://web.example.test")):
        assert r.returncode == 0 and r.stdout.startswith("https://web.example.test/app-signin/link#"), r.stdout
    r = shell("--url", "https://other.example.test", SALA_SIGNIN_LINK_URL="https://web.example.test")
    assert r.stdout.startswith("https://other.example.test/app-signin/link#"), r.stdout
    r = shell(SALA_SIGNIN_LINK_URL="web.example.test")
    assert r.returncode == 2 and r.stdout == "" and "SALA_SIGNIN_LINK_URL" in r.stderr


def test_the_commands_refusals(shell):
    assert shell("--help").returncode == 0
    for bad in (("--url",), ("now",), ("--url", "javascript:alert(1)"), ("--url", "https://web.example.test/#x")):
        r = shell(*bad)
        assert r.returncode == 2 and r.stdout == "", bad
    assert not shell.directory.exists()
    for _ in range(EM.ISSUE_MAX):
        assert shell().returncode == 0
    r = shell()
    assert r.returncode == 1 and r.stdout == ""


# --- the web app -------------------------------------------------------------------------------------------------------------------------------

@pytest.fixture(params=["http://127.0.0.1:9", ""], ids=["board-not-there", "no-board"])
def web(tmp_path, monkeypatch, request):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", request.param)            # a board server that is not there, or none named (the owner list decides)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)
    with TestClient(app, base_url=ORIGIN) as c:
        c.store = EM.Store()
        c.other_identity = 503 if request.param else 403     # a board that cannot be asked admits nobody; the list refuses one it does not name
        yield c


def use(c, code, addr="203.0.113.1"):
    return c.post(EM.ROUTE, data={"code": code}, headers={"x-forwarded-for": addr, "content-type": "application/x-www-form-urlencoded"},
                  follow_redirects=False)


def test_the_page_opens_with_no_identity_and_uses_nothing_up(web):
    code = web.store.issue()
    r = web.get(EM.ROUTE)
    assert r.status_code == 200 and '<form method="post">' in r.text and code not in r.text
    assert r.headers["cache-control"] == "no-store" and r.headers["referrer-policy"] == "no-referrer" and r.headers["x-frame-options"] == "DENY"
    assert web.head(EM.ROUTE).status_code in (200, 401)          # HEAD is not on the open list
    assert use(web, code).status_code == 303


def test_a_code_signs_one_browser_in_as_the_owner_once_and_no_log_holds_it(web, caplog):
    caplog.set_level(logging.DEBUG)
    assert web.get("/api/config").status_code == 401
    code = web.store.issue()
    r = use(web, code)
    assert r.status_code == 303 and r.headers["location"] == "/"
    set_cookie = r.headers["set-cookie"]
    session = set_cookie.split(";")[0].split("=", 1)[1]
    assert set_cookie.startswith(f"{EM.COOKIE}=") and all(x in set_cookie for x in ("; Secure", "; HttpOnly", "; Path=/", "; SameSite=Lax", "=3600"))
    web.cookies.clear()
    assert web.get("/api/config").status_code == 401
    assert web.get("/api/config", headers={"cookie": cookie(session)}).status_code == 200
    assert web.get(ROSTER, headers={"cookie": cookie(session)}).status_code != 403
    assert web.get(ROSTER, headers={IDENT: OTHER}).status_code == web.other_identity     # the owner's routes are still the owner's
    again = use(web, code)
    assert again.status_code == 400 and again.text == "sign-in failed" and "set-cookie" not in again.headers
    ours = "\n".join(x.getMessage() for x in caplog.records if x.name.startswith("sala_web"))
    assert code not in ours and session not in ours
    assert "emergency sign-in: a link was used" in ours and "emergency sign-in: refused: no such live link" in ours


def test_a_use_that_cannot_be_saved_signs_nobody_in_and_says_so(web, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    code = web.store.issue()
    with monkeypatch.context() as m:
        m.setattr(EM.os, "fsync", full)
        r = use(web, code)
    assert r.status_code == 400 and r.text == "sign-in failed" and "set-cookie" not in r.headers
    ours = "\n".join(x.getMessage() for x in caplog.records if x.name.startswith("sala_web"))
    assert "emergency sign-in: the store cannot be written (OSError)" in ours
    assert "no such live link" not in ours and "a link was used" not in ours


def test_sign_out_ends_it(web):
    session = use(web, web.store.issue()).headers["set-cookie"].split(";")[0].split("=", 1)[1]
    web.cookies.clear()
    r = web.get("/app-signin/signout", headers={"cookie": cookie(session)}, follow_redirects=False)
    assert r.status_code == 303 and f"{EM.COOKIE}=;" in "\n".join(r.headers.get_list("set-cookie"))
    assert web.get("/api/config", headers={"cookie": cookie(session)}).status_code == 401


def test_no_request_issues_a_link_and_tries_are_limited(web, tmp_path):
    for method in ("GET", "POST", "PUT", "DELETE", "PATCH"):
        web.request(method, EM.ROUTE, headers={"x-forwarded-for": "203.0.113.6"})     # where the button exists, a POST with no code is its press
    for _ in range(5):
        use(web, "a" * 43, addr="203.0.113.7")
    assert use(web, "a" * 43, addr="203.0.113.7").status_code == 429
    assert not {"link", "issued"} & set(web.store._read())          # the button's count of tries may be kept, a link never
    code = web.store.issue()
    assert use(web, code, addr="203.0.113.7").status_code == 429          # the limited client's good code is not looked at
    assert use(web, code, addr="203.0.113.8").status_code == 303


# --- a server with no sign-in rule -------------------------------------------------------------------------------------------------------------

@pytest.fixture
def bare(tmp_path, monkeypatch):
    """No board check, no required sign-in, no owner list: the server itself refuses nobody who carries no emergency cookie."""
    for name in ("SALA_REQUIRE_SIGNIN", "SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_TRUSTED_PROXY_KEY_FILE",
                 "SALA_SIGNIN_CHECK_URL", "SALA_SIGNIN_CHECK_DECIDES", "SALA_BOARD_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    app = create_app(settings)

    async def probe(ws):
        await ws.accept()
        await ws.send_text("hello")
        await ws.close()

    app.router.routes.append(WebSocketRoute("/srv/u/probe", probe))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as c:
        c.store = EM.Store()
        yield c


@pytest.mark.parametrize("headers", [
    [("cookie", f"{EM.COOKIE}=made-up")],
    [("cookie", f"theme=dark; {EM.COOKIE}={'a' * 43}")],
    [("cookie", f"{EM.COOKIE}=")],
    [("cookie", "theme=dark"), ("cookie", f"{EM.COOKIE}=made-up")],          # any Cookie header, not only the first
], ids=["made-up", "well-shaped", "empty", "second-header"])
def test_a_made_up_emergency_cookie_is_refused_where_no_sign_in_is_asked(bare, headers):
    bare.store.redeem(bare.store.issue())                                      # a session is live, and this is not it
    for path in ("/api/tty-auth", "/api/config", "/no/such/route"):
        assert bare.get(path, headers=headers).status_code == 401, path
    with pytest.raises(WebSocketDisconnect) as e:
        with bare.websocket_connect("/srv/u/probe", headers=dict(headers[-1:])):
            pass
    assert e.value.code == 1008


def test_a_live_emergency_session_is_admitted_and_an_ended_one_is_not(bare):
    first = bare.store.redeem(bare.store.issue())
    held = {"cookie": cookie(first)}
    assert bare.get("/api/tty-auth", headers=held).status_code == 204
    assert bare.get("/api/config", headers=held).status_code == 200
    with bare.websocket_connect("/srv/u/probe", headers=held) as ws:
        assert ws.receive_text() == "hello"
    bare.store.redeem(bare.store.issue())                                      # another link's use ends the session before it
    assert bare.get("/api/tty-auth", headers=held).status_code == 401


@pytest.mark.parametrize("headers", [{}, {"cookie": "theme=dark"}, {"cookie": f"x{EM.COOKIE}=1; {EM.COOKIE}_x=1; a={EM.COOKIE}=1"}],
                         ids=["none", "another", "look-alikes"])
def test_without_the_emergency_cookie_a_server_with_no_sign_in_answers_as_before(bare, headers):
    assert bare.get("/api/tty-auth", headers=headers).status_code == 204
    assert bare.get("/api/config", headers=headers).status_code == 200
    with bare.websocket_connect("/srv/u/probe", headers=headers) as ws:
        assert ws.receive_text() == "hello"
