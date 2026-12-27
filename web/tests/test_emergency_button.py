"""The button on the emergency page (emergency_button.py, routes_emergency.py; web/docs/spec/emergency-link.md): the owner's way in with only a phone,
while the board server does not answer.

The board server is a stand-in on loopback that can say yes or no, answer with an error, stay silent or drop the connection; the pass is test_signin_check.py's
stand-in script. Both clocks are fakes the test moves, the web terminals are not touched (what would be ended is listed), and addresses are made up.

What a wrong answer costs: a way in while the board server says no or simply answers; a second account, a second browser or a session past its hour; a press
that can be replayed or tried without end; a way in that needs the board server after all.

Not covered: a real browser (test_emergency_button_ui.py), the sign-in proxy in front, a real ttyd."""

from __future__ import annotations

import json
import logging
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from starlette.testclient import TestClient

from sala_web import emergency as EM
from sala_web import emergency_button as EB
from sala_web import signin_check as SIC
from sala_web.app import create_app
from sala_web.config import Settings
from test_signin_check import key  # noqa: F401  (a fixture: the web key's pass)

ORIGIN = "https://testserver"
ROSTER = "/api/harness"          # one of the owner's routes
OWNER = "owner@example.test"
OTHER = "other@example.test"
IDENT = "X-Forwarded-User"
ME = {IDENT: OWNER}
GATE_COOKIE = "__Host-sala_signin"


class BoardServer:
    """`mode`: "yes" or "no" (to a question with a pass; 401 without one, as the real server), a status number as text (every request gets it), "drop" (the
    connection closes with no response), "slow" (no response for `delay`)."""

    def __init__(self):
        self.mode, self.delay, self.seen = "yes", 0.0, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                mode = outer.mode
                passed = "Authorization" in self.headers
                outer.seen.append((mode, passed))
                if mode == "drop":
                    self.close_connection = True
                    return
                if mode == "slow":
                    time.sleep(outer.delay)
                    mode = "no"
                if mode in ("yes", "no"):
                    status = 200 if passed else 401
                    yes = mode == "yes"
                    body = json.dumps({"allowed": yes, "reason": "admin" if yes else "unknown_address", "member": None, "expires_at": 4_000_000_000}).encode()
                else:
                    status, body = int(mode), b""
                try:
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(body)))
                    if status == 302:
                        self.send_header("Location", "/elsewhere")
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class Clock:
    def __init__(self, start: float):
        self.now = start

    def __call__(self):
        return self.now


@pytest.fixture
def server():
    s = BoardServer()
    s.mode = "drop"           # not answering, unless a test says so
    yield s
    s.close()


@pytest.fixture
def env(tmp_path, monkeypatch, server, key):
    for name in ("SALA_ACCOUNT_SOURCE", "SALA_REQUIRE_SIGNIN", "SALA_TRUSTED_PROXY_KEY_FILE", "SALA_REDIRECT_OLD_ADDRESS_TO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", server.url)
    monkeypatch.setenv("SALA_SIGNIN_CHECK_DECIDES", "1")


class Web:
    """One run of the web server, its clocks and what it would have done to the web terminals."""

    def __init__(self, tmp_path, wall: Clock, mono: Clock):
        claude = tmp_path / "claude"
        (claude / "sessions").mkdir(parents=True, exist_ok=True)
        (claude / "projects").mkdir(exist_ok=True)
        app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                                  tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
        self.ended: list = []
        app.state.signin_gate.end_terminals = lambda: self.ended.append(True)
        app.state.signin_gate.terminals = lambda: []
        app.state.signin_gate.live = True
        self.button = app.state.emergency_button
        self.store = self.button.store
        self.store.clock, self.store.mono = wall, mono
        self.wait = 0.4
        self.button.probe = lambda base: EB.probe(base, wait=self.wait)
        self.wall, self.mono = wall, mono
        self.client = TestClient(app, base_url=ORIGIN)

    def pass_time(self, seconds: float) -> None:
        self.wall.now += seconds
        self.mono.now += seconds

    def page(self, headers=ME) -> str:
        """The ticket of the page `headers` is shown, "" when it gets none."""
        self.client.cookies.clear()
        r = self.client.get(EM.ROUTE, headers=headers)
        assert r.status_code == 200
        return re.search(r'name="press" id="press" value="([^"]*)"', r.text).group(1)

    def post(self, ticket: str, headers=ME, **more):
        self.client.cookies.clear()
        return self.client.post(EM.ROUTE, data={"code": "", "press": ticket}, follow_redirects=False,
                                headers={**headers, "content-type": "application/x-www-form-urlencoded", "sec-fetch-site": "same-origin", **more})

    def press(self, headers=ME, **more):
        """A tap on the button: the page, then its form."""
        return self.post(self.page(headers), headers, **more)

    def get(self, path, session="", headers=ME):
        self.client.cookies.clear()
        return self.client.get(path, headers={**headers, **({"cookie": f"{EM.COOKIE}={session}"} if session else {})}, follow_redirects=False)

    def events(self) -> list[str]:
        path = self.store.directory / EM.EVENTS
        return [line.split(" ", 1)[1] for line in path.read_text().splitlines()] if path.exists() else []


def session_of(response) -> str:
    assert response.status_code == 303, (response.status_code, response.text)
    return response.headers["set-cookie"].split(";")[0].split("=", 1)[1]


@pytest.fixture
def clocks():
    return Clock(1_800_000_000.0), Clock(5_000.0)


@pytest.fixture
def web(tmp_path, env, clocks):
    w = Web(tmp_path, *clocks)
    with w.client:
        yield w


def until(check, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        time.sleep(0.05)


@pytest.fixture
def quick(monkeypatch):
    """The two waits, shortened: the contract's (a yes later than this is no answer) and the longest a request is waited for."""
    monkeypatch.setattr(SIC, "WAIT_S", 0.3)
    monkeypatch.setattr(SIC, "LATE_S", 3.0, raising=False)


def cut_done(web) -> bool:
    """Whether a no has finished ending the session. The row goes first and the web terminals are ended after it,
    on the thread that heard the no, so none of the three says the others are there yet."""
    cut = "button: cut: the board server said no" in web.events()
    return bool(web.ended) and web.store.button_row() is None and cut


def in_app(web, session, headers=ME) -> bool:
    """Whether the session opens the app and the owner's routes."""
    return web.get("/api/config", session, headers).status_code == 200 and web.get(ROSTER, session, headers).status_code == 200


# --- 1. only while the board server does not answer ------------------------------------------------------------------------------------------------

def test_it_opens_when_the_board_server_does_not_answer(web, server):
    assert web.get("/api/config").status_code == 503             # the normal way is shut: no answer
    r = web.press()
    session = session_of(r)
    assert r.headers["location"] == "/"
    set_cookie = r.headers["set-cookie"]
    assert set_cookie.startswith(f"{EM.COOKIE}=") and all(x in set_cookie for x in ("; Secure", "; HttpOnly", "; Path=/", "; SameSite=Lax", "=3600"))
    assert in_app(web, session)
    assert web.get("/api/tty-auth", session).status_code == 204
    assert [m for m, passed in server.seen if not passed]        # asked with no pass, and nothing about who


def test_it_opens_when_nothing_listens_and_needs_no_pass(web, monkeypatch):
    with socket.socket() as closed:                              # bound and not listening: every connection is refused
        closed.bind(("127.0.0.1", 0))
        monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", "http://127.0.0.1:%d" % closed.getsockname()[1])
        monkeypatch.setenv("STANDIN_MODE", "none")               # no pass to be had, as when the board server is down
        assert in_app(web, session_of(web.press()))


@pytest.mark.parametrize("mode", ["yes", "200", "302", "401", "403", "404", "429", "500", "501"])
def test_it_is_refused_while_the_board_server_answers(web, server, mode):
    server.mode = mode
    r = web.press()
    assert r.status_code == 409 and "set-cookie" not in r.headers
    assert web.store.button_row() is None
    assert f"button: refused: the board server answers (http_{'401' if mode == 'yes' else mode})" in web.events()


@pytest.mark.parametrize("mode", ["502", "503", "504", "521", "530", "slow"])
def test_a_gateway_with_nothing_behind_it_and_silence_are_no_answer(web, server, monkeypatch, mode):
    monkeypatch.setattr(SIC, "LATE_S", 0.8, raising=False)
    server.mode, server.delay = mode, 2.0
    assert session_of(web.press())


def test_one_dropped_connection_is_not_silence():
    calls = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            calls.append(1)
            if len(calls) == 1:
                self.close_connection = True
                return
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        assert EB.probe("http://127.0.0.1:%d" % srv.server_address[1], wait=3.0) == "http_401" and len(calls) == 2
    finally:
        srv.shutdown()
        srv.server_close()


def test_an_answer_that_trickles_past_the_wait_is_no_answer(monkeypatch):
    """The socket's own timeout does not bound a reply that keeps coming: the wait does."""
    monkeypatch.setattr(SIC, "LATE_S", 0.5, raising=False)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    stop = threading.Event()

    def trickle():
        conn, _ = sock.accept()
        with conn:
            conn.sendall(b"HTTP/1.1 ")
            while not stop.wait(0.1):
                try:
                    conn.sendall(b" ")
                except OSError:
                    return

    thread = threading.Thread(target=trickle, daemon=True)
    thread.start()
    try:
        began = time.monotonic()
        assert EB.probe("http://127.0.0.1:%d" % sock.getsockname()[1], wait=0.5) is None
        assert time.monotonic() - began < 2.0
    finally:
        stop.set()
        thread.join(5)
        sock.close()


def test_a_no_it_gave_before_keeps_the_button_shut_after_it_stops_answering_and_after_a_restart(web, server, tmp_path, clocks):
    server.mode = "no"
    assert web.get("/api/config").status_code == 403             # the gate hears the no
    server.mode = "drop"
    r = web.press()
    assert r.status_code == 403 and "last said no" in r.text and "set-cookie" not in r.headers
    assert OWNER not in (web.store.directory / EM.REFUSED).read_text()
    again = Web(tmp_path, *clocks)                               # a new process: nothing in memory
    with again.client:
        assert again.press().status_code == 403
        server.mode = "yes"                                      # let in again: the yes opens the button for the next outage
        until(lambda: again.get("/api/config").status_code == 200, 8)      # the press's unanswered question is held 5 s, as any no answer
        server.mode = "drop"
        assert session_of(again.press())


def test_an_unreadable_record_of_the_noes_shuts_the_button(web):
    web.store.directory.mkdir(parents=True, exist_ok=True)
    (web.store.directory / EM.REFUSED).write_text("[")
    assert web.press().status_code == 403


def test_a_no_while_signed_in_ends_the_session_and_its_terminals(web, server):
    session = session_of(web.press())
    assert in_app(web, session)
    server.mode = "no"
    del web.ended[:]
    # a request of the session asks the board server again
    until(lambda: web.get("/api/config", session).status_code != 200)
    until(lambda: cut_done(web))
    server.mode = "drop"
    assert web.get("/api/config", session).status_code != 200 and web.press().status_code == 403


def test_a_recheck_that_hears_nothing_leaves_the_session(web, server):
    session = session_of(web.press())
    for _ in range(3):
        web.button.tick()
        assert in_app(web, session)


# --- a no refuses however late it comes, and every press asks ---------------------------------------------------------------------------------

def test_a_no_that_comes_late_refuses_the_press(web, server, quick):
    server.mode, server.delay = "slow", 1.0                      # past both waits for a yes; the reply is a no
    r = web.press()
    assert r.status_code == 403 and "last said no" in r.text and "set-cookie" not in r.headers
    assert web.store.button_row() is None
    server.mode = "drop"
    assert web.press().status_code == 403                        # and it is remembered


def test_a_no_that_comes_late_ends_an_open_session_and_is_remembered(web, server, quick):
    session = session_of(web.press())
    server.mode, server.delay = "slow", 1.0
    del web.ended[:]

    def cut():
        web.get("/api/config", session)                          # a request of the session asks the board server again
        return cut_done(web)

    until(cut, 8)
    server.mode = "drop"
    assert web.get("/api/config", session).status_code != 200 and web.press().status_code == 403


def test_a_press_while_the_board_server_says_no_is_recorded(web, server):
    server.mode = "no"                                           # nothing else has asked about the owner
    r = web.press()
    assert r.status_code == 403 and "last said no" in r.text and "set-cookie" not in r.headers
    server.mode = "drop"                                         # the next outage does not let the removed owner in
    assert web.press().status_code == 403 and web.store.button_row() is None


def test_a_press_that_hears_a_no_ends_the_open_session(web, server):
    session = session_of(web.press())
    server.mode = "no"
    del web.ended[:]
    assert web.press().status_code == 403                        # another browser
    assert web.store.button_row() is None and web.ended and "button: cut: the board server said no" in web.events()
    assert web.get("/api/config", session).status_code != 200


def test_a_press_of_the_signed_in_browser_asks_too(web, server):
    session = session_of(web.press())
    assert in_app(web, session)
    until(lambda: any(passed for _, passed in server.seen))      # the question of that request, unanswered
    time.sleep(0.2)
    server.mode = "no"
    web.press({**ME, "cookie": f"{EM.COOKIE}={session}"})
    until(lambda: web.store.button_row() is None, 4)


def test_an_open_session_hears_a_no_within_seconds(web, server):
    session = session_of(web.press())
    assert in_app(web, session)
    until(lambda: any(passed for _, passed in server.seen))      # asked, and not answered
    time.sleep(0.2)
    server.mode = "no"

    def refused():
        return web.get("/api/config", session).status_code != 200

    until(refused, 4)


@pytest.mark.parametrize("listed", ["", " , "])
def test_an_empty_owner_list_keeps_it_shut(web, monkeypatch, listed):
    monkeypatch.setenv("SALA_OWNER_EMAILS", listed)
    assert web.page() == ""
    r = web.post("")
    assert r.status_code == 400 and r.text == "sign-in failed" and web.store.button_row() is None


# --- 2. the owner, one browser, one hour, five tries ----------------------------------------------------------------------------------------------

def test_no_other_account_gets_in(web):
    for who in ({IDENT: OTHER}, {}):
        assert web.page(who) == ""                               # no ticket
        r = web.post("", who)
        assert r.status_code == 403 and r.text == "sign-in failed" and "set-cookie" not in r.headers
    ticket = web.page()                                          # the owner's ticket in another account's hands
    r = web.post(ticket, {IDENT: OTHER})
    assert r.status_code == 403 and "set-cookie" not in r.headers
    assert web.store.button_row() is None
    assert web.events().count("button: refused: not the owner's account") == 3


def test_the_session_is_nothing_without_the_owners_identity(web):
    session = session_of(web.press())
    for who in ({IDENT: OTHER}, {}):
        assert web.get("/api/config", session, who).status_code != 200
        assert web.get(ROSTER, session, who).status_code != 200
    assert in_app(web, session)


def test_with_an_account_source_a_header_says_nothing(web, monkeypatch):
    monkeypatch.setenv("SALA_ACCOUNT_SOURCE", "http://127.0.0.1:9/oauth2/userinfo")
    account = web.button.account
    monkeypatch.setattr(account, "fetch", lambda src, cookie: OWNER if "good" in cookie else OTHER)
    assert web.page(ME) == ""                                    # the header alone
    assert web.page({**ME, "cookie": f"{GATE_COOKIE}=else"}) == ""
    mine = {"cookie": f"{GATE_COOKIE}=good"}
    r = web.press(mine)
    session = session_of(r)
    both = {"cookie": f"{GATE_COOKIE}=good; {EM.COOKIE}={session}"}
    web.client.cookies.clear()
    assert web.client.get(ROSTER, headers=both).status_code == 200
    other = {"cookie": f"{GATE_COOKIE}=else; {EM.COOKIE}={session}", **ME}
    assert web.client.get(ROSTER, headers=other).status_code != 200


def test_the_android_apps_own_address_cannot_press_it(web):
    assert web.page(ME)
    assert web.page({**ME, "X-Sala-Door": "app"}) == ""


def test_the_board_servers_relay_cannot_press_it(web, tmp_path, monkeypatch):
    keyfile = tmp_path / "proxy-key"
    keyfile.write_text("k" * 40)
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(keyfile))
    proxied = {**ME, "X-Stackshot-Proxy-Key": "k" * 40}
    assert web.page(proxied)                                     # the gate that forwards the identity with the key
    assert web.page({**proxied, "X-Sala-Door": "key"}) == ""
    assert web.page(ME) == ""                                    # the header with no key is anyone's


def test_one_browser_at_a_time_and_a_second_press_gives_no_more_time(web):
    session = session_of(web.press())
    r = web.press()                                              # a second browser of the same account
    assert r.status_code == 409 and "Another browser" in r.text and "set-cookie" not in r.headers
    web.pass_time(1800)
    r = web.press({**ME, "cookie": f"{EM.COOKIE}={session}"})    # the browser that is in
    assert r.status_code == 303 and "set-cookie" not in r.headers
    web.pass_time(1801)
    assert web.get("/api/config", session).status_code != 200
    assert "button: refused: another browser is signed in" in web.events() and "button: already signed in" in web.events()


def test_a_link_and_the_button_are_one_browser_between_them(web):
    web.client.cookies.clear()
    r = web.client.post(EM.ROUTE, data={"code": web.store.issue()}, follow_redirects=False)
    linked = session_of(r)
    assert web.press().status_code == 409
    web.client.cookies.clear()
    web.pass_time(EM.SESSION_S + 1)
    session = session_of(web.press())
    second = session_of(web.client.post(EM.ROUTE, data={"code": web.store.issue()}, follow_redirects=False))
    assert web.get("/api/config", session).status_code != 200 and web.get("/api/config", second).status_code == 200 and linked != second


def test_the_session_ends_after_an_hour_and_so_do_its_terminals(web):
    session = session_of(web.press())
    web.pass_time(EM.SESSION_S - 1)
    assert web.button.tick() == pytest.approx(1)
    assert in_app(web, session)
    del web.ended[:]
    web.pass_time(2)
    assert web.button.tick() is None and web.ended == [True]
    assert web.get("/api/config", session).status_code != 200 and web.get("/api/tty-auth", session).status_code != 204
    assert "button: the session has ended" in web.events()


def test_setting_a_clock_back_or_a_restart_gives_no_more_time(web, monkeypatch):
    session = session_of(web.press())
    web.mono.now += EM.SESSION_S + 1                             # an hour has passed, whatever the wall clock was set to
    web.wall.now -= 3600
    assert web.get("/api/config", session).status_code != 200
    web.mono.now -= EM.SESSION_S
    web.wall.now += 3600 + EM.SESSION_S + 1                      # and the other way round
    assert web.get("/api/config", session).status_code != 200
    web.wall.now -= EM.SESSION_S
    assert in_app(web, session)
    web.wall.now -= 60
    assert web.get("/api/config", session).status_code != 200    # a clock before the session began
    web.wall.now += 60
    monkeypatch.setattr(EM, "_boot", lambda: "another-start-of-the-machine")
    assert web.get("/api/config", session).status_code != 200


def test_sign_out_ends_it(web):
    session = session_of(web.press())
    del web.ended[:]
    r = web.get("/app-signin/signout", session, headers={**ME, "sec-fetch-site": "same-origin"})
    assert r.status_code == 303 and f"{EM.COOKIE}=;" in "\n".join(r.headers.get_list("set-cookie"))
    assert web.get("/api/config", session).status_code != 200 and web.ended


def test_the_sixth_try_in_ten_minutes_is_refused(web, server):
    server.mode = "yes"
    for _ in range(EM.TRY_MAX):
        assert web.press().status_code == 409
    server.mode = "drop"                                         # even when it would now open
    r = web.press()
    assert r.status_code == 429 and "set-cookie" not in r.headers
    web.wall.now += EM.TRY_WINDOW_S + 1                          # a clock set forward forgets nothing
    assert web.press().status_code == 429
    web.mono.now += EM.TRY_WINDOW_S + 1
    assert session_of(web.press())
    assert web.events().count("button: refused: too many tries") == 2


def test_another_accounts_presses_use_up_none_of_the_owners(web):
    for _ in range(EM.TRY_MAX + 2):
        web.post("", {IDENT: OTHER})
    assert "button: refused: too many tries" in web.events()
    assert session_of(web.press())


def test_refusals_anyone_can_cause_are_bounded_in_the_log_and_the_owners_are_all_there(web, server):
    server.mode = "yes"
    for _ in range(3 * EM.NOTE_MAX):
        web.post("", {IDENT: OTHER})                             # not the owner's, then past the per-client limit
        web.post("", ME, **{"sec-fetch-site": "cross-site"})
        assert web.store.redeem("x" * 43) is None
    kinds = ["button: refused: not the owner's account", "button: refused: too many tries",
             "button: refused: sent by another site", "use refused: no such live link"]
    first = web.events()
    assert {kind: first.count(kind) for kind in kinds} == dict.fromkeys(kinds, EM.NOTE_MAX)
    assert len(first) == 4 * EM.NOTE_MAX
    for _ in range(EM.TRY_MAX + 2 * EM.NOTE_MAX):               # the owner's own, the refused ones too
        web.press()
    ours = web.events()[len(first):]
    assert len(ours) == EM.TRY_MAX + 2 * EM.NOTE_MAX
    assert ours.count("button: refused: too many tries") == 2 * EM.NOTE_MAX
    web.pass_time(EM.NOTE_WINDOW_S + 1)
    web.post("", {IDENT: OTHER})
    again = web.events()[len(first) + len(ours):]
    assert len(again) == 1 and again[0] in kinds              # a new day: a line again


def test_every_try_and_what_came_of_it_is_logged_and_nothing_secret(web, server, caplog):
    caplog.set_level(logging.DEBUG)
    server.mode = "yes"
    first = web.page()
    web.post(first)
    server.mode = "drop"
    ticket = web.page()
    session = session_of(web.post(ticket))
    web.post(ticket)
    assert web.events() == ["button: refused: the board server answers (http_401)", "button: opened: one browser signed in, 3600 s",
                            "button: refused: no unused ticket of this page"]
    ours = "\n".join(x.getMessage() for x in caplog.records if x.name.startswith("sala_web"))
    assert ours.count("emergency button: ") >= 3 and "emergency button: opened" in ours
    kept = "".join(p.read_text() for p in web.store.directory.iterdir() if p.is_file())
    for secret in (first, ticket, session, OWNER):
        assert secret not in ours and secret not in kept


# --- 3. short-lived, single use, no board server --------------------------------------------------------------------------------------------------

def test_a_pages_ticket_works_once_and_not_for_long(web):
    ticket = web.page()
    assert session_of(web.post(ticket))
    web.pass_time(EM.SESSION_S + 1)
    assert web.post(ticket).status_code == 400                   # replayed
    old = web.page()
    web.pass_time(EM.PRESS_S)
    r = web.post(old)
    assert r.status_code == 400 and "This page is old" in r.text
    assert web.post("").status_code == 400 and web.post("x" * 43).status_code == 400


def test_a_press_sent_by_another_site_does_nothing_and_costs_no_try(web):
    ticket = web.page()
    for _ in range(EM.TRY_MAX + 1):
        assert web.post(ticket, **{"sec-fetch-site": "cross-site"}).status_code == 403
    assert session_of(web.post(ticket))


def test_the_page_alone_opens_nothing(web):
    web.page()
    assert web.store.button_row() is None
    assert web.client.head(EM.ROUTE, headers=ME).status_code in (200, 401, 503)
    assert web.client.put(EM.ROUTE, headers=ME).status_code != 303


@pytest.mark.parametrize("unset", ["SALA_SIGNIN_CHECK_URL", "SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER"])
def test_without_what_it_needs_there_is_no_button(web, monkeypatch, unset):
    monkeypatch.delenv(unset)
    assert web.page() == ""
    r = web.post("")
    assert r.status_code == 400 and r.text == "sign-in failed" and web.store.button_row() is None       # the link's answer, as before


def test_a_named_board_server_is_enough(web, monkeypatch):
    monkeypatch.delenv("SALA_SIGNIN_CHECK_DECIDES")
    session = session_of(web.press())
    assert web.get("/api/config", session).status_code == 200


def test_the_old_address_redirect_leaves_an_emergency_session_here(web, monkeypatch):
    """The new address may be the very server that does not answer."""
    session = session_of(web.press())
    monkeypatch.setenv("SALA_REDIRECT_OLD_ADDRESS_TO", "https://board.example.test")
    assert web.get("/", session).status_code == 200
    r = web.get("/")
    assert r.status_code == 302 and r.headers["location"].startswith("https://board.example.test/")
    assert web.get("/", "a" * 43).status_code == 302
    web.pass_time(EM.SESSION_S + 1)
    web.client.cookies.clear()
    linked = session_of(web.client.post(EM.ROUTE, data={"code": web.store.issue()}, follow_redirects=False))
    assert web.get("/", linked).status_code == 200


@pytest.mark.parametrize("how", ["signout", "expiry", "replaced"])
def test_a_link_sessions_end_ends_the_web_terminals(web, how):
    session = session_of(web.client.post(EM.ROUTE, data={"code": web.store.issue()}, follow_redirects=False,
                                         headers={"content-type": "application/x-www-form-urlencoded"}))
    assert web.button.tick() is not None and web.ended == []
    if how == "signout":
        web.get("/app-signin/signout", session, headers={"sec-fetch-site": "same-origin"})
    else:
        if how == "expiry":
            web.pass_time(EM.SESSION_S + 1)
        else:
            assert web.store.redeem(web.store.issue())
        web.button.tick()
    assert web.ended == [True]
    assert "link: the session has ended" in web.events()


def test_another_sites_sign_out_ends_the_emergency_session_and_no_web_terminal(web):
    session = session_of(web.client.post(EM.ROUTE, data={"code": web.store.issue()}, follow_redirects=False,
                                         headers={"content-type": "application/x-www-form-urlencoded"}))
    web.button.tick()
    web.get("/app-signin/signout", session, headers={"sec-fetch-site": "cross-site"})
    web.button.tick()
    assert web.store.link_row() is None and web.ended == []
