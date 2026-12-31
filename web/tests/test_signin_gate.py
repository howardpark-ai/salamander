"""The board server's answer decides who may use the web server (signin_gate.py, web/docs/spec/sign-in-check.md), on where SALA_SIGNIN_CHECK_URL names a board
server or SALA_SIGNIN_CHECK_DECIDES is on.

The board server is a stand-in on loopback that answers yes, no or nothing (503) per address; the pass is test_signin_check.py's stand-in script. The
gate's clock is moved, so nothing sleeps through an answer's life. The web terminals are stand-in processes. Addresses are made up.

What a wrong answer costs: a removed account that keeps its page, its open stream, its terminal or its phone notices; an unreachable board server that
lets someone in, or signs the Android app out; the emergency way in that needs the board; an address, a token or a pass in the journal.

Not covered: the board server's own rules (its contract's tests), a real key and its approval, a real ttyd, the Android app."""

from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from sala_web import appgoogle as AG
from sala_web import emergency as EM
from sala_web import webpush as WP
from test_app_google import Clock as GoogleClock
from test_app_google import build, files, nonce_of, post_google, token  # noqa: F401  (files is a fixture)
from test_app_signin import KEY_HEADER, OWNER, PROXY_KEY, STRANGER, board, board_start, clock, code_of, pickup, relay  # noqa: F401  (board and clock are fixtures)
from test_live_stream import Stream, live  # noqa: F401  (live is a fixture)
from test_push import Browser, item
from test_signin_check import PASS, key  # noqa: F401  (key is a fixture)

ADDRESS = "user@example.test"
OTHER = "second@example.test"
HEADER = "X-Test-Identity"
ME = {HEADER: ADDRESS}
DECIDES = "SALA_SIGNIN_CHECK_DECIDES"
URL = "SALA_SIGNIN_CHECK_URL"


class BoardServer:
    """`answers[address]` is "yes", "no" or "down" (else `default`); `reasons[address]` overrides the reason ("admin" for a yes, "unknown_address" for a no);
    `calls` is the addresses asked, in order; `delay` holds every reply."""

    def __init__(self):
        self.answers: dict[str, str] = {}
        self.reasons: dict[str, str] = {}
        self.default = "yes"
        self.calls: list[str] = []
        self.delay = 0.0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                address = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["address"]
                outer.calls.append(address)
                time.sleep(outer.delay)
                word = outer.answers.get(address, outer.default)
                yes = word == "yes"
                reply = json.dumps({"allowed": yes, "reason": outer.reasons.get(address, "admin" if yes else "unknown_address"), "member": "Pat" if yes else None,
                                    "expires_at": 4_000_000_000}).encode()
                self.send_response(503 if word == "down" else 200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def server():
    s = BoardServer()
    yield s
    s.close()


def turn_on(monkeypatch, server) -> None:
    monkeypatch.setenv(URL, server.url)
    monkeypatch.setenv(DECIDES, "1")


def turn_off(monkeypatch) -> None:
    """An install with no board server: its own lists decide."""
    monkeypatch.delenv(URL, raising=False)
    monkeypatch.delenv(DECIDES, raising=False)


@pytest.fixture
def env(tmp_path, monkeypatch, server, key):
    """A server behind a gate that forwards the identity header: no owner list, no sign-in guard, no proxy key."""
    for name in ("SALA_OWNER_EMAILS", "SALA_ACCOUNT_SOURCE", "SALA_REQUIRE_SIGNIN", "SALA_TRUSTED_PROXY_KEY_FILE", DECIDES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    turn_on(monkeypatch, server)
    return server


def quiet(app) -> list:
    """The app's gate ends no real process here: what it would have ended is listed."""
    ended: list = []
    gate = getattr(app.state, "signin_gate", None)
    if gate is not None:
        gate.end_terminals = lambda: ended.append(True)
        gate.live = True                                               # as the service's own server is (app.main)
    app.state.ended = ended
    return ended


@pytest.fixture
def app(tmp_path, monkeypatch, env, files):
    a = build(tmp_path, monkeypatch, GoogleClock())
    quiet(a)
    return a


@pytest.fixture
def c(app):
    with TestClient(app) as client:
        yield client


@pytest.fixture
def journal(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


def later(app, seconds: float) -> None:
    """Move the gate's clock on."""
    gate = app.state.signin_gate
    before = gate.clock
    gate.clock = lambda: before() + seconds


def lines(caplog) -> list[str]:
    """The gate's own lines and the refusal lines (refusal_log.py), the latter without their time."""
    loggers = ("sala_web.signin_gate", "sala_web.refusals")
    return [r.getMessage().partition(" time=")[0] for r in caplog.records if r.name in loggers]


def refusals_of(caplog) -> list[str]:
    return [x for x in lines(caplog) if x.startswith("sign-in refused:")]


def said(caplog, words: str) -> bool:
    """A warning of the gate holds `words`, within five seconds: the watcher's first look runs beside the server's start."""
    for _ in range(250):
        if any(words in r.getMessage() for r in list(caplog.records) if r.name == "sala_web.signin_gate" and r.levelno == logging.WARNING):
            return True
        time.sleep(0.02)
    return False


def get(c, path="/api/prefs", headers=ME, **kw):
    return c.get(path, headers=headers, follow_redirects=False, **kw)


# --- no board server named: the lists, as before -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("value", [None, "", "0", "off"])
def test_with_no_board_server_named_and_the_setting_off_nothing_changes(app, env, monkeypatch, journal, value):
    env.default = "no"
    turn_off(monkeypatch)
    if value is not None:
        monkeypatch.setenv(DECIDES, value)
    with TestClient(app) as c:
        assert get(c).status_code == 200
        assert get(c, headers={}).status_code == 200
        assert c.get("/api/tty-auth").status_code == 204
    assert env.calls == [] and lines(journal) == []


def test_with_no_board_server_named_the_owner_list_decides(c, env, monkeypatch):
    env.default = "no"                                                  # what a board server would say is not asked
    turn_off(monkeypatch)
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    assert get(c, "/api/tty-auth").status_code == 204
    r = get(c, "/api/tty-auth", headers={HEADER: OTHER})
    assert r.status_code == 403 and r.text == "owner only"
    assert env.calls == []


# --- a named board server decides ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("word,status", [("yes", 204), ("no", 403), ("down", 503)])
@pytest.mark.parametrize("value", [None, "0", "off"])
def test_a_named_board_server_decides_whatever_the_setting_says(c, env, monkeypatch, value, word, status):
    env.default = word
    if value is None:
        monkeypatch.delenv(DECIDES)
    else:
        monkeypatch.setenv(DECIDES, value)
    for _ in range(2):                                                  # a refused account stays refused
        assert get(c, "/api/tty-auth").status_code == status
    assert get(c, "/api/tty-auth", headers={}).status_code == 401
    assert env.calls[0] == ADDRESS


def test_a_named_board_server_is_followed_past_both_lists(c, env, monkeypatch):
    monkeypatch.delenv(DECIDES)
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)                    # the owner list names ADDRESS, the app's allow list alice
    env.answers.update({ADDRESS: "no", "alice@example.com": "no"})
    assert get(c, "/api/tty-auth").status_code == 403
    assert app_sign_in(c, "alice@example.com").status_code == 400
    assert get(c, "/api/tty-auth", headers={HEADER: OTHER}).status_code == 204     # on neither list: the board's yes makes an owner
    assert app_sign_in(c, OTHER).status_code == 204


@pytest.mark.parametrize("value", ["board.example.test", "ftp://board.example.test", "https://board.example.test/#x"])
def test_a_setting_that_is_no_web_address_refuses_everyone_rather_than_read_the_lists(app, env, monkeypatch, journal, value):
    monkeypatch.delenv(DECIDES)
    monkeypatch.setenv(URL, value)
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    with TestClient(app) as c:
        assert said(journal, "names no http or https address")
        assert get(c, "/api/tty-auth").status_code == 503
    assert env.calls == []


def test_with_no_approved_key_it_says_what_to_approve_and_only_the_emergency_link_gets_in(app, env, monkeypatch, journal):
    monkeypatch.delenv(DECIDES)
    monkeypatch.setenv("STANDIN_MODE", "none")                          # no pass to give: not enrolled, or not approved yet
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    origin = "https://web.example.test"
    with TestClient(app, base_url=origin) as c:
        assert said(journal, "sala stackshot-key enroll --web")
        assert said(journal, "approve the sala-web key")
        assert get(c).status_code == 503
        code = EM.Store().issue()
        r = c.post(EM.ROUTE, data={"code": code}, headers={"content-type": "application/x-www-form-urlencoded", "origin": origin}, follow_redirects=False)
        assert r.status_code == 303
        cookie = {"cookie": r.headers["set-cookie"].split(";")[0]}
        c.cookies.clear()
        assert get(c, "/api/tty-auth", headers=cookie).status_code == 204
    assert env.calls == []
    everything = "\n".join(r.getMessage() for r in journal.records)
    assert ADDRESS not in everything and code not in everything


# --- the answer decides ------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("word,status,body", [("yes", 200, None), ("no", 403, "owner only"), ("down", 503, "unavailable")])
@pytest.mark.parametrize("path", ["/", "/api/prefs", "/api/tty-auth", "/static/app.js"])
def test_the_boards_answer_decides_a_request(c, env, word, status, body, path):
    env.default = word
    r = get(c, path)
    assert r.status_code == (204 if status == 200 and path == "/api/tty-auth" else status)
    if body:
        assert r.text == body and r.headers["cache-control"] == "no-store" and "set-cookie" not in r.headers


def test_a_request_with_no_identity_gets_in_nowhere(c, env):
    assert get(c, headers={}).status_code == 401
    assert c.get("/api/tty-auth").status_code == 401
    assert c.get("/manifest.webmanifest").status_code == 200
    assert env.calls == []


def test_the_owner_list_no_longer_decides(c, env, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OTHER)
    env.answers[OTHER] = "no"
    assert get(c).status_code == 200                                   # the board's yes, not on the list
    assert get(c, headers={HEADER: OTHER}).status_code == 403          # on the list, the board's no
    assert 'data-owner="0"' not in get(c, "/").text


def test_no_board_server_named_is_no_answer(c, env, monkeypatch):
    monkeypatch.delenv("SALA_SIGNIN_CHECK_URL")
    assert get(c).status_code == 503
    assert env.calls == []


def test_an_answer_is_held_for_its_life_and_then_asked_again(app, c, env):
    for _ in range(3):
        assert get(c).status_code == 200
    assert env.calls == [ADDRESS]
    env.answers[ADDRESS] = "no"
    assert get(c).status_code == 200
    later(app, 601)
    assert get(c).status_code == 403
    assert env.calls == [ADDRESS, ADDRESS]


def test_no_answer_past_the_answers_life_shuts_an_admitted_one_out(app, c, env):
    assert get(c).status_code == 200
    env.default = "down"
    assert get(c).status_code == 200                                    # within the answer's life, held in memory
    later(app, 601)
    assert get(c).status_code == 503
    env.default = "yes"
    later(app, 6)
    assert get(c).status_code == 200


def test_a_restart_holds_nothing(tmp_path, monkeypatch, env, files):
    for sub, status in (("a", 200), ("b", 503)):
        (tmp_path / sub).mkdir()
        a = build(tmp_path / sub, monkeypatch, GoogleClock())
        quiet(a)
        with TestClient(a) as client:
            assert get(client).status_code == status
        env.default = "down"


def test_a_slow_board_is_no_answer_within_the_wait(app, c, env):
    env.delay = 1.0
    gate = app.state.signin_gate
    gate.wait = 0.2
    began = time.monotonic()
    assert get(c).status_code == 503
    assert time.monotonic() - began < 0.9
    time.sleep(1.2)                                                     # the late answer is kept for the next request
    assert get(c).status_code == 200 and env.calls == [ADDRESS]


# --- the app's own session ----------------------------------------------------------------------------------------------------------------------

def app_sign_in(c, email):
    n = nonce_of(c)
    return post_google(c, token(n, GoogleClock(), email=email), n)


def app_cookie(c, email=ADDRESS) -> dict:
    r = app_sign_in(c, email)
    assert r.status_code == 204, r.text
    value = r.headers["set-cookie"].split(";")[0]
    c.cookies.clear()
    return {"cookie": value}


@pytest.mark.parametrize("word,status,body,reason", [
    ("no", 400, "sign-in failed", "unknown_address"), ("down", 503, "unavailable", "no_answer")])
def test_the_native_google_sign_in_follows_the_board(c, env, journal, word, status, body, reason):
    env.default = word
    r = app_sign_in(c, "alice@example.com")                             # on the app's own allow list
    assert r.status_code == status and r.text == body and "set-cookie" not in r.headers
    assert refusals_of(journal) == [f"sign-in refused: reason={reason} route=/app-signin/google"]


def test_a_phone_notice_that_is_not_sent_writes_one_refusal_line(app, env, journal):
    env.default = "no"
    assert app.state.signin_gate.may_notify({"who": ADDRESS, "device": "app"}) is False
    assert refusals_of(journal) == ["sign-in refused: reason=unknown_address route=push-notice"]


@pytest.mark.parametrize("word,status", [("no", 403), ("down", 503)])
def test_a_later_request_on_the_apps_cookie_follows_the_board(app, c, env, word, status):
    cookie = app_cookie(c)                                              # an address the app's own allow list does not have
    assert get(c, headers=cookie).status_code == 200
    ok = get(c, "/app-signin/verify", headers=cookie)
    assert ok.status_code == 200 and ok.headers["x-auth-request-email"] == ADDRESS
    env.default = word
    later(app, 601)
    for path in ("/api/prefs", "/app-signin/verify", "/"):
        r = get(c, path, headers=cookie)
        assert r.status_code == status, path
        assert "set-cookie" not in r.headers and "location" not in r.headers   # the app is not signed out
    out = get(c, "/app-signin/signout", headers=cookie)                 # and may still sign itself out
    assert out.status_code == 303 and AG.COOKIE in out.headers["set-cookie"]


@pytest.mark.parametrize("word,status", [("yes", 303), ("no", 403), ("down", 503)])
def test_the_sign_in_through_the_boards_relay_follows_the_board(env, board, monkeypatch, word, status):     # board after env: its header and key stand
    quiet(board.app)
    env.default = word
    r = board_start(board, relay(STRANGER))                             # not on the owner list: the board's answer decides
    assert r.status_code == status, r.text
    if word == "yes":
        got = pickup(board, code_of(r))
        assert got.status_code == 303 and AG.COOKIE in got.headers["set-cookie"]


# --- the two hand-kept lists and the board's answer -------------------------------------------------------------------------------------------

def test_with_no_board_server_named_the_lists_decide_the_apps_sign_in(c, env, monkeypatch):
    turn_off(monkeypatch)
    env.default = "no"
    assert app_sign_in(c, "alice@example.com").status_code == 204        # on the list
    env.default = "yes"
    r = app_sign_in(c, ADDRESS)                                          # not on it
    assert r.status_code == 400 and "set-cookie" not in r.headers


@pytest.fixture
def unlisted(tmp_path, monkeypatch, env, files):
    """A box behind the board's relay with no allow-list file at start; the owner list names ADDRESS alone."""
    (files / "allowed").unlink()
    (files / "key").write_text(PROXY_KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(files / "key"))
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_HEADER", raising=False)
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    a = build(tmp_path, monkeypatch, GoogleClock())
    quiet(a)
    return a


def relayed(email) -> dict:
    return {HEADER: email, KEY_HEADER: PROXY_KEY}


@pytest.mark.parametrize("word,status", [("yes", 204), ("no", 400), ("down", 503)])
def test_with_the_gate_on_the_native_sign_in_needs_no_allow_list_file(unlisted, env, word, status):
    env.default = word
    with TestClient(unlisted) as c:
        r = app_sign_in(c, OTHER)                                        # on neither list
        assert r.status_code == status, r.text
        assert ("set-cookie" in r.headers) == (word == "yes")


@pytest.mark.parametrize("word,status", [("yes", 303), ("no", 403), ("down", 503)])
def test_with_the_gate_on_the_relay_needs_no_allow_list_file(unlisted, env, word, status):
    env.default = word
    with TestClient(unlisted) as c:
        r = board_start(c, relayed(OTHER))
        assert r.status_code == status, r.text
        if word == "yes":
            got = pickup(c, code_of(r))
            assert got.status_code == 303 and AG.COOKIE in got.headers["set-cookie"]


def test_with_neither_the_gate_nor_an_allow_list_the_app_admits_nobody(unlisted, env, monkeypatch):
    with TestClient(unlisted) as c:
        cookie = app_cookie(c)                                           # made while the gate was on
        assert get(c, headers=cookie).status_code == 200
        turn_off(monkeypatch)                                            # no restart
        monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
        assert c.post("/app-signin/nonce").status_code == 404
        assert c.post("/app-signin/google", data={"id_token": "a", "nonce": "b"}).status_code == 404
        assert get(c, "/app-signin/verify", headers=cookie).status_code == 404
        assert get(c, headers=cookie).status_code == 401
        assert board_start(c, relayed(ADDRESS)).status_code == 403       # an owner, and still no app session
        turn_on(monkeypatch, env)                                        # and back on, still no restart
        assert get(c, "/app-signin/verify", headers=cookie).status_code == 200


def test_an_allow_list_with_no_address_admits_nobody(app, c, env, files, monkeypatch):
    turn_off(monkeypatch)
    (files / "allowed").write_text("# nobody\n")
    r = app_sign_in(c, "alice@example.com")
    assert r.status_code == 400 and "set-cookie" not in r.headers


# --- the emergency way in -----------------------------------------------------------------------------------------------------------------------

def test_the_emergency_link_works_with_the_board_blocked_and_never_asks_it(app, env):
    env.default = "down"
    env.delay = 30.0
    origin = "https://web.example.test"
    with TestClient(app, base_url=origin) as c:
        code = EM.Store().issue()
        r = c.post(EM.ROUTE, data={"code": code}, headers={"content-type": "application/x-www-form-urlencoded", "origin": origin}, follow_redirects=False)
        assert r.status_code == 303
        cookie = {"cookie": r.headers["set-cookie"].split(";")[0]}
        c.cookies.clear()
        began = time.monotonic()
        for path, status in (("/", 200), ("/api/prefs", 200), ("/api/tty-auth", 204), ("/api/account", 200)):
            assert get(c, path, headers=cookie).status_code == status, path
        assert time.monotonic() - began < 2.0
    assert env.calls == []


# --- open live screens --------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("word", ["no", "down"])
@pytest.mark.parametrize("which", ["screen", "transcript"])
def test_an_open_stream_ends_when_the_answer_turns(live, env, monkeypatch, word, which):
    turn_on(monkeypatch, env)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    quiet(live.app)
    if which == "screen":
        stream = live.open(watch="rows", headers=ME)
    else:
        stream = Stream(live.url, f"/api/s/{live.pid}/stream", ME)
        live.streams.append(stream)
    assert stream.status == 200
    assert stream.wait(lambda s: s.events)
    env.default = word
    assert not stream.ended.wait(0.5)                                   # the held answer still stands
    later(live.app, 601)
    assert stream.ended.wait(15), "the stream stayed open"
    again = Stream(live.url, "/api/stream?watch=rows&page=page-two", ME)
    live.streams.append(again)
    assert again.status == (403 if word == "no" else 503)


# --- the web terminals --------------------------------------------------------------------------------------------------------------------------

def test_the_watcher_ends_the_web_terminals_when_an_admitted_one_is_refused(app, c, env):
    gate, ended = app.state.signin_gate, app.state.ended
    gate.tick()
    assert get(c, "/api/tty-auth").status_code == 204
    gate.terminals = lambda: [1]
    gate.tick()
    assert ended == [] and env.calls == [ADDRESS]
    env.default = "no"
    later(app, 601)
    gate.tick()                                                         # nobody made a request: the watcher asked
    assert ended == [True] and env.calls == [ADDRESS, ADDRESS]
    later(app, 601)
    gate.tick()
    assert ended == [True]


def test_the_watcher_asks_again_while_only_a_linked_terminal_is_open(app, c, env):
    gate = app.state.signin_gate
    gate.tick()
    assert get(c, "/api/tty-auth").status_code == 204
    gate.terminals = lambda: []                                          # ttyd has none of its own open
    env.default = "no"
    later(app, 601)

    async def relaying() -> None:
        with gate.relays.held(gate.relays.ended) as held:
            gate.tick()
            await asyncio.wait_for(held.wait(), 5)
            assert held.over()

    asyncio.run(relaying())


def test_a_start_of_the_server_ends_no_web_terminal(app, c, env):
    gate, ended = app.state.signin_gate, app.state.ended
    gate.terminals = lambda: [1]
    gate._was_on = False                                                # the watcher's first look, again
    gate.tick()
    assert ended == []


@pytest.mark.parametrize("headers", [ME, {HEADER: ADDRESS, "X-Sala-Door": "app"}], ids=["tailnet", "app"])
def test_no_answer_ends_no_web_terminal_and_a_later_no_does(app, c, env, headers):
    gate, ended = app.state.signin_gate, app.state.ended
    gate.tick()
    gate.terminals = lambda: [1]
    assert c.get("/api/tty-auth", headers=headers).status_code == 204
    env.default = "down"
    later(app, 601)                                                     # the yes has lapsed and nothing replaces it
    gate.tick()
    assert c.get("/api/tty-auth", headers=headers).status_code == 503
    assert ended == []
    env.default = "no"
    later(app, 601)
    gate.tick()                                                         # still asked about after the outage, with no request made
    assert ended == [True]


def test_a_no_for_an_account_never_admitted_ends_no_web_terminal(app, c, env):
    env.answers[OTHER] = "no"
    assert c.get("/api/tty-auth", headers={HEADER: OTHER}).status_code == 403
    assert app.state.ended == []


def test_a_server_systemd_did_not_start_leaves_the_web_terminals_open(app, c, env, caplog):
    gate, ended = app.state.signin_gate, app.state.ended
    gate.live = False
    assert c.get("/api/tty-auth", headers=ME).status_code == 204
    with caplog.at_level(logging.WARNING, logger="sala_web.signin_gate"):
        c.get("/app-signin/signout", headers={**ME, "Sec-Fetch-Site": "same-origin"}, follow_redirects=False)
    assert ended == [] and "left open" in caplog.text


@pytest.mark.parametrize("fd", [None, 3], ids=["run-by-hand", "socket-activated"])
def test_only_a_socket_activated_server_may_end_web_terminals(tmp_path, monkeypatch, fd):
    import uvicorn

    from sala_web import app as APP

    made = []
    create = APP.create_app
    monkeypatch.setattr(APP, "create_app", lambda settings: made.append(create(settings)) or made[-1])
    monkeypatch.setattr(APP, "_systemd_listen_fd", lambda: fd)
    monkeypatch.setattr(APP, "_bound_path", lambda got: tmp_path / "bound.sock")
    monkeypatch.setattr(APP, "link_compat_sockets", lambda settings, sock: None)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: None)
    monkeypatch.setattr(sys, "argv", ["sala-web", "--socket", str(tmp_path / "s" / "w.sock"), "--tmux-socket", "salaweb-pytest-unused"])
    logger = logging.getLogger("sala_web")
    before = (list(logger.handlers), logger.level, logger.propagate)
    try:
        APP.main()
    finally:
        logger.handlers[:], logger.level, logger.propagate = before
    assert made[-1].state.signin_gate.live is (fd is not None)


def test_a_failure_to_end_a_web_terminal_is_logged(monkeypatch, caplog):
    from sala_web import signin_gate as SG

    def refused(pid, sig):
        raise PermissionError

    monkeypatch.setattr(SG.os, "kill", refused)                         # nothing is signalled
    monkeypatch.setattr(SG, "web_terminals", lambda: [1])
    with caplog.at_level(logging.INFO, logger="sala_web.signin_gate"):
        SG.end_web_terminals()
    assert "could not be ended: count=1 (PermissionError)" in caplog.text and "ended: count=0" in caplog.text


def test_an_unreadable_proc_is_logged(monkeypatch, caplog):
    from sala_web import signin_gate as SG

    def refused(path):
        raise PermissionError

    with monkeypatch.context() as m, caplog.at_level(logging.WARNING, logger="sala_web.signin_gate"):
        m.setattr(SG.os, "listdir", refused)
        assert SG.web_terminals() == []
    assert "cannot be listed (PermissionError)" in caplog.text


def test_no_open_terminal_means_nothing_is_asked(app, c, env):
    gate = app.state.signin_gate
    assert get(c).status_code == 200
    gate.terminals = lambda: []
    later(app, 601)
    gate.tick()
    assert env.calls == [ADDRESS]


# A `ttyd` stand-in: it runs the command after "--" on a terminal of its own, as ttyd does for a browser tab. `outside` below is the same program under
# another name: an ssh or desktop terminal.
_TERMINAL = """import os, pty, sys
pid, fd = pty.fork()
if not pid:
    os.execv(sys.argv[1], sys.argv[1:])
print(pid, flush=True)
while True:
    try:
        if not os.read(fd, 4096):
            break
    except OSError:
        break
os.waitpid(pid, 0)
"""


@pytest.mark.skipif(not (shutil.which("tmux") and Path("/proc").is_dir()), reason="needs tmux and /proc")
def test_an_installed_attach_programs_web_terminal_is_ended_and_no_other_attach(tmp_path, monkeypatch):
    from sala_web import signin_gate as SG

    installed = tmp_path / ".local" / "bin" / "ttyd-tmux-attach"      # not this checkout's path or name
    installed.parent.mkdir(parents=True)
    shutil.copy(Path(__file__).resolve().parents[1] / "contrib" / "sala-web-ttyd-attach", installed)
    installed.chmod(0o755)
    for name in ("ttyd", "outside"):
        (tmp_path / name).symlink_to(os.path.realpath(sys.executable))
    socket = f"sala-signin-{os.getpid()}"
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"], "TERM": "xterm", "SHELL": "/bin/sh", "SALA_WEB_TMUX_SOCKET": socket,
           "TMUX_TMPDIR": tempfile.mkdtemp(prefix="sg-", dir="/tmp")}       # short: a socket's path has a length limit
    lock = os.open(env["TMUX_TMPDIR"], os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_SH)
    tmux = ["tmux", "-L", socket, "-f", "/dev/null"]

    def ask(*args: str) -> list[str]:
        return subprocess.run([*tmux, *args], env=env, capture_output=True, text=True, check=True).stdout.split()

    started: list[subprocess.Popen] = []
    attached: list[int] = []

    def terminal(parent: str, *command: str) -> int:
        p = subprocess.Popen([str(tmp_path / parent), "-c", _TERMINAL, *command], env=env, stdout=subprocess.PIPE, text=True)
        started.append(p)
        attached.append(int(p.stdout.readline()))
        return attached[-1]

    def clients() -> set[int]:
        return {int(x) for x in ask("list-clients", "-F", "#{client_pid}")}

    # only this test's own processes can be signalled, whatever the finder returns
    kill = os.kill
    monkeypatch.setattr(SG.os, "kill", lambda pid, sig: kill(pid, sig) if pid in attached else None)
    monkeypatch.setattr(SG, "TTYD", b"ttyd", raising=False)
    try:
        ask("new-session", "-d", "-s", "work", "sleep 120")
        inside = ask("list-panes", "-t", "=work", "-F", "#{pane_pid}")
        web = terminal("ttyd", str(installed), "work")
        other = terminal("outside", shutil.which("tmux"), "-L", socket, "attach-session", "-t", "=work")
        until(lambda: clients() == {web, other})
        found = SG.web_terminals()
        assert web in found and other not in found
        SG.end_web_terminals()
        until(lambda: clients() == {other})
        assert ask("list-panes", "-t", "=work", "-F", "#{pane_pid}") == inside
    finally:
        subprocess.run([*tmux, "kill-server"], env=env, capture_output=True)
        for p in started:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(10)
            p.stdout.close()
        shutil.rmtree(env["TMUX_TMPDIR"], ignore_errors=True)
        os.close(lock)


def until(check, seconds: float = 10.0) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        time.sleep(0.05)


HERE = {"Sec-Fetch-Site": "same-origin"}                                  # what a browser puts on a press of this site's own Sign out


def sign_out(c, headers: dict) -> None:
    assert c.get("/app-signin/signout", headers=headers, follow_redirects=False).status_code == 303


def test_the_owners_sign_out_ends_the_web_terminals_and_a_strangers_does_not(app, c, env):
    ended = app.state.ended
    env.answers[OTHER] = "no"
    for headers in (HERE, {**HERE, HEADER: OTHER}):
        sign_out(c, headers)
    assert ended == []
    sign_out(c, {**HERE, **ME})
    assert ended == [True]


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none", None])
def test_a_sign_out_another_site_can_send_ends_no_web_terminal(app, c, env, site):
    sign_out(c, {**ME, **({"Sec-Fetch-Site": site} if site else {})})     # the sign-out itself still works (303)
    assert app.state.ended == []


@pytest.mark.parametrize("held", ["lapsed", "none"])
def test_a_sign_out_with_the_board_unreachable_ends_an_admitted_owners_web_terminals(app, c, env, monkeypatch, held):
    if held == "lapsed":
        assert c.get("/api/tty-auth", headers=ME).status_code == 204
        later(app, 601)
    else:
        monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)                 # nothing held, as after a restart: the owner list says whose it is
    env.default = "down"
    sign_out(c, {**HERE, **ME})
    assert app.state.ended == [True]


def test_a_sign_out_that_ends_nothing_says_so_in_the_log(app, c, env, caplog):
    env.default = "down"
    with caplog.at_level(logging.INFO, logger="sala_web"):
        sign_out(c, {**HERE, **ME})
    assert app.state.ended == [] and "web terminals left open" in caplog.text


def menu_link(c, monkeypatch, row: str) -> str:
    """Where the menu's row goes for a browser behind a sign-in proxy (the source is only named: the test's identity comes by header)."""
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", "/nonexistent/proxy.sock")
    return c.get("/api/account", headers=ME).json()[row]


def press(c, link: str, headers: dict):
    return c.get(link, headers=headers, follow_redirects=False)


SWITCH_TO = "/oauth2/sign_out?rd=%2Foauth2%2Fstart"


@pytest.mark.parametrize("row,setting,target", [
    ("signOut", None, "/oauth2/sign_out"), ("switch", None, SWITCH_TO),
    ("signOut", "SALA_ACCOUNT_SIGN_OUT_PATH", "/auth/logout"), ("switch", "SALA_ACCOUNT_SWITCH_PATH", "/auth/other")])
def test_a_browsers_sign_out_and_switch_end_the_web_terminals_then_go_to_the_proxy(app, c, env, monkeypatch, row, setting, target):
    if setting:
        monkeypatch.setenv(setting, target)
    r = press(c, menu_link(c, monkeypatch, row), {**HERE, **ME})
    assert app.state.ended == [True]
    assert r.status_code == 303 and r.headers["location"] == target


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none", None])
def test_a_browser_sign_out_link_another_site_sends_ends_no_web_terminal(app, c, env, monkeypatch, site):
    r = press(c, menu_link(c, monkeypatch, "signOut"), {**ME, **({"Sec-Fetch-Site": site} if site else {})})
    assert r.headers["location"] == "/oauth2/sign_out" and app.state.ended == []


@pytest.mark.parametrize("required", [False, True])
def test_a_browser_sign_out_with_no_identity_still_goes_to_the_proxy(app, c, env, monkeypatch, required):
    link = menu_link(c, monkeypatch, "signOut")
    turn_off(monkeypatch)
    if required:
        monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "1")
    r = press(c, link, HERE)
    assert r.status_code == 303 and r.headers["location"] == "/oauth2/sign_out" and app.state.ended == []


def test_a_browser_sign_out_goes_to_the_proxy_when_closing_the_terminals_fails(app, c, env, monkeypatch):
    link = menu_link(c, monkeypatch, "signOut")

    def broken():
        raise OSError("no /proc")

    app.state.signin_gate.end_terminals = broken
    r = press(c, link, {**HERE, **ME})
    assert r.status_code == 303 and r.headers["location"] == "/oauth2/sign_out"


@pytest.mark.parametrize("query,target", [
    ("to=sign-out&rd=https://evil.example", "/oauth2/sign_out"), ("to=https://evil.example", "/"), ("to=//evil.example", "/")])
def test_the_sign_out_never_redirects_to_a_value_of_the_request(app, c, env, query, target):
    assert press(c, "/app-signin/signout?" + query, {**HERE, **ME}).headers["location"] == target


def test_a_browser_sign_out_leaves_the_gates_cookies_to_the_proxy_and_the_apps_notices_alone(app, c, env, monkeypatch):
    link = menu_link(c, monkeypatch, "signOut")
    dropped: list = []
    monkeypatch.setattr(app.state.notifier.store, "remove_device", lambda *a: dropped.append(a) or 0)
    r = press(c, link, {**HERE, **ME, "cookie": "__Host-sala_signin=abc; CF_Authorization=def"})
    names = {v.split("=", 1)[0] for v in r.headers.get_list("set-cookie")}
    assert names == {AG.COOKIE} and dropped == []


# --- phone notices ------------------------------------------------------------------------------------------------------------------------------

def test_a_removed_accounts_notices_stop(app, c, env, monkeypatch):
    sent: list[str] = []
    monkeypatch.setattr(WP, "public_host", lambda parts: True)
    monkeypatch.setattr(WP, "send", lambda store, sub, payload, kind, **kw: sent.append(sub["endpoint"].rsplit("/", 1)[1]))
    notifier = app.state.notifier

    def browser(name):
        b = Browser(f"https://push.example.test/send/{name}").sub
        return {"endpoint": b["endpoint"], "keys": {"p256dh": b["p256dh"], "auth": b["auth"]}}

    for name, who in (("mine", ADDRESS), ("other", OTHER)):
        r = c.post("/api/push/subscribe", json={"subscription": browser(name), "lang": "en"}, headers={HEADER: who})
        assert r.status_code == 200 and r.json()["saved"], r.text
    notifier.store.add({**Browser("https://push.example.test/send/unowned").sub, "device": "browser"})     # saved before the setting was on
    notifier._ready_at = 0.0
    notifier.tick([])

    def ring(n):
        sent.clear()
        notifier.tick([item(n)])
        return sorted(sent)

    assert ring(1) == ["mine", "other"]
    env.answers[OTHER] = "no"
    later(app, 601)
    assert ring(2) == ["mine"]
    env.default = "down"
    later(app, 601)
    assert ring(3) == []
    assert len(notifier.store.subscriptions()) == 3                     # none is dropped: they ring again when the answer is yes


def test_with_no_board_server_named_a_subscription_keeps_who_saved_it_and_every_one_is_sent_to(app, c, env, monkeypatch):
    turn_off(monkeypatch)
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER")
    env.default = "no"                                                  # what the board server would say decides nothing
    sent: list[str] = []
    monkeypatch.setattr(WP, "public_host", lambda parts: True)
    monkeypatch.setattr(WP, "send", lambda store, sub, payload, kind, **kw: sent.append(sub["endpoint"].rsplit("/", 1)[1]))
    notifier = app.state.notifier
    b = Browser("https://push.example.test/send/mine").sub
    body = {"subscription": {"endpoint": b["endpoint"], "keys": {"p256dh": b["p256dh"], "auth": b["auth"]}, "who": OTHER}, "who": OTHER}

    def saved_again() -> str | None:
        r = c.post("/api/push/subscribe", json=body, headers=ME)
        assert r.status_code == 200 and r.json()["saved"], r.text
        (record,) = notifier.store.subscriptions()
        return record.get("who")

    assert saved_again() is None                    # a header this server is not told to trust, and the body's own word: neither is kept
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    assert saved_again() == ADDRESS                 # the page saving again what is held: the same record gains it
    notifier.store.add({**Browser("https://push.example.test/send/unowned").sub, "device": "browser"})
    notifier._ready_at = 0.0
    notifier.tick([])
    notifier.tick([item(1)])
    assert sorted(sent) == ["mine", "unowned"]


# --- the journal --------------------------------------------------------------------------------------------------------------------------------

def test_every_change_and_every_refusal_is_a_line_with_no_address(app, c, env, journal):
    assert get(c).status_code == 200
    assert lines(journal) == ['sign-in gate: answer=yes was=- door=tailnet reason=admin member="Pat"']
    assert get(c).status_code == 200
    assert len(lines(journal)) == 1
    env.default = "no"
    later(app, 601)
    assert get(c).status_code == 403
    assert lines(journal)[1:] == ['sign-in gate: answer=no was=yes door=tailnet reason=unknown_address member=-',
                                  'sign-in refused: reason=unknown_address route=/api/prefs']
    assert get(c).status_code == 403
    assert lines(journal)[3:] == ['sign-in refused: reason=unknown_address route=/api/prefs']
    env.default = "down"
    later(app, 601)
    assert get(c).status_code == 503
    assert lines(journal)[4:] == ['sign-in gate: answer=none was=no door=tailnet reason=no_answer member=- why=http_503',
                                  'sign-in refused: reason=no_answer route=/api/prefs']
    assert get(c, headers={}).status_code == 401
    assert lines(journal)[-1] == "sign-in refused: reason=no_identity route=/api/prefs"
    everything = "\n".join(r.getMessage() for r in journal.records)
    assert ADDRESS not in everything and PASS not in everything


# --- a local caller -----------------------------------------------------------------------------------------------------------------------------

def test_a_local_caller_is_told_who_to_say_it_is(tmp_path):
    script = Path(__file__).resolve().parents[2] / "lib" / "web-identity.py"
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "SALA_CONFIG": str(tmp_path / "no-config"), "SALA_OWNER_IDENTITY_HEADER": HEADER, DECIDES: "1"}
    out = subprocess.run([sys.executable, "-I", str(script), "--headers"], env=env, capture_output=True, text=True, timeout=30, check=True).stdout
    assert out.startswith(f"{HEADER}: ")
    out = subprocess.run([sys.executable, "-I", str(script), "--headers"], env={**env, "SALA_LOCAL_CALLER_EMAIL": OTHER}, capture_output=True, text=True, timeout=30,
                         check=True).stdout
    assert out == f"{HEADER}: {OTHER}\n"
