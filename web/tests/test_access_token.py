"""The Cloudflare Access service token on the calls made to the board's client routes (accesstoken.py), seen on the
wire: an https connection is pointed at a plain local server, which records what arrives.
"""

from __future__ import annotations

import http.client
import http.server
import importlib.util
import json
import socket
import threading
import urllib.request
from pathlib import Path

import pytest

from sala_web import accesstoken, board, emergency_button, projpick, promiselink, signin_check, yourmove

BOARD = "https://board.example.test/main"
TOKEN = {"cf-access-client-id": "id-of-the-test", "cf-access-client-secret": "secret-of-the-test"}
ENV_FILE = "CF_ACCESS_CLIENT_ID=id-of-the-test\nCF_ACCESS_CLIENT_SECRET=secret-of-the-test\n"

_spec = importlib.util.spec_from_file_location(
    "holds", Path(__file__).resolve().parents[2] / "contrib" / "briefing" / "holds.py"
)
holds = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(holds)


@pytest.fixture
def seen(monkeypatch, tmp_path):
    """The requests that arrived, as (path, lower-case headers). A path holding `moved` answers a redirect to another
    origin."""
    got: list[tuple[str, dict]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            got.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
            if "moved" in self.path:
                self.send_response(302)
                self.send_header("Location", "https://elsewhere.example.test/main/client/items")
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"items": []}).encode())

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.do_GET()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()

    def connect(self):
        self.sock = socket.create_connection(("127.0.0.1", server.server_port), 10)

    monkeypatch.setattr(http.client.HTTPSConnection, "connect", connect)
    for name in ("CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET", "XDG_CONFIG_HOME", "SALA_WEB_STACKSHOT_URL",
                 "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("STACKSHOT_URL", BOARD)
    monkeypatch.setattr(holds, "DIR", str(tmp_path / ".config" / "stackshot"))      # read once at its import
    (tmp_path / ".config" / "stackshot").mkdir(parents=True)
    (tmp_path / ".config" / "stackshot" / "client.token").write_text("machine-token\n")
    try:
        yield got
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def token_file(tmp_path, text=ENV_FILE):
    (tmp_path / ".config" / "stackshot" / "access-token.env").write_text(text)


def access(headers):
    return {k: v for k, v in headers.items() if k.startswith("cf-access")}


CALLS = {
    "items": lambda base: board.fetch_items(base, "t", "a-session"),
    "items-batch": lambda base: board.fetch_batch(base, "t", ["a-session"]),
    "your-move": lambda base: yourmove.fetch_your_move(base, "t"),
    "requests": lambda base: promiselink._read_board("t", base),
    "projects": lambda base: projpick._send(f"{base}/client/projects", "GET", "t", None, 5),
    "sign-in": lambda base: signin_check._post(f"{base}/client/may-sign-in", "p", b"{}", 5),
    "probe": lambda base: emergency_button._once(f"{base}/client/may-sign-in", 5),
    "holds": lambda base: holds.fetch(5),
}


@pytest.mark.parametrize("call", CALLS)
def test_every_call_to_a_client_route_carries_the_token(seen, tmp_path, call):
    token_file(tmp_path)
    CALLS[call](BOARD)
    assert [access(h) for _, h in seen] == [TOKEN]


@pytest.mark.parametrize("call", CALLS)
def test_with_no_token_a_call_carries_none(seen, call):
    CALLS[call](BOARD)
    assert [access(h) for _, h in seen] == [{}]


def test_the_environment_overrides_the_file(seen, tmp_path, monkeypatch):
    token_file(tmp_path)
    monkeypatch.setenv("CF_ACCESS_CLIENT_SECRET", "from-the-environment")
    CALLS["items"](BOARD)
    assert access(seen[0][1]) == {**TOKEN, "cf-access-client-secret": "from-the-environment"}


def test_one_value_alone_sends_neither_and_logs_once(seen, tmp_path, caplog, monkeypatch):
    monkeypatch.setattr("sala_web.accesstoken._said_half", False)
    token_file(tmp_path, "CF_ACCESS_CLIENT_SECRET=secret-of-the-test\n")
    CALLS["items"](BOARD)
    CALLS["items"](BOARD)
    assert [access(h) for _, h in seen] == [{}, {}]
    said = [r.getMessage() for r in caplog.records if "neither is sent" in r.getMessage()]
    assert len(said) == 1 and "secret-of-the-test" not in said[0]


@pytest.mark.parametrize("url", ["https://other.example.test/main/client/items", "http://board.example.test/main/client/items",
                                 "https://board.example.test:8443/main/client/items", "https://board.example.test/main/keys/enroll",
                                 "https://board.example.test/client/items"])
def test_nothing_goes_off_the_configured_board_client_routes(seen, tmp_path, monkeypatch, url):
    token_file(tmp_path)
    monkeypatch.setattr(http.client.HTTPConnection, "connect", http.client.HTTPSConnection.connect)
    projpick._send(url, "GET", "t", None, 5)
    assert [access(h) for _, h in seen] == [{}]


def test_another_board_of_the_same_origin_gets_the_token(seen, tmp_path):
    token_file(tmp_path)
    CALLS["items"]("https://board.example.test/pier")
    assert access(seen[0][1]) == TOKEN


@pytest.mark.parametrize("url,carried", [
    ("https://board.example.test/pier/keys/pass", True),        # a listed board's pass trade (lib/stackshot_key.py)
    ("https://other.example.test/pier/keys/pass", False),
    ("http://board.example.test/pier/keys/pass", False),
    ("https://board.example.test/keys/pass", False),
    ("https://board.example.test/pier/keys/pass/more", False),
])
def test_the_pass_trade_of_a_board_of_the_same_origin_gets_the_token(seen, tmp_path, url, carried):
    token_file(tmp_path)
    req = urllib.request.Request(url, data=b"{}", method="POST")
    accesstoken.add(req)
    assert access({k.lower(): v for k, v in req.header_items()}) == (TOKEN if carried else {})


def test_the_address_file_names_the_board_when_the_environment_does_not(seen, tmp_path, monkeypatch):
    monkeypatch.delenv("STACKSHOT_URL")
    token_file(tmp_path)
    (tmp_path / ".config" / "stackshot" / "client.url").write_text(BOARD + "\n")
    CALLS["items"](BOARD)
    assert access(seen[0][1]) == TOKEN


def test_a_redirect_to_another_origin_does_not_carry_the_token(seen, tmp_path):
    token_file(tmp_path)
    projpick._send(f"{BOARD}/client/moved", "GET", "t", None, 5)
    assert [(h["host"], access(h)) for _, h in seen] == [("board.example.test", TOKEN), ("elsewhere.example.test", {})]
