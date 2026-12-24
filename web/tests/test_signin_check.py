"""The sign-in check (signin_check.py, web/readme/217-the-sign-in-check.md): beside each sign-in the board server is asked whether the address may sign in, and
one log line says whether that agrees with what this server did.

The board server is a stand-in on loopback or a function handed in; the pass is a stand-in script's (SALA_STACKSHOT_KEY_PY). Addresses are made up.

What a wrong answer costs: a sign-in that waits on, or changes with, the board server; an address, a token or a pass in the journal; a comparison that says
agree when the two differ.

Not covered: the board server's own rules (its contract's tests), a real key and its approval."""

from __future__ import annotations

import json
import logging
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from starlette.testclient import TestClient

from sala_web import appgoogle as AG
from sala_web import signin_check as SIC
from test_app_google import build, sign_in
from test_app_google import Clock as GoogleClock
from test_app_google import files  # noqa: F401  (a fixture)
from test_app_signin import OWNER, STRANGER, board, board_start, clock, relay  # noqa: F401  (board and clock are fixtures)

ADDRESS = "user@example.test"
PASS = "ssp_standin-pass-for-the-test"
YES = SIC.Answer(True, "admin", "Pat", 4_000_000_000.0)
NO = SIC.Answer(False, "unknown_address", None, 4_000_000_000.0)


class Board:
    """A stand-in for the function that asks: records the questions, answers `answer`, and holds every call while `gate` is cleared."""

    def __init__(self, answer=YES):
        self.answer = answer
        self.asked: list[tuple[str, str, str]] = []
        self.gate = threading.Event()
        self.gate.set()

    def __call__(self, base, address, door):
        assert self.gate.wait(10), "the test never let the board answer"
        self.asked.append((base, address, door))
        return self.answer


def lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "sala_web.signin_check"]


@pytest.fixture
def journal(caplog):
    caplog.set_level(logging.DEBUG)
    return caplog


# --- the reply ---------------------------------------------------------------------------------------------------------------------------------

def body(**over):
    d = {"allowed": True, "reason": "admin", "member": "Pat", "expires_at": 4_000_000_000}
    d.update(over)
    return json.dumps(d).encode()


def test_a_reply_of_the_contracts_shape_is_read():
    assert SIC.read_answer(body()) == SIC.Answer(True, "admin", "Pat", 4_000_000_000.0)
    assert SIC.read_answer(body(allowed=False, reason="not_admin", member=None)).allowed is False


@pytest.mark.parametrize("raw", [b"", b"<html>", b"[]", b"null", b'{"allowed": true}', body(allowed="yes"), body(allowed=1), body(reason=""),
                                 body(reason="Not Admin"), body(reason="no_answer"), body(member=5), body(expires_at="soon"), body(expires_at=True),
                                 b'{"allowed": true, "reason": "admin", "member": null, "expires_at": NaN}'])
def test_any_other_reply_is_no_answer(raw):
    a = SIC.read_answer(raw)
    assert a.allowed is None and a.reason == "no_answer" and a.why == "unreadable"


# --- the question ------------------------------------------------------------------------------------------------------------------------------

class Server:
    def __init__(self):
        self.calls: list[dict] = []
        self.statuses: list[int] = []        # one per call to come; none left = 200
        self.reply = body()
        self.delay = 0.0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.calls.append({"path": self.path, "bearer": self.headers.get("Authorization"), "type": self.headers.get("Content-Type"),
                                    "body": json.loads(raw)})
                time.sleep(outer.delay)
                status = outer.statuses.pop(0) if outer.statuses else 200
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", str(len(outer.reply)))
                self.end_headers()
                self.wfile.write(outer.reply)

            def do_GET(self):
                outer.calls.append({"path": self.path})
                self.send_response(200)
                self.end_headers()

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def server():
    s = Server()
    yield s
    s.close()


@pytest.fixture
def key(tmp_path, monkeypatch):
    """A stand-in for lib/stackshot_key.py that notes how it was called; STANDIN_MODE=none has no pass to give."""
    log = tmp_path / "standin.log"
    script = tmp_path / "standin_key.py"
    script.write_text("import os, sys\n"
                      "open(os.environ['STANDIN_LOG'], 'a').write(' '.join(sys.argv[1:]) + ' url=' + os.environ.get('STACKSHOT_URL', '') + '\\n')\n"
                      "if sys.argv[1] == 'form-pass':\n"
                      "    if os.environ.get('STANDIN_MODE') == 'none': sys.exit(1)\n"
                      f"    print('{PASS}')\n")
    script.chmod(stat.S_IRUSR | stat.S_IWUSR)
    monkeypatch.setenv("SALA_STACKSHOT_PASS", "on")
    monkeypatch.setenv("SALA_STACKSHOT_KEY_PY", str(script))
    monkeypatch.setenv("STANDIN_LOG", str(log))
    monkeypatch.delenv("STANDIN_MODE", raising=False)
    return lambda: log.read_text().splitlines() if log.exists() else []


def test_the_question_is_the_contracts_with_the_web_keys_pass(server, key):
    a = SIC.ask(server.url, ADDRESS, "relay")
    assert a.allowed is True and a.reason == "admin" and a.member == "Pat"
    assert server.calls == [{"path": "/client/may-sign-in", "bearer": f"Bearer {PASS}", "type": "application/json",
                             "body": {"sender": "sala-web", "address": ADDRESS, "door": "relay"}}]
    assert key() == [f"form-pass --web url={server.url}"]


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_pass_is_dropped_and_traded_once_more(server, key, status):
    server.statuses = [status]
    assert SIC.ask(server.url, ADDRESS, "app").allowed is True
    assert len(server.calls) == 2
    assert key() == [f"form-pass --web url={server.url}", f"forget-pass --web url={server.url}", f"form-pass --web url={server.url}"]


@pytest.mark.parametrize("statuses,why", [([403, 403], "http_403"), ([400], "http_400"), ([500], "http_500"), ([201], "http_201"), ([302], "http_302")])
def test_any_status_but_200_is_no_answer_and_no_redirect_is_followed(server, key, statuses, why):
    server.statuses = list(statuses)
    a = SIC.ask(server.url, ADDRESS, "tailnet")
    assert (a.allowed, a.reason, a.why) == (None, "no_answer", why)
    assert [c["path"] for c in server.calls] == ["/client/may-sign-in"] * len(statuses)


def test_a_slow_server_is_no_answer(server, key, monkeypatch):
    monkeypatch.setattr(SIC, "WAIT_S", 0.2)
    server.delay = 0.8
    began = time.monotonic()
    a = SIC.ask(server.url, ADDRESS, "app")
    assert a.allowed is None and a.reason == "no_answer"
    assert time.monotonic() - began < 10


def test_no_pass_and_no_server_are_no_answer(server, key, monkeypatch):
    server.close()
    a = SIC.ask(server.url, ADDRESS, "app")
    assert a.allowed is None and a.why and ADDRESS not in a.why and PASS not in a.why
    monkeypatch.setenv("STANDIN_MODE", "none")
    assert SIC.ask(server.url, ADDRESS, "app").why == "no_pass"


# --- the comparison ----------------------------------------------------------------------------------------------------------------------------

def check_of(answer=YES, url="http://board.example.test", **kw):
    fake = Board(answer)
    return SIC.SignInCheck(url=lambda: url, ask=fake, **kw), fake


@pytest.mark.parametrize("answer,admitted,said", [
    (YES, True, "old=yes board=yes reason=admin result=agree member=\"Pat\""),
    (YES, False, "old=no board=yes reason=admin result=differ member=\"Pat\""),
    (NO, True, "old=yes board=no reason=unknown_address result=differ member=-"),
    (NO, False, "old=no board=no reason=unknown_address result=agree member=-"),
    (SIC.no_answer("http_500"), True, "old=yes board=none reason=no_answer result=none member=- why=http_500"),
])
def test_one_line_per_comparison(journal, answer, admitted, said):
    check, fake = check_of(answer)
    check.observe("app", "  User@Example.test ", admitted)
    check.flush()
    assert fake.asked == [("http://board.example.test", ADDRESS, "app")]
    assert lines(journal) == [f"sign-in check: door=app {said}"]
    assert ADDRESS not in journal.text.lower()


def test_with_no_setting_nothing_is_asked_and_no_thread_starts(journal):
    check, fake = check_of(url="")
    check.observe("app", ADDRESS, True)
    check.flush()
    assert fake.asked == [] and check._thread is None and lines(journal) == []


@pytest.mark.parametrize("name", ["user@example.test", "someone else <x@example.test>", None, "", "  "])
def test_a_member_name_that_is_an_address_or_empty_is_not_written(name):
    assert SIC.member_word(name, ADDRESS) == "-"


def test_a_member_name_is_one_line():
    assert SIC.member_word("Pat\nsign-in check: door=app", ADDRESS) == '"Patsign-in check: door=app"'


def test_observe_returns_at_once_while_the_board_is_silent():
    check, fake = check_of()
    fake.gate.clear()
    began = time.monotonic()
    try:
        for i in range(SIC.QUEUE_MAX + 5):               # past the queue's length too: dropped, never waited for
            check.observe("app", f"user{i}@example.test", True)
        assert time.monotonic() - began < 2
    finally:
        fake.gate.set()
    check.flush()
    assert 0 < len(fake.asked) <= SIC.QUEUE_MAX + 1


def test_an_asker_that_raises_costs_a_line_and_the_thread_goes_on(journal):
    def boom(base, address, door):
        raise RuntimeError(f"held {address}")
    check = SIC.SignInCheck(url=lambda: "http://board.example.test", ask=boom)
    check.observe("app", ADDRESS, True)
    check.observe("app", ADDRESS, True)
    check.flush()
    assert lines(journal) == ["sign-in check: comparison failed (RuntimeError)"] * 2
    assert ADDRESS not in journal.text


def test_an_identity_every_request_carries_is_asked_once_in_an_answers_lifetime():
    t = GoogleClock()
    check, fake = check_of(YES._replace(expires_at=t.now + 120), clock=t)
    say = lambda: (check.observe("tailnet", ADDRESS, True, once=True), check.flush())
    say(); say()
    assert len(fake.asked) == 1
    t.now += 119
    say()
    assert len(fake.asked) == 1
    t.now += 2                        # past the answer's own end
    say()
    assert len(fake.asked) == 2
    check.observe("app", ADDRESS, True, once=True)          # another door is another question
    check.flush()
    assert len(fake.asked) == 3


def test_no_answer_is_asked_again_after_a_minute_and_a_far_end_holds_ten_minutes():
    t = GoogleClock()
    check, fake = check_of(SIC.no_answer("slow"), clock=t)
    say = lambda: (check.observe("app", ADDRESS, True, once=True), check.flush())
    say()
    t.now += SIC.RETRY_S - 1
    say()
    assert len(fake.asked) == 1
    t.now += 2
    fake.answer = YES                 # expires far in the future
    say()
    assert len(fake.asked) == 2
    t.now += SIC.LIFE_S - 1
    say()
    assert len(fake.asked) == 2
    t.now += 2
    say()
    assert len(fake.asked) == 3


def test_a_sign_in_itself_is_compared_every_time():
    check, fake = check_of()
    check.observe("app", ADDRESS, True)
    check.observe("app", ADDRESS, True)
    check.flush()
    assert len(fake.asked) == 2


# --- the doors and the sign-ins of the app ---------------------------------------------------------------------------------------------------------

def outcome(r):
    return r.status_code, r.text, "set-cookie" in r.headers


def on(app, monkeypatch, fake):
    monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", "http://board.example.test/")
    app.state.signin_check.ask = fake


@pytest.mark.parametrize("email,admitted", [("Alice@example.com", True), ("mallory@example.test", False)])
def test_the_native_google_sign_in_is_compared_and_answers_as_before(tmp_path, monkeypatch, files, journal, email, admitted):
    t = GoogleClock()
    app = build(tmp_path, monkeypatch, t)
    fake = Board(NO)
    with TestClient(app) as c:
        app.state.signin_check.ask = fake
        before = outcome(sign_in(c, t, email=email))          # the setting unset
        app.state.signin_check.flush()
        assert fake.asked == []
        on(app, monkeypatch, fake)
        fake.gate.clear()
        began = time.monotonic()
        try:
            during = outcome(sign_in(c, t, email=email))      # the board says nothing yet
            assert time.monotonic() - began < 5
        finally:
            fake.gate.set()
        app.state.signin_check.flush()
    assert during == before and (before[0] < 400) == admitted
    assert fake.asked == [("http://board.example.test", email.lower(), "app")]
    assert [x for x in lines(journal)] == [f"sign-in check: door=app old={'yes' if admitted else 'no'} board=no reason=unknown_address "
                                           f"result={'differ' if admitted else 'agree'} member=-"]
    assert email.lower() not in "\n".join(lines(journal)).lower()       # (the account log has lines of its own, as before)


def test_a_refused_token_is_not_compared(tmp_path, monkeypatch, files):
    t = GoogleClock()
    app = build(tmp_path, monkeypatch, t)
    fake = Board()
    with TestClient(app) as c:
        on(app, monkeypatch, fake)
        assert sign_in(c, t, email_verified=False).status_code == 400
        app.state.signin_check.flush()
    assert fake.asked == []


@pytest.mark.parametrize("who,admitted", [(OWNER, True), (STRANGER, False)])
def test_the_relays_app_sign_in_is_compared_once_with_what_it_decided(board, monkeypatch, who, admitted):
    fake = Board()
    on(board.app, monkeypatch, fake)
    r = board_start(board, relay(who))
    assert (r.status_code == 303) == admitted
    board.app.state.signin_check.flush()
    assert fake.asked == [("http://board.example.test", who, "app")]


def test_a_gate_identity_is_compared_at_its_first_request_and_named_by_its_door(board, monkeypatch, journal):
    fake = Board()
    on(board.app, monkeypatch, fake)
    for headers in (relay(), relay(), {**relay(), "x-sala-door": "app"}):
        assert board.get("/api/account", headers=headers).status_code == 200
    board.app.state.signin_check.flush()
    assert [door for _, _, door in fake.asked] == ["relay", "app"]
    assert all(" old=yes " in x for x in lines(journal))
    assert OWNER not in journal.text


def test_with_no_proxy_key_a_gate_identity_is_the_tailnets(tmp_path, monkeypatch, files):
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Forwarded-User")
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
    app = build(tmp_path, monkeypatch, GoogleClock())
    fake = Board()
    with TestClient(app) as c:
        h = {"X-Forwarded-User": ADDRESS}
        before = c.get("/api/account", headers=h).json()
        app.state.signin_check.ask = fake
        on(app, monkeypatch, fake)
        assert c.get("/api/account", headers=h).json() == before
        c.get("/api/account", headers={**h, "user-agent": "Mozilla/5.0 (Linux; Android 15) salaapp/1.0"})
        app.state.signin_check.flush()
    assert fake.asked == [("http://board.example.test", ADDRESS, "tailnet"), ("http://board.example.test", ADDRESS, "app")]


def test_a_request_with_the_apps_own_cookie_is_not_a_new_sign_in(tmp_path, monkeypatch, files):
    t = GoogleClock()
    app = build(tmp_path, monkeypatch, t)
    fake = Board()
    with TestClient(app) as c:
        cookie = sign_in(c, t).headers["set-cookie"].split(";")[0]
        assert cookie.startswith(AG.COOKIE + "=")
        on(app, monkeypatch, fake)
        assert c.get("/api/account", headers={"cookie": cookie}).status_code == 200
        app.state.signin_check.flush()
    assert fake.asked == []


@pytest.mark.parametrize("headers,path,door", [
    ({}, "/", "tailnet"),
    ({"x-sala-door": "app"}, "/", "app"),
    ({}, "/app-signin/start", "app"),
    ({"user-agent": "Mozilla/5.0 (Linux; Android 15) salaapp/1.0"}, "/", "app"),
])
def test_the_door_of_a_request(monkeypatch, headers, path, door):
    monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
    from starlette.datastructures import Headers
    assert SIC.door_of(Headers(headers), path) == door
