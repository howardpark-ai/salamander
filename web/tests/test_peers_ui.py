"""Another machine's sessions on the page (static/peers.js), in headless Chromium: the row, its conversation as plain
text, and the send box. All
values are invented."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_serve import serve_app
from test_peers import ADDRESS, KEY_, SID, a_row, certificate, clean, fake, make_app, peers_file, rows_doc  # noqa: F401
from test_signin_gate import HEADER

HOSTILE = '<img src=x onerror="window.pwned=1"> ![p](http://127.0.0.1:9/p.png) [link](javascript:window.pwned=1)'


@pytest.fixture
def page(tmp_path, monkeypatch, certificate, fake, browser):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    peers_file(tmp_path, monkeypatch, fake.url, certificate[0])
    fake.doc("/api/sessions", rows_doc(a_row(name="far-away")))
    fake.doc(
        "/api/s/7/transcript",
        {
            "session": {"sessionId": SID},
            "before": 0,
            "start": True,
            "messages": [
                {"role": "user", "blocks": [{"kind": "text", "text": "a question from there"}]},
                {"role": "assistant", "blocks": [{"kind": "text", "text": HOSTILE}]},
            ],
        },
    )
    app = make_app(tmp_path / "here", [])
    server, thread, port = serve_app(app)
    url = f"http://127.0.0.1:{port}"
    urllib.request.urlopen(
        urllib.request.Request(
            url + "/api/prefs",
            data=json.dumps({"v3Advanced": True}).encode(),
            method="PUT",
            headers={"Content-Type": "application/json", HEADER: ADDRESS},
        ),
        timeout=10,
    ).read()
    browser.send("Network.enable")
    browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
    try:
        yield browser, url, fake
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)


def until(browser, expression: str, seconds: float = 40.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if got := browser.evaluate(expression):
            return got
        time.sleep(0.2)
    pytest.fail(f"never true: {expression}\n{browser.evaluate('document.body.innerText.slice(0, 2000)')}")


def test_a_row_opens_its_conversation_as_plain_text_and_types_into_it(page):
    browser, url, fake = page
    browser.open(url + "/overview")
    browser.wait_ready()
    row = "r.textContent.includes('far-away') && r.querySelector('.sp-peer')"
    until(browser, f"[...document.querySelectorAll('#sp-table tbody tr')].some((r) => {row})")
    browser.evaluate("[...document.querySelectorAll('#sp-table a')].find((a) => a.textContent === 'far-away').click()")
    until(browser, "document.querySelector('#chat').textContent.includes('a question from there')")
    assert browser.evaluate("document.querySelector('#chat').textContent.includes('<img src=x')")
    assert browser.evaluate("!document.querySelector('#chat img, #chat a') && !window.pwned")
    editor = "document.querySelector('#composer .cm-editor')"
    hidden = f"getComputedStyle({editor}.closest('#composer > *')).display === 'none'"
    assert browser.evaluate(f"{editor} === null || {hidden}")
    until(browser, "!!document.querySelector('#peer-text')")
    browser.evaluate(
        "document.querySelector('#peer-text').value = 'hello from here'; document.querySelector('#peer-send').click()"
    )
    until(browser, "document.querySelector('#peer-text').value === ''")
    assert fake.posted == [("/api/s/7/send", {"text": "hello from here", "sessionId": SID})]
    # the address opens it again, with Advanced on or off, and leaving it puts this machine's composer back
    browser.open(url + "/s/peer:" + KEY_)
    browser.wait_ready()
    until(browser, "document.querySelector('#chat').textContent.includes('a question from there')")


def test_a_file_and_a_picture_are_attached_and_sent_from_the_box(page, tmp_path):
    browser, url, fake = page
    name = "a" * 32 + ".png"
    ref = "b" * 32 + "/notes.txt"
    fake.answers["/api/upload"] = (200, {}, json.dumps({"ok": True, "name": name}).encode())
    fake.answers["/api/upload?name=notes.txt"] = (200, {}, json.dumps({"ok": True, "name": ref}).encode())
    browser.open(url + "/s/peer:" + KEY_)
    browser.wait_ready()
    until(browser, "!!document.querySelector('.peer-row .attach-btn')")
    pick = (
        "(async () => {{ const c = document.createElement('canvas'); c.width = c.height = 8;"
        " const blob = await new Promise((r) => c.toBlob(r, {type!r}));"
        " const d = new DataTransfer(); d.items.add(new File([blob], {file!r}, {{type: {type!r}}}));"
        " const i = document.querySelector('.peer-row input[type=file]'); i.files = d.files;"
        " i.dispatchEvent(new Event('change')); }})()"
    )
    browser.evaluate(pick.format(type="text/plain", file="notes.txt"))
    until(browser, "!!document.querySelector('.peer-band .chip.file:not(.uploading):not(.failed)')")
    browser.evaluate(pick.format(type="image/png", file="shot.png"))
    sendable = "!document.querySelector('#peer-send').disabled"
    until(browser, "!!document.querySelector('.peer-band .chip:not(.uploading) img') && " + sendable)
    browser.evaluate("document.querySelector('#peer-send').click()")
    until(browser, "!document.querySelector('.peer-band .chip')")
    assert [p for p, _ in fake.posted] == ["/api/upload?name=notes.txt", "/api/upload", "/api/s/7/send"]
    assert fake.posted[1][1].startswith(b"\x89PNG")
    assert fake.posted[2][1] == {"text": "", "sessionId": SID, "uploads": [ref, name]}
