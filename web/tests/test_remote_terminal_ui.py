"""The Terminal tab of another machine's session, in headless Chromium against two real apps: its pane is seen, and a
line typed here arrives there and nowhere on this machine. Private tmux servers and `cat`; all values are invented."""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

from helpers_board_items_ui import wait_for
from sala_web import sessions as S
from helpers_serve import serve_app
from test_farterm import tmux, vm  # noqa: F401  (the other machine)
from test_peers import ADDRESS, HEADER, SID, certificate, clean, make_app  # noqa: F401  (fixtures)


@pytest.fixture
def mine(tmp_path, monkeypatch, vm, browser):
    """This machine, with a tmux session of the same name, served to the browser as its owner."""
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    sock = f"sala-mine-{os.getpid()}"
    server = thread = app = None
    try:
        tmux(sock, "new-session", "-d", "-s", "ada", "-x", "80", "-y", "24", "cat", "-u")
        app = make_app(tmp_path / "here", [])
        app.state.settings.tmux_socket_name = sock
        server, thread, port = serve_app(app)
        url = f"http://127.0.0.1:{port}"
        urllib.request.urlopen(urllib.request.Request(
            url + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT",
            headers={"Content-Type": "application/json", HEADER: ADDRESS}), timeout=10).read()
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        yield url, sock
    finally:
        if server:
            app.state.shutting_down.set()
            server.should_exit = True
            thread.join(timeout=10)
        with contextlib.suppress(subprocess.CalledProcessError):
            tmux(sock, "kill-server")
        Path(f"/tmp/tmux-{os.getuid()}/{sock}").unlink(missing_ok=True)


def test_the_remote_chat_s_terminal_shows_its_pane_and_types_there_only(mine, vm, browser):
    url, here_sock = mine
    _vm_url, _pid, there_sock = vm
    tmux(there_sock, "send-keys", "-t", "=ada:", "-l", "written over there")
    browser.width = 1280
    browser.open(f"{url}/s/ada%40vm-a")
    browser.wait_ready()
    assert wait_for(browser, "!!(state.current && state.current.host === 'vm-a')")
    browser.evaluate("document.querySelector('.tab[data-tab=terminal]').click()")
    frame = "document.querySelector('#terminal-pane iframe')"
    screen = f"{frame}?.contentDocument?.querySelector('#screen')?.textContent || ''"
    assert wait_for(browser, f"({screen}).includes('written over there')")
    box = f"{frame}.contentDocument.querySelector('#keys')"
    assert wait_for(browser, f"!{box}.disabled")
    browser.evaluate(f"{frame}.focus(); {box}.focus()")
    browser.send("Input.insertText", {"text": " and typed from here"})
    for kind in ("keyDown", "keyUp"):
        browser.send("Input.dispatchKeyEvent",
                     {"type": kind, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13})
    line = "written over there and typed from here"
    # cat prints the line again once Enter has arrived
    assert wait_for(browser, f"({screen}).split({line!r}).length > 2")
    time.sleep(0.5)
    assert tmux(there_sock, "capture-pane", "-p", "-t", "=ada:").count(line) == 2
    assert "typed from here" not in tmux(here_sock, "capture-pane", "-p", "-t", "=ada:")
    assert "SECRET-ELSEWHERE" not in browser.evaluate(screen)


def test_a_long_paste_arrives_whole_and_in_order(mine, vm, browser, tmp_path):
    url, _here_sock = mine
    _vm_url, _pid, there_sock = vm
    got = tmp_path / "got"
    tmux(there_sock, "respawn-pane", "-k", "-t", "=ada:", "sh", "-c", f"stty raw -echo; echo ready; exec cat > {got}")
    pid = int(tmux(there_sock, "display", "-p", "-t", "=ada:", "#{pane_pid}"))
    pane = tmux(there_sock, "display", "-p", "-t", "=ada:", "#{pane_id}")
    (tmp_path / "vm" / "claude" / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": SID, "name": "ada", "cwd": "/srv/demo", "status": "idle",
         "tmux": f"ada:@0.{pane}", "procStart": S.proc_start(pid)}))
    browser.open(f"{url}/static/remote-terminal.html?host=vm-a&pid={pid}&sid={SID}")
    box = "document.querySelector('#keys')"
    assert wait_for(browser, f"!!{box} && !{box}.disabled && "
                             "document.querySelector('#screen').textContent.includes('ready')")
    # over the size of one frame and the burst allowed, with a surrogate pair on every odd offset
    text = "a" + "\U0001F600" * 3000 + "".join(f"{i:05d}." for i in range(1500))
    browser.evaluate(f"{box}.focus()")
    browser.send("Input.insertText", {"text": text})
    browser.send("Input.insertText", {"text": "END"})
    want = (text + "END").encode()
    for _ in range(300):
        if got.exists() and len(got.read_bytes()) >= len(want):
            break
        assert not browser.evaluate(f"{box}.disabled"), "the terminal closed"
        time.sleep(0.1)
    assert got.read_bytes() == want
