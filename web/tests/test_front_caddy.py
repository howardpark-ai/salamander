"""`?host=` requests through the front's own Caddy listener (contrib/member/Caddyfile): its forward_auth asks
/api/tty-auth before anything, and that question must not be read as one to forward. The terminal stays refused with
`host=`. Skipped where no `caddy` is installed (SALA_CADDY names another one). All values are invented."""

from __future__ import annotations

import contextlib
import fcntl
import os
import shutil
import socket
import socketserver
import ssl
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import httpx2
import pytest
import uvicorn
import wsproto
from wsproto import events as WE

from sala_web import peer_guard as PG
from test_farterm import tmux, vm  # noqa: F401  (fixtures and helpers)
from test_front import example
from test_peers import ADDRESS, HEADER, OTHER, SID, certificate, clean, make_app  # noqa: F401  (fixtures)

CADDY = os.environ.get("SALA_CADDY") or shutil.which("caddy")
CADDYFILE = Path(__file__).resolve().parents[2] / "contrib" / "member" / "Caddyfile"
pytestmark = pytest.mark.skipif(not CADDY, reason="no caddy on this machine")


class Ttyd(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path: str):
        self.got: list[str] = []
        got = self.got

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def address_string(self):
                return "unix"

            def do_GET(self):
                got.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

        super().__init__(path, H)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def front(tmp_path, monkeypatch, certificate, vm):
    """The front machine as installed: sala-web and a stand-in ttyd on their unix sockets, Caddy in front."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    with tempfile.TemporaryDirectory(prefix="sala-fc-") as run:      # a unix socket's path must be short
        lock = os.open(run, os.O_RDONLY)
        fcntl.flock(lock, fcntl.LOCK_SH)
        for d in ("sala-web", "sala-web-ttyd"):
            os.mkdir(f"{run}/{d}")
        app = make_app(tmp_path / "front", [])
        srv = uvicorn.Server(uvicorn.Config(app, uds=f"{run}/sala-web/sala-web.sock", log_level="warning"))
        web = threading.Thread(target=srv.run, daemon=True)
        ttyd = Ttyd(f"{run}/sala-web-ttyd/ttyd.sock")
        caddy, port = None, free_port()
        try:
            web.start()
            threading.Thread(target=ttyd.serve_forever, daemon=True).start()
            text = CADDYFILE.read_text()
            head, rest = text.split("# >>> peer >>>")            # a front takes no peer requests: install.sh cuts it
            text = head + rest.split("# <<< peer <<<")[1]
            for k, v in (("PORT", port), ("LISTEN", "127.0.0.1"), ("CERT", certificate[0]),
                         ("TLSKEY", certificate[1])):
                text = text.replace(f"@{k}@", str(v))
            (tmp_path / "Caddyfile").write_text(text)
            env = {**os.environ, "XDG_RUNTIME_DIR": run, "HOME": str(tmp_path),
                   "XDG_DATA_HOME": str(tmp_path / "data"), "XDG_CONFIG_HOME": str(tmp_path / "config")}
            caddy = subprocess.Popen([CADDY, "run", "--config", str(tmp_path / "Caddyfile"), "--adapter", "caddyfile"],
                                     env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(200):
                assert caddy.poll() is None, "caddy did not start"
                with contextlib.suppress(OSError):
                    socket.create_connection(("127.0.0.1", port), 0.2).close()
                    if srv.started:
                        break
                time.sleep(0.05)
            yield f"127.0.0.1:{port}", ttyd, vm
        finally:
            if caddy:
                caddy.terminate()
                caddy.wait(timeout=10)
            app.state.shutting_down.set()
            srv.should_exit = True
            web.join(timeout=10)
            ttyd.shutdown()
            ttyd.server_close()
            os.close(lock)


def client(address: str, who: str | None) -> httpx2.Client:
    headers = {"Origin": f"https://{address}"} | ({HEADER: who} if who else {})
    return httpx2.Client(base_url=f"https://{address}", verify=False, headers=headers, timeout=20)


class Socket:
    """A websocket through Caddy. `status` is the answer to the upgrade: 101, or what refused it."""

    def __init__(self, address: str, target: str, who: str | None):
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        host, port = address.split(":")
        self.sock = ctx.wrap_socket(socket.create_connection((host, int(port)), 20))
        self.conn = wsproto.WSConnection(wsproto.ConnectionType.CLIENT)
        headers = [(b"origin", f"https://{address}".encode())] + ([(HEADER.encode(), who.encode())] if who else [])
        self.sock.sendall(self.conn.send(WE.Request(host=address, target=target, extra_headers=headers)))
        first = next(self.events())
        self.status = 101 if isinstance(first, WE.AcceptConnection) else first.status_code

    def events(self):
        while True:
            data = self.sock.recv(65536)
            assert data, "the socket closed"
            self.conn.receive_data(data)
            yield from self.conn.events()

    def until(self, word: bytes) -> None:
        got = b""
        for event in self.events():
            if isinstance(event, WE.BytesMessage):
                got += bytes(event.data)
                if word in got:
                    return

    def send(self, data: bytes) -> None:
        self.sock.sendall(self.conn.send(WE.BytesMessage(data=data)))


def test_the_owner_reads_sends_uploads_and_types_through_caddy(front):
    address, ttyd, (_url, pid, sock) = front
    with client(address, ADDRESS) as c:
        assert c.get(f"/api/s/{pid}/transcript?host=vm-a").status_code == 200
        for path in (f"/api/s/{pid}/dialog?host=vm-a", "/api/outbox/ada?host=vm-a"):
            assert c.get(path).status_code == 200, path
        with c.stream("GET", f"/api/s/{pid}/stream?host=vm-a") as r:
            assert r.status_code == 200 and next(r.iter_raw())
        r = c.post(f"/api/s/{pid}/send?host=vm-a", json={"text": "said through caddy", "sessionId": SID})
        # the other machine's own answer (`cat` is no prompt): the send went through
        assert (r.status_code, r.json()["why"]) == (409, "inputBox"), r.text
        r = c.post("/api/upload?host=vm-a&name=a.txt", content=b"hello", headers={"Content-Type": "text/plain"})
        assert r.status_code == 200, r.text
        assert c.get(f"/api/upload/{r.json()['name']}?host=vm-a").content == b"hello"
    ws = Socket(address, f"/api/vmtty/vm-a/{pid}/{SID}/ws", ADDRESS)
    with ws.sock:
        assert ws.status == 101
        ws.send(b'{"AuthToken": "", "columns": 80, "rows": 24}')
        ws.until(b"\x1b[")      # the client there has drawn
        ws.send(b"0typed-here")
        for _ in range(100):
            if "typed-here" in tmux(sock, "capture-pane", "-p", "-t", "=ada:"):
                break
            time.sleep(0.05)
    assert "typed-here" in tmux(sock, "capture-pane", "-p", "-t", "=ada:")
    assert not ttyd.got


@pytest.mark.parametrize("who", [OTHER, None], ids=["another-member", "no-identity"])
def test_nobody_else_reaches_anything_through_caddy(front, who):
    address, ttyd, (_url, pid, sock) = front
    with client(address, who) as c:
        for method, route in (k for k in PG.CHAT if k[0] != "WS"):
            r = c.request(method, example(route) + "?host=vm-a", json={"text": "hello"})
            assert r.status_code == 403, route
        for path in ("/tty/", "/tty/?host=vm-a", "/api/config"):
            assert c.get(path).status_code == 403, path
    ws = Socket(address, f"/api/vmtty/vm-a/{pid}/{SID}/ws", who)
    ws.sock.close()
    assert ws.status == 403
    assert "hello" not in tmux(sock, "capture-pane", "-p", "-t", "=ada:")
    assert not ttyd.got


def test_a_host_query_never_reaches_the_local_terminal(front):
    address, ttyd, _vm = front
    with client(address, ADDRESS) as c:
        for path in ("/tty?host=vm-a", "/tty/?host=vm-a", "/tty/?arg=x&host=", "/tty/?h%6Fst=vm-a",
                     "/tty/token?host=vm-a", "/%74ty/?host=vm-a"):
            # 404: an empty name is no machine
            assert c.get(path).status_code == (404 if path.endswith("host=") else 403), path
        ws = Socket(address, "/tty/ws?host=vm-a", ADDRESS)
        ws.sock.close()
        assert ws.status == 403
        assert not ttyd.got
        assert c.get("/tty/?arg=x").status_code == 200      # without it the owner's terminal is as before
    assert ttyd.got == ["/tty/?arg=x"]
