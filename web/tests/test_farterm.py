"""The terminal of a session on another machine: this machine's page speaks ttyd's protocol to this server (fartty.py),
which relays a tmux client of that machine's (farterm.py). Two apps, private tmux servers, `cat` as the session's
program and a stand-in for this machine's ttyd page; all values are invented."""

from __future__ import annotations

import asyncio
import base64
import collections
import contextlib
import fcntl
import json
import os
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx2
import pytest
import wsproto
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from wsproto import events as WE

from helpers_serve import serve_app
from sala_web import farterm as FT
from sala_web import fartty as FTT
from sala_web import sessions as S
from sala_web import vmhosts as VM
from sala_web.app import create_app
from sala_web.config import Settings
from test_front import configure, serving
from test_peers import ADDRESS, HEADER, OTHER, SID, certificate, clean, here, make_app  # noqa: F401  (fixtures)

TTYD_PAGE = b"<!doctype html><title>stand-in</title><p>ttyd's page</p>"


def tmux(sock: str, *args: str) -> str:
    return subprocess.run(["tmux", "-L", sock, "-f", "/dev/null", *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def end_tmux(sock: str) -> None:
    with contextlib.suppress(subprocess.CalledProcessError):
        tmux(sock, "kill-server")      # the private socket's server: nobody else's
    Path(f"/tmp/tmux-{os.getuid()}/{sock}").unlink(missing_ok=True)


def wait(check, what: str, seconds: float = 10.0) -> None:
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            pytest.fail(what)
        time.sleep(0.05)


def session_file(tmp_path: Path, sock: str) -> int:
    """The record of the session whose program is in the active pane of "ada"; its pid."""
    pid = int(tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_pid}"))
    pane = tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_id}")
    (tmp_path / "vm" / "claude" / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": SID, "name": "ada", "cwd": "/srv/demo", "status": "idle",
         "tmux": f"ada:@0.{pane}", "procStart": S.proc_start(pid)}))
    return pid


def respawn(tmp_path: Path, sock: str, script: str) -> int:
    """The session's program replaced by `script`, which says "ready"; its pid."""
    tmux(sock, "respawn-pane", "-k", "-t", "=ada:", "sh", "-c", script)
    pid = session_file(tmp_path, sock)
    wait(lambda: "ready" in pane_text(sock), "the program did not start")
    return pid


def pane_text(sock: str) -> str:
    return tmux(sock, "capture-pane", "-p", "-J", "-t", "=ada:")


def in_mode(sock: str) -> str:
    return tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_in_mode}")


# what is read is written back with control characters shown (^X), bracketed paste asked for as Claude Code does
SHOWS_KEYS = "stty raw -echo; printf '\\033[?2004h'; echo ready; exec cat -v"


@pytest.fixture
def vm(tmp_path, monkeypatch, certificate):
    """A machine whose session "ada" runs `cat` in a pane, beside another tmux session; its url, pid and socket."""
    sock = f"sala-farterm-{os.getpid()}"
    try:
        tmux(sock, "new-session", "-d", "-s", "ada", "-x", "80", "-y", "24", "cat", "-u")
        tmux(sock, "new-session", "-d", "-s", "other", "echo SECRET-ELSEWHERE; sleep 60")
        claude = tmp_path / "vm" / "claude"
        (claude / "sessions").mkdir(parents=True)
        pid = session_file(tmp_path, sock)
        app = create_app(Settings(socket=tmp_path / "vm.sock", state_dir=tmp_path / "vm" / "state", claude_dir=claude,
                                  sala_state_dir=tmp_path / "vm" / "sala", tmux_socket_name=sock,
                                  roles_cmd=["false"]))
        with serving(app, certificate) as url:
            configure(tmp_path, monkeypatch, certificate, vm_a=url)
            yield url, pid, sock
    finally:
        end_tmux(sock)


class _Page(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


@contextlib.contextmanager
def ttyd_page():
    """A unix socket that answers GET /tty/ with a page, as this machine's ttyd does; its path."""
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            first = self.rfile.readline()
            while self.rfile.readline() not in (b"\r\n", b""):
                pass
            status = b"200 OK" if first.startswith(b"GET /tty/ ") else b"404 Not Found"
            self.wfile.write(b"HTTP/1.1 " + status + b"\r\ncontent-type: text/html\r\nconnection: close\r\n"
                             b"content-length: %d\r\n\r\n" % len(TTYD_PAGE) + TTYD_PAGE)

    with tempfile.TemporaryDirectory(prefix="sala-tty-") as top:      # a unix socket's path must be short
        lock = os.open(top, os.O_RDONLY)
        fcntl.flock(lock, fcntl.LOCK_SH)
        server = _Page(f"{top}/ttyd.sock", Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield Path(top) / "ttyd.sock"
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=10)
            os.close(lock)


@pytest.fixture
def front(tmp_path, monkeypatch, vm, request):
    """This machine, served: its own tmux server with the prefix `request.param` (C-a unless a test says; None: no
    server, so none can be read). (port, app)."""
    prefix = getattr(request, "param", "C-a")
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    sock = f"sala-front-{os.getpid()}"
    server = thread = app = None
    try:
        if prefix:
            tmux(sock, "new-session", "-d", "-s", "mine", "sleep", "300")
            tmux(sock, "set", "-g", "prefix", prefix)
        with ttyd_page() as page:
            app = make_app(tmp_path / "front", [])
            app.state.settings.tmux_socket_name = sock
            app.state.settings.ttyd_socket = page
            server, thread, port = serve_app(app)
            yield port, app
    finally:
        if server:
            app.state.shutting_down.set()
            server.should_exit = True
            thread.join(timeout=10)
        end_tmux(sock)


def address(pid: int, host: str = "vm-a", sid: str = SID) -> str:
    return f"/api/vmtty/{host}/{pid}/{sid}/"


class Term:
    """The browser's side of ttyd's protocol, over a plain socket with a time limit. `got` is all the output."""

    def __init__(self, port: int, pid: int, who: str | None = ADDRESS, origin: str | None = None,
                 size: tuple[int, int] | None = (100, 30)):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=15)
        self.conn = wsproto.WSConnection(wsproto.ConnectionType.CLIENT)
        self.pending: collections.deque = collections.deque()
        self.got, self.part, self.closed = bytearray(), bytearray(), None
        origin = f"http://127.0.0.1:{port}" if origin is None else origin
        headers = ([(b"origin", origin.encode())] if origin else []) + (
            [(HEADER.encode(), who.encode())] if who else [])
        self.sock.sendall(self.conn.send(WE.Request(host=f"127.0.0.1:{port}", target=address(pid) + "ws",
                                                    extra_headers=headers, subprotocols=["tty"])))
        first = self.event()
        self.status = 101 if isinstance(first, WE.AcceptConnection) else first.status_code
        if self.status == 101 and size:
            self.send(json.dumps({"AuthToken": "", "columns": size[0], "rows": size[1]}).encode())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.sock.close()

    def event(self):
        while not self.pending:
            data = self.sock.recv(65536)
            self.conn.receive_data(data or None)
            self.pending.extend(self.conn.events())
            if not data and not self.pending:
                raise EOFError("the socket closed")
        return self.pending.popleft()

    def send(self, data: bytes) -> None:
        self.sock.sendall(self.conn.send(WE.BytesMessage(data=data)))

    def type(self, data: bytes) -> None:
        self.send(b"0" + data)

    def frame(self) -> None:
        event = self.event()
        if isinstance(event, WE.BytesMessage):
            self.part += event.data
            if event.message_finished:
                if self.part[:1] == b"0":
                    self.got += self.part[1:]
                self.part = bytearray()
        elif isinstance(event, WE.CloseConnection):
            self.closed = event.code
        elif isinstance(event, WE.Ping):
            self.sock.sendall(self.conn.send(event.response()))

    def until(self, word: bytes) -> None:
        while word not in self.got:
            assert self.closed is None, (word, bytes(self.got))
            self.frame()

    def until_closed(self) -> int:
        while self.closed is None:
            self.frame()
        return self.closed


def clients(sock: str) -> str:
    return tmux(sock, "list-clients", "-F", "#{client_name}")


def attached(sock: str) -> None:
    wait(lambda: clients(sock) != "", "no tmux client attached")
    time.sleep(0.3)


def test_a_tmux_client_there_draws_the_session_at_the_page_s_size(front, vm):
    port, _app = front
    _url, pid, sock = vm
    tmux(sock, "send-keys", "-t", "=ada:", "-l", "written over there")
    with Term(port, pid) as term:
        term.until(b"written over there")
        assert tmux(sock, "list-clients", "-F", "#{session_name}") == "ada"
        assert tmux(sock, "display", "-p", "-t", "=ada:", "#{window_width} #{window_height}") == "100 29"
        term.send(b'1{"columns": 90, "rows": 20}')
        wait(lambda: tmux(sock, "display", "-p", "-t", "=ada:", "#{window_width}") == "90", "not resized")
        assert b"SECRET-ELSEWHERE" not in term.got
    wait(lambda: clients(sock) == "", "the client stayed after the page left")
    # sala-shell is the app's own: it makes the Shell drawer's session at start-up on a running tmux server
    assert set(tmux(sock, "list-sessions", "-F", "#{session_name}").split()) - {"sala-shell"} == {"ada", "other"}


def test_every_key_reaches_the_pane_and_none_is_tmux_s(front, vm, tmp_path):
    port, _app = front
    _url, _pid, sock = vm
    pid = respawn(tmp_path, sock, SHOWS_KEYS)
    with Term(port, pid) as term:
        attached(sock)
        for key in (b"c", b"s", b"n", b"&", b":", b"("):      # new window, chooser, next, kill, prompt, session
            term.type(b"\x01")
            term.type(key)
        for keys in (b"\x1b[A", b"\x1b[Z", b"\x1bx", b"\x01", b"\x01", b"\x02", b"\x1b",
                     b"\x1b[200~one\rtwo\x1b[201~", b"END"):
            term.type(keys)
        wait(lambda: "END" in pane_text(sock), "the keys did not arrive")
        assert "^[[A^[[Z^[x^A^B^[^[[200~one^Mtwo^[[201~END" in pane_text(sock)
        assert tmux(sock, "list-windows", "-t", "=ada", "-F", "#{window_index}") == "0"
        assert tmux(sock, "list-clients", "-F", "#{session_name}") == "ada" and in_mode(sock) == "0"


@pytest.mark.parametrize("front,prefix,other", [("C-a", b"\x01", b"\x02"), (None, b"\x02", b"\x01")],
                         indirect=["front"], ids=["this-machine-s-C-a", "C-b-when-unreadable"])
def test_copy_mode_opens_by_this_machine_s_prefix(front, prefix, other, vm, tmp_path):
    port, _app = front
    _url, _pid, sock = vm
    pid = respawn(tmp_path, sock, SHOWS_KEYS)
    with Term(port, pid) as term:
        attached(sock)
        term.type(other)
        term.type(b"[")
        wait(lambda: "[" in pane_text(sock), "the other control key and [ are the program's")
        assert in_mode(sock) == "0"
        term.type(prefix)
        term.type(b"[")
        wait(lambda: in_mode(sock) == "1", "no copy mode")
        for key in (b":", b"/", b"?", b"q"):      # a prompt, had one opened, would take the q
            term.type(key)
        wait(lambda: in_mode(sock) == "0", "copy mode stayed")
        term.type(b"END")
        wait(lambda: "END" in pane_text(sock), "typing did not go on")


def test_a_large_paste_arrives_whole_and_in_order(front, vm, tmp_path):
    port, _app = front
    _url, _pid, sock = vm
    got = tmp_path / "got"
    pid = respawn(tmp_path, sock, f"stty raw -echo; printf '\\033[?2004h'; echo ready; exec cat > {got}")
    text = "".join(f"{i:05d}." for i in range(20000)) + "\U0001F600" * 3000
    want = b"\x1b[200~" + text.encode() + b"\x1b[201~"
    with Term(port, pid) as term:
        attached(sock)
        term.type(want)
        wait(lambda: got.exists() and len(got.read_bytes()) >= len(want), "the paste did not arrive", 30)
    assert got.read_bytes() == want


def test_a_long_draw_goes_in_frames_the_asking_machine_takes():
    drawn, sent = bytes(range(256)) * 2000, []

    class Page:
        async def send_text(self, text: str) -> None:
            sent.append(text)

    class Client:
        def __init__(self):
            self.reads = [drawn, None]

        async def read(self, seconds: float) -> bytes | None:
            return self.reads.pop(0)

        async def state(self) -> str:
            return "there"

        def on_its_pane(self, state: str) -> bool:
            return True

    assert asyncio.run(FT._look(Page(), Client())) == "gone"
    assert FTT.TTY_BYTES <= 1 << 18 and max(map(len, sent)) <= FTT.TTY_BYTES
    assert b"".join(base64.b64decode(json.loads(x)["data"]) for x in sent) == drawn


def test_a_paste_past_the_limit_closes_with_a_line(front, vm):
    port, _app = front
    _url, pid, sock = vm
    with Term(port, pid) as term:
        attached(sock)
        term.type(b"x" * (FT.INPUT_MAX + 1))
        term.until(b"too much to send")
        assert term.until_closed() == 1000
    assert "xxx" not in pane_text(sock)


def test_with_the_switch_off_it_is_read_only(front, vm, monkeypatch):
    monkeypatch.delenv("SALA_PEER_SEND", raising=False)
    port, _app = front
    _url, pid, sock = vm
    tmux(sock, "send-keys", "-t", "=ada:", "-l", "shown")
    with Term(port, pid) as term:
        term.until(b"shown")
        term.type(b"not typed")
        term.type(b"\x01")
        term.type(b"[")
        time.sleep(1)
        assert "not typed" not in pane_text(sock) and in_mode(sock) == "0"


@pytest.mark.parametrize("change,line", [
    (("kill-session", "-t", "=ada"), b"has ended"),
    (("switch-client", "-c", "{client}", "-t", "=other:"), b"active pane changed"),
    (("new-window", "-t", "=ada:", "echo SECRET-WINDOW; sleep 60"), b"active pane changed"),
    (("choose-tree", "-t", "=ada:"), b"active pane changed"),
], ids=["session-ends", "client-moved", "pane-changes", "chooser"])
def test_the_client_never_shows_another_session_or_pane(front, vm, change, line):
    port, _app = front
    _url, pid, sock = vm
    tmux(sock, "set", "-g", "detach-on-destroy", "off")      # a user's tmux.conf may say so
    with Term(port, pid) as term:
        attached(sock)
        assert tmux(sock, "show", "-t", "=ada:", "-v", "detach-on-destroy") == "on"
        client = clients(sock)
        tmux(sock, *(x.replace("{client}", client) for x in change))
        term.until(line)
        assert term.until_closed() == 1000
        assert b"SECRET" not in term.got
    wait(lambda: clients(sock) == "", "the client stayed")


@pytest.mark.parametrize("before", ["", "off"], ids=["unset", "set"])
def test_detach_on_destroy_is_as_before_once_the_last_client_has_left(front, vm, before):
    port, _app = front
    _url, pid, sock = vm

    def value() -> str:
        return tmux(sock, "show", "-t", "=ada:", "-v", "detach-on-destroy")

    if before:
        tmux(sock, "set", "-t", "=ada:", "detach-on-destroy", before)
    with Term(port, pid):
        attached(sock)
        with Term(port, pid):
            wait(lambda: len(clients(sock).split()) == 2, "no second client")
        wait(lambda: len(clients(sock).split()) == 1, "the second client stayed")
        time.sleep(0.5)
        assert value() == "on"
    wait(lambda: value() == before, "not put back")


@pytest.mark.parametrize("who,origin", [(None, None), (OTHER, None), (ADDRESS, ""), (ADDRESS, "https://evil.test")],
                         ids=["no-identity", "another-member", "no-origin", "another-site"])
def test_only_the_owner_s_own_page_opens_it(front, vm, who, origin):
    port, _app = front
    _url, pid, sock = vm
    with Term(port, pid, who=who, origin=origin) as term:
        assert term.status == 403
    assert clients(sock) == ""


@pytest.mark.parametrize("who", [None, OTHER], ids=["no-identity", "another-member"])
def test_nobody_else_gets_the_page_or_its_token(front, vm, who):
    port, _app = front
    _url, pid, _sock = vm
    with httpx2.Client(base_url=f"http://127.0.0.1:{port}", headers={HEADER: who} if who else {}) as c:
        for path in (address(pid), address(pid) + "token"):
            r = c.get(path)
            assert r.status_code in (401, 403) and b"stand-in" not in r.content, path


def test_the_page_is_this_machine_s_ttyd_page(front, vm):
    port, app = front
    _url, pid, _sock = vm
    with httpx2.Client(base_url=f"http://127.0.0.1:{port}", headers={HEADER: ADDRESS}) as c:
        r = c.get(address(pid))
        assert r.status_code == 200 and r.content == TTYD_PAGE and r.headers["content-type"].startswith("text/html")
        assert "frame-ancestors 'self'" in r.headers["content-security-policy"]
        assert c.get(address(pid) + "token").json() == {"token": ""}
        assert c.get(address(pid, host="vm-nope")).status_code == 404
        app.state.settings.ttyd_socket = app.state.settings.ttyd_socket.with_name("absent.sock")
        r = c.get(address(pid))
        assert r.status_code == 502 and "ttyd does not answer" in r.text
        assert c.get("/static/remote-terminal.html").status_code == 404


@pytest.mark.parametrize("word,line", [("refused", b"version of sala"), ("version", b"version of sala"),
                                       ("unreachable", b"does not answer")])
def test_a_machine_that_refuses_gets_a_line_and_no_blank_page(front, vm, monkeypatch, word, line):
    port, _app = front

    async def refused(*args, **kwargs):
        raise VM.Failed(word)

    monkeypatch.setattr(VM, "websocket", refused)
    with Term(port, vm[1]) as term:
        term.until(line)
        assert term.until_closed() == 1000


class Far:
    """A stand-in for the other machine: sends `first`, then `later` once three inputs have come, then `last`."""

    def __init__(self, first: list[bytes], later: list[bytes], last: str):
        self.sent: list[dict] = []
        self.frames = [{"data": base64.b64encode(x).decode()} for x in first]
        self.later = [{"data": base64.b64encode(x).decode()} for x in later] + [{"end": last}]

    async def receive(self, limit: int) -> str:
        while not self.frames:
            if sum("keys" in x for x in self.sent) >= 3:
                self.frames, self.later = self.later, []
            await asyncio.sleep(0.02)
        return json.dumps(self.frames.pop(0))

    async def send(self, text: str) -> None:
        self.sent.append(json.loads(text))

    def close(self) -> None:
        pass


def test_what_the_other_machine_sends_is_filtered_here(front, vm, monkeypatch):
    port, _app = front
    far = Far([b"\x1b[8;50;", b"200t\x1b]0;a title\a\x1bP$q", b"m\x1b\\\x1b]52;;dGFr", b"ZW4=\ashown"],
              [b"\x1b]52;;" + base64.b64encode(b"copied") + b"\adone"], "<script>")

    async def opened(*args, **kwargs):
        return far

    monkeypatch.setattr(VM, "websocket", opened)
    with Term(port, vm[1]) as term:
        term.until(b"shown")
        assert bytes(term.got) == b"shown"
        for report in (b"\x1b[<0;3;4M", b"\x1b[<32;9;4M", b"\x1b[<0;9;4m"):      # a drag: a copy gesture
            term.type(report)
        term.until(b"done")
        assert b"\x1b]52;c;" + base64.b64encode(b"copied") + b"\a" in term.got
        term.until(b"Disconnected.")
        assert b"<script>" not in term.got and term.until_closed() == 1000
    assert far.sent[0] == {"size": [100, 30], "prefix": "C-a"}


def test_the_other_machine_itself_refuses_another_member_and_takes_no_local_one(vm, here, monkeypatch):
    url, pid, _sock = vm
    [peer] = VM.hosts()

    async def opened(user: str, pid: int = pid) -> bool:
        try:
            sock = await VM.websocket(peer, f"/api/s/{pid}/tty?sid={SID}", user=user)
        except VM.Failed:
            return False
        sock.close()
        return True

    assert asyncio.run(opened(ADDRESS)) is True
    assert asyncio.run(opened(OTHER)) is False
    assert asyncio.run(opened(ADDRESS, os.getpid())) is False      # only a session's own pid has a terminal
    with pytest.raises(WebSocketDisconnect):      # without the peer key the route serves nobody
        with TestClient(here.app).websocket_connect(f"/api/s/{pid}/tty?sid={SID}", headers={HEADER: ADDRESS}) as ws:
            ws.receive_json()


@pytest.mark.parametrize("name", ["sala-server", "claude-rc", "sala-shell"])
def test_there_is_no_terminal_into_a_session_that_runs_sala_or_the_shell(vm, name):
    _url, pid, sock = vm
    [peer] = VM.hosts()

    async def opened() -> bool:
        try:
            far = await VM.websocket(peer, f"/api/s/{pid}/tty?sid={SID}", user=ADDRESS)
        except VM.Failed:
            return False
        far.close()
        return True

    assert asyncio.run(opened()) is True
    with contextlib.suppress(subprocess.CalledProcessError):
        tmux(sock, "kill-session", "-t", "=" + name)      # the app made the Shell's own at start-up: free the name
    tmux(sock, "rename-session", "-t", "=ada", name)
    assert asyncio.run(opened()) is False


@pytest.mark.parametrize("said,got", [("C-a\n", "C-a"), ("C-b\n", "C-b"), ("C-Space\n", ""), ("`\n", ""),
                                      (FT.T.TmuxError("no server"), "C-b")])
def test_this_machine_s_prefix_is_read_as_one_control_letter(monkeypatch, said, got):
    async def run(settings, *args, **kwargs):
        assert args == ("show-options", "-gv", "prefix")
        if isinstance(said, Exception):
            raise said
        return said

    monkeypatch.setattr(FTT.T, "run_tmux", run)
    assert asyncio.run(FTT.tmux_prefix(None)) == got


def test_open_and_close_are_logged_and_no_key_or_screen_text(front, vm, caplog):
    port, _app = front
    _url, pid, sock = vm
    tmux(sock, "send-keys", "-t", "=ada:", "-l", "screen words")
    with caplog.at_level("INFO", logger="sala_web"):
        with Term(port, pid) as term:
            term.until(b"screen words")
            term.type(b" quiet words")
            wait(lambda: "quiet words" in pane_text(sock), "not typed")
        wait(lambda: "peer terminal closed" in caplog.text and "status=closed" in caplog.text, "no closing line")
    lines = [r.getMessage() for r in caplog.records]
    for start in ("peer terminal opened: time=", "peer terminal closed: time="):
        [line] = [x for x in lines if x.startswith(start)]
        assert f"pid={pid} session={SID}" in line
    for status in ("open", "closed"):
        [line] = [x for x in lines if "route=WS /api/vmtty" in x and x.endswith(f"status={status}")]
        assert f"host=vm-a session={SID} pid={pid}" in line
    assert "quiet words" not in caplog.text and "screen words" not in caplog.text
