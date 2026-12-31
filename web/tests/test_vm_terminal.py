"""A linked machine's full terminal (vmtty.py, ttyd.py): the page server's page, token and socket, and the session
machine's peer socket.

No tmux, no ttyd and no browser: tmux is a stand-in that records what it was asked, ttyd a small server on a unix socket
in a temp folder of its own, held under flock and removed when the test ends. What the page's scripts do is run in node."""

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
from sala_web import tmuxio as T
from sala_web import ttyd as TY
from sala_web import vmhosts as VM
from sala_web import vmtty as VT
from sala_web.app import STATIC
from test_front import configure, serving
from test_peers import (  # noqa: F401  (fixtures)
    ADDRESS,
    HEADER,
    KEYED,
    OTHER,
    PEER_KEY,
    certificate,
    clean,
    here,
    make_app,
)

SHELL = "/api/shell/tty"
ORIGIN = {"origin": "https://testserver"}
NOWHERE = "https://127.0.0.1:1"
PAGE = b"<!DOCTYPE html><html><head><title>ttyd - Terminal</title></head><body><script>page()</script></body></html>"
NODE = shutil.which("node")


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


@pytest.fixture
def tmux(monkeypatch):
    """Every tmux call, in order; nothing runs."""
    asked: list[tuple] = []

    async def ensure(settings):
        asked.append(("ensure",))
        return True

    async def run_tmux(settings, *args, **kwargs):
        asked.append(args)
        return ""

    monkeypatch.setattr(T, "ensure_shell_session", ensure)
    monkeypatch.setattr(T, "run_tmux", run_tmux)
    return asked


@pytest.fixture(autouse=True)
def unset(monkeypatch):
    for name in ("SALA_PEER_SHELL", "SALA_SHELL_HOST", "SALA_NO_OWN_SESSIONS", "SALA_SHELL_SESSION"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def switched_on(tmp_path, monkeypatch):
    """The settings of a session machine that serves its shell to the linked page's admin."""
    (tmp_path / "vm-peer.key").write_text(PEER_KEY + "\n")
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "vm-peer.key"))
    for name in ("SALA_PEER_CHAT", "SALA_PEER_SHELL", "SALA_PEER_SEND"):
        monkeypatch.setenv(name, "on")
    monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", ADDRESS)


@pytest.fixture
def vm_side(tmp_path, ttyd, tmux, switched_on):
    return TestClient(make_app(tmp_path / "vm", []))


def opening(token: str = "theirs") -> bytes:
    return json.dumps({"AuthToken": token, "columns": 80, "rows": 24}).encode()


def closed(client, path: str, headers: dict) -> int:
    """The code a socket that is not to be had is closed with."""
    with pytest.raises(WebSocketDisconnect) as caught:
        with client.websocket_connect(path, headers=headers) as ws:
            ws.receive_bytes()
    return caught.value.code


def lines(caplog, start: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(start)]


# ---------------------------------------------------------------- the session machine


def test_the_peer_socket_is_relayed_to_this_machine_s_own_ttyd(vm_side, ttyd, tmux, caplog):
    with caplog.at_level("INFO", logger="sala_web"):
        with vm_side.websocket_connect(SHELL + "?arg=theirs", headers=KEYED) as ws:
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
    assert tmux == made * 2
    for word in ("peer shell opened: time=", "peer shell closed: time="):
        [line] = lines(caplog, word)
        assert " host=" in line and ADDRESS in line
    assert "quiet words" not in caplog.text


def test_with_sending_off_nothing_typed_goes_on_and_the_rest_does(vm_side, ttyd, monkeypatch):
    monkeypatch.delenv("SALA_PEER_SEND")
    with vm_side.websocket_connect(SHELL, headers=KEYED) as ws:
        ws.send_bytes(opening())
        ws.receive_bytes()
        for message in (b"0not typed", b'1{"columns":90,"rows":20}', b"2", b"3"):
            ws.send_bytes(message)
        until(lambda: len(ttyd.sockets[0]["got"]) == 4)
    assert [m[:1] for m in ttyd.sockets[0]["got"]] == [b"{", b"1", b"2", b"3"]


def test_the_shell_s_end_closes_the_socket_for_good(vm_side):
    with vm_side.websocket_connect(SHELL, headers=KEYED) as ws:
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
    with vm_side.websocket_connect(SHELL, headers=KEYED) as ws:
        ws.send_bytes(first)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_bytes()
    assert ttyd.sockets[0]["got"] == []


@pytest.mark.parametrize("message", [b"{}", b"4", b"1not json", b"2more"])
def test_a_message_that_is_none_of_ttyd_s_ends_the_terminal(vm_side, ttyd, message):
    with vm_side.websocket_connect(SHELL, headers=KEYED) as ws:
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
    with vm_side.websocket_connect(SHELL, headers=KEYED) as ws:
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
    with vm_side.websocket_connect(SHELL, headers=KEYED) as ws:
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
    with serving(make_app(tmp_path / "vm", []), certificate) as url:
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
    return client.websocket_connect("/vm-shell/ws?arg=", headers=ORIGIN, subprotocols=["tty"])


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
    configure(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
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
    configure(tmp_path, monkeypatch, certificate, vm_a=NOWHERE, vm_b=NOWHERE)
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    asked = []

    async def refused(peer, target, *, user, **kwargs):
        asked.append((peer.label, target, user))
        raise VM.Failed("refused")

    monkeypatch.setattr(VM, "websocket", refused)
    token = token_of(here)
    with here.websocket_connect("/vm-shell/ws?host=vm-b&arg=vm-b", headers=ORIGIN) as ws:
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
    configure(tmp_path, monkeypatch, certificate, vm_a=NOWHERE)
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
    configure(tmp_path, monkeypatch, certificate, vm_a="https://192.0.2.1:1" if case == "not-loopback" else NOWHERE)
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


def test_the_page_is_told_of_the_shell_s_host_only_when_one_is_set(here, monkeypatch):
    plain = here.get("/api/config").json()
    assert "shellHost" not in plain and "noOwnSessions" not in plain
    monkeypatch.setenv("SALA_SHELL_HOST", "vm-a")
    monkeypatch.setenv("SALA_NO_OWN_SESSIONS", "1")
    told = here.get("/api/config").json()
    assert told["shellHost"] == "vm-a" and told["noOwnSessions"] is True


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
const away = { unfocused: () => { focused = false; }, hidden: () => { visible = "hidden"; }, closed: () => { rects = 0; } };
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
    out[name] = [await navigator.clipboard.writeText(name).then(() => "wrote", () => "refused"), document.execCommand("copy")];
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
globalThis.document = { baseURI: "https://page.test/", querySelector: () => null, get activeElement() { return active; },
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


def test_a_linked_terminal_s_frame_is_never_let_read_the_clipboard():
    for name in ("app.js", "terminal.js"):
        src = (STATIC / name).read_text()
        assert 'far ? "clipboard-write" : "clipboard-read; clipboard-write"' in src, name
