"""The Notifications switch in the sidebar's Settings box (v3-push.js), in a browser whose permission prompt and push service are stand-ins:
a press turns it on and the server holds the subscription, a second press removes it, and a refused permission says so under the row.

SALA_PUSH_SHOTS=<folder> also saves a picture of the open menu at each size and theme.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request

import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import SCHEMES, SIZES, STRIP_UP, open_at, steady
from helpers_v3_menu_ui import click, open_menu, tip_state
from sala_web import webpush as WP

SHOTS = os.environ.get("SALA_PUSH_SHOTS")


def stand_in(permission: str) -> str:
    """A script that runs before the page's own: Notification and the service worker answer from memory, so no push service is asked."""
    sub = {"endpoint": "https://push.example.test/send/abc",
           "keys": {"p256dh": WP.b64u(WP.public_bytes(ec.generate_private_key(ec.SECP256R1()).public_key())), "auth": WP.b64u(os.urandom(16))}}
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


def menu(browser, served, monkeypatch, size, scheme="dark", permission="granted") -> None:
    open_at(browser, served, monkeypatch, "/chat", size, scheme, doc=api_chat(), scripts=[stand_in(permission)])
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


def test_the_explanation_is_behind_the_question_mark(served, browser, monkeypatch):
    menu(browser, served, monkeypatch, SIZES[0].values[0])
    words = browser.evaluate("SalaI18n.t('v3.push.tip')")
    assert words not in browser.evaluate("document.getElementById('sidebar').innerText")
    click(browser, ".v3-tip-btn[data-tip='v3.push.tip']")
    s = tip_state(browser)
    assert s["shown"] and s["text"] == words, s
