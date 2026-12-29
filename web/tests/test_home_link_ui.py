"""The sala logo at the left of every page that is not the chat: a link to the chat (static/v3-bar.css #v3-home, static/terminal.html .term-bar), in a headless
Chromium (skipped when none is installed; GitHub CI runs it). All names are invented.

The rule (the owner, Thu Dec 3rd: from the Overview the only way back to the chat was the ⋯ menu): a page of the app that is not the chat carries the logo at the
left of its header, and it goes to the chat. The pages are PAGES below, one test each per window (a phone's 390 x 844 and a desktop's 1280 x 800), named by the page, so a
page without the link fails under its own name ("test_the_logo_is_in_the_header_and_goes_to_the_chat[overview-phone]"). Held for each:
  - a link `#v3-home` in the page's header (the bar; the terminal page's own bar), drawn, the first thing in it from the left, inside the window, no sideways scroll;
  - an accessible name that says "sala", and a tooltip;
  - a target of 44 x 44 px at least, and a tap at its centre reaches it (nothing is over it);
  - a press on it opens the chat: the address is /chat and the page is the chat view (no logo, the thread's pane drawn); on the terminal page that is a load of /chat;
  - the keyboard reaches it with Tab and it has a focus ring of its own;
  - in the light and the dark theme its text and the bar's ground differ enough to be read (WCAG contrast 4.5).
The pages are DERIVED, not trusted: test_every_page_the_app_serves_is_in_the_list reads the app's route table and fails, naming the path, for a route that is neither a
listed page, nor a chat view (no logo there), nor a known non-page (data, a redirect, an asset): a new page must be listed or classified before this suite passes.
Also: the chat page, a session's page and the old page have no logo; with no chat session set the logo is not in the page (there is no chat to go to).
Not covered: a real phone's safe-area inset on the terminal page, and the item sheet (a layer over the chat with its own Back: itempanel's tests)."""

from __future__ import annotations

import json
import urllib.request

import pytest
from starlette.testclient import TestClient

from conftest import CHAT_READY, NAME
from sala_web.app import create_app
from sala_web.config import Settings
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import SCHEMES, open_at

# page -> (address as opened, the route's path in the table). The route of each is in the app's table; the terminal page is a page of its own, the rest are views of the one page.
PAGES = {
    "agents": ("/agents", "/agents"),
    "overview": ("/overview", "/overview"),
    "machines": ("/machines", "/machines"),
    "usage": ("/usage", "/usage"),
    "lane": ("/lane/subscription-1", "/lane/{id}"),
    "search": ("/search?q=demo", "/search"),
    "harness": ("/harness", "/harness"),
    "jobs": ("/jobs", "/jobs"),
    "job": ("/jobs/nightly-sync", "/jobs/{name}"),
    "job on a machine": ("/jobs/nightly-sync/on/box-b", "/jobs/{name}/on/{machine}"),
    "new": ("/new", "/new"),
    "side": ("/side", "/side"),
    "terminal": ("/terminal?arg=demo", "/terminal"),
}
# the routes that show the chat (or a session's own view of it): no logo there, by the rule
CHAT_VIEWS = {"/": "the root opens the chat (or the Overview when no chat session is set)", "/chat": "the chat view",
              "/s/{name:path}": "a session's own view: the conversation, like the chat"}
# pages whose header has no logo, each with the reason; their way to the chat is the rail or the tab bar (test_entry_navigation_ui.py holds that both are drawn there)
NO_LOGO = {"/board": "the board's view has no icon"}
# the views the v3 page does not have at all (v3-advanced.js, "never": an address of one opens the chat in its place); none today
CLOSED_ON_V3: dict[str, str] = {}
# the routes that are not a page of the app (a person never reads them as one): data, an asset, a redirect, a plain-text log
NOT_PAGES = {
    "/manifest.webmanifest": "the install manifest", "/sw.js": "the service worker", "/sessions": "a redirect to /agents", "/list": "a redirect to /agents", "/schedules": "a redirect to /jobs",
    "/mockup": "a redirect to the board's canvas", "/mockup/{n:path}": "a redirect to the board's canvas",
    "/op": "a plain-text log of an operation", "/op/{id:path}": "a plain-text log of an operation",
    "/oauth2/callback": "where Google returns the emergency button's sign-in: it hands the token to the app and moves"
                        " on, and is a 404 when not set up",
    "/.well-known/assetlinks.json": "Android's app link check: a JSON file for the app, not a page",
    "/v3": "a redirect to /", "/v3/{rest:path}": "a redirect to /", "/old": "a redirect to /", "/old/{rest:path}": "a redirect to /",
    "/find": "the search page's address with the pages at the root (routes_pages.py): the page is /search's, and there is no such route without the front server's header",
    "/shell": "the terminal page as a view, only where the front server routes it (test_shell_page_ui.py)",
}
# whole families that are not pages: the app's data (/api/...), its files (/static), the apps' sign-in doors
NOT_PAGE_PREFIXES = {"/api/": "data", "/static": "files", "/app-signin": "the Android app's sign-in doors", "/app-google": "the native Google sign-in doors", "/app-update": "the Android app's version note and update file"}

SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
ROW = [pytest.param(name, id=name) for name in PAGES]
FORMS = {"new", "side"}   # the form puts the cursor in its name field on open, so a Tab starts after the logo, not before it
ROW_KEYS = [pytest.param(name, id=name) for name in PAGES if name not in FORMS]


def _routes(tmp_path) -> list[str]:
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    app = create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                              tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"]))
    return sorted({r.path for r in app.routes if getattr(r, "path", None)})


def test_every_page_the_app_serves_is_in_the_list(tmp_path):
    listed = {route for _, route in PAGES.values()}
    routes = _routes(tmp_path)
    unknown = [p for p in routes
               if p not in listed and p not in CHAT_VIEWS and p not in NO_LOGO and p not in NOT_PAGES and p not in CLOSED_ON_V3 and not any(p.startswith(x) for x in NOT_PAGE_PREFIXES)]
    assert not unknown, (f"a route of the app is no listed page, chat view or known non-page: {unknown}. A page that is not the chat needs the sala logo link in its header "
                         f"(v3-bar.css #v3-home) and a line in PAGES; a route that is not a page goes in NOT_PAGES with its reason")
    gone = [p for p in listed | set(CHAT_VIEWS) | set(NO_LOGO) | set(CLOSED_ON_V3) if p not in routes]
    assert not gone, f"a listed route the app no longer has: {gone}"


# the views the daily page does not have: with Advanced off they open the Overview instead (v3-advanced.js), so the test saves the setting first, which also draws the drawer's button on a phone
ADVANCED = {"machines", "usage", "lane", "new", "side", "list"}


def _open(browser, served, monkeypatch, name, size, scheme="dark"):
    path = PAGES[name][0]
    if name in ADVANCED:
        req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            assert json.load(r)["v3Advanced"] is True
    if name == "terminal":
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
        browser.width, browser.height = size
        browser.send("Page.enable")
        browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
        browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
        browser.send("Page.navigate", {"url": served["url"] + path})
        assert wait_for(browser, "document.readyState === 'complete' && !!document.getElementById('v3-home')", 30.0), f"{name}: the page did not load"
        # terminal.js adds the frame after api/config answers and moves focus into it when it loads: a Tab pressed before that loses the focus it gave
        assert wait_for(browser, "document.activeElement && document.activeElement.tagName === 'IFRAME'", 30.0), f"{name}: the terminal's frame did not take the focus"
    else:
        open_at(browser, served, monkeypatch, "/v3" + path, size, scheme=scheme, ready="")   # /v3/<view> is a 302 to the view; a plain view path would open the old page in these tests (conftest old_url)
        assert wait_for(browser, "document.body.classList.contains('overview-open') || document.body.classList.contains('new-open') || "
                                 "document.body.classList.contains('search-open') || document.body.classList.contains('harness-open') || document.body.classList.contains('jobs-open') || document.body.classList.contains('board-open')", 30.0), f"{name}: no page opened"
        # a page that reads nothing of the session list is drawn before api/chat answers, and that answer gives the tab bar's Chat tab and the wordmark their address
        assert wait_for(browser, "!!chatView.data", 30.0), f"{name}: the chat session was not read"


FACTS = r"""(() => {
  const a = document.getElementById('v3-home');
  if (!a) return null;
  const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
  const header = a.closest('#v3-bar, .term-bar');
  const b = box(a), cx = b.l + b.w / 2, cy = b.t + b.h / 2, over = document.elementFromPoint(cx, cy);
  const buttons = [...document.querySelectorAll('#menu-reload, #top-menu-btn, #shell-btn')].filter((e) => e.getClientRects().length).map((e) => e.getBoundingClientRect().left);
  const cs = getComputedStyle(a);
  return { shown: a.getClientRects().length > 0, header: header ? header.id || header.className : null, box: b, name: a.getAttribute('aria-label') || a.textContent.trim(),
           title: a.getAttribute('title'), href: a.getAttribute('href'), reached: !!over && a.contains(over), tag: a.tagName,
           // the drawer's button (Advanced, a phone) is at the very left and the logo right after it, not over it; nothing else is left of the logo
           firstFromLeft: [...header.querySelectorAll('a, button')].filter((e) => e !== a && e.getClientRects().length).every((e) => {
             const r = e.getBoundingClientRect(); return e.id === 'v3-rail-open' ? r.right <= b.l + 0.5 : r.left >= b.l - 0.5; }),
           leftOfButtons: buttons.every((l) => b.r <= l + 0.5), scrollW: document.documentElement.scrollWidth, innerW: innerWidth,
           inWindow: b.l >= 0 && b.r <= innerWidth && b.t >= 0 && b.b <= innerHeight, color: cs.color };
})()"""


# the bar's logo is drawn where the sidebar is not: a phone (the drawer is shut), and the terminal page (it has no sidebar). On a desktop the sidebar's wordmark is the logo (below).
IN_BAR = [pytest.param(n, sz, id=f"{n}-{i}") for n in PAGES for sz, i in ((PHONE, "phone"), (DESKTOP, "desktop")) if sz == PHONE or n == "terminal"]
ON_DESKTOP_SIDEBAR = [pytest.param(n, id=n) for n in PAGES if n != "terminal"]


@pytest.mark.parametrize("name, size", IN_BAR)
def test_the_logo_is_in_the_header_and_goes_to_the_chat(served, browser, monkeypatch, name, size):
    _open(browser, served, monkeypatch, name, size)
    got = browser.evaluate(FACTS)
    assert got is not None, f"{name}: no #v3-home link in the page: a page that is not the chat needs the sala logo at the left of its header"
    assert got["tag"] == "A" and got["href"] == "chat" and got["shown"], f"{name}: the logo is not a drawn link to the chat: {got}"
    assert got["header"] in ("v3-bar", "term-bar"), f"{name}: the logo is not in the header: {got}"
    assert "sala" in got["name"].lower() and got["title"], f"{name}: the logo has no accessible name or tooltip: {got}"
    assert got["box"]["w"] >= 44 and got["box"]["h"] >= 44, f"{name}: the logo's target is under 44 px: {got['box']}"
    assert got["reached"], f"{name}: a tap at the logo's centre does not reach it (something is over it): {got}"
    assert got["inWindow"] and got["firstFromLeft"] and got["leftOfButtons"], f"{name}: the logo is not the first thing at the left of the header, inside the window: {got}"
    assert got["scrollW"] <= got["innerW"], f"{name}: the page scrolls sideways with the logo ({got['scrollW']} > {got['innerW']})"
    browser.evaluate("document.getElementById('v3-home').click()")
    assert wait_for(browser, "location.pathname === '/chat'", 15.0), f"{name}: the logo did not open the chat: {browser.evaluate('location.href')}"
    browser.wait_ready()
    after = browser.evaluate("""(() => ({ pages: ['overview-open', 'new-open', 'search-open', 'harness-open', 'jobs-open', 'board-open'].filter((c) => document.body.classList.contains(c)),
      chat: document.getElementById('chat-pane').getClientRects().length, home: (document.getElementById('v3-home') || {getClientRects: () => []}).getClientRects().length }))()""")
    assert after["pages"] == [] and after["chat"] > 0 and after["home"] == 0, f"{name}: after the logo the page is not the chat, or still has the logo: {after}"


@pytest.mark.parametrize("name", ROW_KEYS)
def test_the_keyboard_reaches_the_logo_and_it_has_a_focus_ring(served, browser, monkeypatch, name):
    _open(browser, served, monkeypatch, name, PHONE)
    for _ in range(12):
        browser.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9})
        if browser.evaluate("document.activeElement && document.activeElement.id === 'v3-home'"):
            break
    got = browser.evaluate("(() => { const a = document.activeElement, s = getComputedStyle(a); return { id: a.id, style: s.outlineStyle, width: parseFloat(s.outlineWidth), color: s.outlineColor }; })()")
    assert got["id"] == "v3-home", f"{name}: Tab does not reach the logo within 12 presses: {got}"
    assert got["style"] != "none" and got["width"] >= 2, f"{name}: the focused logo has no ring: {got}"


LUMA = """(() => {
  const rgb = (s) => (s.match(/[\\d.]+/g) || []).slice(0, 3).map(Number).map((v) => (/^color\\(srgb/.test(s) ? v * 255 : v)); // a color-mix() ground computes to color(srgb 0..1 ...), not rgb(0..255)
  const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const L = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ratio = (a, b) => { const x = L(a), y = L(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const a = document.getElementById('v3-home'), s = getComputedStyle(a);
  let g = a; while (g && /rgba\\(.*, 0\\)|transparent/.test(getComputedStyle(g).backgroundColor)) g = g.parentElement;
  const ground = getComputedStyle(g).backgroundColor;
  return { text: ratio(rgb(s.color), rgb(ground)), ground, color: s.color };
})()"""


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("name", ["overview", "harness", "terminal"])
def test_the_logo_is_readable_in_both_themes(served, browser, monkeypatch, name, scheme):
    _open(browser, served, monkeypatch, name, PHONE, scheme=scheme)
    got = browser.evaluate(LUMA)
    assert got["text"] >= 4.5, f"{name} ({scheme}): the logo's text is under 4.5:1 on its ground: {got}"


@pytest.mark.parametrize("path", ["/v3/chat", f"/v3/s/{NAME}"])
def test_the_chat_and_a_session_page_have_no_logo(served, browser, monkeypatch, path):
    open_at(browser, served, monkeypatch, path, DESKTOP, ready=CHAT_READY, advanced=True)   # Advanced: the session path is a page only there
    assert browser.evaluate("(document.getElementById('v3-home') || {getClientRects: () => []}).getClientRects().length") == 0, f"{path}: the chat page has a logo link"


def test_with_no_chat_session_set_the_page_has_no_logo_link(tmp_path, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    (claude / "projects").mkdir()
    client = TestClient(create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))
    assert 'id="v3-home"' not in client.get("/overview").text
    monkeypatch.setenv("SALA_CHAT_SESSION", "demo-chat")
    html = client.get("/overview").text
    assert html.count('id="v3-home"') == 1 and 'href="chat"' in html and "{{home}}" not in html


LINKS = r"""(() => {
  const vis = (e) => !!e && e.getClientRects().length > 0 && e.checkVisibility({ visibilityProperty: true }), box = (e) => { const r = e.getBoundingClientRect(); return { w: r.width, h: r.height, l: r.left, r: r.right, t: r.top, b: r.bottom }; };
  const w = document.getElementById('v3-wordmark'), h = document.getElementById('v3-home');
  const logos = [h, w].filter(vis), chatLinks = [...document.querySelectorAll('a[href]')].filter(vis).filter((a) => { try { return new URL(a.href).pathname === '/chat'; } catch (e) { return false; } });
  const over = w && vis(w) ? document.elementFromPoint(box(w).l + box(w).w / 2, box(w).t + box(w).h / 2) : null;
  return { logos: logos.map((e) => e.id), chat: chatLinks.map((a) => a.id || a.className), home: vis(h), mark: vis(w), tag: w && w.tagName, path: w && new URL(w.href).pathname, name: w && (w.getAttribute('aria-label') || w.textContent.trim()),
           box: w && box(w), reached: !!over && w.contains(over), scrollW: document.documentElement.scrollWidth, innerW: innerWidth, side: document.getElementById('sidebar').getBoundingClientRect().width };
})()"""


@pytest.mark.parametrize("folded", [False, True], ids=["open", "folded"])
@pytest.mark.parametrize("size", [pytest.param((800, 800), id="800"), pytest.param(DESKTOP, id="1280")])
@pytest.mark.parametrize("name", ON_DESKTOP_SIDEBAR)
def test_on_a_desktop_the_sidebars_wordmark_is_the_one_logo_and_goes_to_the_chat(served, browser, monkeypatch, name, size, folded):
    """Where the sidebar is drawn (a desktop, from 761 px, open or folded to the icon rail) its wordmark is the way back to the chat and the bar's logo is not drawn, whatever
    page's state shows it (overview-open, search-open, harness-open: the show rules `body.X-open #v3-bar #v3-home` of the bar's CSS lose to the one hide rule): exactly one
    logo link, and no gap left at the bar's left end (its first column is empty)."""
    _open(browser, served, monkeypatch, name, size)
    assert wait_for(browser, "!!document.getElementById('v3-wordmark') && document.documentElement.hasAttribute('data-v3-side')", 20.0), f"{name}: no sidebar"
    want = "folded" if folded else "open"
    if browser.evaluate("document.documentElement.getAttribute('data-v3-side')") != want:
        browser.evaluate("document.getElementById('v3-side-fold').click(); document.getAnimations().forEach((a) => a.finish()); ''")
        assert wait_for(browser, f"document.documentElement.getAttribute('data-v3-side') === '{want}'", 5.0)
    assert browser.evaluate("document.getElementById('v3-bar').getBoundingClientRect().height") == 0, f"{name}: the bar is the floating top (no height), so no gap is left at its left end where the logo was"
    got = browser.evaluate(LINKS)
    assert got["side"] == (60 if folded else 260), got
    if folded:   # the closed rail has the toggle and the icons only: no logo link, and the bar's logo is not drawn either; the Chat entry is the way to the chat
        assert got["logos"] == [] and not got["home"] and not got["mark"], f"{name}: no logo link is drawn on the folded rail: {got}"
        assert "v3-go-chat" in got["chat"] and got["scrollW"] <= got["innerW"], f"{name}: the Chat entry must be drawn and go to the chat: {got}"
        way = "v3-go-chat"
    else:
        assert got["logos"] == ["v3-wordmark"] and not got["home"], f"{name}: exactly one logo link must be drawn on a desktop, the sidebar's wordmark: {got}"
        assert "v3-wordmark" in got["chat"], f"{name}: at least one drawn link to the chat must exist: {got}"
        assert got["tag"] == "A" and got["path"] == "/chat" and "sala" in got["name"].lower(), f"{name}: the wordmark is not a named link to the chat: {got}"
        assert got["box"]["w"] >= 44 and got["box"]["h"] >= 44 and got["reached"] and got["scrollW"] <= got["innerW"], f"{name}: the wordmark's target is under 44 px, covered, or the page scrolls sideways: {got}"
        way = "v3-wordmark"
    browser.evaluate(f"document.getElementById('{way}').click()")
    assert wait_for(browser, "location.pathname === '/chat'", 15.0), f"{name}: {way} did not open the chat: {browser.evaluate('location.href')}"
    browser.wait_ready()
    after = browser.evaluate("""(() => ({ pages: ['overview-open', 'new-open', 'search-open', 'harness-open', 'jobs-open', 'board-open'].filter((c) => document.body.classList.contains(c)), chat: document.getElementById('chat-pane').getClientRects().length }))()""")
    assert after["pages"] == [] and after["chat"] > 0, f"{name}: after the wordmark the page is not the chat: {after}"


@pytest.mark.parametrize("name", ON_DESKTOP_SIDEBAR)
def test_on_a_phone_with_the_drawer_shut_the_bars_logo_is_the_one_drawn_link_to_the_chat(served, browser, monkeypatch, name):
    _open(browser, served, monkeypatch, name, PHONE)
    got = browser.evaluate(LINKS)
    assert got["logos"] == ["v3-home"] and not got["mark"] and got["chat"] == ["v3-home", "v3-tab-chat"], f"{name}: a phone with the drawer shut has two drawn links to the chat, the bar's logo and the tab bar's Chat tab: {got}"
