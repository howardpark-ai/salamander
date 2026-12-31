"""A linked machine's full terminals (vmtty.py, ttyd.py), the Shell drawer's and one session's: the page server's page,
token and socket, and the session machine's peer socket.

No tmux, no ttyd and no browser: tmux is a stand-in that records what it was asked, ttyd a small server on a unix socket
in a temp folder of its own, held under flock and removed when the test ends. What the page's scripts do is run in
node."""

from __future__ import annotations

import asyncio
import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from sala_web import owner as OW
from sala_web import shelllink as SL
from sala_web import spawn as SP
from sala_web import tmuxio as T
from sala_web import ttyd as TY
from sala_web import vmhosts as VM
from sala_web import vmtty as VT
from sala_web.app import STATIC
from test_front import Hostile, configure, serving
from test_peers import (  # noqa: F401  (fixtures)
    ADDRESS,
    HEADER,
    KEYED,
    OTHER,
    PEER_KEY,
    SID,
    certificate,
    clean,
    here,
    make_app,
)

SHELL = "/api/shell/tty"
THEIRS = f"/api/session/tty/{SID}"
OURS = f"/vm-term/vm-a/{SID}/"
ORIGIN = {"origin": "https://testserver"}
NOWHERE = "https://127.0.0.1:1"
PAGE = b"<!DOCTYPE html><html><head><title>ttyd - Terminal</title></head><body><script>page()</script></body></html>"
NODE = shutil.which("node")
HAS_SALA = SL.has_sala      # as it is: test_front.configure stands in for it


def a_session_machine(monkeypatch, app):
    """The two machines of a test share one environment, the page server's settings with it: `app` is the other one."""
    real = SL.no_local_shell
    monkeypatch.setattr(SL, "no_local_shell", lambda settings: settings is not app.state.settings and real(settings))
    return app


def until(true, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.02)


class Ttyd:
    """ttyd's two addresses under /tty. It greets an opening message, keeps what each socket sent it, and ends with code
    1000, as ttyd does when its command ends well, on the typed word "exit"."""

    greeting = [b"1bash (vm)", b'2{"enableTrzsz":true,"enableZmodem":true}', b"9unknown", b"0$ "]

    def __init__(self):
        self.sockets: list[dict] = []

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            found = scope["path"] == "/tty/"
            await send({"type": "http.response.start", "status": 200 if found else 404,
                        "headers": [(b"content-type", b"text/html"), (b"content-length", b"%d" % len(PAGE))]})
            await send({"type": "http.response.body", "body": PAGE})
            return
        ws = WebSocket(scope, receive, send)
        got: list[bytes] = []
        self.sockets.append({"path": scope["path"], "query": scope["query_string"], "headers": dict(ws.headers),
                             "subprotocols": scope["subprotocols"], "got": got})
        await ws.accept(subprotocol="tty")
        while (message := await ws.receive())["type"] != "websocket.disconnect":
            data = message.get("bytes") or (message.get("text") or "").encode()
            got.append(data)
            if data.startswith(b"{"):
                for out in self.greeting:
                    await ws.send_bytes(out)
            elif data == b"0exit":
                await ws.close(1000)
                return


@pytest.fixture
def ttyd(monkeypatch):
    fake = Ttyd()
    with tempfile.TemporaryDirectory(prefix="fake-ttyd-", dir="/tmp") as folder:   # short: a socket's path is bounded
        held = os.open(folder, os.O_RDONLY)
        try:
            fcntl.flock(held, fcntl.LOCK_EX)
            sock = Path(folder) / "ttyd.sock"
            monkeypatch.setenv("SALA_WEB_TTYD_SOCKET", str(sock))
            server = uvicorn.Server(uvicorn.Config(fake, uds=str(sock), log_level="warning", lifespan="off"))
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            try:
                until(lambda: server.started)
                yield fake
            finally:
                server.should_exit = True
                thread.join(timeout=10)
        finally:
            os.close(held)


class Tmux(list):
    """Every call, in order. It knows one pane, %0, of this very process, in the session `session`, whose one window has
    the size and window-size option a test sets."""

    session, size, mode, clients = "work", (200, 50), "", ""

    def answer(self, args) -> str:
        if args[0] == "display-message":
            return f"%0 {os.getpid()}\n" if "pane_pid" in args[-1] else self.session + "\n"
        if args[0] == "list-windows":
            return f"@0 {self.size[0]} {self.size[1]}\n"
        if args[0] == "show-options":
            return self.mode
        if args[0] == "list-clients":
            return self.clients
        if args[0] == "resize-window":
            self.size = (int(args[4]), int(args[6]))
        return ""


@pytest.fixture
def tmux(monkeypatch):
    """Every tmux call, in order; nothing runs."""
    asked = Tmux()

    async def ensure(settings):
        asked.append(("ensure",))
        return True

    async def run_tmux(settings, *args, **kwargs):
        asked.append(args)
        return asked.answer(args)

    monkeypatch.setattr(T, "ensure_shell_session", ensure)
    monkeypatch.setattr(T, "run_tmux", run_tmux)
    return asked


@pytest.fixture(autouse=True)
def unset(monkeypatch):
    for name in ("SALA_PEER_SHELL", "SALA_SHELL_HOST", "SALA_NO_OWN_SESSIONS", "SALA_SHELL_SESSION",
                 "SALA_PEER_TERMINAL", "SALA_VM_TERMINAL_HOSTS"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def switched_on(tmp_path, monkeypatch):
    """The settings of a session machine that serves its shell to the linked page's admin."""
    (tmp_path / "vm-peer.key").write_text(PEER_KEY + "\n")
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "vm-peer.key"))
    for name in ("SALA_PEER_CHAT", "SALA_PEER_SHELL", "SALA_PEER_SEND"):
        monkeypatch.setenv(name, "on")
    monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", ADDRESS)
    monkeypatch.setattr(VT, "LEAVE_STEP_S", 0.01)      # how long a closed terminal's window sizes wait to be put back
    monkeypatch.setattr(VT, "LEAVE_S", 0.2)


def linked_to(tmp_path, monkeypatch, certificate, **urls) -> None:
    """A page server's settings: its linked machines, and the address of the admin who may have their terminals."""
    configure(tmp_path, monkeypatch, certificate, **urls)
    monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", ADDRESS)


@pytest.fixture
def vm_side(tmp_path, ttyd, tmux, switched_on):
    return TestClient(make_app(tmp_path / "vm", []))


def opening(token: str = "theirs") -> bytes:
    return json.dumps({"AuthToken": token, "columns": 80, "rows": 24}).encode()


def closed(client, path: str, headers: dict) -> int:
    """The code of a refused handshake. A socket that is accepted and closed afterwards does not pass."""
    with pytest.raises(WebSocketDisconnect) as caught:
        with client.websocket_connect(path, headers=dict(headers)):     # the test client writes into the dict
            pass
    return caught.value.code


def lines(caplog, start: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(start)]


# ---------------------------------------------------------------- the session machine


def test_the_peer_socket_is_relayed_to_this_machine_s_own_ttyd(vm_side, ttyd, tmux, caplog):
    with caplog.at_level("INFO", logger="sala_web"):
        with vm_side.websocket_connect(SHELL + "?arg=theirs", headers=dict(KEYED)) as ws:
            ws.send_bytes(opening())
            assert [ws.receive_bytes() for _ in ttyd.greeting] == ttyd.greeting
            for message in (b"0quiet words\r", b'1{"columns":100,"rows":30}', b"2", b"3"):
                ws.send_bytes(message)
            until(lambda: len(ttyd.sockets[0]["got"]) == 5)
    [seen] = ttyd.sockets
    assert seen["path"] == "/tty/ws" and seen["query"] == b"arg=sala-shell" and seen["subprotocols"] == ["tty"]
    assert seen["headers"]["host"] == "localhost" and seen["headers"]["origin"] == "http://localhost"
    assert not any(name.startswith("x-sala") for name in seen["headers"])
    assert json.loads(seen["got"][0]) == {"AuthToken": "", "columns": 80, "rows": 24}
    assert seen["got"][1:] == [b"0quiet words\r", b'1{"columns": 100, "rows": 30}', b"2", b"3"]
    # the session is there, and set to take its client with it, before ttyd is reached; asked again for the command
    made = [("ensure",), ("set-option", "-t", "=sala-shell:", "detach-on-destroy", "on")]
    assert [a for a in tmux if a[0] in ("ensure", "set-option")] == made * 2
    for word in ("peer shell opened: time=", "peer shell closed: time="):
        [line] = lines(caplog, word)
        assert " host=" in line and ADDRESS in line
    assert "quiet words" not in caplog.text


def test_with_sending_off_nothing_typed_goes_on_and_the_rest_does(vm_side, ttyd, monkeypatch):
    monkeypatch.delenv("SALA_PEER_SEND")
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        ws.receive_bytes()
        for message in (b"0not typed", b'1{"columns":90,"rows":20}', b"2", b"3"):
            ws.send_bytes(message)
        until(lambda: len(ttyd.sockets[0]["got"]) == 4)
    assert [m[:1] for m in ttyd.sockets[0]["got"]] == [b"{", b"1", b"2", b"3"]


def test_the_shell_s_end_closes_the_socket_for_good(vm_side):
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        for _ in Ttyd.greeting:
            ws.receive_bytes()
        ws.send_bytes(b"0exit")
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_bytes()
    assert caught.value.code == 1000      # ttyd's page waits for Enter after this code and no other


@pytest.mark.parametrize("first", [b"0typed before the command is there", b'1{"columns":1,"rows":1}', b"{}",
                                   b'{"columns":"80","rows":24}'])
def test_only_an_opening_message_starts_a_terminal(vm_side, ttyd, first):
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(first)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert ttyd.sockets[0]["got"] == []


def test_the_shell_s_window_gets_its_size_back(vm_side, tmux):
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        ws.receive_bytes()
        tmux.size = (80, 24)      # what the terminal's tmux client made of it
        ws.close(1000)
        until(lambda: len(window_calls(tmux)) == 2)
    assert window_calls(tmux) == [("resize-window", "-t", "@0", "-x", "200", "-y", "50"),
                                  ("set-option", "-w", "-u", "-t", "@0", "window-size")]


@pytest.mark.parametrize("message", [b"{}", b"4", b"1not json", b"2more"])
def test_a_message_that_is_none_of_ttyd_s_ends_the_terminal(vm_side, ttyd, message):
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        for _ in ttyd.greeting:
            ws.receive_bytes()
        ws.send_bytes(message)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert len(ttyd.sockets[0]["got"]) == 1


@pytest.mark.parametrize("setting,value", [
    ("SALA_PEER_SHELL", None), ("SALA_PEER_CHAT", None), ("SALA_PEER_ADMIN_EMAIL", None),
    ("SALA_PEER_ADMIN_EMAIL", OTHER), ("SALA_PEER_KEY_FILE", None),
])
def test_a_switch_or_the_key_missing_refuses_the_shell_and_touches_nothing(vm_side, ttyd, tmux, monkeypatch, setting,
                                                                           value):
    if value is None:
        monkeypatch.delenv(setting)
    else:
        monkeypatch.setenv(setting, value)
    closed(vm_side, SHELL, KEYED)
    assert ttyd.sockets == [] and tmux == []


@pytest.mark.parametrize("change", [
    {"X-Sala-Peer-Key": "not-the-key"}, {"X-Sala-Peer-User": OTHER}, {"X-Sala-Peer-From": "203.0.113.7"},
], ids=["wrong-key", "not-the-admin", "not-loopback"])
def test_anyone_but_the_admin_on_this_machine_gets_no_shell(vm_side, ttyd, tmux, change):
    closed(vm_side, SHELL, {**KEYED, **change})
    assert ttyd.sockets == [] and tmux == []


def test_the_read_only_key_gets_no_shell(vm_side, ttyd, tmux, monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", str(tmp_path / "vm-peer.key"))  # one secret, both files
    closed(vm_side, SHELL, KEYED)
    assert ttyd.sockets == [] and tmux == []


@pytest.mark.parametrize("switch,headers", [
    ("off", KEYED), ("off", {**KEYED, "X-Sala-Peer-User": OTHER}), ("off", {}),
    ("on", {**KEYED, "X-Sala-Peer-User": OTHER}), ("on", {}),
], ids=["off-peer", "off-another-user", "off-no-key", "on-another-user", "on-no-key"])
def test_refused_the_shell_s_address_is_answered_as_an_unknown_one(vm_side, monkeypatch, switch, headers):
    if switch == "off":
        monkeypatch.delenv("SALA_PEER_SHELL")
    assert closed(vm_side, SHELL, headers) == closed(vm_side, "/api/no-such/tty", headers)
    ours, none = vm_side.get(SHELL, headers=headers), vm_side.get("/api/no-such/tty", headers=headers)
    assert (ours.status_code, ours.content) == (none.status_code, none.content)


@pytest.mark.parametrize("name", ["sala-server", "claude-rc", "my.shell", "two words"])
def test_a_shell_session_that_runs_sala_or_that_ttyd_would_not_attach_is_not_served(vm_side, ttyd, tmux, monkeypatch,
                                                                                    name):
    monkeypatch.setattr(VT, "SHELL_SESSION", name)
    closed(vm_side, SHELL, KEYED)
    assert ttyd.sockets == [] and tmux == []


@pytest.mark.parametrize("setting", ["SALA_PEER_SHELL", "SALA_PEER_CHAT", "SALA_PEER_ADMIN_EMAIL",
                                     "SALA_PEER_KEY_FILE"])
def test_an_open_shell_closes_once_a_switch_or_the_key_is_gone(vm_side, monkeypatch, setting):
    monkeypatch.setattr(TY, "GUARD_S", 0.05)
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        for _ in Ttyd.greeting:
            ws.receive_bytes()
        monkeypatch.delenv(setting)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()


@pytest.mark.parametrize("setting", ["SALA_PEER_SHELL", "SALA_PEER_KEY_FILE"])
def test_nothing_is_typed_after_a_switch_or_the_key_is_gone_before_the_next_guard(vm_side, ttyd, monkeypatch,
                                                                                  setting):
    monkeypatch.setattr(TY, "GUARD_S", 3600.0)
    with vm_side.websocket_connect(SHELL, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        for _ in ttyd.greeting:
            ws.receive_bytes()
        monkeypatch.delenv(setting)
        ws.send_bytes(b"0not typed")
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert len(ttyd.sockets[0]["got"]) == 1


def test_a_send_nobody_reads_cannot_keep_a_terminal_open(monkeypatch):
    monkeypatch.setattr(TY, "GUARD_S", 0.01)
    monkeypatch.setattr(TY, "CLOSE_S", 0.05)

    class Far:
        close_code, closed = None, False

        async def receive_bytes(self, limit):
            return b"0more"

        def close(self):
            self.closed = True

    class Stuck:
        code = None

        async def send_bytes(self, data):
            await asyncio.sleep(3600)

        async def receive(self):
            await asyncio.sleep(3600)

        async def close(self, code=1000):
            self.code = code
            await asyncio.sleep(3600)

    async def may():
        return False

    far, ws = Far(), Stuck()
    asyncio.run(asyncio.wait_for(TY.relay(ws, far, may), 5))
    assert far.closed and ws.code == 1008


# ---------------------------------------------------------------- the page server


@pytest.fixture
def linked(tmp_path, monkeypatch, certificate, ttyd, tmux, switched_on):
    """A session machine that serves its shell, and the settings of the page server that opens it."""
    with serving(a_session_machine(monkeypatch, make_app(tmp_path / "vm", [])), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
        yield url


@pytest.fixture
def server(linked, here, tmux):
    tmux.clear()      # its own start-up's
    return here


def token_of(client) -> str:
    got = client.get("/vm-shell/token")
    assert got.status_code == 200 and got.headers["cache-control"] == "no-store"
    return got.json()["token"]


def socket_of(client):
    return client.websocket_connect("/vm-shell/ws?arg=", headers=dict(ORIGIN), subprotocols=["tty"])


def test_the_page_is_this_server_s_own_ttyd_s_with_the_clipboard_held_first(server, ttyd, tmux):
    page = server.get("/vm-shell/?arg=")
    assert page.status_code == 200
    assert page.content == PAGE.replace(b"<head>", b"<head>" + VT.CLIPBOARD_GUARD)
    assert page.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert page.headers["permissions-policy"] == "clipboard-read=()"
    assert tmux == [] and ttyd.sockets == []      # a page opens no terminal, here or there


def test_a_page_address_with_an_option_of_ttyd_s_is_refused(server):
    assert server.get("/vm-shell/?enableTrzsz=true").status_code == 404
    assert server.get("/vm-shell/?arg=&fontSize=3").status_code == 404


def test_without_its_own_ttyd_the_page_says_so(tmp_path, monkeypatch, certificate, tmux, request):
    monkeypatch.setenv("SALA_WEB_TTYD_SOCKET", str(tmp_path / "absent.sock"))
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    page = request.getfixturevalue("here").get("/vm-shell/")
    assert page.status_code == 503 and "sala-web-ttyd.service" in page.text


def test_the_terminal_goes_through_both_and_only_its_open_and_close_are_logged(server, ttyd, caplog):
    with caplog.at_level("INFO", logger="sala_web"):
        token = token_of(server)
        with socket_of(server) as ws:
            assert ws.accepted_subprotocol == "tty"
            ws.send_bytes(opening(token))
            assert [ws.receive_bytes() for _ in range(3)] == [b"1bash (vm)", TY.OWN_PREFERENCES, b"0$ "]
            ws.send_bytes(b"0quiet words\r")
            until(lambda: ttyd.sockets[0]["got"][-1] == b"0quiet words\r")
        until(lambda: all(lines(caplog, f"{side} shell closed: time=") for side in ("vm", "peer")))
    assert token.encode() not in b"".join(ttyd.sockets[0]["got"])      # this server's token stays here
    for word in ("vm shell opened", "vm shell closed", "peer shell opened", "peer shell closed"):
        [line] = lines(caplog, word + ": time=")
        assert " host=" in line and ADDRESS in line
    assert "quiet words" not in caplog.text and token not in caplog.text


@pytest.mark.parametrize("size", [200_000, 1 << 20], ids=["200kB", "1MiB"])
def test_a_long_paste_arrives_whole_and_the_terminal_stays(server, ttyd, size):
    paste = b"0" + b"x" * size
    token = token_of(server)
    with socket_of(server) as ws:
        ws.send_bytes(opening(token))
        ws.receive_bytes()
        ws.send_bytes(paste)
        ws.send_bytes(b"0after")
        until(lambda: ttyd.sockets[0]["got"][-1] == b"0after")
    assert ttyd.sockets[0]["got"][1:] == [paste, b"0after"]


def test_more_than_a_mebibyte_at_once_ends_the_terminal(server, ttyd):
    token = token_of(server)
    with socket_of(server) as ws:
        ws.send_bytes(opening(token))
        for _ in range(3):
            ws.receive_bytes()
        ws.send_bytes(b"0" + b"x" * ((1 << 20) + 1))
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_bytes()
    assert caught.value.code == 1009
    assert len(ttyd.sockets[0]["got"]) == 1


def test_a_reader_refused_after_the_handshake_is_logged_as_that(server, ttyd, monkeypatch, caplog):
    token = token_of(server)
    with caplog.at_level("INFO", logger="sala_web"):
        with socket_of(server) as ws:
            monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", OTHER)
            ws.send_bytes(opening(token))
            with pytest.raises(WebSocketDisconnect):
                ws.receive_bytes()
    [line] = lines(caplog, "vm shell refused: time=")
    assert line.endswith(": no longer allowed") and token not in caplog.text
    assert ttyd.sockets == []


def test_a_token_is_good_once_and_not_after_a_minute(server, ttyd):
    token = token_of(server)
    with socket_of(server) as ws:
        ws.send_bytes(opening(token))
        ws.receive_bytes()
    for bad in (token, "", "made-up"):
        with socket_of(server) as ws:
            ws.send_bytes(opening(bad))
            with pytest.raises(WebSocketDisconnect) as caught:
                ws.receive_bytes()
        assert caught.value.code == 1000
    late = token_of(server)
    server.app.state.shell_tickets.clock = lambda: time.monotonic() + VT.TICKET_S + 1
    with socket_of(server) as ws:
        ws.send_bytes(opening(late))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert len(ttyd.sockets) == 1      # the other machine was asked for the good one alone


def test_a_ticket_is_for_one_admin_and_one_terminal():
    tickets = VT.Tickets(clock=lambda: 100.0)
    mine = ("a@example.test", "vm-a", "shell")
    for other in (("b@example.test", "vm-a", "shell"), ("a@example.test", "vm-b", "shell")):
        token = tickets.new(mine)
        assert not tickets.take(token, other)
        assert not tickets.take(token, mine)      # gone, though the first use was refused
    assert tickets.take(tickets.new(mine), mine)
    assert all(tickets.new(mine) for _ in range(VT.TICKETS_MAX))
    assert tickets.new(mine) is None
    tickets.clock = lambda: 100.0 + VT.TICKET_S
    assert tickets.new(mine)


def test_only_the_named_host_is_asked(tmp_path, monkeypatch, certificate, here):
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE, vm_b=NOWHERE)
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    asked = []

    async def refused(peer, target, *, user, **kwargs):
        asked.append((peer.label, target, user))
        raise VM.Failed("refused")

    monkeypatch.setattr(VM, "websocket", refused)
    token = token_of(here)
    with here.websocket_connect("/vm-shell/ws?host=vm-b&arg=vm-b", headers=dict(ORIGIN)) as ws:
        ws.send_bytes(opening(token))
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_bytes()
    assert caught.value.code == 1000 and asked == [("vm-a", SHELL, ADDRESS)]


def test_a_session_machine_with_the_drawer_off_refuses_the_server(server, ttyd, monkeypatch):
    monkeypatch.delenv("SALA_PEER_SHELL")
    token = token_of(server)
    with socket_of(server) as ws:
        ws.send_bytes(opening(token))
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert ttyd.sockets == []


def test_the_server_itself_types_nothing_with_sending_off(tmp_path, monkeypatch, certificate, here):
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    monkeypatch.delenv("SALA_PEER_SEND")
    sent: list[bytes] = []

    class Far:
        close_code = None

        async def receive_bytes(self, limit):
            await asyncio.sleep(3600)

        async def send_bytes(self, data):
            sent.append(data)

        def close(self):
            pass

    async def opened(peer, target, **kwargs):
        return Far()

    monkeypatch.setattr(VM, "websocket", opened)
    token = token_of(here)
    with socket_of(here) as ws:
        ws.send_bytes(opening(token))
        for message in (b"0not typed", b'1{"columns":90,"rows":20}', b"2", b"3"):
            ws.send_bytes(message)
        until(lambda: len(sent) == 4)
    assert [m[:1] for m in sent] == [b"{", b"1", b"2", b"3"]


def answers(client, path: str, headers: dict) -> list:
    got = [client.request(method, path, headers=headers) for method in ("GET", "HEAD", "POST")]
    return [(r.status_code, r.content) for r in got]


@pytest.mark.parametrize("case", ["unset", "no-such-host", "not-loopback", "not-admin", "another-member",
                                  "another-machine", "another-site"])
def test_off_or_not_the_admin_each_new_address_is_answered_as_an_unknown_one(tmp_path, monkeypatch, certificate, here,
                                                                             case):
    linked_to(tmp_path, monkeypatch, certificate, vm_a="https://192.0.2.1:1" if case == "not-loopback" else NOWHERE)
    if case != "unset":
        monkeypatch.setenv("SALA_SHELL_HOST", "vm-z" if case == "no-such-host" else "vm-a")
    if case == "not-admin":      # an owner whom the board server calls no admin
        monkeypatch.setattr(OW.Owner, "is_admin", lambda self, request: False)
    headers = {"another-member": {HEADER: OTHER}, "another-machine": {"X-Sala-Peer-Key": PEER_KEY},
               "another-site": {"origin": "https://evil.test"}}.get(case, {})
    for ours, none in (("/vm-shell/", "/no-such/"), ("/vm-shell/token", "/no-such/token"),
                       ("/vm-shell", "/no-such")):
        assert answers(here, ours, headers) == answers(here, none, headers), ours
    asked = {**ORIGIN, **headers}
    assert closed(here, "/vm-shell/ws", asked) == closed(here, "/no-such/ws", asked)


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.test"}, {"origin": "null"}],
                         ids=["no-origin", "another-site", "opaque"])
def test_the_socket_is_the_page_s_own_origin_s_alone(server, ttyd, headers):
    closed(server, "/vm-shell/ws", headers)
    assert ttyd.sockets == []


def test_the_page_is_told_of_the_shell_s_host_only_when_one_is_set(tmp_path, monkeypatch, certificate, here):
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
    plain = here.get("/api/config").json()
    assert "shellHost" not in plain and "noLocalShell" not in plain
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    told = here.get("/api/config").json()
    assert told["shellHost"] == "vm-a" and told["noLocalShell"] is True


@pytest.mark.parametrize("named", [None, OTHER], ids=["unset", "another-address"])
def test_a_server_that_does_not_name_the_reader_has_no_linked_terminal(tmp_path, monkeypatch, certificate, here,
                                                                       named):
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    monkeypatch.setenv("SALA_VM_TERMINAL_HOSTS", "vm-a")
    told = here.get("/api/config").json()
    assert told["shellHost"] == "vm-a" and told["vmTerminalHosts"] == ["vm-a"]      # the reader it does name
    assert here.get("/vm-shell/token").status_code == 200 and here.get(OURS + "token").status_code == 200
    if named is None:
        monkeypatch.delenv("SALA_PEER_ADMIN_EMAIL")
    else:
        monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", named)
    told = here.get("/api/config").json()
    assert "shellHost" not in told and "vmTerminalHosts" not in told
    for base in ("/vm-shell/", OURS):
        for leaf in ("", "token"):
            ours = base + leaf
            none = ours.replace("/vm-shell", "/no-such").replace("/vm-term", "/no-such")
            assert answers(here, ours, {}) == answers(here, none, {}), ours
        assert closed(here, base + "ws", ORIGIN) == closed(here, "/no-such/ws", ORIGIN)


# ---------------------------------------------------------------- one session's terminal, on its own machine


@pytest.fixture
def session_side(tmp_path, ttyd, tmux, switched_on, monkeypatch):
    """A machine that serves its sessions' terminals and not its shell."""
    monkeypatch.delenv("SALA_PEER_SHELL")
    monkeypatch.setenv("SALA_PEER_TERMINAL", "on")
    return TestClient(make_app(tmp_path / "vm", [(SID, "words")]))


def window_calls(tmux) -> list[tuple]:
    return [a for a in tmux if a[0] == "resize-window" or (a[0] == "set-option" and "window-size" in a)]


def test_a_session_is_attached_by_its_id_alone(session_side, ttyd, tmux, caplog):
    with caplog.at_level("INFO", logger="sala_web"):
        with session_side.websocket_connect(THEIRS + "?arg=theirs", headers=dict(KEYED)) as ws:
            ws.send_bytes(opening())
            assert [ws.receive_bytes() for _ in ttyd.greeting] == ttyd.greeting
            ws.send_bytes(b"0quiet words\r")
            until(lambda: len(ttyd.sockets[0]["got"]) == 2)
    [seen] = ttyd.sockets
    assert seen["query"] == b"arg=work"      # the session the list has that id's pane in
    assert not any("detach-on-destroy" in a for a in tmux)      # as a local terminal of it: nothing is switched off
    for word in ("peer session terminal opened: time=", "peer session terminal closed: time="):
        [line] = lines(caplog, word)
        assert " host=" in line and ADDRESS in line and SID in line
    assert "quiet words" not in caplog.text
    closed(session_side, SHELL, KEYED)      # its own switch is off


@pytest.mark.parametrize("sid", ["99999999-2222-3333-4444-555555555555", "work", "%0"])
def test_an_id_the_machine_s_own_list_does_not_have_connects_nothing(session_side, ttyd, tmux, sid):
    closed(session_side, "/api/session/tty/" + sid, KEYED)
    assert ttyd.sockets == [] and not any(a[0] == "list-windows" for a in tmux)


@pytest.mark.parametrize("name", ["sala-server", "claude-rc", "two words"])
def test_a_session_that_runs_sala_or_that_ttyd_would_not_attach_is_not_served(session_side, ttyd, tmux, name):
    tmux.session = name
    closed(session_side, THEIRS, KEYED)
    assert ttyd.sockets == []


@pytest.mark.parametrize("change", [
    {"X-Sala-Peer-Key": "not-the-key"}, {"X-Sala-Peer-User": OTHER}, {"X-Sala-Peer-From": "203.0.113.7"},
], ids=["wrong-key", "not-the-admin", "not-loopback"])
def test_anyone_but_the_admin_on_this_machine_gets_no_session_terminal(session_side, ttyd, tmux, change):
    closed(session_side, THEIRS, {**KEYED, **change})
    assert ttyd.sockets == [] and tmux == []


def test_the_read_only_key_gets_no_session_terminal(session_side, ttyd, tmux, monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", str(tmp_path / "vm-peer.key"))
    closed(session_side, THEIRS, KEYED)
    assert ttyd.sockets == [] and tmux == []


@pytest.mark.parametrize("setting", ["SALA_PEER_TERMINAL", "SALA_PEER_CHAT", "SALA_PEER_ADMIN_EMAIL",
                                     "SALA_PEER_KEY_FILE"])
def test_a_session_terminal_needs_every_switch_and_closes_when_one_goes(session_side, ttyd, tmux, monkeypatch,
                                                                        setting):
    monkeypatch.setattr(TY, "GUARD_S", 0.05)
    with session_side.websocket_connect(THEIRS, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        for _ in ttyd.greeting:
            ws.receive_bytes()
        monkeypatch.delenv(setting)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    tmux.clear()
    closed(session_side, THEIRS, KEYED)
    assert len(ttyd.sockets) == 1 and tmux == []


@pytest.mark.parametrize("switch,headers", [
    ("off", KEYED), ("off", {}), ("on", {**KEYED, "X-Sala-Peer-User": OTHER}), ("on", {}),
], ids=["off-peer", "off-no-key", "on-another-user", "on-no-key"])
def test_refused_a_session_s_address_is_answered_as_an_unknown_one(session_side, monkeypatch, switch, headers):
    if switch == "off":
        monkeypatch.delenv("SALA_PEER_TERMINAL")
    assert closed(session_side, THEIRS, headers) == closed(session_side, f"/api/no-such/tty/{SID}", headers)
    ours, none = session_side.get(THEIRS, headers=headers), session_side.get(f"/api/no-such/tty/{SID}", headers=headers)
    assert (ours.status_code, ours.content) == (none.status_code, none.content)


def test_a_session_that_ended_before_the_command_started_is_not_attached(session_side, ttyd, tmp_path):
    with session_side.websocket_connect(THEIRS, headers=dict(KEYED)) as ws:
        for f in (tmp_path / "vm" / "claude" / "sessions").glob("*.json"):
            f.unlink()
        ws.send_bytes(opening())
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert ttyd.sockets[0]["got"] == []


@pytest.mark.parametrize("mode,back", [
    ("", ("set-option", "-w", "-u", "-t", "@0", "window-size")),
    ("manual", ("set-option", "-w", "-t", "@0", "window-size", "manual")),
], ids=["unset", "its-own"])
@pytest.mark.parametrize("code", [1000, 1006], ids=["closed", "dropped"])
def test_the_window_gets_its_size_back_however_the_terminal_ends(session_side, ttyd, tmux, mode, back, code):
    tmux.mode = mode
    with session_side.websocket_connect(THEIRS, headers=dict(KEYED)) as ws:
        ws.send_bytes(opening())
        ws.receive_bytes()
        tmux.size = (80, 24)      # what the terminal's tmux client made of it
        ws.close(code)
        until(lambda: len(window_calls(tmux)) == 2)
    assert window_calls(tmux) == [("resize-window", "-t", "@0", "-x", "200", "-y", "50"), back]
    assert tmux.size == (200, 50)
    assert not any(a[0] in ("kill-session", "kill-window", "kill-pane", "send-keys") for a in tmux)


def test_the_size_is_left_to_a_client_that_stays_and_to_a_window_that_kept_it(tmux, monkeypatch):
    monkeypatch.setattr(VT, "LEAVE_STEP_S", 0.001)
    monkeypatch.setattr(VT, "LEAVE_S", 0.01)

    async def two_terminals():
        sizes = VT.Sizes()
        await sizes.note(None, "work")
        tmux.size = (80, 24)
        await sizes.note(None, "work")       # the first size is the one kept
        await sizes.put_back(None, "work")
        assert window_calls(tmux) == []      # one terminal is still on it
        tmux.clients = "4321\n"
        await sizes.put_back(None, "work")
        assert window_calls(tmux) == []      # someone else's client decides the size
        tmux.clients = ""
        await sizes.note(None, "work")
        await sizes.put_back(None, "work")
        assert window_calls(tmux) == []      # the size is the one noted

    asyncio.run(two_terminals())


def test_a_terminal_whose_window_sizes_cannot_be_read_is_not_opened(session_side, ttyd, monkeypatch, tmux):
    real = tmux.answer

    def answer(args):
        if args[0] == "list-windows":
            raise T.TmuxError("no")
        return real(args)

    monkeypatch.setattr(tmux, "answer", answer)
    closed(session_side, THEIRS, KEYED)
    assert ttyd.sockets == []


# ---------------------------------------------------------------- one session's terminal, on the page server


@pytest.fixture
def linked_sessions(tmp_path, monkeypatch, certificate, ttyd, tmux, switched_on):
    monkeypatch.delenv("SALA_PEER_SHELL")
    monkeypatch.setenv("SALA_PEER_TERMINAL", "on")
    with serving(a_session_machine(monkeypatch, make_app(tmp_path / "vm", [(SID, "words")])), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        monkeypatch.setenv("SALA_VM_TERMINAL_HOSTS", "vm-a")
        yield url


def test_a_session_s_terminal_goes_through_both(linked_sessions, here, ttyd, caplog):
    page = here.get(OURS)
    assert page.status_code == 200 and VT.CLIPBOARD_GUARD in page.content
    assert page.headers["content-security-policy"] == "frame-ancestors 'self'"
    with caplog.at_level("INFO", logger="sala_web"):
        token = here.get(OURS + "token").json()["token"]
        with here.websocket_connect(OURS + "ws", headers=dict(ORIGIN), subprotocols=["tty"]) as ws:
            ws.send_bytes(opening(token))
            assert [ws.receive_bytes() for _ in range(3)] == [b"1bash (vm)", TY.OWN_PREFERENCES, b"0$ "]
            ws.send_bytes(b"0quiet words\r")
            until(lambda: ttyd.sockets[0]["got"][-1] == b"0quiet words\r")
        until(lambda: all(lines(caplog, f"{side} session terminal closed: time=") for side in ("vm", "peer")))
    assert ttyd.sockets[0]["query"] == b"arg=work"
    for side in ("vm", "peer"):
        [line] = lines(caplog, f"{side} session terminal opened: time=")
        assert " host=" in line and ADDRESS in line and SID in line
    assert "quiet words" not in caplog.text
    assert here.get("/vm-shell/").content == here.get("/no-such/").content      # the drawer is a switch of its own


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.test"}, {"origin": "null"}],
                         ids=["no-origin", "another-site", "opaque"])
def test_a_session_s_socket_is_the_page_s_own_origin_s_alone(linked_sessions, here, ttyd, headers):
    closed(here, OURS + "ws", headers)
    assert ttyd.sockets == []


def test_a_token_is_for_one_host_and_one_session(tmp_path, monkeypatch, certificate, here):
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE, vm_b=NOWHERE)
    monkeypatch.setenv("SALA_VM_TERMINAL_HOSTS", "vm-a,vm-b")
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    asked = []

    async def refused(peer, target, **kwargs):
        asked.append((peer.label, target))
        raise VM.Failed("refused")

    monkeypatch.setattr(VM, "websocket", refused)
    other = "99999999-2222-3333-4444-555555555555"
    pages = [OURS, f"/vm-term/vm-b/{SID}/", f"/vm-term/vm-a/{other}/", "/vm-shell/"]
    for of in pages:
        for on in pages:
            token = here.get(of + "token").json()["token"]
            asked.clear()
            with here.websocket_connect(on + "ws", headers=dict(ORIGIN)) as ws:
                ws.send_bytes(opening(token))
                with pytest.raises(WebSocketDisconnect):
                    ws.receive_bytes()
            assert bool(asked) == (of == on), (of, on)
    assert here.get(OURS + "token").status_code == 200
    token = here.get(OURS + "token").json()["token"]
    asked.clear()
    for _ in range(2):
        with here.websocket_connect(OURS + "ws", headers=dict(ORIGIN)) as ws:
            ws.send_bytes(opening(token))
            with pytest.raises(WebSocketDisconnect):
                ws.receive_bytes()
    assert asked == [("vm-a", THEIRS)]      # once


@pytest.mark.parametrize("case", ["unset", "host-not-listed", "not-a-chat-host", "not-loopback", "not-admin",
                                  "another-member", "another-machine", "another-site", "only-the-drawer"])
def test_off_or_not_the_admin_a_session_s_addresses_are_unknown_ones(tmp_path, monkeypatch, certificate, here, case):
    far = "https://192.0.2.1:1" if case == "not-loopback" else NOWHERE
    linked_to(tmp_path, monkeypatch, certificate, vm_a=far, vm_b=NOWHERE, vm_z=NOWHERE)
    host = {"host-not-listed": "vm-b", "not-a-chat-host": "vm-z"}.get(case, "vm-a")
    if case == "only-the-drawer":
        monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    elif case != "unset":
        monkeypatch.setenv("SALA_VM_TERMINAL_HOSTS", "vm-a,vm-z")
    if case == "not-admin":
        monkeypatch.setattr(OW.Owner, "is_admin", lambda self, request: False)
    headers = {"another-member": {HEADER: OTHER}, "another-machine": {"X-Sala-Peer-Key": PEER_KEY},
               "another-site": {"origin": "https://evil.test"}}.get(case, {})
    for leaf in ("/", "/token", ""):
        ours, none = f"/vm-term/{host}/{SID}{leaf}", f"/no-such/{host}/{SID}{leaf}"
        assert answers(here, ours, headers) == answers(here, none, headers), ours
    asked = {**ORIGIN, **headers}
    assert closed(here, f"/vm-term/{host}/{SID}/ws", asked) == closed(here, f"/no-such/{host}/{SID}/ws", asked)


def test_the_page_is_told_only_of_the_hosts_this_server_would_serve(tmp_path, monkeypatch, certificate, here):
    linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE, vm_b="https://192.0.2.1:1", vm_z=NOWHERE)
    assert "vmTerminalHosts" not in here.get("/api/config").json()
    monkeypatch.setenv("SALA_VM_TERMINAL_HOSTS", "vm-a, vm-b, vm-z")
    for unserved in ("vm-b", "vm-z", "vm-none"):      # not loopback, no chat host, no machine at all
        monkeypatch.setenv("SALA_SHELL_HOST", unserved)
        told = here.get("/api/config").json()
        assert told["vmTerminalHosts"] == ["vm-a"] and "shellHost" not in told, unserved


# ---------------------------------------------------------------- a sign-in that ends


def sign_out(server, site: str = "same-origin") -> None:
    """The same owner signs out from another client."""
    other = TestClient(server.app, base_url="https://testserver", follow_redirects=False, headers={HEADER: ADDRESS})
    assert other.get("/app-signin/signout", headers={"sec-fetch-site": site}).status_code == 303


@pytest.fixture(params=[("linked", "/vm-shell/", "shell"), ("linked_sessions", OURS, "session terminal")],
                ids=["drawer", "session"])
def either(request, tmux):
    """(the page server, the terminal's addresses, what its log lines call it), for each of the two linked terminals."""
    settings, base, kind = request.param
    request.getfixturevalue(settings)
    return request.getfixturevalue("here"), base, kind


def open_socket(client, base: str):
    return client.websocket_connect(base + "ws", headers=dict(ORIGIN), subprotocols=["tty"])


def new_token(client, base: str) -> str:
    return client.get(base + "token").json()["token"]


def ended_with(ws) -> int:
    with pytest.raises(WebSocketDisconnect) as caught:
        ws.receive_bytes()
    return caught.value.code


@pytest.mark.parametrize("typing", [True, False], ids=["typing", "idle"])
def test_a_sign_out_elsewhere_closes_an_open_linked_terminal(either, ttyd, caplog, typing):
    client, base, kind = either
    token = new_token(client, base)
    with caplog.at_level("INFO", logger="sala_web"):
        with open_socket(client, base) as ws:
            ws.send_bytes(opening(token))
            for _ in range(3):
                ws.receive_bytes()
            ws.send_bytes(b"0before")
            until(lambda: b"0before" in ttyd.sockets[0]["got"])
            sign_out(client)
            if typing:
                ws.send_bytes(b"0after the sign-out")
                ws.send_bytes(b"0exit")        # ends a terminal that was left open, so the test fails and does not hang
            else:
                until(lambda: lines(caplog, f"vm {kind} closed: time="))
            assert ended_with(ws) == 1000      # ttyd's page does not open it again by itself
        until(lambda: all(lines(caplog, f"{side} {kind} closed: time=") for side in ("vm", "peer")))
    assert ttyd.sockets[0]["got"][1:] == [b"0before"]
    [line] = lines(caplog, f"vm {kind} closed: time=")
    assert line.endswith(": sign-in ended")
    assert token not in caplog.text and "after the sign-out" not in caplog.text


def test_a_token_from_before_a_sign_out_opens_nothing(either, ttyd):
    client, base, _ = either
    token = new_token(client, base)
    sign_out(client)
    with open_socket(client, base) as ws:
        ws.send_bytes(opening(token))
        assert ended_with(ws) == 1000
    assert ttyd.sockets == []
    with open_socket(client, base) as ws:      # who is still signed in opens a new one
        ws.send_bytes(opening(new_token(client, base)))
        assert ws.receive_bytes() == b"1bash (vm)"


def test_a_sign_out_before_the_opening_message_leaves_nothing_to_open(either, ttyd):
    client, base, _ = either
    token = new_token(client, base)
    with open_socket(client, base) as ws:
        sign_out(client)
        ws.send_bytes(opening(token))
        assert ended_with(ws) == 1000
    assert ttyd.sockets == []


def test_a_sign_out_while_the_other_machine_is_connecting_starts_no_command(either, ttyd, monkeypatch, caplog):
    client, base, kind = either
    real = VM.websocket

    async def signed_out_meanwhile(*args, **kwargs):
        far = await real(*args, **kwargs)
        client.app.state.signin_gate.close_terminals("sign-out")
        return far

    monkeypatch.setattr(VM, "websocket", signed_out_meanwhile)
    token = new_token(client, base)
    with caplog.at_level("INFO", logger="sala_web"):
        with open_socket(client, base) as ws:
            ws.send_bytes(opening(token))
            assert ended_with(ws) == 1000
    assert [s["got"] for s in ttyd.sockets] == [[]]
    [line] = lines(caplog, f"vm {kind} refused: time=")
    assert line.endswith(": sign-in ended")


def test_another_site_s_link_to_sign_out_leaves_the_linked_terminal_open(server, ttyd):
    token = token_of(server)
    with socket_of(server) as ws:
        ws.send_bytes(opening(token))
        ws.receive_bytes()
        sign_out(server, "cross-site")
        ws.send_bytes(b"0still typed")
        until(lambda: ttyd.sockets[0]["got"][-1] == b"0still typed")


# ---------------------------------------------------------------- the page's scripts, in node


def node(script: str) -> dict:
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# a page whose focus, visibility and drawn frame the test sets, and a clipboard that keeps what it was asked
BROWSER = """
const wrote = [];
let reads = 0, focused = true, visible = "visible", rects = 1, active = null;
const clipboard = { writeText: async (t) => { wrote.push(t); }, write: async (d) => { wrote.push(d); },
  readText: async () => { reads++; return "secret"; }, read: async () => { reads++; return ["secret"]; } };
Object.defineProperty(globalThis, "navigator", { value: { clipboard, platform: "Linux" }, configurable: true });
const front = () => { focused = true; visible = "visible"; rects = 1; };
const away = { unfocused: () => { focused = false; }, hidden: () => { visible = "hidden"; },
  closed: () => { rects = 0; } };
"""


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_served_page_reads_no_clipboard_and_writes_it_only_in_front():
    guard = VT.CLIPBOARD_GUARD.decode().removeprefix("<script>").removesuffix("</script>")
    got = node(BROWSER + """
const ran = [];
globalThis.window = { frameElement: { getClientRects: () => ({ length: rects }) } };
globalThis.document = { get visibilityState() { return visible; }, hasFocus: () => focused,
  execCommand: (name) => { ran.push(name); return true; } };
""" + guard + """
(async () => {
  const out = { read: [await navigator.clipboard.readText(), await navigator.clipboard.read()] };
  await navigator.clipboard.writeText("front");
  out.front = [document.execCommand("copy"), document.execCommand("paste")];
  for (const [name, leave] of Object.entries(away)) {
    front(); leave();
    const said = await navigator.clipboard.writeText(name).then(() => "wrote", () => "refused");
    out[name] = [said, document.execCommand("copy")];
  }
  console.log(JSON.stringify({ ...out, wrote, ran, reads }));
})();
""")
    assert got == {"read": ["", []], "front": [True, False], "unfocused": ["refused", False],
                   "hidden": ["refused", False], "closed": ["refused", False], "wrote": ["front"], "ran": ["copy"],
                   "reads": 0}


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_a_linked_terminal_sets_the_clipboard_only_in_front_and_takes_the_key_row_s_keys():
    got = node(BROWSER + """
const typed = [];
globalThis.window = globalThis;
window.isSecureContext = true;
globalThis.document = { baseURI: "https://page.test/", querySelector: () => null,
  get activeElement() { return active; },
  get visibilityState() { return visible; }, hasFocus: () => focused };
""" + (STATIC / "termclip.js").read_text() + """
const make = (data) => {
  let handler;
  const term = { parser: { registerOscHandler: (n, fn) => { handler = fn; } }, attachCustomKeyEventHandler() {},
    paste() {}, input: (d) => typed.push(d) };
  const frame = { isConnected: true, dataset: data, contentWindow: { term }, addEventListener() {},
    getClientRects: () => ({ length: rects }) };
  hookTerminalClipboard(frame);
  return { frame, osc: (text) => handler("c;" + text) };
};
const far = make({ vm: "vm-a" }), local = make({});
active = far.frame;
far.osc(btoa("front"));
far.osc("?");
for (const [name, leave] of Object.entries(away)) { front(); leave(); far.osc(btoa(name)); }
front(); active = null;
far.osc(btoa("elsewhere"));
local.osc(btoa("local"));      // a terminal of this machine is as it was
for (const key of ["Up", "C-c", "Escape", "Tab", "Nothing"]) typeShellKey(far.frame, () => {}, key);
setTimeout(() => console.log(JSON.stringify({ wrote, reads, typed })), 20);
""")
    assert got == {"wrote": ["front", "local"], "reads": 0, "typed": ["\x1b[A", "\x03", "\x1b", "\t"]}


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_drawer_keeps_its_frame_only_for_the_machine_it_was_made_for():
    src = (STATIC / "app.js").read_text()
    start = src.index("async function ensureShellFrame() {")
    fn = src[start:src.index("\n}\n", start) + 3]
    got = node("""
const state = { shellHost: "", terminalUrl: "tty/?arg=" };
const shell = { open: true, seq: 0 };
let shown = null;
const shellHost = { querySelector: () => shown, replaceChildren: (f) => { shown = f; } };
const el = (tag, attrs) => ({ src: attrs.src, dataset: {}, contentWindow: { term: {} }, addEventListener() {} });
const apiFetch = async () => ({ ok: true, json: async () => ({ ok: true, created: false, session: "sala-shell" }) });
const vmShellBase = () => "vm-shell/?arg=";
const shellTitle = () => "", shellNote = () => {}, narrow = () => true, inTextField = () => false;
const hookTerminalClipboard = () => {}, hookTerminalFont = () => {}, hookShellTerminal = () => {};
const shellKeys = { hookCtrl() {} };
""" + fn + """
(async () => {
  const out = [];
  for (const host of ["", "vm-a", "vm-a", "", "vm-a", "vm-b"]) {
    state.shellHost = host;
    const before = shown;
    await ensureShellFrame();
    out.push([shown !== before, shown.src]);
  }
  console.log(JSON.stringify(out));
})();
""")
    local, far = "tty/?arg=sala-shell", "vm-shell/?arg="
    assert got == [[True, local], [True, far], [False, far], [True, local], [True, far], [True, far]]


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_drawer_opens_nothing_on_a_server_with_no_shell_of_its_own():
    src = (STATIC / "app.js").read_text()
    start = src.index("async function ensureShellFrame() {")
    fn = src[start:src.index("\n}\n", start) + 3]
    got = node("""
const state = { shellHost: "", noLocalShell: true };
const shell = { open: true, seq: 0 };
const shown = [], asked = [];
const shellHost = { querySelector: () => null, replaceChildren: (f) => { shown.push(f.text); } };
const el = (tag, attrs) => attrs;
const tl = (key) => key;
const apiFetch = async (url) => { asked.push(url); };
""" + fn + """
ensureShellFrame().then(() => console.log(JSON.stringify({ shown, asked })));
""")
    assert got == {"shown": ["app.shell.none"], "asked": []}


@pytest.mark.skipif(not NODE, reason="node is not installed")
@pytest.mark.parametrize("answer", ["null", "{ shellSession: 'sala-shell', noLocalShell: true }"],
                         ids=["no-config", "no-shell"])
def test_the_full_size_page_opens_nothing_without_a_shell_to_open(answer):
    src = (STATIC / "terminal.js").read_text()
    body = src[src.index("(async function () {"):]
    got = node("""
const answer = """ + answer + """;
const shown = [], asked = [];
const location = { search: "?arg=sala-shell" };
const document = { baseURI: "https://page.test/", getElementById: () => ({ append: (e) => shown.push(e.textContent) }),
  createElement: () => ({ style: {} }) };
const fetch = async (url) => { asked.push(url);
  if (!answer) throw new Error("no network");
  return { ok: true, json: async () => answer }; };
const tl = (key) => key;
""" + body + """
setTimeout(() => console.log(JSON.stringify({ shown, asked })), 20);
""")
    assert got == {"shown": ["app.shell.none"], "asked": ["api/config"]}


def test_a_linked_terminal_s_frame_is_never_let_read_the_clipboard():
    for name, frames in (("app.js", 2), ("terminal.js", 1)):      # the Terminal tab and the drawer; the full-size page
        src = (STATIC / name).read_text()
        assert src.count('far ? "clipboard-write" : "clipboard-read; clipboard-write"') == frames, name


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_terminal_tab_takes_the_full_terminal_only_where_it_is_switched_on_for_the_admin():
    src = (STATIC / "app.js").read_text()
    start = src.index("const vmTerminalUrl = (s) => {")
    fn = src[start:src.index("\n};\n", start) + 4]
    got = node("""
const state = { vmTerminalHosts: ["vm-a"] };
const root = { dataset: {} };
const document = { baseURI: "https://page.test/sessions/", documentElement: root };
const SalaHost = { bare: (s) => s.split("@")[0] };
const isSleeping = (s) => s.sleeping !== undefined;
""" + fn + """
const s = { host: "vm-a", pid: 2 ** 32 + 7, sessionId: "ab-1@vm-a" };
const out = { on: vmTerminalUrl(s), other: vmTerminalUrl({ ...s, host: "vm-b" }),
  asleep: vmTerminalUrl({ ...s, sleeping: "x" }), gone: vmTerminalUrl({ ...s, pid: 2 ** 32 }),
  unnamed: vmTerminalUrl({ ...s, sessionId: "" }) };
root.dataset.admin = "0";
out.member = vmTerminalUrl(s);
console.log(JSON.stringify(out));
""")
    assert got == {"on": "https://page.test/sessions/vm-term/vm-a/ab-1/", "other": "", "asleep": "", "gone": "",
                   "unnamed": "", "member": ""}


# ---------------------------------------------------------------- a server with no shell of its own

LINKED_ONLY = ("vm-hosts", "terminal-hosts", "peers-file")


def page_server(tmp_path, monkeypatch, certificate, case: str, sala: str) -> None:
    """The settings of a server whose own sala, when it has one, is at `sala`."""
    monkeypatch.setenv("HOME", str(tmp_path))      # spawn.resolve_cmd also looks in the home directory
    monkeypatch.setenv("SALA_WEB_SALA_CMD", sala)
    if case == "no-own-sessions":
        monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
    elif case == "shell-host":
        monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    elif case == "vm-hosts":
        monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    elif case == "terminal-hosts":
        monkeypatch.setenv("SALA_VM_TERMINAL_HOSTS", "vm-a")
    elif case == "peers-file":
        monkeypatch.setenv("SALA_PEERS_FILE", str(tmp_path / "peers.json"))


def ran(monkeypatch) -> list[list[str]]:
    """Every queued operation asked of sala; nothing runs."""
    asked: list[list[str]] = []

    async def run(argv, seconds):
        if "op" in argv:
            asked.append(argv)
        return 1, "", "no"

    monkeypatch.setattr(SP, "run", run)
    return asked


def sessions_here(client) -> list[tuple[int, str | None]]:
    """Both starts and a wake on this server: the status and the refusal's code."""
    spawn = client.post("/api/spawn", json={})
    start = client.post("/api/start", json={})
    wake = client.post("/api/wake", json={"name": "sleepy", "how": "button"})
    return [(r.status_code, r.json().get("code")) for r in (spawn, start, wake)]


def local_shell(client) -> list[int]:
    return [client.post("/api/shell/open", json={}).status_code,
            client.post("/api/shell/keys", json={"key": "Enter"}).status_code,
            client.post("/api/shell/keylog", json=[]).status_code,
            client.get("/api/tty-auth", headers={"x-forwarded-uri": "/tty/"}).status_code]


def proxy_asks(client, uri: str | None, **headers: str) -> int:
    """The proxy's question about the request for `uri`; None: it does not say."""
    said = {} if uri is None else {"x-forwarded-uri": uri}
    return client.get("/api/tty-auth", headers={**headers, **said}).status_code


PAGES = ["/", "/chat", "/api/sessions?host=x", OURS, "/vm-shell/ws", "/api/shell/tty", THEIRS, "/api/s/1/tty?sid=a",
         "/static/app.js", "/s/ada%40vm-a", "//chat", "/chat?next=/tty/", "/.well-known/assetlinks.json"]
TERMINALS = ["/tty", "/tty/", "/tty/ws", "/tty/?arg=shell", "/tty?arg=shell", "/TTY", "/Tty/ws", "/%74ty", "/t%54%79/",
             "/%2Ftty", "/%2ftty%2Fws", "/tty%2F", "//tty", "///tty//ws", "/./tty", "/chat/../tty", "/chat/%2e%2E/tty",
             "/tty/.", "/tty/..", "/tty.", "/tty%20", "/tty%3F", "/tty;x", "/ttyd", "/%2574ty", "/%00tty", "/%5Ctty",
             "\\tty", "tty", "*", "", "https://testserver/tty", "https://testserver/chat"]


@pytest.mark.parametrize("case", ["no-own-sessions", *LINKED_ONLY])
def test_a_page_server_refuses_the_proxy_only_its_terminal(tmp_path, monkeypatch, certificate, tmux, request, case):
    """A member's proxy asks before every request: a refusal of them all would shut the whole page."""
    page_server(tmp_path, monkeypatch, certificate, case, "no-such-sala-anywhere")
    here = request.getfixturevalue("here")
    assert {uri: proxy_asks(here, uri) for uri in PAGES} == dict.fromkeys(PAGES, 204)
    assert {uri: proxy_asks(here, uri, **{HEADER: OTHER}) for uri in PAGES} == dict.fromkeys(PAGES, 403)
    assert {uri: proxy_asks(here, uri) for uri in TERMINALS} == dict.fromkeys(TERMINALS, 403)
    assert proxy_asks(here, None) == 403
    twice = [("x-forwarded-uri", "/chat"), ("x-forwarded-uri", "/chat")]
    assert here.get("/api/tty-auth", headers=twice).status_code == 403


def test_a_screen_server_answers_for_the_sessions_machine_s_terminal(tmp_path, monkeypatch, tmux, request):
    """Its proxy asks before it passes /tty to the other machine: no ttyd of its own is reached."""
    monkeypatch.setenv("SALA_WEB_ROLE", "screen")
    monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
    here = request.getfixturevalue("here")
    assert proxy_asks(here, "/tty/") == 204
    assert proxy_asks(here, "/tty/", **{HEADER: OTHER}) == 403


@pytest.mark.parametrize("case", ["no-own-sessions", "shell-host", *LINKED_ONLY])
def test_a_page_server_gives_no_shell_of_its_own(tmp_path, monkeypatch, certificate, tmux, request, case):
    page_server(tmp_path, monkeypatch, certificate, case, "no-such-sala-anywhere")
    here = request.getfixturevalue("here")
    asked = ran(monkeypatch)
    assert local_shell(here) == [403, 403, 403, 403]
    assert sessions_here(here) == [(403, "noShell")] * 3 and asked == []
    assert ("ensure",) not in tmux and not any(a[0] == "send-keys" for a in tmux)   # its start made none
    assert here.get("/api/config").json()["noLocalShell"] is True


@pytest.mark.parametrize("linked_hosts", [True, False], ids=["linked", "alone"])
def test_a_machine_with_a_sala_keeps_its_own_shell(tmp_path, monkeypatch, certificate, tmux, request, linked_hosts):
    sala = tmp_path / "sala"
    sala.write_text("#!/bin/sh\n")
    sala.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(sala))
    if linked_hosts:
        linked_to(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
        monkeypatch.setattr(SL, "has_sala", HAS_SALA)
    here = request.getfixturevalue("here")
    assert local_shell(here) == [200, 200, 200, 204]
    assert proxy_asks(here, None) == 204
    # each reaches its handler: an empty form, an empty start, an awake name
    assert sessions_here(here) == [(400, None), (400, "refused"), (200, "awake")]
    assert "noLocalShell" not in here.get("/api/config").json()


@pytest.mark.parametrize("path", [SHELL, THEIRS, f"/api/s/{os.getpid()}/tty?sid={SID}"],
                         ids=["shell", "session", "text"])
def test_a_page_server_serves_no_terminal_of_its_own_to_a_peer(tmp_path, ttyd, tmux, switched_on, monkeypatch, path):
    monkeypatch.setenv("SALA_PEER_TERMINAL", "on")
    monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
    client = TestClient(make_app(tmp_path / "vm", [(SID, "words")]))
    closed(client, path, KEYED)
    assert ttyd.sockets == [] and tmux == []


def test_a_page_server_still_wakes_a_linked_machine_s_session(tmp_path, monkeypatch, certificate, request):
    hostile = Hostile(certificate)
    try:
        hostile.row = {"sleeping": "2026-01-01T00:00:00Z"}
        hostile.body = b'{"ok": true, "code": "awake", "name": "ada"}'
        linked_to(tmp_path, monkeypatch, certificate, vm_a=hostile.url)
        monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
        here = request.getfixturevalue("here")
        asked = ran(monkeypatch)
        r = here.post("/api/wake?host=vm-a", json={"name": "ada", "how": "button"})
        assert r.status_code == 200 and r.json()["code"] == "awake", r.text
        assert hostile.asked("/api/wake") and asked == []
    finally:
        hostile.srv.shutdown()
        hostile.srv.server_close()


@pytest.mark.parametrize("hosts, said, lines", [("vm-a", None, 1), ("vm-a", "1", 0), ("vm-a", "0", 0), ("", None, 0)],
                         ids=["forgotten", "page-server", "own-sessions", "no-linked-machine"])
def test_the_start_warns_when_nobody_said_whose_sessions_it_has(monkeypatch, tmux, request, caplog, hosts, said, lines):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", hosts)
    if said is None:
        monkeypatch.delenv("SALA_NO_OWN_SESSIONS", raising=False)
    else:
        monkeypatch.setenv("SALA_NO_OWN_SESSIONS", said)
    request.getfixturevalue("here")
    told = [r for r in caplog.records
            if r.levelname == "WARNING" and "SALA_NO_OWN_SESSIONS" in r.getMessage()]
    assert len(told) == lines
