"""A picture and a file attached on the page to another machine's chat, in headless Chromium against two real apps: the
bytes are stored on that machine alone, and its pictures draw back through this one. All values are invented."""

from __future__ import annotations

import base64
import json
import os
import time

import pytest

from helpers_outbox_send import Pane
from helpers_serve import serve_app
from sala_web import tmuxio as T
from sala_web import transcript as TR
from test_front import configure, serving
from test_peers import ADDRESS, CWD, SID, certificate, clean, make_app  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhWpkWQAAAABJRU5ErkJggg==")


@pytest.fixture
def two_pages(tmp_path, monkeypatch, certificate, browser):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    pane = Pane()

    async def pane_pid(_s, _pane):
        return os.getpid()

    async def capture(_s, _pane):
        return pane.screen()

    async def paste(_s, _pane, text):
        pane.draft += text

    async def send_enter(_s, _pane):
        if pane.draft:
            pane.submitted.append(pane.draft)
            pane.draft = ""

    async def clear_box(_s, _pane):
        pane.draft = ""
        return True, ""

    for fake in (pane_pid, capture, paste, send_enter, clear_box):
        monkeypatch.setattr(T, fake.__name__, fake)
    there = make_app(tmp_path / "vm", [(SID, "words on the other machine")])
    front = make_app(tmp_path / "front", [])
    with serving(there, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        server, thread, port = serve_app(front)
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        state = front.state.settings.state_dir
        state.mkdir(parents=True, exist_ok=True)
        (state / "prefs.json").write_text(json.dumps({"v3Advanced": True}))
        try:
            yield browser, f"http://127.0.0.1:{port}", there, front, pane, tmp_path
        finally:
            front.state.shutting_down.set()
            server.should_exit = True
            thread.join(timeout=10)


def stored(app) -> dict[str, bytes]:
    top = app.state.settings.uploads_dir
    return {p.name: p.read_bytes() for p in top.rglob("*") if p.is_file()} if top.exists() else {}


def attach(browser, name: str, kind: str, raw: bytes) -> None:
    browser.evaluate(f"""(() => {{
      const raw = Uint8Array.from(atob("{base64.b64encode(raw).decode()}"), (c) => c.charCodeAt(0));
      const input = document.querySelector('.compose-row input[type=file]');
      const dt = new DataTransfer();
      dt.items.add(new File([raw], "{name}", {{ type: "{kind}" }}));
      input.files = dt.files;
      input.dispatchEvent(new Event('change'));
    }})()""")


def test_a_picture_and_a_file_reach_the_other_machine_alone(two_pages):
    browser, url, there, front, pane, tmp_path = two_pages
    browser.open(url + "/s/ada@vm-a")
    browser.wait_ready()
    until(browser, "document.querySelector('#chat').textContent.includes('words on the other machine')")
    attach(browser, "dot.png", "image/png", PNG)
    attach(browser, "notes.txt", "text/plain", b"a few notes")
    until(browser, "document.querySelectorAll('#chips > *').length === 2 && !document.querySelector('#send').disabled")
    until(browser, "!document.querySelector('#chips .uploading, #chips .err, #chips .error')")
    end = time.monotonic() + 20
    while len(stored(there)) < 2 and time.monotonic() < end:
        time.sleep(0.2)
    assert sorted(stored(there).values()) == sorted([PNG, b"a few notes"]), browser.evaluate("document.body.innerText")
    assert stored(front) == {}
    browser.evaluate("document.querySelector('#send').click()")
    end = time.monotonic() + 40
    while not pane.submitted and time.monotonic() < end:
        time.sleep(0.2)
    assert pane.submitted, browser.evaluate("document.body.innerText.slice(-1500)")
    assert all(name in pane.submitted[0] for name in stored(there))
    log = there.state.settings.claude_dir / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"
    with log.open("a") as f:
        image = {"type": "base64", "media_type": "image/png", "data": base64.b64encode(PNG).decode()}
        content = [{"type": "text", "text": pane.submitted[0]}, {"type": "image", "source": image}]
        f.write(json.dumps({"type": "user", "uuid": "22222222-2222-3333-4444-555555555555",
                            "timestamp": "2026-01-01T00:01:00Z",
                            "message": {"role": "user", "content": content}}) + "\n")
    pictures = "[...document.querySelectorAll('#chat img')].filter((i) => i.src.includes('api/image/'))"
    until(browser, f"{pictures}.some((i) => i.complete && i.naturalWidth === 1)")
    assert until(browser, f"{pictures}.every((i) => i.src.includes('host=vm-a'))")
    # a file over the page's one-request size goes up in pieces
    big = 33 * 1024 * 1024
    browser.evaluate(f"""(() => {{
      const input = document.querySelector('.compose-row input[type=file]');
      const dt = new DataTransfer();
      dt.items.add(new File([new Uint8Array({big})], "big.bin"));
      input.files = dt.files;
      input.dispatchEvent(new Event('change'));
    }})()""")
    end = time.monotonic() + 60
    while big not in map(len, stored(there).values()) and time.monotonic() < end:
        time.sleep(0.5)
    assert big in map(len, stored(there).values()), browser.evaluate("document.body.innerText.slice(-1500)")
    assert stored(front) == {}
    # a direct send into a box that holds text offers Replace, which the other machine then does, once
    pane.draft = "half typed"
    sent = len(pane.submitted)
    browser.evaluate("""(() => {
      const p = { id: 999, session: 'ada@vm-a', text: 'again please', images: [], status: 'sending',
                  sentAt: Date.now() };
      state.pending.push(p); redrawPending(p); placeBubble(p.node); deliver(p);
    })()""")
    until(browser, "!!document.querySelector('#chat .replace-btn')")
    assert len(pane.submitted) == sent
    browser.evaluate("document.querySelector('#chat .replace-btn').click()")
    end = time.monotonic() + 30
    while len(pane.submitted) == sent and time.monotonic() < end:
        time.sleep(0.2)
    assert pane.submitted[sent:] == ["again please"]
