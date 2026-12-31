"""A question or permission prompt of a session in a VM, on this machine's session page: the card with its buttons, at
desktop and phone width, and a press answering it in the VM's pane. Two real apps over TLS, the VM's pane in a real tmux
server of the test's own, headless Chromium. All values are invented."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

import pytest

from conftest import advanced_on
from helpers_window_screens import AUTO_MODE_PLAIN, AUTO_TITLE
from helpers_serve import serve_app
from sala_web import sessions as S
from sala_web import transcript as TR
from test_front import configure, serving
from test_peers import ADDRESS, CWD, OTHER, SID, certificate, clean, make_app  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER

SOCKET = f"sala-vmq-{os.getpid()}"
AWAY = "ada@vm-a"
# draws the screen file, again whenever it changes, and notes every byte typed
PANE = """
import os, select, sys, tty
screen, keys, shown = sys.argv[1], sys.argv[2], None
tty.setraw(0)
while True:
    text = open(screen).read()
    if text != shown:
        shown = text
        os.write(1, b"\\x1b[2J\\x1b[H" + text.replace("\\n", "\\r\\n").encode())
    if select.select([0], [], [], 0.1)[0]:
        got = os.read(0, 64)
        open(keys, "ab").write(got)
        if got in (b"1", b"2", b"\\x1b"):
            open(screen, "w").write("answered\\n")
"""


def question(command: str) -> str:
    rule = "─" * 60
    return (f"● Working\n\n{rule}\n Bash command\n\n   {command}\n\n Do you want to proceed?\n"
            " ❯ 1. Yes\n   2. No\n\n Esc to cancel · Tab to amend\n")


class VmPane:
    def __init__(self, top):
        self.screen, self.keys = top / "screen", top / "keys"
        self.keys.write_bytes(b"")

    def show(self, text: str) -> None:
        new = self.screen.with_suffix(".new")
        new.write_text(text)
        new.replace(self.screen)

    def typed(self) -> bytes:
        return self.keys.read_bytes()


def tmux(*args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    return subprocess.run(["tmux", "-L", SOCKET, "-f", "/dev/null", *args], env=env, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def vm_question(tmp_path, monkeypatch, certificate, browser):
    """(browser, this machine's url, the VM's pane): a session that waits on a permission question in the VM."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.delenv("TMUX", raising=False)
    pane = VmPane(tmp_path)
    pane.show(question("rm -r ./scratch-one"))
    with tempfile.TemporaryDirectory(prefix="vmq-") as sockets:
        monkeypatch.setenv("TMUX_TMPDIR", sockets)
        tmux("new-session", "-d", "-x", "100", "-y", "40", "-s", "ada", sys.executable, "-c", PANE,
             str(pane.screen), str(pane.keys))
        try:
            pane_id, pid = tmux("display-message", "-p", "-t", "ada", "#{pane_id} #{pane_pid}").split()
            there = make_app(tmp_path / "vm", [])
            there.state.settings.tmux_socket_name = SOCKET
            claude = there.state.settings.claude_dir
            (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
                {"pid": int(pid), "sessionId": SID, "name": "ada", "cwd": CWD, "status": "waiting",
                 "tmux": f"ada:@0.{pane_id}", "procStart": S.proc_start(int(pid))}))
            project = claude / "projects" / TR.project_slug(CWD)
            project.mkdir(parents=True, exist_ok=True)
            (project / f"{SID}.jsonl").write_text(json.dumps(
                {"type": "user", "uuid": "u1", "timestamp": "2026-01-01T00:00:00Z",
                 "message": {"role": "user", "content": "clean the scratch folder"}}) + "\n")
            here = make_app(tmp_path / "here", [])
            advanced_on({"settings": here.state.settings})   # outside it "/s/<name>@<host>" leads to the chat
            with serving(there, certificate) as vm_url:
                configure(tmp_path, monkeypatch, certificate, vm_a=vm_url)
                server, thread, port = serve_app(here)
                browser.send("Network.enable")
                browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
                try:
                    yield browser, f"http://127.0.0.1:{port}", pane
                finally:
                    browser.send("Network.setExtraHTTPHeaders", {"headers": {}})
                    here.state.shutting_down.set()
                    server.should_exit = True
                    thread.join(timeout=10)
        finally:
            tmux("kill-server")


CARD = "document.querySelector('.q-card')"
BUTTONS = "[...document.querySelectorAll('.q-card button')].map((b) => b.textContent)"
# every button of the card is inside the window and is what a press at its middle would reach
PRESSABLE = """[...document.querySelectorAll('.q-card button')].every((b) => {
  b.scrollIntoView({ block: 'nearest' });
  const r = b.getBoundingClientRect(), at = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  return r.left >= 0 && r.right <= innerWidth && b.contains(at);
})"""


def open_card(browser, url: str, command: str) -> None:
    browser.open(f"{url}/s/{AWAY.replace('@', '%40')}")
    browser.wait_ready()
    until(browser, f"!!{CARD} && {CARD}.textContent.includes('{command}')")


def post(browser, body: dict) -> list:
    """The card's own request, as the page makes it: [status, the answer]."""
    return json.loads(browser.evaluate(
        "(async () => { const r = await fetch(`api/s/${state.current.pid}/dialog`, { method: 'POST',"
        f" headers: {{ 'Content-Type': 'application/json' }}, body: JSON.stringify({json.dumps(body)}) }});"
        " return JSON.stringify([r.status, await r.json().catch(() => ({}))]); })()"))


def wait_typed(pane: VmPane, want: bytes) -> None:
    end = time.monotonic() + 20
    while pane.typed() != want and time.monotonic() < end:
        time.sleep(0.1)
    time.sleep(1)   # and nothing after it
    assert pane.typed() == want


@pytest.mark.parametrize("width", [1280, 390], ids=["desktop", "phone"])
def test_a_press_on_the_card_answers_in_the_vm(vm_question, width):
    browser, url, pane = vm_question
    browser.width = width
    open_card(browser, url, "scratch-one")
    labels = browser.evaluate(BUTTONS)
    assert labels[:2] == ["Yes", "No"] and len(labels) == 3, labels
    assert browser.evaluate(PRESSABLE)
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert pane.typed() == b""   # reading the card typed nothing
    browser.evaluate(f"{CARD}.querySelector('button.q-opt').click()")
    wait_typed(pane, b"1")
    until(browser, f"!{CARD}")


def test_a_digit_from_the_composer_answers_the_shown_question_in_the_vm(vm_question):
    browser, url, pane = vm_question
    open_card(browser, url, "scratch-one")
    browser.evaluate("document.querySelector('#input').focus(); ''")
    browser.send("Input.insertText", {"text": "1"})   # typed: the words are tied to the question on screen now
    browser.evaluate("send(); ''")
    wait_typed(pane, b"1")
    until(browser, "getText() === ''")


def test_a_question_that_changed_is_not_answered(vm_question):
    browser, url, pane = vm_question
    open_card(browser, url, "scratch-one")
    old = json.loads(browser.evaluate("JSON.stringify(SalaQuestionCard.standing())"))["text"]
    pane.show(question("rm -r ./scratch-two"))
    time.sleep(1)
    status, got = post(browser, {"expect": old, "key": "1"})
    assert (status, got.get("changed")) == (409, True), got
    assert pane.typed() == b""
    until(browser, f"!!{CARD} && {CARD}.textContent.includes('scratch-two')")   # the card follows the pane


@pytest.mark.parametrize("who", [OTHER, ""], ids=["another-account", "not-signed-in"])
def test_only_the_owner_reads_or_answers(vm_question, who):
    browser, url, pane = vm_question
    open_card(browser, url, "scratch-one")
    old = json.loads(browser.evaluate("JSON.stringify(SalaQuestionCard.standing())"))["text"]
    browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: who} if who else {}})
    for answer in ({"key": "1"}, {"text": "go on"}):
        status, got = post(browser, {"expect": old, **answer})
        assert status == 403, got
    time.sleep(1)
    assert pane.typed() == b""


@pytest.mark.parametrize("how", ["button", "composer"])
def test_a_window_with_no_numbers_is_closed_in_the_vm(vm_question, how):
    browser, url, pane = vm_question
    pane.show(AUTO_MODE_PLAIN)
    open_card(browser, url, AUTO_TITLE)
    assert browser.evaluate(BUTTONS) == ["Close window (Esc)"]
    assert pane.typed() == b""
    if how == "button":
        browser.evaluate(f"{CARD}.querySelector('button').click()")
    else:
        browser.evaluate("document.querySelector('#input').focus(); ''")
        browser.send("Input.insertText", {"text": "esc"})
        browser.evaluate("send(); ''")
    wait_typed(pane, b"\x1b")
    until(browser, f"!{CARD}")
