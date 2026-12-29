"""Who gets into a member install (contrib/member): the install runs into an empty temporary home with stubs, then the real sala-web runs on the
config it wrote. Only the person's address sent with the proxy key is answered; anything else gets 403. Where `caddy` is on PATH (or named in
SALA_TEST_CADDY) the same is asked through the HTTPS listener the install wrote, the terminal included."""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import http.client
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EMAIL = "person@example.test"
KEY = "proxy-key-for-tests"
GOOD = {"X-Stackshot-Proxy-Key": KEY, "X-Auth-Request-Email": EMAIL}
REFUSED = {
    "nothing": {},
    "no key": {"X-Auth-Request-Email": EMAIL},
    "wrong key": {"X-Stackshot-Proxy-Key": "not-the-key", "X-Auth-Request-Email": EMAIL},
    "key, no address": {"X-Stackshot-Proxy-Key": KEY},
    "another address": {"X-Stackshot-Proxy-Key": KEY, "X-Auth-Request-Email": "other@example.test"},
}
PATHS = ("/", "/chat", "/api/sessions", "/api/chat/thread", "/api/tty-auth")


PEER = "fake-peer-key-for-tests"


class _Beside(BaseHTTPRequestHandler):
    """Stands for a program a route file sends to; 299 so that its answer cannot be taken for sala-web's."""

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(299)
        self.send_header("Content-Length", "0")
        self.end_headers()


def _certificate(cert: Path, key: Path) -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "member")])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key()).serial_number(1)
         .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=1))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("member")]), critical=False).sign(k, hashes.SHA256()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Unix(http.client.HTTPConnection):
    def __init__(self, path: str):
        super().__init__("localhost", timeout=30)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(30)
        self.sock.connect(self.path)


def _status(conn: http.client.HTTPConnection, path: str, headers: dict) -> int:
    try:
        conn.request("GET", path, headers=headers)
        return conn.getresponse().status
    finally:
        conn.close()


def _wait(ready, proc: subprocess.Popen, log: Path) -> None:
    end = time.monotonic() + 60
    while time.monotonic() < end and proc.poll() is None:
        try:
            if ready():
                return
        except OSError:
            pass
        time.sleep(0.2)
    pytest.fail("did not come up:\n" + log.read_text()[-3000:])


@contextlib.contextmanager
def installed_home(peer: bool = False):
    """An installed temporary home with its sala-web running; yields (dir, environment, port of the HTTPS listener)."""
    top = Path(tempfile.mkdtemp(prefix="member-", dir="/tmp"))   # short: unix socket paths have a length limit
    lock = os.open(top, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    procs, tmux_name = [], "member-%d" % os.getpid()
    try:
        home, run, stubs = top / "home", top / "run", top / "bin"
        for d in (home, run, stubs):
            d.mkdir(mode=0o700)
        for name in ("claude", "uv", "caddy", "ttyd", "systemctl", "loginctl"):
            (stubs / name).write_text("#!/bin/sh\nexit 0\n")
            (stubs / name).chmod(0o755)
        # the install looks at the proxy it started: this one is up and never restarted
        (stubs / "systemctl").write_text(
            '#!/bin/sh\ncase "$*" in *ActiveState*) echo active ;; *NRestarts*) echo 0 ;; esac\n'
        )
        (top / "proxy.key").write_text(KEY + "\n")
        _certificate(top / "tls.crt", top / "tls.key")
        more = []
        if peer:
            (top / "peer.key").write_text(PEER + "\n")
            more = ["--peer-key-file", str(top / "peer.key")]
        port = _port()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SALA_", "XDG_", "TMUX"))}
        env.update(HOME=str(home), XDG_RUNTIME_DIR=str(run))
        installed = subprocess.run(
            [str(ROOT / "contrib/member/install.sh"), "--board", "acme", "--email", EMAIL, "--proxy-key-file", str(top / "proxy.key"), "--tls-cert", str(top / "tls.crt"),
             "--tls-key", str(top / "tls.key"), "--listen", "127.0.0.1", "--port", str(port), *more],
            env=dict(env, PATH="%s:%s" % (stubs, env["PATH"]), SALA_JOB_SYSTEMCTL=str(stubs / "systemctl")),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        assert installed.returncode == 0, installed.stdout + installed.stderr
        log = top / "web.log"
        with log.open("w") as out:
            procs.append(subprocess.Popen([sys.executable, "-m", "sala_web.app", "--tmux-socket", tmux_name], env=env, stdout=out, stderr=out))
        sock = str(run / "sala-web" / "sala-web.sock")
        _wait(lambda: _status(_Unix(sock), "/api/account", {}) == 200, procs[-1], log)
        yield top, env, port
    finally:
        for p in procs:
            p.terminate()
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        if shutil.which("tmux"):
            subprocess.run(["tmux", "-L", tmux_name, "kill-server"], capture_output=True)
        os.close(lock)
        shutil.rmtree(top, ignore_errors=True)


@pytest.fixture(scope="module")
def member():
    with installed_home() as made:
        yield made


@pytest.mark.parametrize("path", PATHS)
def test_only_the_person_with_the_proxy_key_is_answered(member, path):
    sock = str(member[0] / "run" / "sala-web" / "sala-web.sock")
    assert _status(_Unix(sock), path, GOOD) in (200, 204)
    for why, headers in REFUSED.items():
        assert _status(_Unix(sock), path, headers) == 403, why


def test_the_https_listener(member):
    caddy = os.environ.get("SALA_TEST_CADDY") or shutil.which("caddy")
    ttyd = shutil.which("ttyd")
    if not caddy or not ttyd:
        pytest.skip("caddy and ttyd are needed")
    top, env, port = member
    (top / "run" / "sala-web-ttyd").mkdir(mode=0o700, exist_ok=True)
    env = dict(env, XDG_CONFIG_HOME=str(top / "caddy-config"), XDG_DATA_HOME=str(top / "caddy-data"))
    tls = ssl.create_default_context(cafile=str(top / "tls.crt"))
    tls.check_hostname = False   # the caller pins the certificate and may send any name, or none

    def https():
        return http.client.HTTPSConnection("127.0.0.1", port, context=tls, timeout=30)

    procs, log = [], top / "proxy.log"
    beside = _port()
    routes = top / "home/.config/sala-member/routes"
    routes.mkdir(exist_ok=True)
    (routes / "release-app.caddy").write_text(f"reverse_proxy /release-app/* 127.0.0.1:{beside}\n")
    stand_in = HTTPServer(("127.0.0.1", beside), _Beside)
    threading.Thread(target=stand_in.serve_forever, daemon=True).start()
    try:
        with log.open("w") as out:
            procs.append(subprocess.Popen([ttyd, "--interface", str(top / "run/sala-web-ttyd/ttyd.sock"), "--base-path", "/tty", "true"], env=env, stdout=out, stderr=out))
            procs.append(subprocess.Popen([caddy, "run", "--config", str(top / "home/.config/sala-member/Caddyfile"), "--adapter", "caddyfile"], env=env, stdout=out, stderr=out))
        _wait(lambda: _status(https(), "/tty/", GOOD) == 200, procs[-1], log)
        # a route file of sala-member/routes (release-app's) is behind the same sign-in
        for why, headers in REFUSED.items():
            assert _status(https(), "/release-app/", headers) == 403, why
        assert _status(https(), "/release-app/", GOOD) == 299
        upgrade = {"Connection": "Upgrade", "Upgrade": "websocket", "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ=="}
        for path in ("/", "/api/sessions", "/api/account", "/static/app.js", "/tty/", "/tty/ws"):
            for why, headers in REFUSED.items():
                assert _status(https(), path, headers) == 403, (path, why)
        for why, headers in REFUSED.items():
            assert _status(https(), "/tty/ws", {**headers, **upgrade}) == 403, why
        assert _status(https(), "/api/sessions", GOOD) == 200
        # no server name, the certificate's, or one nobody knows: the placed certificate,
        # and the same access rules behind it
        placed = ssl.PEM_cert_to_DER_cert((top / "tls.crt").read_text())
        for sni in (None, "member", "unknown.example.test"):
            with socket.create_connection(("127.0.0.1", port), 30) as raw, tls.wrap_socket(
                raw, server_hostname=sni
            ) as s:
                assert s.getpeercert(True) == placed, sni
                s.sendall(b"GET /api/sessions HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
                assert s.recv(64).startswith(b"HTTP/1.1 403"), sni
        assert _status(https(), "/tty/ws", {**GOOD, **upgrade, "Sec-WebSocket-Protocol": "tty"}) == 101   # the person's terminal does open
        procs[0].terminate()   # the terminal server is down: the error the listener logs must not hold the key
        procs[0].wait(20)
        assert _status(https(), "/tty/", GOOD) == 502
        end = time.monotonic() + 10
        while "ttyd.sock" not in log.read_text() and time.monotonic() < end:
            time.sleep(0.1)
        assert "ttyd.sock" in log.read_text() and KEY not in log.read_text()
    finally:
        stand_in.shutdown()
        stand_in.server_close()
        for p in procs:
            p.terminate()
            p.wait(20)


def _proxy_file(top: Path) -> str:
    return (top / "home/.config/sala-member/Caddyfile").read_text()


def test_without_a_peer_key_file_the_proxy_has_no_peer_line(member):
    assert "@peer" not in _proxy_file(member[0])
    settings = (member[0] / "home/.config/salamander/config").read_text().splitlines()
    assert not [line for line in settings if line.startswith("SALA_PEER_KEY_FILE=")]


def test_the_peer_key_reads_the_list_and_nothing_else():
    """--peer-key-file: the proxy passes a peer request to sala-web without asking first, never to the terminal."""
    with installed_home(peer=True) as (top, env, port):
        head, sock = {"X-Sala-Peer-Key": PEER}, str(top / "run" / "sala-web" / "sala-web.sock")
        assert "@peer header X-Sala-Peer-Key *" in _proxy_file(top)
        assert "SALA_PEER_KEY_FILE=%s" % (top / "peer.key") in (top / "home/.config/salamander/config").read_text()
        assert _status(_Unix(sock), "/api/sessions", head) == 200
        assert _status(_Unix(sock), "/api/tty-auth", head) == 403
        caddy = os.environ.get("SALA_TEST_CADDY") or shutil.which("caddy")
        if not caddy:
            pytest.skip("caddy is needed for the listener's half")
        tls = ssl.create_default_context(cafile=str(top / "tls.crt"))
        tls.check_hostname = False

        def https():
            return http.client.HTTPSConnection("127.0.0.1", port, context=tls, timeout=30)

        # a terminal server that would answer 200: a peer request must never reach it
        (top / "run" / "sala-web-ttyd").mkdir(mode=0o700, exist_ok=True)
        env = dict(env, XDG_CONFIG_HOME=str(top / "caddy-config"), XDG_DATA_HOME=str(top / "caddy-data"))
        log = top / "proxy.log"
        with log.open("w") as out:
            config = str(top / "home/.config/sala-member/Caddyfile")
            proxy = subprocess.Popen([caddy, "run", "--config", config, "--adapter", "caddyfile"],
                                     env=env, stdout=out, stderr=out)
        try:
            _wait(lambda: _status(https(), "/api/sessions", head) == 200, proxy, log)
            for path in ("/", "/tty/", "/tty/ws", "/api/account", "/static/app.js"):
                assert _status(https(), path, head) == 403, path
                assert _status(https(), path, {**GOOD, **head}) == 403, path
            assert _status(https(), "/api/sessions", {"X-Sala-Peer-Key": "wrong"}) == 401
            # named in Connection, the header is dropped on the way up: unless the proxy sets it again, the request
            # walks past forward_auth
            hop = {"X-Sala-Peer-Key": "wrong", "Connection": "X-Sala-Peer-Key"}
            for path in ("/api/account", "/static/app.js", "/sw.js", "/manifest.webmanifest", "/api/sessions", "/tty/"):
                assert _status(https(), path, hop) == 401, path
            (top / "peer.key").write_text("")
            assert _status(https(), "/api/sessions", head) == 401
        finally:
            proxy.terminate()
            proxy.wait(20)
