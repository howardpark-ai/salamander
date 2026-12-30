"""/chat stays /chat when the chat session runs on another machine and the page and the data come from two servers, in
headless Chromium against two real apps. The server that draws the page was not told where the chat runs
(SALA_CHAT_HOST), so it names the session "ada"; the one that answers api/ lists it as "ada@vm-a". All values are
invented."""

from __future__ import annotations

import asyncio
import json
import re
import time

import pytest

from conftest import transcript_line
from helpers_serve import serve_app
from test_chat_host import AWAY, FAR, NAME, apps  # noqa: F401  (the fixture)
from test_peers import ADDRESS, SID, certificate, clean  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER

TYPED = "a line typed into the session over there"
APP = " salaapp/0.5.2"
CHAT_DELAY_S = 1.5   # api/chat answers late, as from a far busy machine: the page has opened its address by then
TOLD = re.compile(rb'data-chat-session="([^"@]*)@[^"]*"')
HERE_SAVED = f"#s={NAME}%40vm-a"
PAGES = ("/", "/chat", "/overview")   # pages the page server draws (split.py); /s/ and /api/ are the data server's
# every address the page writes, in order
ADDRESSES = """(() => { window.__addresses = [];
  for (const name of ['pushState', 'replaceState']) {
    const real = History.prototype[name];
    History.prototype[name] = function (...a) { real.apply(this, a); window.__addresses.push(location.pathname); };
  } })()"""


class PageServerApart:
    """`app`, but the pages a page server draws (PAGES) name the chat session with no machine, as a server does that was
    not told where the chat runs."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/api/chat":
            await asyncio.sleep(CHAT_DELAY_S)
        if scope["type"] != "http" or scope["path"] not in PAGES:
            return await self.app(scope, receive, send)
        drop = (b"accept-encoding", b"if-none-match", b"if-modified-since")   # the whole body, readable
        sent = []

        async def keep(message):
            sent.append(message)

        await self.app(dict(scope, headers=[(k, v) for k, v in scope["headers"] if k not in drop]), receive, keep)
        start, body = sent[0], TOLD.sub(rb'data-chat-session="\1"', b"".join(m.get("body", b"") for m in sent[1:]))
        headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
        await send({**start, "headers": [*headers, (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


@pytest.fixture
def page(apps, browser):
    """(the browser, signed in as the owner; the one address in front of the two servers; the data server's app)"""
    here = apps[0]
    server, thread, port = serve_app(PageServerApart(here))
    try:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.send("Page.enable")
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": ADDRESSES})
        yield browser, f"http://127.0.0.1:{port}", here
    finally:
        here.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)


def advanced(here, on: bool) -> None:
    prefs = here.state.settings.state_dir / "prefs.json"
    prefs.parent.mkdir(parents=True, exist_ok=True)
    prefs.write_text(json.dumps({"v3Advanced": on}))


def data_server_not_told(apps, monkeypatch, tmp_path) -> None:
    """The data server was not told where the chat runs either; it has the session on record as released to vm-a.
    The session's transcript over there gets a line its owner typed, which the session's view draws."""
    [transcript] = apps[1].state.settings.claude_dir.glob(f"projects/*/{SID}.jsonl")
    with transcript.open("a") as f:
        f.write(transcript_line("user", [{"type": "text", "text": TYPED}], "u2", human=True))
    monkeypatch.delenv("SALA_CHAT_HOST")
    peers = tmp_path / "peers.json"
    doc = json.loads(peers.read_text())
    doc["peers"][0]["released"] = [NAME]
    peers.write_text(json.dumps(doc))
    never = tmp_path / "never-start"
    never.write_text(NAME + "\n")
    monkeypatch.setenv("SALA_NEVER_START_FILE", str(never))


def launch(browser, url: str, path: str, app: bool = False, saved: str = "") -> None:
    """Open `path`; `app`: in the Android app; `saved`: the last view an earlier visit left in this browser."""
    if app:
        agent = browser.evaluate("navigator.userAgent") + APP
        browser.send("Emulation.setUserAgentOverride", {"userAgent": agent})
    if saved:
        browser.send("Page.navigate", {"url": url + "/api/page-version"})   # a document of this origin with no script
        until(browser, "location.pathname === '/api/page-version' && document.readyState === 'complete'")
        browser.evaluate(f"localStorage.setItem('salaweb.lastView3', {json.dumps(saved)}); ''")
    browser.open(url + path)
    browser.wait_ready()


def stayed_on_chat(browser) -> None:
    """The page has opened the chat session, and every address it wrote, also after the chat and the sessions were read
    again, is /chat (or the root it was launched on)."""
    until(browser, "typeof loadChatMarks === 'function' && (!!state.current || location.pathname.startsWith('/s/') || "
                   "document.body.classList.contains('overview-open'))")
    browser.evaluate("loadChatMarks().then(() => refreshSessions()).then(() => '')")
    time.sleep(2)   # what a late answer, or the app's Back stack (300 ms after the load), would still write
    at, written, shown, told = json.loads(browser.evaluate(
        "JSON.stringify([location.pathname, window.__addresses, state.current && state.current.name, "
        "document.querySelector('script[data-chat-session]').getAttribute('data-chat-session')])"))
    assert told == NAME, "the page was drawn by a server that names the session with no machine"
    assert at == "/chat" and set(written) <= {"/", "/chat"}, (at, written)
    assert shown == AWAY, (shown, written)


def drawn(browser, words: str) -> None:
    until(browser, f"document.querySelector('#chat').textContent.includes({json.dumps(words)})")
    assert browser.evaluate("!document.querySelector('.ref-page') && location.pathname === '/chat'")


def chat_view(browser) -> None:
    """The chat session's own view, its thread read from the machine it runs on."""
    drawn(browser, FAR)
    assert browser.evaluate("document.body.classList.contains('chat-session')")


@pytest.mark.parametrize("app", [False, True], ids=["browser", "app"])
@pytest.mark.parametrize("path", ["/", "/chat"])
def test_a_launch_with_advanced_on_stays_on_chat(page, path, app):
    browser, url, here = page
    advanced(here, True)
    launch(browser, url, path, app=app)
    stayed_on_chat(browser)
    chat_view(browser)


@pytest.mark.parametrize("app", [False, True], ids=["browser", "app"])
@pytest.mark.parametrize("path", ["/", "/chat"])
def test_a_data_server_not_told_where_the_chat_runs_stays_on_chat(page, apps, monkeypatch, tmp_path, path, app):
    """Neither the page nor api/chat names the machine: api/resolve does, and /chat shows the session there."""
    browser, url, here = page
    data_server_not_told(apps, monkeypatch, tmp_path)
    advanced(here, False)
    launch(browser, url, path, app=app)
    stayed_on_chat(browser)
    drawn(browser, TYPED)


@pytest.mark.parametrize("data_told", [True, False], ids=["data-server-told", "data-server-not-told"])
def test_a_tap_on_the_chat_tab_opens_chat(page, apps, monkeypatch, tmp_path, data_told):
    browser, url, here = page
    if not data_told:
        data_server_not_told(apps, monkeypatch, tmp_path)
    advanced(here, False)
    launch(browser, url, "/overview")
    until(browser, f"typeof state !== 'undefined' && state.byName.has({json.dumps(AWAY)}) && "
                   "!!document.querySelector('#v3-tab-chat')")
    # api/chat may not have answered yet (CHAT_DELAY_S): the tab leads to the chat view in this page all the same
    browser.evaluate("window.__addresses = []; window.__tapped = true; "
                     "document.querySelector('#v3-tab-chat').click(); ''")
    until(browser, "!!document.body && !document.body.classList.contains('overview-open')")
    assert browser.evaluate("window.__tapped === true"), "the tap loaded a new page"
    stayed_on_chat(browser)
    drawn(browser, FAR if data_told else TYPED)


@pytest.mark.parametrize("app, saved", [
    pytest.param(True, HERE_SAVED, id="app-plain-view"),
    pytest.param(True, f"#s={NAME}", id="app-plain-view-bare-name"),
    pytest.param(False, HERE_SAVED, id="phone-plain-view"),
    pytest.param(True, "#overview", id="app-overview"),
])
def test_a_launch_with_a_saved_view_opens_chat(page, app, saved):
    """The app's start is the chat, whatever was saved; a phone's saved plain view of the chat session is the chat."""
    browser, url, here = page
    advanced(here, True)
    launch(browser, url, "/", app=app, saved=saved)
    stayed_on_chat(browser)
    chat_view(browser)


def test_a_phone_browser_still_reopens_another_saved_view(page):
    browser, url, _ = page
    launch(browser, url, "/", saved="#overview")
    until(browser, "document.body.classList.contains('overview-open')")
    assert browser.evaluate("location.pathname") == "/overview"


def test_the_chat_session_s_own_address_is_still_its_plain_view_with_advanced_on(page):
    browser, url, here = page
    advanced(here, True)
    launch(browser, url, f"/s/{NAME}%40vm-a")
    until(browser, f"typeof state !== 'undefined' && !!state.current && state.current.name === {json.dumps(AWAY)}")
    time.sleep(2)
    assert browser.evaluate("location.pathname") == f"/s/{NAME}%40vm-a"
    assert browser.evaluate("!document.body.classList.contains('chat-session')")


def test_a_chat_session_that_runs_nowhere_says_so_on_chat(page, monkeypatch):
    browser, url, _ = page
    monkeypatch.delenv("SALA_CHAT_HOST")
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-absent")
    launch(browser, url, "/chat")
    until(browser, "!!document.querySelector('#chat > .ref-page')")
    time.sleep(2)
    at, written = json.loads(browser.evaluate("JSON.stringify([location.pathname, window.__addresses])"))
    assert at == "/chat" and set(written) <= {"/chat"}, (at, written)
