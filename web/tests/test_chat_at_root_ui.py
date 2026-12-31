"""The pages at the root of the address, in a headless Chromium (routes_pages.py, static/address.js, app.js, v3-push.js; the server's side: test_chat_at_root.py).

A small front stands where the board server does with its switch on: the app's page addresses at the root go to the app as they are, everything under
/sessions/ goes to it with the prefix stripped (both with the trusted key, X-Forwarded-Prefix: /sessions, X-Forwarded-Chat-Root: 1 and X-Forwarded-Shell: 1), the bare root
sends to /chat, the root with a query is the board's home (its count feed is answered too), and any other path is a 404 (and is listed). Loaded at /chat:
  - the chat renders and every asset and fetch it makes is asked for under /sessions/;
  - the Board view frames the board's home, not this app again, and a board page's link to the chat or to the root moves the shell, never the frame;
  - the service worker's scope (/sessions/) does not cover the page, and the Notifications switch still turns on."""

from __future__ import annotations

import json
import re

import pytest

import conftest
from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_v3_menu_ui import click, open_menu
from test_app_links_ui import APP, PRESS
from test_push_ui import made_up

KEY = "fake-key-for-tests-0004"
AT = "location.pathname + location.search"
CHAT_VIEW = "document.body.classList.contains('chat-session') && !!document.querySelector('#chat-strip')"
FRAME = "document.getElementById('board-frame')"
# the frame holds the board's home, and no copy of this app
BOARD_HOME = f"!!{FRAME}.contentDocument.getElementById('board-home') && !{FRAME}.contentDocument.getElementById('sidebar')"
EMPTIED = f"{FRAME}.contentWindow.location.href === 'about:blank'"
PAGES = re.compile(r"/(chat|agents|overview|machines|usage|new|harness|side|find|board|shell|jobs(/.*)?|s/.+|lane/.+)")
BOARD = b'<!doctype html><title>board</title><h1 id="board-home">Board</h1><a id="to-chat" href="/chat">Chat</a> <a id="to-root" href="/">Home</a>'


@pytest.fixture
def fronted(monkeypatch, tmp_path):
    """Puts the app `served` starts behind the front. "outside" is what was asked for that the front has no page for, "under" the paths under /sessions/ answered 200."""
    (tmp_path / "proxy-key").write_text(KEY + "\n")
    monkeypatch.setenv("SALA_TRUSTED_PROXY_KEY_FILE", str(tmp_path / "proxy-key"))
    seen = {"outside": [], "under": []}
    real = conftest.create_app

    def create(settings):
        app = real(settings)
        extra = [(b"x-stackshot-proxy-key", KEY.encode()), (b"x-forwarded-prefix", b"/sessions"), (b"x-forwarded-chat-root", b"1"), (b"x-forwarded-shell", b"1")]

        async def answer(send, status, headers=(), body=b""):
            await send({"type": "http.response.start", "status": status, "headers": list(headers)})
            await send({"type": "http.response.body", "body": body})

        async def front(scope, receive, send):
            if scope["type"] != "http":
                return await app(scope, receive, send)
            path = scope["path"]
            if path == "/" and not scope["query_string"]:
                return await answer(send, 302, [(b"location", b"/chat")])
            if path == "/":
                return await answer(send, 200, [(b"content-type", b"text/html; charset=utf-8")], BOARD)
            if path == "/open-counts.json":   # the board's own count feed, asked for because the board is on this origin
                return await answer(send, 200, [(b"content-type", b"application/json")], b'{"mine": 0}')
            if path == "/fragment-routes.json":   # a board with no list of fragment pages: its home is asked for as a fragment and, answered with a page, framed
                return await answer(send, 404)
            if path == "/runners.json":   # the board's own answer to whether this viewer may open its runners page (the sidebar's Runners entry): not this one
                return await answer(send, 403)
            if path == "/audit/status":   # the board's own answer to whether this viewer is its admin (the menu's Audits row): not this one
                return await answer(send, 403)
            if path in ("/projects", "/canvas"):   # the board's own projects page and canvas list, asked for because the count feed names no board: this board has neither
                return await answer(send, 404)
            if path.startswith("/sessions/"):
                inner = dict(scope, path=path[len("/sessions"):], raw_path=scope["raw_path"][len("/sessions"):])
            elif PAGES.fullmatch(path):
                inner = dict(scope)
            else:
                if path != "/favicon.ico":
                    seen["outside"].append(path)
                return await answer(send, 404)
            inner["headers"] = [h for h in scope["headers"] if h[0] not in (b"x-stackshot-proxy-key", b"x-forwarded-prefix", b"x-forwarded-chat-root", b"x-forwarded-shell")] + extra

            async def noted(message):
                if message["type"] == "http.response.start" and message["status"] == 200 and path.startswith("/sessions/"):
                    seen["under"].append(path)
                await send(message)
            await app(inner, receive, noted)
        return front

    monkeypatch.setattr(conftest, "create_app", create)
    return seen


@pytest.fixture
def page(fronted, served, browser, monkeypatch):
    """The browser on /chat behind the front, the chat session and the board set."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/")
    browser.send("Page.enable")
    browser.open(f"{served['url']}/chat")
    browser.wait_ready(CHAT_VIEW)
    return browser


def test_the_chat_at_the_root_takes_its_assets_and_data_from_under_the_prefix(page, fronted):
    assert wait_for(page, r"!!performance.getEntriesByType('resource').find((e) => /\/sessions\/api\/chat$/.test(e.name))")
    assert page.evaluate(AT) == "/chat"
    assert page.evaluate("document.baseURI").endswith("/sessions/")
    assert "/sessions/static/app.js" in fronted["under"] and "/sessions/api/chat" in fronted["under"], fronted["under"]
    assert page.evaluate("document.querySelector('#side-ovw').getAttribute('href')") == "/overview"
    assert page.evaluate("document.querySelector('#shell-full').pathname") == "/shell"
    assert fronted["outside"] == [], "every asset and fetch was asked for under /sessions/"

    page.evaluate("go('#sessions'); ''")
    assert wait_for(page, "location.pathname === '/overview' && document.body.classList.contains('overview-open')")
    page.reload("document.body.classList.contains('overview-open')")
    assert page.evaluate(AT) == "/overview"
    page.evaluate("go('#chat'); ''")
    assert wait_for(page, f"location.pathname === '/chat' && {CHAT_VIEW}")
    assert fronted["outside"] == []


def test_an_old_address_under_the_prefix_takes_the_page_s_own(page, served):
    page.evaluate("window.__stale = true; ''")
    page.send("Page.navigate", {"url": f"{served['url']}/sessions/overview"})
    page.wait_ready("document.body.classList.contains('overview-open')")
    assert page.evaluate(AT) == "/overview"


def test_the_board_view_frames_the_board_s_home_and_never_this_app(page, fronted, served):
    assert page.evaluate("document.querySelector('#v3-board').pathname") == "/board"
    page.evaluate("go('#board='); ''")
    assert wait_for(page, BOARD_HOME), page.evaluate(f"{FRAME}.src")
    assert page.evaluate(AT) == "/board" and page.evaluate(f"{FRAME}.src") == served["url"] + "/?view=board"

    for link in ("to-chat", "to-root"):   # a board page's link to the chat, and to the root that sends there
        page.evaluate(f"{FRAME}.contentDocument.getElementById('{link}').click(); ''")
        assert wait_for(page, f"location.pathname === '/chat' && {CHAT_VIEW} && {EMPTIED}"), (link, page.evaluate(AT))
        page.evaluate("go('#board='); ''")
        assert wait_for(page, f"location.pathname === '/board' && {BOARD_HOME}"), (link, page.evaluate(f"{FRAME}.src"))

    # loaded at /board, the same frame
    page.reload(f"document.body.classList.contains('board-open') && {BOARD_HOME}")
    assert page.evaluate(AT) == "/board"
    assert fronted["outside"] == []


def test_the_notifications_switch_turns_on_on_a_page_the_worker_does_not_cover(page, served):
    sub = made_up("root-page")
    stand_in = """(() => {
      window.Notification = { permission: "default", requestPermission: async () => (window.Notification.permission = "granted") };
      let held = null;
      PushManager.prototype.getSubscription = async () => held;
      PushManager.prototype.subscribe = async (o) => (held = { endpoint: %s, options: { applicationServerKey: new Uint8Array(o.applicationServerKey).buffer },
        toJSON: () => (%s), unsubscribe: async () => { held = null; return true; } });
    })()""" % (json.dumps(sub["endpoint"]), json.dumps(sub))
    page.send("Page.addScriptToEvaluateOnNewDocument", {"source": stand_in})
    page.reload(CHAT_VIEW)
    assert wait_for(page, "navigator.serviceWorker.getRegistration().then((r) => !!r && !!r.active)")
    assert page.evaluate("navigator.serviceWorker.getRegistration().then((r) => new URL(r.scope).pathname)") == "/sessions/"
    assert page.evaluate("navigator.serviceWorker.controller === null"), "the page is outside the worker's scope"
    open_menu(page)
    state = "(() => { const s = document.getElementById('v3-push'); return JSON.stringify([s.checked, s.disabled]); })()"
    assert wait_for(page, f"!!document.getElementById('v3-push') && {state} === '[false,false]'", 10.0)
    click(page, "#v3-push")
    assert wait_for(page, f"{state} === '[true,false]'", 15.0), page.evaluate("document.querySelector('.v3-push-fail').textContent")
    assert page.evaluate("fetch('api/push').then((r) => r.json()).then((s) => s.active)") is True
    click(page, "#v3-push")
    assert wait_for(page, f"{state} === '[false,false]'", 15.0)
    assert page.evaluate("fetch('api/push').then((r) => r.json()).then((s) => s.active)") is False, "off found the registration and the subscription"


def test_an_item_link_pressed_in_the_app_at_the_root_opens_on_this_origin_s_board(page, served):
    board = "https://board.example.test"
    served["settings"].stackshot_web, served["settings"].home_board = board, "quay"
    page.send("Emulation.setUserAgentOverride", {"userAgent": APP})
    page.reload(CHAT_VIEW)
    to = page.evaluate(PRESS)
    assert to == served["url"] + "/quay/items/7"   # a path under the board's name: the board's page, not one of the chat's
    assert page.evaluate(f"SalaAddress.own(new URL('{to}'))") is None
    assert page.evaluate(f"SalaAddress.board.src(SalaAddress.board.view(new URL('{to}')))") == to
    assert page.evaluate(f"SalaAnswerFrame.address('{board}/items/7').page") == to


@pytest.mark.parametrize("address", ["/board?board=x", "/board??board=x"])
def test_the_board_address_keeps_its_query(page, served, address):
    page.send("Page.navigate", {"url": served["url"] + address})
    page.wait_ready("document.body.classList.contains('board-open')")
    assert wait_for(page, BOARD_HOME), page.evaluate(f"{FRAME}.src")
    assert page.evaluate(f"{FRAME}.src") == served["url"] + "/?board=x"


def test_the_chat_links_lead_to_the_app_before_the_chat_is_read(page, served):
    # api/chat never answers: the page as it is before the chat session is read
    hold = "(() => { const real = window.fetch; window.fetch = (u, o) => /api\\/chat(\\?|$)/.test(String(u)) ? new Promise(() => {}) : real(u, o); })()"
    page.send("Page.addScriptToEvaluateOnNewDocument", {"source": hold})
    page.send("Page.navigate", {"url": served["url"] + "/overview"})
    page.wait_ready("document.body.classList.contains('overview-open') && !!document.getElementById('v3-go-chat')")
    hrefs = "['#v3-go-chat', '#v3-tab-chat', '#v3-wordmark'].map((s) => document.querySelector(s).getAttribute('href'))"
    # the page was served with the chat session's name, so the links are the chat's own address already
    assert wait_for(page, f"""{hrefs}.join(' ') === '/chat /chat /chat'"""), page.evaluate(hrefs)
    # a session with no address of its own (address.js `named`)
    assert page.evaluate("viewHref('#s=nobody-here', 's/nobody-here')") == "./"
    page.evaluate("document.querySelector('#v3-go-chat').click(); ''")
    assert wait_for(page, "location.pathname === '/chat'"), page.evaluate(AT)
