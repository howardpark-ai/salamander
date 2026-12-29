"""The split between the screens and the sessions (split.py), run in a real Caddy between this test and two stand-ins: the screens' sala-web on a unix
socket, and the sessions' listener over TLS. No session, tmux or network beyond loopback; the names are example.test and the key is invented.

Held:
  - every route of sides.py, by every method, reaches its side; the terminal, a path nobody declared and a route under /static declared for the
    sessions reach the sessions; sign-out runs on both;
  - the event stream arrives as it is written, and the terminal's websocket passes;
  - without the key every call is a bare 401 that reaches neither side;
  - the terminal (page, assets, websocket) is passed on only after the screens' sala-web answers the owner check with a yes;
  - the headers each side is handed, the relay's X-Forwarded-For appended to and anyone else's replaced;
  - sign-out clears the browser's cookies when the sessions' side is down;
  - the screens' app answers the proxy only with the key file set, and the document names the settings that machine needs;
  - the key is in no log line when a side is down, and would be without the log filter;
  - a method added to a screen route has to be placed;
  - with a second listener set, only the peer routes, spelled as written, reach it, behind the caller's key, with its
    own key, the relay's user and its own name in place of the caller's.

Needs `caddy` (hosted-setup.sh installs it on a GitHub-hosted runner, where its absence fails); elsewhere the tests that run it are skipped."""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import fcntl
import http.client
import os
import re
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.routing import Mount
from starlette.testclient import TestClient

from sala_web import appsignin, owner, signin_guard
from sala_web import sides as SD
from sala_web import split as SP
from sala_web.app import create_app
from test_signin_check import key  # noqa: F401  (key is a fixture)
from test_signin_gate import quiet, server  # noqa: F401  (server is a fixture)

KEY = "fake-key-for-tests-0041"
KEY_HEADER = "X-Stackshot-Proxy-Key"
SCREENS = "screens.example.test"
SESSIONS = "sessions.example.test"
METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
# written out apart from split.py's own list: what the screens' side takes besides GET and HEAD
SIGNIN_WRITES = {"/app-signin/pickup", "/app-signin/nonce", "/app-signin/google", "/app-signin/link",
                 "/oauth2/callback"}
HELD = "/static/held-by-sessions"   # a route a later change could declare under /static


# --- the pieces: scratch, certificates, the two stand-ins, Caddy, a client ----------------------------------------------------------------


@contextlib.contextmanager
def scratch():
    """A short-named temp folder (a unix socket's path has a length limit), locked while in use and removed at the end."""
    folder = Path(tempfile.mkdtemp(prefix="split-"))
    lock = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield folder
    finally:
        os.close(lock)
        shutil.rmtree(folder, ignore_errors=True)


def certificates(folder: Path, names: tuple = (SCREENS, SESSIONS)) -> None:
    """A throwaway CA (ca.pem) and one certificate for each name (<name>.pem, <name>.key)."""
    now = dt.datetime.now(dt.UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test ca")])

    def issue(subject, public, extensions):
        builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(ca_name).public_key(public)
                   .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=1)))
        for value, critical in extensions:
            builder = builder.add_extension(value, critical)
        return builder.sign(ca_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)

    usage = dict.fromkeys(("content_commitment", "key_encipherment", "data_encipherment", "key_agreement", "encipher_only", "decipher_only"), False)
    (folder / "ca.pem").write_bytes(issue(ca_name, ca_key.public_key(), [
        (x509.BasicConstraints(ca=True, path_length=None), True),
        (x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, **usage), True),
        (x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False)]))
    for name in names:
        key = ec.generate_private_key(ec.SECP256R1())
        (folder / f"{name}.pem").write_bytes(issue(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]), key.public_key(), [
            (x509.SubjectAlternativeName([x509.DNSName(name)]), False),
            (x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)]))
        (folder / f"{name}.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


class Stand(BaseHTTPRequestHandler):
    """Either side: notes what it was handed and answers with its own name."""

    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *args):
        pass

    def answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.seen.append((self.server.side, self.command, self.path, self.headers))
        if self.headers.get("Upgrade", "").lower() == "websocket":
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")   # the answer to the client's fixed key
            self.end_headers()
            self.wfile.write(b"echo:" + self.rfile.read(4))   # all of b"ping", however many pieces it arrives in
            self.close_connection = True
            return
        if self.path.endswith("?live"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b"data: one\n\n")
            self.server.release.wait(20)
            self.wfile.write(b"data: two\n\n")
            return
        self.send_response(303 if self.path == "/app-signin/signout" else 200)
        self.send_header("X-Stub-Side", self.server.side)
        if self.path == "/app-signin/signout":
            for name in ("one", "two"):
                self.send_header("Set-Cookie", f"{self.server.side}-{name}=; Max-Age=0")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = answer


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def serving(server, side: str, seen: list, release: threading.Event):
    server.side, server.seen, server.release = side, seen, release
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        release.set()
        server.shutdown()
        server.server_close()


def door_in(folder: Path, session_port: int) -> SP.Door:
    (folder / "key").write_text(KEY + "\n")
    return SP.Door(name=SCREENS, port=free_port(), bind="127.0.0.1", cert=str(folder / f"{SCREENS}.pem"), tls_key=str(folder / f"{SCREENS}.key"),
                   key_file=str(folder / "key"), socket=str(folder / "s"), session_address=f"127.0.0.1:{session_port}", session_name=SESSIONS,
                   session_ca=str(folder / "ca.pem"), relay_address="127.0.0.1")   # the client here stands for the relay


@contextlib.contextmanager
def running(caddy: str, folder: Path, text: str, port: int):
    """Caddy serving `text`; yields the file its log goes to. Stopped at the end."""
    (folder / "Caddyfile").write_text(text)
    log = folder / "caddy.log"
    env = {**os.environ, "HOME": str(folder), "XDG_CONFIG_HOME": str(folder / "config"), "XDG_DATA_HOME": str(folder / "data")}
    with log.open("wb") as out:
        proc = subprocess.Popen([caddy, "run", "--config", str(folder / "Caddyfile"), "--adapter", "caddyfile"], env=env, stdout=out, stderr=out)
    try:
        deadline = time.monotonic() + 20
        while True:
            assert proc.poll() is None and time.monotonic() < deadline, log.read_text()
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        yield log
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


class Client:
    """What the relay is to the screens' machine: TLS to its address under its name, with the key."""

    def __init__(self, folder: Path, port: int):
        self.port = port
        self.tls = ssl.create_default_context(cafile=str(folder / "ca.pem"))

    def connect(self) -> ssl.SSLSocket:
        return self.tls.wrap_socket(socket.create_connection(("127.0.0.1", self.port), timeout=10), server_hostname=SCREENS)

    @contextlib.contextmanager
    def open(self, method: str, path: str, headers: dict | None = None, key: str | None = KEY):
        sent = {"Host": SCREENS, **({} if key is None else {KEY_HEADER: key}), **(headers or {})}
        conn = http.client.HTTPSConnection(SCREENS, self.port, context=self.tls)
        conn.sock = self.connect()
        try:
            conn.request(method, path, headers=sent)
            yield conn.getresponse()
        finally:
            conn.close()

    def call(self, method: str, path: str, headers: dict | None = None, key: str | None = KEY):
        with self.open(method, path, headers, key) as r:
            return r.status, r.headers, r.read()

    def upgrade(self, path: str, key: str | None = KEY, extra: dict | None = None) -> tuple[bytes, bytes]:
        """A websocket upgrade -> (the answer's head, what came back for b"ping" once upgraded)."""
        lines = [f"GET {path} HTTP/1.1", f"Host: {SCREENS}", "Connection: Upgrade", "Upgrade: websocket", "Sec-WebSocket-Version: 13",
                 "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==", f"Origin: https://{SCREENS}", *([] if key is None else [f"{KEY_HEADER}: {key}"]),
                 *(f"{name}: {value}" for name, value in (extra or {}).items())]
        with self.connect() as s:
            s.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            got = b""
            while b"\r\n\r\n" not in got:
                more = s.recv(4096)
                assert more, got
                got += more
            head, _, rest = got.partition(b"\r\n\r\n")
            if not head.startswith(b"HTTP/1.1 101"):
                return head, b""
            s.sendall(b"ping")
            while b"echo:ping" not in rest:
                more = s.recv(4096)
                assert more, rest
                rest += more
            return head, rest


@pytest.fixture(scope="module")
def caddy():
    found = shutil.which("caddy")
    if found is None:
        assert os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted", "hosted-setup.sh installs caddy; a skip here would read as a pass"
        pytest.skip("no caddy on this machine")
    return found


@dataclasses.dataclass
class Split:
    client: Client
    seen: list              # (side, method, path, headers), in the order the stand-ins were called
    release: threading.Event
    folder: Path


@pytest.fixture(scope="module")
def running_split(caddy):
    seen: list = []
    release = threading.Event()
    with scratch() as folder:
        certificates(folder)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(folder / f"{SESSIONS}.pem", folder / f"{SESSIONS}.key")
        sessions = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
        sessions.socket = tls.wrap_socket(sessions.socket, server_side=True)
        door = door_in(folder, sessions.server_address[1])
        with serving(sessions, "session", seen, release), serving(UnixServer(door.socket, Stand), "screen", seen, release):
            with running(caddy, folder, SP.caddyfile(door, {**SD.SIDES, HELD: SD.SESSION}), door.port):
                yield Split(Client(folder, door.port), seen, release, folder)


@pytest.fixture
def split(running_split):
    running_split.seen.clear()
    running_split.release.clear()
    return running_split


def sides_called(split, method: str, path: str, **kw) -> list[str]:
    split.seen.clear()
    split.client.call(method, path, **kw)
    calls = [(side, m, p) for side, m, p, _ in split.seen if (side, m, p) != ("screen", "GET", "/api/tty-auth")]
    assert [(m, p) for _, m, p in calls] == [(method, path)] * len(calls)   # passed on as asked
    return [side for side, *_ in calls]


def the_owner_check(path: str) -> list[str]:
    """What the screens' side is asked before a terminal address is passed on."""
    return ["screen"] if path.split("?")[0] == "/tty" or path.startswith("/tty/") else []


def concrete(path: str) -> str:
    if path == "/static":
        return "/static/app.js"
    return re.sub(r"\{\w+(?::(\w+))?\}", lambda m: {"int": "1", "path": "a/b"}.get(m.group(1), "x"), path)


# --- which side answers ------------------------------------------------------------------------------------------------------------------


def test_every_route_reaches_its_side_by_every_method(split):
    wrong = {}
    for path, side in SD.SIDES.items():
        for method in METHODS:
            if path == "/app-signin/signout" and method == "GET":
                expected = ["screen", "session"]
            elif side == SD.SCREEN and (method in ("GET", "HEAD") or (method == "POST" and path in SIGNIN_WRITES)):
                expected = ["screen"]
            else:
                expected = ["session"]
            assert SP.screen_serves(method, concrete(path)) is ("screen" in expected), (method, path)   # the screen role refuses the rest
            got = sides_called(split, method, concrete(path))
            if got != expected:
                wrong[method, path] = got
    assert wrong == {}


@pytest.mark.parametrize("path", [
    "/tty", "/tty/", "/tty/token", "/brand-new", "/chat/", "/Chat", "/staticx", HELD, "/api/v3/item/1/answer",
    "/static/../api/sessions", "/static/%2e%2e/api/sessions", "/old/x/../../api/sessions"])
def test_the_terminal_and_whatever_nobody_placed_reach_the_sessions(split, path):
    assert sides_called(split, "GET", path) == ["session"]
    assert [side for side, _, p, _ in split.seen if p == "/api/tty-auth"] == the_owner_check(path)
    assert not SP.screen_serves("GET", unquote(path), {**SD.SIDES, HELD: SD.SESSION})


def test_sign_out_runs_on_both_and_the_sessions_answer(split):
    status, headers, _ = split.client.call("GET", "/app-signin/signout")
    assert [side for side, *_ in split.seen] == ["screen", "session"]
    assert (status, headers["X-Stub-Side"]) == (303, "session")
    assert set(headers.get_all("Set-Cookie")) == {f"{side}-{name}=; Max-Age=0" for side in ("screen", "session") for name in ("one", "two")}


def test_sign_out_clears_the_cookies_when_the_sessions_side_is_down(caddy):
    seen: list = []
    with scratch() as folder:
        certificates(folder)
        door = door_in(folder, free_port())   # nothing listens there
        with serving(UnixServer(door.socket, Stand), "screen", seen, threading.Event()):
            with running(caddy, folder, SP.caddyfile(door), door.port) as log:
                status, headers, _ = Client(folder, door.port).call("GET", "/app-signin/signout")
            written = log.read_text()
    assert [side for side, *_ in seen] == ["screen"]
    assert status == 502
    assert headers.get_all("Set-Cookie") == ["screen-one=; Max-Age=0", "screen-two=; Max-Age=0"]
    assert KEY not in written


@pytest.mark.parametrize("path", ["/api/stream?live", "/api/s/1/stream?live"])
def test_the_stream_arrives_as_it_is_written(split, path):
    with split.client.open("GET", path) as r:
        assert r.status == 200
        assert r.readline() == b"data: one\n"   # held back until the second event, this would time out
        split.release.set()
        assert b"data: two" in r.read()
    assert [side for side, *_ in split.seen] == ["session"]


def test_the_terminal_s_websocket_passes(split):
    head, echoed = split.client.upgrade("/tty/ws?arg=s1")
    assert head.startswith(b"HTTP/1.1 101"), head
    assert echoed == b"echo:ping"
    [(asked, method, question, _), (side, _, path, headers)] = split.seen
    assert (asked, method, question.split("?")[0]) == ("screen", "GET", "/api/tty-auth")
    assert (side, path) == ("session", "/tty/ws?arg=s1")
    assert (headers["Host"], headers["Origin"]) == (SESSIONS, f"https://{SESSIONS}")


# --- who gets in, and with what ------------------------------------------------------------------------------------------------------------


CALLS = [("GET", "/chat"), ("GET", "/static/app.js"), ("GET", "/api/sessions"), ("GET", "/tty/"), ("POST", "/app-signin/nonce"),
         ("GET", "/app-signin/signout"), ("DELETE", "/brand-new")]


def refused(split, key: str | None) -> None:
    for method, path in CALLS:
        status, _, body = split.client.call(method, path, key=key)
        assert (status, body) == (401, b""), (method, path, key)
    head, _ = split.client.upgrade("/tty/ws", key=key)
    assert head.startswith(b"HTTP/1.1 401"), head
    assert split.seen == []


@pytest.mark.parametrize("key", [None, "", "wrong-key"])
def test_without_the_key_nothing_is_reached(split, key):
    refused(split, key)


def test_an_empty_or_missing_key_file_lets_nobody_in(split):
    keyfile = split.folder / "key"
    try:
        keyfile.write_text("")
        refused(split, "")
        refused(split, KEY)
        keyfile.unlink()
        refused(split, "")
        refused(split, KEY)
    finally:
        keyfile.write_text(KEY + "\n")


def test_what_each_side_is_handed(split, monkeypatch):
    sent = {"X-Sala-Door": "app", "Origin": f"https://{SCREENS}", "X-Forwarded-For": "203.0.113.5"}

    def handed(method, path, **more):
        split.seen.clear()
        split.client.call(method, path, headers={**sent, **more})
        [(side, _, _, headers)] = split.seen
        assert headers.get_all("X-Sala-Door") == ["key"], (path, headers.get_all("X-Sala-Door"))
        assert headers[KEY_HEADER] == KEY
        return side, headers

    side, headers = handed("GET", "/api/sessions")
    assert (side, headers["Host"], headers["Origin"]) == ("session", SESSIONS, f"https://{SESSIONS}")
    assert headers["X-Forwarded-For"] == "203.0.113.5, 127.0.0.1"
    side, headers = handed("GET", "/api/sessions", Origin="https://elsewhere.example.test")
    assert headers["Origin"] == "https://elsewhere.example.test"   # only this machine's own name is rewritten: the listener still judges any other
    side, headers = handed("GET", "/chat")
    assert (side, headers["Host"], headers["Origin"], headers["X-Forwarded-For"]) == ("screen", SCREENS, f"https://{SCREENS}", None)
    for method, path in (("GET", "/app-signin/verify"), ("POST", "/app-signin/nonce")):
        side, headers = handed(method, path)
        assert (side, headers["X-Forwarded-For"]) == ("screen", "203.0.113.5, 127.0.0.1")   # the relay's word, then the relay
    # and the sign-in limits of the screens' app count the caller from it, not the relay
    monkeypatch.setenv(owner.KEY_FILE_ENV, str(split.folder / "key"))
    received = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
    assert appsignin.client_of(Request({"type": "http", "headers": received, "client": None})) == "203.0.113.5"


def test_only_the_relay_s_x_forwarded_for_is_kept(caddy):
    seen: list = []
    with scratch() as folder:
        certificates(folder)
        door = dataclasses.replace(door_in(folder, free_port()), relay_address="192.0.2.9")   # so this caller is not the relay
        with serving(UnixServer(door.socket, Stand), "screen", seen, threading.Event()), running(caddy, folder, SP.caddyfile(door), door.port):
            Client(folder, door.port).call("POST", "/app-signin/nonce", headers={"X-Forwarded-For": "203.0.113.5"})
    [(_, _, _, headers)] = seen
    assert headers["X-Forwarded-For"] == "127.0.0.1"


# --- the terminal asks the owner check ----------------------------------------------------------------------------------------------------

IDENTITY = "X-Test-Identity"
TERMINAL = ("/tty", "/tty/", "/tty/token", "/tty/assets/app.js", "/TTY/token", "/%74ty/", "/tty//token", "/static/../tty/")


@contextlib.contextmanager
def serving_app(app, path: str):
    """The app itself on the unix socket the proxy asks."""
    web = uvicorn.Server(uvicorn.Config(app, uds=path, log_level="warning"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not web.started:
            assert thread.is_alive() and time.monotonic() < deadline, "the screens' app did not start"
            time.sleep(0.05)
        yield
    finally:
        web.should_exit = True
        thread.join(20)


def test_the_terminal_is_passed_on_only_to_who_the_owner_check_admits(caddy, monkeypatch, server, key):  # noqa: F811
    seen: list = []
    release = threading.Event()
    server.answers.update({"owner@example.test": "yes", "stranger@example.test": "no", "unheard@example.test": "down"})
    owner_s = {IDENTITY: "owner@example.test"}
    with scratch() as folder:
        for name in list(os.environ):
            if name.startswith(("SALA_", "XDG_", "TMUX")) and not name.startswith("SALA_STACKSHOT_"):
                monkeypatch.delenv(name)
        certificates(folder)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(folder / f"{SESSIONS}.pem", folder / f"{SESSIONS}.key")
        sessions = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
        sessions.socket = tls.wrap_socket(sessions.socket, server_side=True)
        door = door_in(folder, sessions.server_address[1])
        for name, value in {"HOME": str(folder), "SALA_WEB_ROLE": "screen", "SALA_SIGNIN_CHECK_URL": server.url, "SALA_REQUIRE_SIGNIN": "1",
                            owner.HEADER_ENV: IDENTITY, owner.KEY_FILE_ENV: door.key_file}.items():
            monkeypatch.setenv(name, value)
        app = create_app()
        quiet(app)   # the gate ends no real terminal of the machine that runs the test
        with serving(sessions, "session", seen, release), running(caddy, folder, SP.caddyfile(door), door.port) as log:
            client = Client(folder, door.port)
            with serving_app(app, door.socket):
                for path in TERMINAL:
                    for method in ("GET", "POST"):
                        seen.clear()
                        status, _, _ = client.call(method, path, headers=owner_s)
                        assert (status, [(side, m, p) for side, m, p, _ in seen]) == (200, [("session", method, path)]), (method, path)
                head, echoed = client.upgrade("/tty/ws?arg=s1", extra=owner_s)
                assert head.startswith(b"HTTP/1.1 101") and echoed == b"echo:ping", head
                for headers, expected in (({IDENTITY: "stranger@example.test"}, {403}), ({IDENTITY: "unheard@example.test"}, {503}),
                                          ({}, {401}), ({"Accept": "text/html"}, {302, 401})):
                    for path in TERMINAL:
                        seen.clear()
                        status, _, _ = client.call("GET", path, headers=headers)
                        assert status in expected and seen == [], (headers, path, status, seen)
                    head, _ = client.upgrade("/tty/ws?arg=s1", extra=headers)
                    assert int(head.split()[1]) in expected and seen == [], (headers, head, seen)
            # the screens' sala-web is down: the check cannot be answered
            seen.clear()
            assert client.call("GET", "/tty/", headers=owner_s)[0] == 502
            assert client.upgrade("/tty/ws", extra=owner_s)[0].startswith(b"HTTP/1.1 502")
            assert seen == []
        assert KEY not in log.read_text()


# --- the log -------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("filtered", [True, False], ids=["as-made", "without-the-filter"])
def test_the_key_is_in_no_log_line_when_a_side_is_down(caddy, filtered):
    """Both sides are down, so Caddy logs each failed call with the request. The unfiltered run shows that this test would see the key."""
    with scratch() as folder:
        certificates(folder)
        door = door_in(folder, free_port())   # nothing listens there, and no socket is made
        text = SP.caddyfile(door)
        if not filtered:
            assert text.count(SP.LOG_FILTER) == 1
            text = text.replace(SP.LOG_FILTER, "")
        client = Client(folder, door.port)
        with running(caddy, folder, text, door.port) as log:
            for path in ("/chat?code=query-for-the-test", "/api/sessions?code=query-for-the-test", "/app-signin/signout"):
                assert client.call("GET", path)[0] == 502
            assert client.upgrade("/tty/ws")[0].startswith(b"HTTP/1.1 502")
        written = log.read_text()
    assert written.count('"http.log.error') >= 4, written
    assert (KEY in written) is (not filtered), "the key in Caddy's log" if filtered else written
    if filtered:
        assert "query-for-the-test" not in written


# --- what the second machine needs ------------------------------------------------------------------------------------------------------------


def test_the_screens_app_answers_the_proxy_only_with_the_key_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv(owner.KEY_FILE_ENV, raising=False)
    client = TestClient(create_app(), base_url="https://testserver", follow_redirects=False)
    headers = {"X-Sala-Door": "key", KEY_HEADER: KEY}
    assert client.get("/app-signin/signout", headers=headers).status_code == 401
    (tmp_path / "key").write_text(KEY + "\n")
    monkeypatch.setenv(owner.KEY_FILE_ENV, str(tmp_path / "key"))
    assert client.get("/app-signin/signout", headers=headers).status_code == 303


def test_the_document_names_the_settings_the_second_machine_needs():
    document = (Path(__file__).resolve().parents[2] / "docs" / "web-proxy.md").read_text()
    section = document.split("## Screens on one machine, sessions on another")[1].split("\n## ")[0]
    for name in (owner.KEY_FILE_ENV, owner.OWNERS_ENV, owner.HEADER_ENV, signin_guard.SETTING, "--relay-address"):
        assert name in section, name


def test_the_screen_proxy_s_start_script_runs_caddy_on_the_generator_s_configuration(tmp_path):
    """web/contrib/sala-screen-proxy (what the screen machine's unit starts), run from a stand-in checkout whose venv is this one."""
    web = tmp_path / "web"
    (web / "contrib").mkdir(parents=True)
    (web / ".venv" / "bin").mkdir(parents=True)
    shutil.copy2(Path(__file__).resolve().parents[1] / "contrib" / "sala-screen-proxy", web / "contrib")
    (web / ".venv" / "bin" / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (web / ".venv" / "bin" / "python").chmod(0o755)
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "caddy").write_text('#!/bin/sh\nprintf "%s\\n" "$*"\n')
    (tmp_path / "bin" / "caddy").chmod(0o755)
    (tmp_path / "key").write_text(KEY + "\n")
    env = {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path / "run"),
           "PYTHONPATH": str(Path(SP.__file__).resolve().parents[1]), "SALA_SCREEN_NAME": SCREENS, "SALA_SCREEN_CERT": "/srv/demo/c.pem",
           "SALA_SCREEN_TLS_KEY": "/srv/demo/k.pem", "SALA_SCREEN_SESSION_ADDRESS": "192.0.2.2:8445", "SALA_SCREEN_SESSION_NAME": SESSIONS,
           "SALA_TRUSTED_PROXY_KEY_FILE": str(tmp_path / "key")}
    done = subprocess.run([str(web / "contrib" / "sala-screen-proxy")], env=env, capture_output=True, text=True, timeout=60, check=True)
    made = tmp_path / "run" / "sala-screen-proxy" / "Caddyfile"
    assert done.stdout.strip() == f"run --config {made} --adapter caddyfile"
    assert made.read_text() == SP.caddyfile(SP.Door(
        name=SCREENS, port=8445, bind="127.0.0.1", cert="/srv/demo/c.pem", tls_key="/srv/demo/k.pem", key_file=str(tmp_path / "key"),
        socket=str(tmp_path / "run" / "sala-screen" / "web.sock"), session_address="192.0.2.2:8445", session_name=SESSIONS, relay_address="127.0.0.1"))
    env |= {"SALA_SCREEN_PEERS_ADDRESS": "192.0.2.4:8443", "SALA_SCREEN_PEERS_NAME": "vm.example.test",
            "SALA_SCREEN_PEERS_KEY_FILE": str(tmp_path / "key"), "SALA_SCREEN_PEERS_CA": "/srv/demo/vm-ca.pem"}
    subprocess.run([str(web / "contrib" / "sala-screen-proxy")], env=env, capture_output=True, timeout=60, check=True)
    text = made.read_text()
    assert "reverse_proxy @peers_far https://192.0.2.4:8443" in text
    assert "tls_trust_pool file /srv/demo/vm-ca.pem" in text


# --- the second listener for the peer routes ------------------------------------------------------------

FAR = "vm.example.test"
# written out apart from split.py's own list
CREDENTIALS = ("Cookie", "Authorization", "Proxy-Authorization", "X-Sala-Peer-Key")
FAR_KEY = "fake-far-key-for-tests-0042"
FAR_PEER = "box%3A01234567-89ab-cdef-0123-456789abcdef"   # as static/peers.js writes a peer's key
PEER_CALLS = [(method, path) for method in ("GET", "HEAD")
              for path in ("/api/peers", f"/api/peers/{FAR_PEER}/transcript")]
PEER_CALLS += [("POST", f"/api/peers/{FAR_PEER}/send"),
               ("GET", f"/api/peers/{FAR_PEER.replace('%3A', ':')}/transcript?before=7")]


def with_far(door: SP.Door, folder: Path, port: int) -> SP.Door:
    (folder / "far-key").write_text(FAR_KEY + "\n")
    return dataclasses.replace(door, peers_address=f"127.0.0.1:{port}", peers_name=FAR,
                               peers_key_file=str(folder / "far-key"), peers_ca=str(folder / "far" / "ca.pem"))


@pytest.fixture(scope="module")
def running_far(caddy):
    """The split with the second listener set, under a CA of its own."""
    seen: list = []
    release = threading.Event()
    with scratch() as folder:
        certificates(folder)
        (folder / "far").mkdir()
        certificates(folder / "far", (FAR,))
        servers = []
        for where, name in ((folder, SESSIONS), (folder / "far", FAR)):
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(where / f"{name}.pem", where / f"{name}.key")
            server = ThreadingHTTPServer(("127.0.0.1", 0), Stand)
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            servers.append(server)
        sessions, far = servers
        door = with_far(door_in(folder, sessions.server_address[1]), folder, far.server_address[1])
        screens = serving(UnixServer(door.socket, Stand), "screen", seen, release)
        with serving(sessions, "session", seen, release), serving(far, "far", seen, release), screens:
            with running(caddy, folder, SP.caddyfile(door, {**SD.placed(True), HELD: SD.SESSION}), door.port):
                yield Split(Client(folder, door.port), seen, release, folder)


@pytest.fixture
def far(running_far):
    running_far.seen.clear()
    running_far.release.set()
    return running_far


def test_the_peer_routes_reach_the_second_listener_with_its_key_and_the_user(far):
    sent = {"Origin": f"https://{SCREENS}", "X-Forwarded-User": "person@example.test",
            "X-Auth-Request-Email": "forged@example.test", "X-Sala-Door": "app", "Cookie": "__Host-sala_app=fake",
            "Authorization": "Bearer fake", "Proxy-Authorization": "Basic fake", "X-Sala-Peer-Key": "fake"}
    for method, path in PEER_CALLS:
        far.seen.clear()
        status, _, _ = far.client.call(method, path, headers=sent)
        [(side, asked, got, headers)] = far.seen
        assert (status, side, asked, got) == (200, "far", method, path)
        assert headers.get_all(KEY_HEADER) == [FAR_KEY]
        assert not [name for name in CREDENTIALS if name in headers]
        assert headers.get_all("X-Auth-Request-Email") == ["person@example.test"]
        assert (headers["Host"], headers["Origin"], headers.get_all("X-Sala-Door")) == (FAR, f"https://{FAR}", ["key"])


@pytest.mark.parametrize("extra", [
    {}, {"Connection": "X-Auth-Request-Email, X-Stackshot-Proxy-Key"}, {"Connection": "X-Forwarded-User"}])
def test_the_caller_cannot_name_the_user_or_the_second_key(far, extra):
    forged = {"X-Auth-Request-Email": "forged@example.test", "x-auth-request-email": "also@example.test"}
    far.client.call("GET", "/api/peers", headers={**forged, **extra})
    [(side, _, _, headers)] = far.seen
    assert side == "far"
    assert not any(headers.get_all("X-Auth-Request-Email") or [])
    assert headers.get_all(KEY_HEADER) == [FAR_KEY]
    assert headers.get_all("Origin") is None


@pytest.mark.parametrize("key", [None, "", "wrong-key", FAR_KEY])
def test_the_second_listener_is_behind_the_caller_s_key(far, key):
    for method, path in PEER_CALLS:
        assert far.client.call(method, path, key=key)[0] == 401
    assert far.seen == []


def test_no_other_call_reaches_the_second_listener(far):
    peers = {path.replace("{key}", FAR_PEER) for path in SD.PEERS}
    paths = {re.sub(r"\{\w+(:\w+)?\}", "1", path) for path in set(SD.SIDES) - set(SD.PEERS)} | {"/tty/", "/brand-new"}
    calls = [(method, path) for method in METHODS for path in paths]
    calls += [(method, path) for method in METHODS for path in peers
              if method not in (("POST",) if path.endswith("/send") else ("GET", "HEAD"))]
    key = FAR_PEER
    tricks = [
        "/api/peers/", "/api/peers//", "//api/peers", "/api//peers", "/api/./peers", "/api/x/../peers",
        "/static/../api/peers", "/api/peers/.", "/api/peers/..", "/api/peers/../sessions", "/api/%70eers",
        "/api%2Fpeers",
        "/API/peers", "/api/Peers", "/api/peers%2F", "/api/peers%3F", "/api/peers;x", "/api/peersx", "/api/peers-1",
        "/api/peers.json", "/x/api/peers", f"/api/peers/{key}", f"/api/peers/{key}/transcript/",
        f"/api/peers/{key}/transcriptx", f"/api/peers/{key}/sendx", f"/api/peers/{key}/send/x", "/api/peers/a/b/send",
        "/api/peers/a%2Fb/send", "/api/peers/a%2fb/transcript", "/api/peers/%2E%2E/transcript",
        "/api/peers/../transcript", "/api/peers/./send", "/api/peers//send", f"/api/peers/{key}/..%2F..%2Fsessions",
        f"/api/peers/{key}%2Fsend", f"/api/peers/{key}/%73end", "/api/sessions?x=/api/peers"]
    calls += [(method, path) for method in ("GET", "POST") for path in tricks]
    reached = []
    for method, path in calls:
        far.seen.clear()
        far.client.call(method, path)
        reached += [(method, path) for side, _, _, _ in far.seen if side == "far"]
    assert reached == []


def test_an_empty_or_missing_second_key_file_sends_nothing(far):
    keyfile = far.folder / "far-key"
    try:
        for spoil in (lambda: keyfile.write_text(""), keyfile.unlink):
            spoil()
            for method, path in PEER_CALLS:
                assert far.client.call(method, path)[0] == 503
        assert far.seen == []
    finally:
        keyfile.write_text(FAR_KEY + "\n")


def test_without_the_second_listener_the_peer_routes_go_where_the_table_puts_them(split):
    for method, path in (("GET", "/api/peers"), ("POST", f"/api/peers/{FAR_PEER}/send")):
        assert sides_called(split, method, path) == ["session"]
    for part in ("peers_far", "X-Auth-Request-Email", "X-Forwarded-User"):
        assert part not in SP.caddyfile(a_door())


@pytest.mark.parametrize("given", [
    ("peers_address",), ("peers_name",), ("peers_key_file",), ("peers_ca",), ("peers_address", "peers_name")])
def test_half_a_second_listener_is_refused(given):
    values = {"peers_address": "192.0.2.4:8443", "peers_name": FAR, "peers_key_file": "/x/far-key",
              "peers_ca": "/x/far-ca.pem"}
    with pytest.raises(ValueError):
        SP.caddyfile(dataclasses.replace(a_door(), **{name: values[name] for name in given}))


@pytest.mark.parametrize("value", ["8.8.8.8:8443", "vm:8443"])
def test_a_public_or_named_second_listener_is_refused(value):
    with pytest.raises(ValueError):
        SP.caddyfile(dataclasses.replace(a_door(), peers_address=value, peers_name=FAR, peers_key_file="/x/far-key"))


def test_the_configuration_drops_the_caller_s_credentials_on_the_peer_routes_alone():
    door = dataclasses.replace(a_door(), peers_address="192.0.2.4:8443", peers_name=FAR, peers_key_file="/x/far-key")
    blocks = re.findall(r"reverse_proxy (.*?)\n(.*?)\n\t\t\}\n", SP.caddyfile(door, SD.placed(True)), re.DOTALL)
    far = [body for head, body in blocks if head.startswith("@peers_far")]
    assert len(far) == 2
    for header in CREDENTIALS:
        assert all(f"header_up -{header}\n" in body for body in far), header
        assert sum(f"header_up -{header}\n" in body for _, body in blocks) == 2, header


# --- the table and the generator -------------------------------------------------------------------------------------------------------------


def test_a_method_added_to_a_screen_route_has_to_be_placed(tmp_path, monkeypatch):
    """A method split.py does not send to the screens goes to the sessions' listener; a route that grows one is named here."""
    monkeypatch.setenv("HOME", str(tmp_path))
    routes = create_app().routes
    assert SP.MOUNTS == tuple(r.path for r in routes if isinstance(r, Mount))
    assert set(SP.WRITES) == SIGNIN_WRITES
    for route in routes:
        # the canvas forwarding takes every method, and its writes are meant for the sessions' listener
        if SD.side_of(route.path) != SD.SCREEN or isinstance(route, Mount) or route.path.startswith("/mockup"):
            continue
        extra = set(route.methods) - {"GET", "HEAD"}
        refused_inside = ("/app-signin/", "/oauth2/", "/.well-known/")   # registered with every method, refused inside
        if route.path.startswith(refused_inside):
            alone = TestClient(Starlette(routes=[route]), base_url="https://testserver", raise_server_exceptions=False, follow_redirects=False)
            extra = {method for method in extra if alone.request(method, route.path).status_code != 405}
        assert extra == ({"POST"} if route.path in SIGNIN_WRITES else set()), route.path


def a_door() -> SP.Door:
    return SP.Door(name=SCREENS, port=8445, bind="192.0.2.1", cert="/x/cert.pem", tls_key="/x/key.pem", key_file="/x/proxy-key",
                   socket="/x/sala-web.sock", session_address="192.0.2.2:8445", session_name=SESSIONS, relay_address="192.0.2.3")


@pytest.mark.parametrize("field, value", [
    ("bind", "0.0.0.0"), ("bind", "::"), ("bind", "8.8.8.8"), ("session_address", "8.8.8.8:8445"), ("session_address", "sessions:8445"),
    ("relay_address", "8.8.8.8"), ("relay_address", "0.0.0.0"), ("relay_address", "192.0.2.0/24"), ("name", "a b"), ("session_name", "x.test {"), ("key_file", "/x/a key"), ("socket", "relative.sock"), ("port", 0)])
def test_a_value_that_would_open_or_break_the_door_is_refused(field, value):
    with pytest.raises(ValueError):
        SP.caddyfile(dataclasses.replace(a_door(), **{field: value}))


def test_the_command_prints_the_same_configuration(capsys):
    door = a_door()
    argv = [word for name, value in dataclasses.asdict(door).items() if value for word in (f"--{name.replace('_', '-')}", str(value))]
    SP.main(argv)
    assert capsys.readouterr().out == SP.caddyfile(door)
    assert "tls_trust_pool" not in SP.caddyfile(door)
    far = dataclasses.replace(door, peers_address="192.0.2.4:8443", peers_name=FAR, peers_key_file="/x/far-key",
                              peers_ca="/x/far-ca.pem")
    given = dataclasses.asdict(far).items()
    SP.main([word for name, value in given if value for word in (f"--{name.replace('_', '-')}", str(value))])
    assert capsys.readouterr().out == SP.caddyfile(far)
