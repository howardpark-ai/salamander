"""The app's unsigned update check through a member VM's Caddy listener (contrib/member/Caddyfile).
The board's relay sends them with the proxy key and no identity, so they pass its forward_auth,
marked as the key door, where sala-web still demands the key. Skipped where no `caddy` is installed
(SALA_CADDY names another one). All values are invented."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import time

import httpx2
import pytest
import uvicorn

from sala_web.app import create_app
from sala_web.config import Settings
from test_front_caddy import CADDY, CADDYFILE, free_port
from test_peers import certificate, clean  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not CADDY, reason="no caddy on this machine")

KEY = {"X-Stackshot-Proxy-Key": "fake-key-for-tests-0003"}
OWNER = "owner@example.com"
GETS = ("/app-update/latest", "/app-update/apk")


@pytest.fixture
def front(tmp_path, monkeypatch, certificate):
    """sala-web on its unix socket with a published update, the rendered Caddyfile in front."""
    (tmp_path / "key").write_text(KEY["X-Stackshot-Proxy-Key"] + "\n")
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "key"))
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", "X-Auth-Request-Email")
    monkeypatch.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "state"))
    update = tmp_path / "state" / "app-update"
    update.mkdir(parents=True)
    (update / "app.apk").write_bytes(b"apk")
    latest = {"versionCode": 1, "versionName": "1", "size": 3, "sha256": hashlib.sha256(b"apk").hexdigest()}
    (update / "latest.json").write_text(json.dumps(latest))
    (tmp_path / "claude" / "sessions").mkdir(parents=True)
    (tmp_path / "claude" / "projects").mkdir()
    with tempfile.TemporaryDirectory(prefix="sala-ad-") as run:      # a unix socket's path must be short
        lock = os.open(run, os.O_RDONLY)
        fcntl.flock(lock, fcntl.LOCK_SH)
        os.mkdir(f"{run}/sala-web")
        app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state",
                                  claude_dir=tmp_path / "claude", tmux_socket_name="salaweb-pytest-unused",
                                  roles_cmd=["false"]))
        seen: list[tuple[str, str, list[str]]] = []

        async def recorded(scope, receive, send):
            if scope["type"] == "http":
                doors = [v.decode() for k, v in scope["headers"] if k == b"x-sala-door"]
                seen.append((scope["method"], scope["path"], doors))
            await app(scope, receive, send)

        srv = uvicorn.Server(uvicorn.Config(recorded, uds=f"{run}/sala-web/sala-web.sock", log_level="warning"))
        web = threading.Thread(target=srv.run, daemon=True)
        caddy, port = None, free_port()
        try:
            web.start()
            text = CADDYFILE.read_text()
            head, rest = text.split("# >>> peer >>>")
            text = head + rest.split("# <<< peer <<<")[1]
            subs = (("PORT", port), ("LISTEN", "127.0.0.1"), ("CERT", certificate[0]),
                    ("TLSKEY", certificate[1]), ("CONF", tmp_path))
            for k, v in subs:
                text = text.replace(f"@{k}@", str(v))
            (tmp_path / "Caddyfile").write_text(text)
            env = {**os.environ, "XDG_RUNTIME_DIR": run, "HOME": str(tmp_path),
                   "SALA_TEST_UPDATE": "latest", "XDG_DATA_HOME": str(tmp_path / "data"),
                   "XDG_CONFIG_HOME": str(tmp_path / "config")}
            caddy = subprocess.Popen([CADDY, "run", "--config", str(tmp_path / "Caddyfile"), "--adapter", "caddyfile"],
                                     env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(200):
                assert caddy.poll() is None, "caddy did not start"
                with contextlib.suppress(OSError):
                    socket.create_connection(("127.0.0.1", port), 0.2).close()
                    if srv.started:
                        break
                time.sleep(0.05)
            with httpx2.Client(base_url=f"https://127.0.0.1:{port}", verify=False, timeout=20) as c:
                yield c, seen
        finally:
            if caddy:
                caddy.terminate()
                caddy.wait(timeout=10)
            app.state.shutting_down.set()
            srv.should_exit = True
            web.join(timeout=10)
            os.close(lock)


def test_the_update_check_passes_with_the_key_and_no_identity(front):
    c, seen = front
    assert c.get("/app-update/latest", headers=KEY).status_code == 200
    assert c.get("/app-update/apk", headers=KEY).content == b"apk"
    for path in GETS:
        assert c.get(path, headers={**KEY, "X-Sala-Door": "app", "Connection": "X-Sala-Door"}).status_code == 200
        assert seen[-1] == ("GET", path, ["key"])


@pytest.mark.parametrize(
    "sent", [{}, {"X-Stackshot-Proxy-Key": "wrong"}, {"X-Sala-Door": "app"}], ids=["none", "wrong", "claims-app-door"]
)
def test_without_the_key_sala_refuses_it(front, sent):
    c, seen = front
    for path in GETS:
        r = c.get(path, headers=sent)
        assert (r.status_code, r.content) == (401, b""), path
        assert seen[-1] == ("GET", path, ["key"])


def test_a_relays_key_mark_on_another_path_still_arrives(front):
    """Another machine's relay marks every call it passes here (split.py)."""
    c, seen = front
    r = c.get("/api/prefs", headers={**KEY, "X-Sala-Door": "key", "X-Auth-Request-Email": OWNER})
    assert r.status_code == 200, r.text
    assert seen[-1] == ("GET", "/api/prefs", ["key"])


def test_nothing_else_is_passed_without_an_identity(front):
    c, seen = front
    others = [("POST", "/app-update/latest"), ("HEAD", "/app-update/latest"), ("GET", "/APP-UPDATE/latest"),
              ("GET", "/app-update/Latest"), ("GET", "/app-update/latest/"), ("GET", "//app-update/latest"),
              ("GET", "/app-update//latest"), ("GET", "/app-update/latest/../../api/sessions"),
              ("GET", "/api/sessions"), ("POST", "/app-signin/pickup")]
    for method, path in others:
        before = len(seen)
        r = c.request(method, httpx2.URL(f"{c.base_url}".rstrip("/") + path), headers=KEY)
        assert r.status_code >= 300, (method, path, r.status_code)
        # sala saw only the proxy's question, never the request itself
        assert [p for _m, p, _d in seen[before:]] == ["/api/tty-auth"], (method, path, seen[before:])


def test_a_path_that_only_becomes_an_update_path_is_still_asked(front):
    """Braces and dots sent percent-encoded: a matcher that expands or cleans the decoded path
    would pass these unasked."""
    c, seen = front
    paths = ["/app-update/latest%7Bx%7D", "/app-update/apk%7Bx%7D", "/app-update/%7Benv.HOME%7D",
             "/app-update/%7Benv.SALA_TEST_UPDATE%7D", "/app-update/%2e%2e/app-update/latest",
             "/app-update/x/%2e%2e/apk"]
    tls = ssl.create_default_context()
    tls.check_hostname, tls.verify_mode = False, ssl.CERT_NONE
    for path in paths:
        before = len(seen)
        head = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n"
        head += "".join(f"{k}: {v}\r\n" for k, v in KEY.items())
        # a raw socket: a client would rewrite the path
        with socket.create_connection((c.base_url.host, c.base_url.port), 20) as raw, tls.wrap_socket(raw) as s:
            s.sendall((head + "\r\n").encode())
            status = int(s.makefile("rb").readline().split()[1])
        assert status >= 300, (path, status)
        assert [p for _m, p, _d in seen[before:]] == ["/api/tty-auth"], (path, seen[before:])
