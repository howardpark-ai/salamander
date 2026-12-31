"""One session's terminal on another machine (farterm.py, relayed by front.py): its own pane's text and typing into it,
nothing else. A private tmux server and `cat` as the session's program; all values are invented."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest
import wsproto
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import farterm as FT
from sala_web import sessions as S
from sala_web import tmuxio as T
from sala_web import vmhosts as VM
from sala_web.app import create_app
from sala_web.config import Settings
from test_front import configure, serving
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

ORIGIN = {"origin": "https://testserver"}


def tmux(sock: str, *args: str) -> str:
    return subprocess.run(["tmux", "-L", sock, "-f", "/dev/null", *args], check=True, capture_output=True,
                          text=True).stdout.strip()


@pytest.fixture
def vm(tmp_path, monkeypatch, certificate):
    """A machine whose session "ada" runs `cat` in a pane, beside another tmux session; its url, pid and socket."""
    sock = f"sala-farterm-{os.getpid()}"
    try:
        tmux(sock, "new-session", "-d", "-s", "ada", "-x", "80", "-y", "24", "cat", "-u")
        tmux(sock, "new-session", "-d", "-s", "other", "echo SECRET-ELSEWHERE; sleep 60")
        pid = int(tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_pid}"))
        pane = tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_id}")
        claude = tmp_path / "vm" / "claude"
        (claude / "sessions").mkdir(parents=True)
        (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": SID, "name": "ada", "cwd": "/srv/demo", "status": "idle",
             "tmux": f"ada:@0.{pane}", "procStart": S.proc_start(pid)}))
        app = create_app(Settings(socket=tmp_path / "vm.sock", state_dir=tmp_path / "vm" / "state", claude_dir=claude,
                                  sala_state_dir=tmp_path / "vm" / "sala", tmux_socket_name=sock,
                                  roles_cmd=["false"]))
        with serving(app, certificate) as url:
            configure(tmp_path, monkeypatch, certificate, vm_a=url)
            yield url, pid, sock
    finally:
        with contextlib.suppress(subprocess.CalledProcessError):
            tmux(sock, "kill-server")
        Path(f"/tmp/tmux-{os.getuid()}/{sock}").unlink(missing_ok=True)


def path(pid: int) -> str:
    return f"/api/s/{pid}/tty?host=vm-a&sid={SID}"


def until(ws, word: str) -> dict:
    for _ in range(40):
        got = ws.receive_json()
        if word in got["screen"]:
            return got
    pytest.fail(word)


def test_the_session_s_pane_is_seen_and_typed_into_and_nothing_else(vm, here, monkeypatch):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    _url, pid, sock = vm
    with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
        ws.send_json({"keys": "\x02s"})     # tmux's own keys reach the program as bytes, not tmux
        ws.send_json({"keys": "hello there\r"})
        got = until(ws, "hello there")
        assert got["input"] is True and "SECRET-ELSEWHERE" not in got["screen"] and "\x1b" not in got["screen"]
    assert tmux(sock, "list-windows", "-t", "=ada", "-F", "#{window_index}") == "0"


def test_with_the_switch_off_it_is_read_only(vm, here, monkeypatch):
    monkeypatch.delenv("SALA_PEER_SEND", raising=False)
    _url, pid, sock = vm
    tmux(sock, "send-keys", "-t", "=ada:", "-l", "shown")
    with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
        assert until(ws, "shown")["input"] is False
        ws.send_json({"keys": "not typed"})
        time.sleep(1)
    assert "not typed" not in tmux(sock, "capture-pane", "-p", "-t", "=ada:")


def test_an_open_terminal_closes_once_its_key_only_reads(vm, here, monkeypatch, tmp_path):
    url, pid, sock = vm
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setattr(FT, "GUARD_S", 0.0)
    with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
        ws.receive_json()
        monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", os.environ["SALA_PEER_KEY_FILE"])  # one secret, both files
        with pytest.raises(WebSocketDisconnect):
            for n in range(200):
                tmux(sock, "send-keys", "-t", "=ada:", "-l", str(n))
                ws.receive_json()


@pytest.mark.parametrize("headers", [{}, {"origin": "https://evil.test"}, {**ORIGIN, HEADER: OTHER}],
                         ids=["no-origin", "another-site", "another-member"])
def test_only_the_owner_s_own_page_opens_it(vm, here, headers):
    with pytest.raises(WebSocketDisconnect):
        with here.websocket_connect(path(vm[1]), headers=headers) as ws:
            ws.receive_json()


def test_only_a_session_s_own_pid_has_a_terminal(vm, here):
    with pytest.raises(WebSocketDisconnect):
        with here.websocket_connect(path(os.getpid()), headers=ORIGIN) as ws:
            ws.receive_json()


def test_the_other_machine_itself_refuses_another_member_and_takes_no_local_one(vm, here, monkeypatch):
    url, pid, _sock = vm
    [peer] = VM.hosts()

    async def opened(user: str) -> bool:
        try:
            sock = await VM.websocket(peer, f"/api/s/{pid}/tty?sid={SID}", user=user)
        except VM.Failed:
            return False
        sock.close()
        return True

    assert asyncio.run(opened(ADDRESS)) is True
    assert asyncio.run(opened(OTHER)) is False
    with pytest.raises(WebSocketDisconnect):      # without the peer key the route serves nobody
        with TestClient(here.app).websocket_connect(f"/api/s/{pid}/tty?sid={SID}", headers={HEADER: ADDRESS}) as ws:
            ws.receive_json()


def test_only_the_two_known_fields_come_back(tmp_path, monkeypatch, certificate, here):
    configure(tmp_path, monkeypatch, certificate, vm_a="https://127.0.0.1:1")
    frames = [json.dumps({"screen": "plain", "html": "<script>x()</script>"}), "<script>not json</script>"]

    class Far:
        async def receive(self, limit):
            return frames.pop(0) if frames else None

        async def send(self, text):
            pass

        def close(self):
            pass

    async def opened(*args, **kwargs):
        return Far()

    monkeypatch.setattr(VM, "websocket", opened)
    with here.websocket_connect(path(1), headers=ORIGIN) as ws:
        assert ws.receive_json() == {"screen": "plain", "input": False}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_the_terminal_page_is_this_machine_s_own(here):
    page = here.get("/static/remote-terminal.html")
    assert page.status_code == 200 and "remote-terminal.js" in page.text
    assert page.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert "innerHTML" not in here.get("/static/remote-terminal.js").text


def test_every_key_reaches_the_pane_as_on_this_machine(vm, here, monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    _url, _pid, sock = vm
    tmux(sock, "respawn-pane", "-k", "-t", "=ada:", "sh", "-c", "stty raw -echo; echo ready; exec cat -v")
    pid = int(tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_pid}"))
    pane = tmux(sock, "display", "-p", "-t", "=ada:", "#{pane_id}")
    (tmp_path / "vm" / "claude" / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": SID, "name": "ada", "cwd": "/srv/demo", "status": "idle",
         "tmux": f"ada:@0.{pane}", "procStart": S.proc_start(pid)}))
    with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
        until(ws, "ready")
        ws.send_json({"keys": "\x1a\x1c\x03!"})
        until(ws, "^Z^\\^C!")


@pytest.mark.parametrize("name", ["sala-server", "claude-rc"])
def test_there_is_no_terminal_into_a_session_that_runs_sala(vm, here, name):
    _url, pid, sock = vm
    with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
        assert "screen" in ws.receive_json()
    tmux(sock, "rename-session", "-t", "=ada", name)
    with pytest.raises(WebSocketDisconnect):
        with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
            ws.receive_json()


def test_open_and_close_are_logged_and_no_typed_text(vm, here, monkeypatch, caplog):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    _url, pid, _sock = vm
    with caplog.at_level("INFO", logger="sala_web"):
        with here.websocket_connect(path(pid), headers=ORIGIN) as ws:
            ws.send_json({"keys": "quiet words"})
            until(ws, "quiet words")
            ws.close()
            for _ in range(100):
                if "peer terminal closed" in caplog.text:
                    break
                time.sleep(0.05)
    for word in ("peer terminal opened: time=", "peer terminal closed: time="):
        [line] = [r.getMessage() for r in caplog.records if r.getMessage().startswith(word)]
        assert f"pid={pid} session={SID}" in line
    assert "quiet words" not in caplog.text


def test_typing_too_fast_closes_the_socket(vm, here, monkeypatch):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    with here.websocket_connect(path(vm[1]), headers=ORIGIN) as ws:
        ws.send_json({"keys": "first"})
        until(ws, "first")
        for _ in range(200):
            ws.send_json({"keys": "a"})
        with pytest.raises(WebSocketDisconnect):
            for _ in range(100):
                ws.receive_json()


def test_another_conversation_at_the_same_pid_is_not_reached(vm, here):
    for sid in ("", "&sid=00000000-0000-0000-0000-000000000000"):
        with pytest.raises(WebSocketDisconnect):
            with here.websocket_connect(f"/api/s/{vm[1]}/tty?host=vm-a{sid}", headers=ORIGIN) as ws:
                ws.receive_json()


def test_a_host_that_pings_without_reading_is_dropped_not_buffered_for():
    class Transport:
        held = 0

        def get_write_buffer_size(self):
            return self.held

    class Writer:
        transport = Transport()

        def write(self, data):
            self.transport.held += len(data)

    class Reader:
        async def read(self, n):
            return b"\x89\x7d" + b"p" * 125      # one ping after another

    conn = wsproto.Connection(wsproto.ConnectionType.CLIENT)
    sock = VM.Socket(Reader(), Writer(), conn)

    async def run() -> None:
        with pytest.raises(VM.Failed):
            await asyncio.wait_for(sock.receive(1000), 5)

    asyncio.run(run())
    assert Writer.transport.held < 2 * VM.Socket.UNSENT_MAX


def test_a_scope_that_cancels_a_closing_socket_still_knows_its_own_cancel():
    async def run() -> bool:
        with anyio.CancelScope() as scope:
            task = asyncio.create_task(asyncio.sleep(60))
            await asyncio.sleep(0)      # it is waiting, as a socket's tasks are
            asyncio.get_running_loop().call_soon(scope.cancel)      # lands while stop() waits for it
            await FT.stop([task])
        return scope.cancelled_caught

    assert asyncio.run(run()) is True


SHELL = "/api/shell/tty"


@pytest.fixture
def shell_vm(tmp_path, monkeypatch):
    """A VM that serves its shell to the linked page's admin, with no tmux: one pane, what is typed into it kept, and
    how often the session was asked for. Its client and that stand-in."""
    (tmp_path / "vm-peer.key").write_text(PEER_KEY + "\n")
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "vm-peer.key"))
    for name in ("SALA_PEER_CHAT", "SALA_PEER_SHELL", "SALA_PEER_SEND"):
        monkeypatch.setenv(name, "on")
    monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", ADDRESS)
    fake = SimpleNamespace(typed=b"", made=0)

    async def ensure(settings):
        fake.made += 1
        return True

    async def run_tmux(settings, *args, **kwargs):
        if args[0] == "list-panes":
            return "%7\n"
        if args[0] == "capture-pane":
            return "$ "
        if args[0] == "send-keys":
            fake.typed += bytes(int(h, 16) for h in args[4:])
        return ""

    monkeypatch.setattr(T, "ensure_shell_session", ensure)
    monkeypatch.setattr(T, "run_tmux", run_tmux)
    return TestClient(make_app(tmp_path / "vm", [])), fake


def test_the_shell_is_made_seen_and_typed_into_and_the_log_holds_no_key(shell_vm, caplog):
    client, fake = shell_vm
    with caplog.at_level("INFO", logger="sala_web"):
        with client.websocket_connect(SHELL, headers=KEYED) as ws:
            assert ws.receive_json() == {"screen": "$ ", "input": True}
            ws.send_json({"keys": "quiet words\r"})
            for _ in range(100):
                if fake.typed:
                    break
                time.sleep(0.05)
    assert fake.typed == b"quiet words\r" and fake.made == 1
    for word in ("peer terminal opened: time=", "peer terminal closed: time="):
        [line] = [r.getMessage() for r in caplog.records if r.getMessage().startswith(word)]
        assert " shell host=" in line
    assert "quiet words" not in caplog.text


def test_with_sending_off_the_shell_is_read_only(shell_vm, monkeypatch):
    client, fake = shell_vm
    monkeypatch.delenv("SALA_PEER_SEND")
    with client.websocket_connect(SHELL, headers=KEYED) as ws:
        assert ws.receive_json()["input"] is False
        ws.send_json({"keys": "not typed"})
        time.sleep(0.5)
    assert fake.typed == b""


@pytest.mark.parametrize("setting,value", [
    ("SALA_PEER_SHELL", None), ("SALA_PEER_CHAT", None), ("SALA_PEER_ADMIN_EMAIL", None),
    ("SALA_PEER_ADMIN_EMAIL", OTHER), ("SALA_PEER_KEY_FILE", None),
])
def test_a_switch_or_the_key_missing_refuses_the_shell_and_makes_none(shell_vm, monkeypatch, setting, value):
    client, fake = shell_vm
    if value is None:
        monkeypatch.delenv(setting)
    else:
        monkeypatch.setenv(setting, value)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(SHELL, headers=KEYED) as ws:
            ws.receive_json()
    assert fake.made == 0


def test_the_read_only_key_and_a_request_with_no_key_get_no_shell(shell_vm, monkeypatch, tmp_path):
    client, fake = shell_vm
    for headers in ({}, {k: v for k, v in KEYED.items() if k != "X-Sala-Peer-Key"}):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(SHELL, headers=headers) as ws:
                ws.receive_json()
    monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", str(tmp_path / "vm-peer.key"))  # one secret, both files
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(SHELL, headers=KEYED) as ws:
            ws.receive_json()
    assert fake.made == 0


@pytest.mark.parametrize("setting", ["SALA_PEER_SHELL", "SALA_PEER_CHAT", "SALA_PEER_ADMIN_EMAIL",
                                     "SALA_PEER_KEY_FILE"])
def test_an_open_shell_closes_once_a_switch_or_the_key_is_gone(shell_vm, monkeypatch, setting):
    client, _fake = shell_vm
    monkeypatch.setattr(FT, "GUARD_S", 0.0)
    with client.websocket_connect(SHELL, headers=KEYED) as ws:
        ws.receive_json()
        monkeypatch.delenv(setting)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


@pytest.mark.parametrize("setting", ["SALA_PEER_SHELL", "SALA_PEER_KEY_FILE"])
def test_nothing_is_typed_after_a_switch_or_the_key_is_gone_before_the_next_guard(shell_vm, monkeypatch, setting):
    client, fake = shell_vm
    monkeypatch.setattr(FT, "GUARD_S", 3600.0)
    with client.websocket_connect(SHELL, headers=KEYED) as ws:
        ws.receive_json()
        monkeypatch.delenv(setting)
        ws.send_json({"keys": "not typed"})
        time.sleep(0.5)
    assert fake.typed == b""


def test_a_shell_session_named_like_one_that_runs_sala_is_not_served(shell_vm, monkeypatch):
    client, fake = shell_vm
    monkeypatch.setattr(FT, "SHELL_SESSION", "sala-server")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(SHELL, headers=KEYED) as ws:
            ws.receive_json()
    assert fake.made == 0
