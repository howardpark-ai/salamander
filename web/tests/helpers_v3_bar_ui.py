"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import time
import urllib.request

from conftest import CHAT_READY, NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, NO_LAYER, PHONE, api_chat, stub

SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]

SCHEMES = ["light", "dark"]

STRIP_UP = "document.querySelectorAll('#chat-strip-wait .wait-tab').length === 1 && !document.querySelector('#chat-strip-wait').hidden"

MEASURE = r"""(() => {
  const q = (s) => document.querySelector(s);
  const shown = (e) => !!e && e.getClientRects().length > 0;
  const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, w: b.width, h: b.height }; };
  const hit = (e) => { if (!shown(e)) return false; const b = e.getBoundingClientRect(), n = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2); return !!n && e.contains(n); };
  const bar = q('#v3-bar'), top = q('#shell-top'), pane = q('#chat-pane'), wait = q('#chat-strip-wait'), main = q('#main');
  const tabs = [...document.querySelectorAll('#chat-strip-wait .wait-tab')];
  return {
    ui: document.documentElement.dataset.ui || null, bar: box(bar), barScroll: bar ? [bar.scrollWidth, bar.clientWidth] : null,
    top: top ? { display: getComputedStyle(top).display, h: top.getBoundingClientRect().height } : null,
    reload: box(q('#menu-reload')), more: box(q('#top-menu-btn')), tabs: tabs.map(box), tabText: tabs.map((t) => t.textContent.trim()),
    inBar: bar ? { shell: bar.contains(q('#shell-btn')), reload: bar.contains(q('#menu-reload')), more: bar.contains(q('#top-menu-btn')), menu: bar.contains(q('#top-tools')), strip: bar.contains(wait) } : null,
    hit: { shell: hit(q('#shell-btn')), reload: hit(q('#menu-reload')), more: hit(q('#top-menu-btn')), tabs: tabs.every(hit) },
    pane: box(pane), paneH: pane.clientHeight, stripInPane: pane.contains(wait) && shown(wait) ? wait.getBoundingClientRect().height : 0,
    stripShown: shown(q('#v3-bar-strip')), inset: parseFloat(getComputedStyle(main).paddingTop) || 0,
    scrollW: document.documentElement.scrollWidth, innerW: innerWidth, innerH: innerHeight,
    shell: box(q('#shell-btn')), shellShown: shown(q('#shell-btn')), shellWord: shown(q('#shell-btn .shell-label')),
    drawn: { status: shown(q('#top-status')), dot: shown(q('#title .dot')), name: shown(q('#title .name')), side: shown(q('#side-open')), role: shown(q('#menu-session')) },
    reloadShown: shown(q('#menu-reload')), moreShown: shown(q('#top-menu-btn')), burgerShown: shown(q('#v3-rail-open')),
    dockedW: shown(q('#sidebar')) && innerWidth > 760 ? q('#sidebar').getBoundingClientRect().right : 0 };
})()"""


def put_advanced(served, on: bool) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": on}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def open_at(browser, served, monkeypatch, path, size, scheme="dark", doc=None, ready=CHAT_READY, inset_top=None, scripts=(), advanced=False, chat=NAME, layer=False) -> None:
    """The page at `path` in a window of `size`, in `scheme`, with the chat session set, api/chat answering `doc` (None: the real answer) and the chat's layer
    files absent (the thread drawn by the shared script, as the chat strip's tests draw it; `layer`: present, the answer frame of a row with them). `advanced` saves
    the Advanced switch on first (default: off)."""
    if chat is None:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    else:
        monkeypatch.setenv("SALA_CHAT_SESSION", chat)
    if advanced:
        put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.navigate", {"url": "about:blank"})
    assert wait_for(browser, "location.href === 'about:blank'", 10.0)
    if not layer:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NO_LAYER})
    if doc is not None:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(doc)})
    for source in scripts:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    if inset_top is not None:
        try:
            browser.send("Emulation.setSafeAreaInsetsOverride", {"insets": {"top": inset_top, "bottom": 0, "left": 0, "right": 0}})
        except RuntimeError as e:
            pytest.skip(f"this Chromium cannot emulate safe-area insets: {e}")
    browser.send("Page.navigate", {"url": served["url"] + path})
    browser.wait_ready(ready)


def chat_at(browser, served, monkeypatch, size, scheme="dark", **kw) -> dict:
    """The chat session's page with the strip drawn, measured."""
    open_at(browser, served, monkeypatch, "/v3/chat", size, scheme, doc=kw.pop("doc", api_chat()), **kw)
    assert wait_for(browser, STRIP_UP, 15.0), browser.evaluate(MEASURE)
    steady(browser, "#chat-pane")
    return browser.evaluate(MEASURE)


def steady(browser, selector: str, timeout: float = 20.0) -> None:
    """Wait until the box of `selector` and of the bar is the same in three reads 0.2 s apart (the page's layout has stopped moving). The shared `settle` also
    waits for the web fonts, which a box with no network never finishes."""
    read = ("(() => JSON.stringify(['#v3-bar', %r].map((s) => { const e = document.querySelector(s); const r = e && e.getBoundingClientRect(); "
            "return r ? [r.left, r.top, r.width, r.height].map(Math.round) : null; })))()") % selector
    end, last, same = time.time() + timeout, None, 0
    while time.time() < end:
        now = browser.evaluate(read)
        same = same + 1 if now == last else 0
        if same >= 3:
            return
        last = now
        time.sleep(0.2)
    raise AssertionError(f"the layout of {selector} did not settle within {timeout:.0f} s: {last}")


def key(browser, name: str, code: str, vk: int) -> None:
    browser.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": name, "code": code, "windowsVirtualKeyCode": vk})
    browser.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": name, "code": code, "windowsVirtualKeyCode": vk})
