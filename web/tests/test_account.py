"""The signed-in account of a request (account.py, GET /api/account, web/docs/spec/account.md) and the sign-in log.

The source is a real HTTP server on a unix socket (and once on a loopback port) in this process that answers like a sign-in proxy's userinfo and records what
it was sent; the clock the cache reads is a fake the test moves. The log lives in a temporary folder pytest removes. Every address is a@example.com or like it.

What a wrong answer costs: an account shown for a cookie the proxy never accepted, a cookie sent to the source that is not the gate's, the cookie or its hash
on disk or in the log, a page that breaks when the proxy is down, a sign-in line for every request instead of every new cookie, a log that grows for ever or
that other users of the machine can read.

Not covered: a real oauth2-proxy (the answer's shape is the documented one: a JSON body with `email`), the menu drawn (test_account_ui.py)."""

from __future__ import annotations

import hashlib
import http.server
import json
import logging
import os
import re
import socketserver
import stat
import threading

import pytest
from starlette.testclient import TestClient

from sala_web import account as ACC
from sala_web.app import create_app
from sala_web.config import Settings

GATE = "__Host-sala_signin"
COOKIE_A = "AAAA1111secretvalueA"
COOKIE_B = "BBBB2222secretvalueB"
LINE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d signin email=(\S+) source=gate-cookie-first-seen$")


class Source:
    """A userinfo endpoint that knows which gate cookie belongs to which address and records what it was sent."""

    def __init__(self):
        self.people = {f"{GATE}={COOKIE_A}": "a@example.com", f"{GATE}={COOKIE_B}": "b@example.com"}
        self.seen: list[dict] = []
        self.mode = "ok"   # ok | 500 | junk | badmail | slow-close

    def handler(self):
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.seen.append({"path": self.path, "cookie": self.headers.get("Cookie")})
                if outer.mode == "500":
                    return self._send(500, b"{}")
                if outer.mode == "junk":
                    return self._send(200, b"<html>not json")
                mail = outer.people.get(self.headers.get("Cookie") or "")
                if outer.mode == "badmail":
                    mail = "a b@example.com\nsignin email=x@example.com"
                if mail is None:
                    return self._send(401, b"{}")
                self._send(200, json.dumps({"email": mail, "user": "someone"}).encode())

            def _send(self, code, body):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return H


class UnixServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    address_family = __import__("socket").AF_UNIX
    daemon_threads = True

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "localhost", 0

    def get_request(self):
        req, _ = super().get_request()
        return req, ("local", 0)


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_TZ", "Europe/Berlin")
    for k in (ACC.SOURCE_ENV, ACC.SIGN_OUT_ENV, ACC.SWITCH_ENV):
        monkeypatch.delenv(k, raising=False)
    src = Source()
    sock = tmp_path / "px.sock"
    server = UnixServer(str(sock), src.handler())
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    src.sock = str(sock)
    try:
        yield src
    finally:
        server.shutdown()
        server.server_close()
        t.join(5)


class Clock:
    now = 1_800_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def acc(tmp_path, clock):
    return ACC.Account(tmp_path / "state", clock=clock)


def cookie(value=COOKIE_A):
    return f"theme=dark; {GATE}={value}; _other=1"


def signins(tmp_path):
    p = tmp_path / "state" / ACC.LOG_NAME
    return p.read_text().splitlines() if p.exists() else []


def test_with_no_source_set_nothing_is_asked_and_the_answer_says_so(acc, source, monkeypatch):
    assert acc.email_of(cookie()) is None and source.seen == []
    assert acc.answer(cookie()) == {"email": None, "source": False}


def test_a_source_that_is_not_a_socket_path_or_an_http_url_is_off(acc, source, monkeypatch):
    for bad in ("relative/path.sock", "ftp://host/x", "javascript:alert(1)", "http://"):
        monkeypatch.setenv(ACC.SOURCE_ENV, bad)
        assert ACC.source() == "", bad
        assert acc.answer(cookie())["source"] is False


def test_the_gate_cookie_goes_to_the_source_alone_and_the_address_comes_back(acc, source, monkeypatch):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    assert acc.email_of(cookie()) == "a@example.com"
    assert source.seen == [{"path": "/oauth2/userinfo", "cookie": f"{GATE}={COOKIE_A}"}], "the userinfo path, and the gate's cookie only (not theme, not _other)"


def test_a_request_with_no_gate_cookie_is_none_and_asks_nothing(acc, source, monkeypatch):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    for header in (None, "", "theme=dark", "other=1; x=2"):
        assert acc.email_of(header) is None
    assert source.seen == []


def test_a_cookie_the_proxy_does_not_know_is_none(acc, source, monkeypatch):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    assert acc.email_of(cookie("unknownvalue")) is None


def test_an_answer_is_kept_for_a_minute_and_asked_again_after_it(acc, source, monkeypatch, clock):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    for _ in range(3):
        assert acc.email_of(cookie()) == "a@example.com"
    assert len(source.seen) == 1
    clock.now += 59
    acc.email_of(cookie())
    assert len(source.seen) == 1
    clock.now += 2
    assert acc.email_of(cookie()) == "a@example.com" and len(source.seen) == 2
    assert acc.email_of(cookie(COOKIE_B)) == "b@example.com" and len(source.seen) == 3, "another cookie is another answer"


@pytest.mark.parametrize("mode", ["500", "junk", "badmail"])
def test_a_source_that_fails_or_answers_nonsense_is_none_and_never_raises(acc, source, monkeypatch, mode):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    source.mode = mode
    assert acc.email_of(cookie()) is None
    assert signins(acc.state_dir.parent) == []


def test_a_source_that_is_down_is_none_and_is_asked_again_after_five_seconds(acc, source, monkeypatch, clock, tmp_path):
    monkeypatch.setenv(ACC.SOURCE_ENV, str(tmp_path / "nobody-listens.sock"))
    assert acc.email_of(cookie()) is None
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    assert acc.email_of(cookie()) is None and source.seen == [], "the failure is kept for a moment, so a dead proxy is not hammered"
    clock.now += 6
    assert acc.email_of(cookie()) == "a@example.com"


def test_a_source_given_as_a_url_is_asked_at_that_url(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    src = Source()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), src.handler())
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        monkeypatch.setenv(ACC.SOURCE_ENV, f"http://127.0.0.1:{server.server_port}/oauth2/userinfo")
        assert ACC.Account(tmp_path / "state", clock=clock).email_of(cookie()) == "a@example.com"
        assert src.seen == [{"path": "/oauth2/userinfo", "cookie": f"{GATE}={COOKIE_A}"}]
    finally:
        server.shutdown()
        server.server_close()
        t.join(5)


def test_the_cookie_and_its_hash_are_on_no_disk_and_in_no_log(acc, source, monkeypatch, tmp_path, caplog):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    caplog.set_level(logging.DEBUG, logger="sala_web")
    acc.email_of(cookie())
    acc.email_of(cookie(COOKIE_B))
    source.mode = "500"
    acc.email_of(cookie("unknownvalue"))
    needles = []
    for v in (COOKIE_A, COOKIE_B, "unknownvalue"):
        needles += [v.encode(), hashlib.sha256(f"{GATE}={v}".encode()).hexdigest().encode(), hashlib.sha256(v.encode()).hexdigest().encode()]
    files = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert files, "the sign-in log exists"
    for p in files:
        data = p.read_bytes()
        assert not [n for n in needles if n in data], p
    text = caplog.text
    assert "a@example.com" in text and not [n for n in needles if n.decode() in text]


def test_one_line_is_written_for_each_new_cookie_and_none_for_a_cookie_seen_before(acc, source, monkeypatch, tmp_path, clock, caplog):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    caplog.set_level(logging.INFO, logger="sala_web")
    acc.email_of(cookie())
    acc.email_of(cookie())
    clock.now += 120   # the answer is asked again; the cookie is the same one
    acc.email_of(cookie())
    acc.email_of(cookie(COOKIE_B))
    acc.email_of(None)
    lines = signins(tmp_path)
    assert [LINE.match(x).group(1) for x in lines] == ["a@example.com", "b@example.com"], lines
    assert re.search(r"[+-]0[12]:00 signin", lines[0]), "the local time of the setting's zone, with its offset"
    assert [r.getMessage() for r in caplog.records if "signin email=" in r.getMessage()] == [
        "signin email=a@example.com source=gate-cookie-first-seen", "signin email=b@example.com source=gate-cookie-first-seen"]
    again = ACC.Account(tmp_path / "state", clock=clock)   # a restart forgets what it saw: the same cookie is logged once more
    again.email_of(cookie())
    assert len(signins(tmp_path)) == 3


def test_the_log_is_mode_0600_and_rotates_at_its_size_keeping_two(acc, source, monkeypatch, tmp_path):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    monkeypatch.setattr(ACC, "LOG_MAX", 200)
    base = tmp_path / "state" / ACC.LOG_NAME
    for i in range(12):
        source.people[f"{GATE}=v{i:02d}"] = f"user{i:02d}@example.com"
        assert acc.email_of(f"{GATE}=v{i:02d}") == f"user{i:02d}@example.com"
    names = sorted(p.name for p in base.parent.iterdir())
    assert names == [ACC.LOG_NAME, ACC.LOG_NAME + ".1", ACC.LOG_NAME + ".2"], names
    for p in base.parent.iterdir():
        assert stat.S_IMODE(os.stat(p).st_mode) == 0o600, p
        assert p.stat().st_size <= 200 + 100
    joined = "".join((base.parent / n).read_text() for n in (ACC.LOG_NAME + ".2", ACC.LOG_NAME + ".1", ACC.LOG_NAME))
    got = [LINE.match(x).group(1) for x in joined.splitlines()]
    assert got == [f"user{i:02d}@example.com" for i in range(12)][-len(got):] and got[-1] == "user11@example.com", "the newest lines are kept, in order"


def test_a_log_that_cannot_be_written_does_not_take_the_answer_with_it(source, monkeypatch, tmp_path, clock):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    blocked = tmp_path / "file-not-folder"
    blocked.write_text("x")
    assert ACC.Account(blocked / "state", clock=clock).email_of(cookie()) == "a@example.com"


# ── the route ────────────────────────────────────────────────────────────────
@pytest.fixture
def client(tmp_path, source):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "salastate",
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    with TestClient(create_app(settings)) as c:
        yield c


def test_the_route_with_no_source_says_so_and_asks_nothing(client, source):
    r = client.get("/api/account", headers={"cookie": cookie()})
    assert r.status_code == 200 and r.json() == {"email": None, "source": False}
    assert r.headers["cache-control"] == "no-store" and source.seen == []


def test_the_route_answers_the_address_of_the_request_s_own_cookie_and_the_two_paths(client, source, monkeypatch):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    r = client.get("/api/account", headers={"cookie": cookie()})
    assert r.json() == {"email": "a@example.com", "source": True, "name": "a", "signOut": OUT_LINK, "switch": SWITCH_LINK}
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/api/account", headers={"cookie": cookie(COOKIE_B)}).json()["email"] == "b@example.com", "each request is told by its own cookie"
    none = client.get("/api/account").json()
    assert none["email"] is None and none["source"] is True


OUT_LINK, SWITCH_LINK = "/app-signin/signout?to=sign-out", "/app-signin/signout?to=switch"   # a browser's two rows: through sala-web's sign-out


def lands(client, row: str) -> str:
    """Where the menu's row ends up: sala-web's sign-out answers it with a redirect."""
    link = client.get("/api/account", headers={"cookie": cookie()}).json()[row]
    assert link == {"signOut": OUT_LINK, "switch": SWITCH_LINK}[row]
    return client.get(link, follow_redirects=False).headers["location"]


def test_the_two_paths_are_settings_and_a_value_that_is_no_path_of_this_site_is_the_default(client, source, monkeypatch):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    monkeypatch.setenv(ACC.SIGN_OUT_ENV, "/auth/logout")
    monkeypatch.setenv(ACC.SWITCH_ENV, "https://elsewhere.example.net/steal")
    assert lands(client, "signOut") == "/auth/logout" and lands(client, "switch") == ACC.DEFAULT_SWITCH
    monkeypatch.setenv(ACC.SWITCH_ENV, "//elsewhere.example.net/x")
    assert lands(client, "switch") == ACC.DEFAULT_SWITCH


@pytest.mark.parametrize("path", ["/\\evil.example.net", "/\\/evil.example.net", "https://evil.example.net/x", "//evil.example.net", "/a b", "/a\nb"])
def test_a_path_setting_with_a_backslash_or_no_leading_single_slash_is_the_default(client, source, monkeypatch, path):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    monkeypatch.setenv(ACC.SIGN_OUT_ENV, path)
    assert lands(client, "signOut") == ACC.DEFAULT_SIGN_OUT


def test_a_percent_encoded_backslash_is_kept_as_written_because_the_validator_does_not_decode(client, source, monkeypatch):
    # "/%5Cevil" is a path of this site to a browser (the %5C stays encoded in the address); only a literal backslash is read as a slash by one
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    monkeypatch.setenv(ACC.SIGN_OUT_ENV, "/%5Cevil")
    assert lands(client, "signOut") == "/%5Cevil"


@pytest.mark.parametrize("bad", ["a\x1bb@example.com", "a\x00b@example.com", "ab\x7f@example.com", "a@exam\x1bple.com"])
def test_an_address_with_a_control_character_is_refused_and_never_logged(acc, source, monkeypatch, tmp_path, caplog, bad):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    caplog.set_level(logging.INFO, logger="sala_web")
    source.people[f"{GATE}={COOKIE_A}"] = bad
    assert acc.email_of(cookie()) is None
    assert signins(tmp_path) == [] and "signin email=" not in caplog.text


def test_the_route_is_a_get_only_and_a_failing_source_is_a_null_not_an_error(client, source, monkeypatch):
    monkeypatch.setenv(ACC.SOURCE_ENV, source.sock)
    source.mode = "500"
    r = client.get("/api/account", headers={"cookie": cookie()})
    assert r.status_code == 200 and r.json()["email"] is None and r.json()["source"] is True
    assert client.post("/api/account").status_code == 405
