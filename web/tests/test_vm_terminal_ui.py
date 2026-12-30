"""The Terminal tab of another machine's session in headless Chromium: ttyd's own page and xterm.js, against two real
apps, this machine's ttyd (for the page) and a tmux client on the other machine. Typing and pasting work as on a local
session's tab, and there is no second box to type into. Private tmux servers; all values are invented. Skipped without
ttyd."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import pytest

from helpers_board_items_ui import wait_for
from helpers_serve import serve_app
from test_farterm import SHOWS_KEYS, end_tmux, pane_text, respawn, tmux, vm, wait  # noqa: F401  (the other machine)
from test_peers import ADDRESS, HEADER, certificate, clean, make_app  # noqa: F401  (fixtures)
from ttyd_harness import CTRL, SHIFT, press

FRAME = "document.querySelector('#terminal-pane iframe')"
TERM = f"{FRAME}?.contentWindow?.term"
ROWS = (f"(() => {{ const t = {TERM}; return t ? Array.from({{ length: t.buffer.active.length }}, "
        "(_, i) => t.buffer.active.getLine(i)?.translateToString(true) || '').join('\\n') : ''; })()")


@pytest.fixture
def ttyd():
    """This machine's ttyd on a unix socket of its own, for its page alone; the socket."""
    if not shutil.which("ttyd"):
        pytest.skip("ttyd is not installed")
    with tempfile.TemporaryDirectory(prefix="sala-ttyd-") as top:      # a unix socket's path must be short
        lock = os.open(top, os.O_RDONLY)
        fcntl.flock(lock, fcntl.LOCK_SH)
        sock = Path(top) / "ttyd.sock"
        proc = subprocess.Popen(["ttyd", "-i", str(sock), "-b", "/tty", "true"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait(sock.exists, "ttyd did not listen")
            yield sock
        finally:
            proc.terminate()      # the process started here
            proc.wait(timeout=10)
            os.close(lock)


@pytest.fixture
def mine(tmp_path, monkeypatch, vm, ttyd, browser):
    """This machine, with a tmux session of the same name and the prefix C-a, served to the browser as its owner."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    sock = f"sala-mine-{os.getpid()}"
    server = thread = app = None
    try:
        tmux(sock, "new-session", "-d", "-s", "ada", "-x", "80", "-y", "24", "cat", "-u")
        tmux(sock, "set", "-g", "prefix", "C-a")
        app = make_app(tmp_path / "here", [])
        app.state.settings.tmux_socket_name = sock
        app.state.settings.ttyd_socket = ttyd
        server, thread, port = serve_app(app)
        url = f"http://127.0.0.1:{port}"
        urllib.request.urlopen(urllib.request.Request(
            url + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT",
            headers={"Content-Type": "application/json", HEADER: ADDRESS}), timeout=10).read()
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.call("Browser.grantPermissions",
                     {"origin": url, "permissions": ["clipboardReadWrite", "clipboardSanitizedWrite"]})
        browser.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        yield url, sock
    finally:
        if server:
            app.state.shutting_down.set()
            server.should_exit = True
            thread.join(timeout=10)
        end_tmux(sock)


def open_tab(browser, url: str, drawn: str) -> None:
    """The VM session's Terminal tab, once it shows `drawn` and the app's clipboard hook is on it."""
    browser.open(f"{url}/s/ada%40vm-a")
    browser.wait_ready()
    assert wait_for(browser, "!!(state.current && state.current.host === 'vm-a')")
    browser.evaluate("document.querySelector('.tab[data-tab=terminal]').click()")
    assert wait_for(browser, f"({ROWS}).includes({json.dumps(drawn)})", 30), browser.evaluate(ROWS)
    assert wait_for(browser, f"typeof {TERM}._core._customKeyEventHandler === 'function'")
    browser.evaluate(f"{FRAME}.focus(); {TERM}.focus()")


def test_the_vm_tab_is_the_real_terminal_with_no_second_box(mine, vm, browser):
    url, here_sock = mine
    _vm_url, _pid, there = vm
    tmux(there, "send-keys", "-t", "=ada:", "-l", "written over there")
    browser.width = 1280
    open_tab(browser, url, "written over there")
    assert browser.evaluate("document.querySelectorAll('#terminal-pane iframe').length") == 1
    assert browser.evaluate(f"{FRAME}.getAttribute('src')").startswith("api/vmtty/vm-a/")
    boxes = browser.evaluate(f"Array.from({FRAME}.contentDocument.querySelectorAll('input, textarea, "
                             "[contenteditable]'), (e) => e.className)")
    assert boxes == ["xterm-helper-textarea"]
    assert browser.evaluate("document.querySelectorAll('#terminal-pane input, #terminal-pane textarea').length") == 0
    assert wait_for(browser, f"String({TERM}.options.fontFamily).includes('D2Coding')")
    browser.send("Input.insertText", {"text": " and typed from here"})
    wait(lambda: "written over there and typed from here" in pane_text(there), "typing did not arrive")
    assert "typed from here" not in tmux(here_sock, "capture-pane", "-p", "-t", "=ada:")
    assert "SECRET-ELSEWHERE" not in browser.evaluate(ROWS)


def test_paste_works_by_ctrl_v_shift_insert_and_the_system_s_paste(mine, vm, browser, tmp_path):
    url, _here_sock = mine
    _vm_url, _pid, there = vm
    respawn(tmp_path, there, SHOWS_KEYS)
    browser.width = 1280
    open_tab(browser, url, "ready")

    def arrived(text: str) -> None:
        wait(lambda: f"^[[200~{text}^[[201~" in pane_text(there), f"{text}: {pane_text(there)!r}")

    browser.evaluate("navigator.clipboard.writeText('by-ctrl-v')")
    press(browser, "v", "KeyV", 86, CTRL, commands=["paste"])
    arrived("by-ctrl-v")
    browser.evaluate("navigator.clipboard.writeText('by-shift-insert')")
    press(browser, "Insert", "Insert", 45, SHIFT, commands=["paste"])
    arrived("by-shift-insert")
    # a long press's "Paste" on a phone: the system hands a paste event to xterm's textarea
    browser.evaluate(f"""(() => {{ const w = {FRAME}.contentWindow, data = new w.DataTransfer();
        data.setData('text/plain', 'by-long-press');
        w.document.querySelector('.xterm-helper-textarea').dispatchEvent(
          new w.ClipboardEvent('paste', {{ clipboardData: data, bubbles: true, cancelable: true }})); }})()""")
    arrived("by-long-press")
    assert "^V" not in pane_text(there)
