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
    until(browser, f"{SENT}.includes('hello from hereSent.')")
    assert fake.posted == [("/api/s/7/send", {"text": "hello from here", "sessionId": SID})]
    # the address opens it again, with Advanced on or off, and leaving it puts this machine's composer back
    browser.open(url + "/s/peer:" + KEY_)
    browser.wait_ready()
    until(browser, "document.querySelector('#chat').textContent.includes('a question from there')")


def talk(*messages, uuid_from=0, **extra):
    return {
        "session": {"sessionId": SID},
        "before": 0,
        "start": True,
        "messages": [
            {"role": role, "uuid": f"m-{uuid_from + i}", "blocks": [{"kind": "text", "text": text}]}
            for i, (role, text) in enumerate(messages)
        ],
        **extra,
    }


def opened(browser, url, shows: str):
    browser.open(url + "/s/peer:" + KEY_)
    browser.wait_ready()
    until(browser, f"document.querySelector('#chat').textContent.includes('{shows}')")
    until(browser, "!!document.querySelector('#peer-text')")


def press_enter(browser, text: str):
    browser.evaluate(
        f"(() => {{ const b = document.querySelector('#peer-text'); b.value = '{text}';"
        " b.dispatchEvent(new Event('input'));"
        " b.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true})); })()"
    )


SENT = "[...document.querySelectorAll('#chat .msg.pending')].map((n) => n.textContent).join('|')"


def test_a_sent_line_stands_at_once_and_gives_way_to_the_conversation_s_copy(page):
    browser, url, fake = page
    fake.doc("/api/s/7/transcript", talk(("user", "first"), ("assistant", "one")))
    opened(browser, url, "one")
    press_enter(browser, "and then")
    until(browser, f"{SENT}.includes('and thenSent.')")
    assert browser.evaluate("document.querySelector('#peer-text').value") == ""
    assert [p[1]["text"] for p in fake.posted] == ["and then"]
    answer = "**bold** `x<y` [there](http://127.0.0.1:9/) <b>raw</b>\n\n- item"
    said = talk(("user", "first"), ("assistant", "one"), ("user", "and then"), ("assistant", answer))
    fake.doc("/api/s/7/transcript", said)
    until(browser, "!document.querySelector('#chat .msg.pending') && !!document.querySelector('#chat .md strong')")
    md = "document.querySelector('#chat .md:has(strong)')"
    assert browser.evaluate(f"{md}.querySelector('code').textContent") == "x<y"
    assert browser.evaluate(f"{md}.querySelector('li').textContent") == "item"
    assert browser.evaluate(f"{md}.textContent.includes('[there](http://127.0.0.1:9/) <b>raw</b>')")
    assert browser.evaluate("!document.querySelector('#chat a, #chat b, #chat img')")


def test_a_refused_line_says_why_and_is_sent_again_on_retry(page):
    browser, url, fake = page
    fake.doc("/api/s/7/transcript", talk(("assistant", "one")))
    fake.answers["/api/s/7/send"] = (409, {}, b'{"ok": false, "why": "dialog"}')
    opened(browser, url, "one")
    press_enter(browser, "go on")
    until(browser, f"{SENT}.includes('the session is asking a question')")
    del fake.answers["/api/s/7/send"]
    browser.evaluate("document.querySelector('#chat .peer-retry').click()")
    until(browser, f"{SENT}.includes('go onSent.')")
    assert len(fake.posted) == 2


def test_a_draft_stays_and_a_machine_that_stops_answering_is_said_until_it_is_back(page):
    browser, url, fake = page
    good = talk(("assistant", "one"))
    fake.doc("/api/s/7/transcript", good)
    opened(browser, url, "one")
    browser.evaluate(
        "(() => { const b = document.querySelector('#peer-text'); b.value = 'half a thought';"
        " b.dispatchEvent(new Event('input')); })()"
    )
    opened(browser, url, "one")
    assert browser.evaluate("document.querySelector('#peer-text').value") == "half a thought"
    fake.answers["/api/s/7/transcript"] = (500, {}, b"{}")
    until(browser, "document.querySelector('#chat').textContent.includes('not answering')")
    assert browser.evaluate("document.querySelector('#chat').textContent.includes('one')")
    fake.doc("/api/s/7/transcript", talk(("assistant", "one"), ("assistant", "two")))
    browser.evaluate("window.dispatchEvent(new Event('online'))")
    until(browser, "document.querySelector('#chat').textContent.includes('two')")
    assert browser.evaluate("!document.querySelector('#chat').textContent.includes('not answering')")


def test_older_messages_stay_while_new_answers_keep_arriving(page):
    browser, url, fake = page
    newest = talk(("assistant", "recent"), uuid_from=10, before=5, start=False)
    fake.doc("/api/s/7/transcript", newest)
    opened(browser, url, "recent")
    fake.doc("/api/s/7/transcript", talk(("assistant", "long ago")))
    browser.evaluate("document.querySelector('.peer-older').click()")
    until(browser, "document.querySelector('#chat').textContent.includes('long ago')")
    fake.doc("/api/s/7/transcript", talk(("assistant", "recent"), ("assistant", "newer"), uuid_from=10))
    until(browser, "document.querySelector('#chat').textContent.includes('newer')")
    text = browser.evaluate("document.querySelector('#chat').textContent")
    assert text.index("long ago") < text.index("recent") < text.index("newer")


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
    until(browser, f"{SENT}.includes('[notes.txt]') && {SENT}.includes('[Image]Sent.')")
    assert [p for p, _ in fake.posted] == ["/api/upload?name=notes.txt", "/api/upload", "/api/s/7/send"]
    assert fake.posted[1][1].startswith(b"\x89PNG")
    assert fake.posted[2][1] == {"text": "", "sessionId": SID, "uploads": [ref, name]}
    said = talk(("user", "a question from there"), ("user", "[Image #1]"))
    fake.doc("/api/s/7/transcript", said)
    until(browser, "!document.querySelector('#chat .msg.pending')")
