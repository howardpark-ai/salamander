"""The Notifications switch in the sidebar's Settings box (v3-push.js), in a browser whose permission prompt and push service are stand-ins:
a press turns it on and the server holds the subscription, a second press removes it, and a refused permission says so under the row.
In the Android app the same switch works through the page bridge, here a stand-in that answers as SalaBridge.kt does.

SALA_PUSH_SHOTS=<folder> also saves a picture of the open menu at each size and theme.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.request

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import SCHEMES, SIZES, STRIP_UP, open_at, steady
from helpers_v3_menu_ui import click, open_menu, tip_state
from sala_web import webpush as WP

SHOTS = os.environ.get("SALA_PUSH_SHOTS")


def made_up(name: str = "abc") -> dict:
    return {"endpoint": f"https://push.example.test/send/{name}",
            "keys": {"p256dh": WP.b64u(WP.public_bytes(ec.generate_private_key(ec.SECP256R1()).public_key())), "auth": WP.b64u(os.urandom(16))}}


def stand_in(permission: str) -> str:
    """A script that runs before the page's own: Notification and the service worker answer from memory, so no push service is asked."""
    sub = made_up()
    return """(() => {
      let held = null;
      const reg = { pushManager: {
        getSubscription: async () => held,
        subscribe: async (o) => (held = { endpoint: %(endpoint)s, options: { applicationServerKey: new Uint8Array(o.applicationServerKey).buffer },
          toJSON: () => (%(sub)s), unsubscribe: async () => { held = null; return true; } }),
      } };
      Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: {
        register: async () => reg, ready: Promise.resolve(reg), getRegistration: async () => reg, addEventListener: () => {}, controller: null } });
      window.PushManager = window.PushManager || function () {};
      window.Notification = { permission: "default", requestPermission: async () => (window.Notification.permission = %(permission)s) };
    })()""" % {"endpoint": json.dumps(sub["endpoint"]), "sub": json.dumps(sub), "permission": json.dumps(permission)}


def app_stand_in(allowed: bool = True) -> str:
    """The Android app's page bridge: it keeps what the page posts and answers a "push" message the way the app does."""
    return """(() => {
      let on = false;
      window.__posts = [];
      window.salaApp = { onmessage: null, postMessage(text) {
        window.__posts.push(text);
        const asked = JSON.parse(text);
        if (asked.type !== "push") return;
        const reply = { type: "push", id: asked.id };
        if (asked.do === "on") { if (%(allowed)s) on = true; else reply.error = "blocked"; }
        if (asked.do === "off") on = false;
        reply.on = on;
        if (on) reply.subscription = %(sub)s;
        setTimeout(() => this.onmessage && this.onmessage({ data: JSON.stringify(reply) }), 20);
      } };
    })()""" % {"allowed": json.dumps(allowed), "sub": json.dumps(made_up("from-the-app"))}


def menu(browser, served, monkeypatch, size, scheme="dark", permission="granted", script=None) -> None:
    open_at(browser, served, monkeypatch, "/chat", size, scheme, doc=api_chat(), scripts=[script or stand_in(permission)])
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane")
    open_menu(browser)


def active(served) -> bool:
    with urllib.request.urlopen(served["url"] + "/api/push", timeout=10) as r:
        return json.load(r)["active"]


STATE = "(() => { const s = document.getElementById('v3-push'); return [s.checked, s.disabled]; })()"
FAIL = "(() => { const f = document.querySelector('.v3-push-fail'); return f.getClientRects().length ? f.textContent : ''; })()"


def shot(browser, name: str) -> None:
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        with open(os.path.join(SHOTS, name), "wb") as f:
            f.write(base64.b64decode(browser.send("Page.captureScreenshot", {"format": "png"})["data"]))


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_a_press_turns_notifications_on_and_a_second_press_turns_them_off(served, browser, monkeypatch, size, scheme):
    menu(browser, served, monkeypatch, size, scheme)
    assert browser.evaluate(STATE) == [False, False] and active(served) is False
    shot(browser, f"push-off-{size[0]}-{scheme}.png")
    click(browser, "#v3-push")
    assert wait_for(browser, f"JSON.stringify({STATE}) === '[true,false]'", 10.0), browser.evaluate(FAIL)
    assert active(served) is True
    shot(browser, f"push-on-{size[0]}-{scheme}.png")
    click(browser, "#v3-push")
    assert wait_for(browser, f"JSON.stringify({STATE}) === '[false,false]'", 10.0), browser.evaluate(FAIL)
    assert active(served) is False and browser.evaluate(FAIL) == ""


def test_a_refused_permission_leaves_the_switch_off_and_says_so(served, browser, monkeypatch):
    menu(browser, served, monkeypatch, SIZES[0].values[0], permission="denied")
    click(browser, "#v3-push")
    assert wait_for(browser, f"{FAIL} !== ''", 10.0)
    assert browser.evaluate(FAIL) == browser.evaluate("SalaI18n.t('v3.push.blocked')")
    assert browser.evaluate(STATE) == [False, False] and active(served) is False


ROW = "!!document.getElementById('v3-push')"
# exactly the shapes SalaBridge.kt accepts: the words in this order, nothing more
BRIDGE_SHAPES = (r'\{"type":"push","do":"(status|off)","id":\d{1,9}\}', r'\{"type":"push","do":"on","id":\d{1,9},"key":"[A-Za-z0-9_-]{87}"\}')


@pytest.mark.parametrize("scheme", SCHEMES)
def test_inside_the_app_the_switch_turns_the_apps_notifications_on_and_off(served, browser, monkeypatch, scheme):
    menu(browser, served, monkeypatch, SIZES[0].values[0], scheme, script=app_stand_in())
    assert wait_for(browser, ROW, 10.0)
    assert browser.evaluate(STATE) == [False, False] and active(served) is False
    click(browser, "#v3-push")
    assert wait_for(browser, f"JSON.stringify({STATE}) === '[true,false]'", 10.0), browser.evaluate(FAIL)
    assert active(served) is True
    shot(browser, f"push-app-on-{scheme}.png")
    click(browser, "#v3-push")
    assert wait_for(browser, f"JSON.stringify({STATE}) === '[false,false]'", 10.0), browser.evaluate(FAIL)
    assert active(served) is False and browser.evaluate(FAIL) == ""
    posts = browser.evaluate("window.__posts")
    assert all(any(re.fullmatch(shape, p) for shape in BRIDGE_SHAPES) for p in posts), posts
    assert {json.loads(p)["do"] for p in posts} == {"status", "on", "off"}


def test_inside_the_app_a_refused_permission_says_where_to_allow_it(served, browser, monkeypatch):
    menu(browser, served, monkeypatch, SIZES[0].values[0], script=app_stand_in(allowed=False))
    assert wait_for(browser, ROW, 10.0)
    click(browser, "#v3-push")
    assert wait_for(browser, f"{FAIL} !== ''", 10.0)
    assert browser.evaluate(FAIL) == browser.evaluate("SalaI18n.t('v3.push.blockedApp')")
    assert browser.evaluate(STATE) == [False, False] and active(served) is False


def test_an_app_that_does_not_answer_has_no_row(served, browser, monkeypatch):
    menu(browser, served, monkeypatch, SIZES[0].values[0], script="window.salaApp = { postMessage: () => {} };")
    assert browser.evaluate(ROW) is False


def test_a_phone_browser_says_the_app_already_notifies(served, browser, monkeypatch):
    request = urllib.request.Request(served["url"] + "/api/push/subscribe", method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps({"subscription": made_up("from-the-app"), "app": True}).encode())
    with urllib.request.urlopen(request, timeout=10) as r:
        assert json.load(r)["saved"] is True
    agent = browser.evaluate("navigator.userAgent")
    browser.send("Emulation.setUserAgentOverride", {"userAgent": "Mozilla/5.0 (Linux; Android 10; K) Chrome/143.0.0.0 Mobile Safari/537.36"})
    try:
        menu(browser, served, monkeypatch, SIZES[0].values[0])
        click(browser, "#v3-push")
        assert wait_for(browser, f"{FAIL} !== ''", 10.0)
        assert browser.evaluate(FAIL) == browser.evaluate("SalaI18n.t('v3.push.inApp')")
        assert browser.evaluate(STATE) == [False, False]
    finally:
        browser.send("Emulation.setUserAgentOverride", {"userAgent": agent})


def test_the_explanation_is_behind_the_question_mark(served, browser, monkeypatch):
    menu(browser, served, monkeypatch, SIZES[0].values[0])
    words = browser.evaluate("SalaI18n.t('v3.push.tip')")
    assert words not in browser.evaluate("document.getElementById('sidebar').innerText")
    click(browser, ".v3-tip-btn[data-tip='v3.push.tip']")
    s = tip_state(browser)
    assert s["shown"] and s["text"] == words, s


def test_a_visible_page_says_so_with_no_notifications_on(served, browser):
    assert active(served) is False
    browser.open(served["url"] + "/")
    viewed = served["settings"].socket.parent / "viewed"   # what deploy.sh reads before it restarts the app
    end = time.monotonic() + 10
    while not viewed.exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert viewed.exists()
