"""The chat view at a proxy's own root, in a headless Chromium (routes_pages.py, static/address.js; the server's side: test_chat_at_root.py).

A small front stands where the board's proxy does: GET /chat and /s/<ref> go to the app as they are, and everything under /sessions/ goes to it with the
prefix stripped, both with the trusted key, X-Forwarded-Prefix: /sessions and X-Forwarded-Chat-Root: 1; any other path is a 404 (and is listed). The page is loaded at /chat:
  - the chat renders, and every asset and fetch it makes (api/chat among them) was asked for under /sessions/ and answered;
  - the address stays /chat, the Overview is /sessions/overview, and Chat from there is /chat again; a session's view is /s/<ref>.
Without the root pages' mode (the base at "./" as before) the assets of /chat would be asked for at /static/..., outside the front."""

from __future__ import annotations

import time

import pytest

import conftest
from conftest import NAME

KEY = "fake-key-for-tests-0004"
AT = "location.pathname + location.search"
# the chat view is drawn: its page class (the session's thread has no turn of the owner's here, so no message is waited for) and its strip
CHAT_VIEW = "document.body.classList.contains('chat-session') && !!document.querySelector('#chat-strip')"


@pytest.fixture
def fronted(monkeypatch, tmp_path):
    """Puts the app `served` starts behind the front; the lists are what was asked for outside /sessions/ and /chat, /s/, and the paths under /sessions/ answered 200."""
    (tmp_path / "proxy-key").write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "proxy-key"))
    seen = {"outside": [], "ok": []}
    real = conftest.create_app

    def create(settings):
        app = real(settings)
        extra = [(b"x-stackshot-proxy-key", KEY.encode()), (b"x-forwarded-prefix", b"/sessions"), (b"x-forwarded-chat-root", b"1")]

        async def front(scope, receive, send):
            if scope["type"] != "http":
                return await app(scope, receive, send)
            path = scope["path"]
            if path.startswith("/sessions/"):
                inner = dict(scope, path=path[len("/sessions"):], raw_path=scope["raw_path"][len("/sessions"):])
            elif path == "/chat" or path.startswith("/s/"):
                inner = dict(scope)
            else:
                if path != "/favicon.ico":
                    seen["outside"].append(path)
                await send({"type": "http.response.start", "status": 404, "headers": []})
                return await send({"type": "http.response.body", "body": b""})
            inner["headers"] = [h for h in scope["headers"] if h[0] not in (b"x-stackshot-proxy-key", b"x-forwarded-prefix", b"x-forwarded-chat-root")] + extra

            async def wrapped(message):
                if message["type"] == "http.response.start" and message["status"] == 200:
                    seen["ok"].append(path)
                await send(message)
            await app(inner, receive, wrapped)
        return front

    monkeypatch.setattr(conftest, "create_app", create)
    return seen


def until(browser, expr: str, timeout: float = 30.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if browser.evaluate(expr):
                return
        except RuntimeError:
            pass
        time.sleep(0.1)
    raise AssertionError(f"not within {timeout:.0f} s: {expr}")


def test_the_chat_page_at_the_root_loads_its_assets_and_data_under_the_prefix(fronted, served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    browser.send("Page.enable")
    browser.open(f"{served['url']}/chat")
    browser.wait_ready(CHAT_VIEW)
    until(browser, "!!performance.getEntriesByType('resource').find((e) => /\\/sessions\\/api\\/chat/.test(e.name))")
    assert browser.evaluate(AT) == "/chat"
    assert browser.evaluate("document.baseURI").endswith("/sessions/")
    assert "/sessions/api/chat" in fronted["ok"] and "/sessions/static/app.js" in fronted["ok"], fronted["ok"]
    assert fronted["outside"] == [], "everything but the two root pages was asked for under /sessions/"

    # the Overview is under the prefix, and Chat from there is the root's /chat
    browser.evaluate("go('#sessions', { push: true }); ''")
    until(browser, f"location.pathname === '/sessions/overview' && document.body.classList.contains('overview-open')")
    browser.evaluate("go('#chat', { push: true }); ''")
    until(browser, "location.pathname === '/chat'")
    browser.wait_ready(CHAT_VIEW)

    # a reload on each address shows the same view
    browser.reload(CHAT_VIEW)
    assert browser.evaluate(AT) == "/chat"
    assert fronted["outside"] == []
