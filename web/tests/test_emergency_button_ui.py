"""The emergency button in a headless Chromium at a phone's width, 390 x 844 (web/docs/spec/emergency-link.md; skipped where no browser is installed).

The board server is an address nothing answers on, and the browser sends the identity header on every request, as the proxy in front would. The owner opens the
address alone, sees one button, taps it and is in the app; the address is made up.

Not held here: the rules of the button (test_emergency_button.py), a real sign-in proxy, a home-screen icon."""

from __future__ import annotations

import base64
import hashlib
import socket
import time

import jwt
import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_menu_ui import click, open_menu
from sala_web import appgoogle as AG
from test_app_google import KEY, PEM

OWNER = "owner@example.test"
IDENT = "X-Forwarded-User"
ROUTE = "/app-signin/link"


@pytest.fixture
def silent_board(monkeypatch, tmp_path):
    """The settings the button needs, with a board server that does not answer: a port that is held and never listened on."""
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))
        monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
        monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", IDENT)
        monkeypatch.delenv("SALA_ACCOUNT_SOURCE", raising=False)
        monkeypatch.delenv("SALA_TRUSTED_PROXY_KEY_FILE", raising=False)
        monkeypatch.setenv("SALA_SIGNIN_CHECK_URL", "http://127.0.0.1:%d" % closed.getsockname()[1])
        monkeypatch.setenv("SALA_SIGNIN_CHECK_DECIDES", "1")
        yield


BUTTON = """(() => { const b = document.getElementById('go'); if (!b || !b.getClientRects().length) return null; const r = b.getBoundingClientRect();
  return { text: b.textContent.trim(), w: r.width, h: r.height, l: r.left, r: r.right, wide: document.documentElement.scrollWidth }; })()"""


def test_on_a_phone_one_tap_on_the_address_alone_opens_sala(browser, silent_board, served):
    browser.send("Network.enable")
    browser.send("Network.setExtraHTTPHeaders", {"headers": {IDENT: OWNER}})
    browser.send("Page.enable")
    browser.open(served["url"] + ROUTE)          # sets the phone's viewport too
    assert wait_for(browser, "document.readyState === 'complete' && !!document.getElementById('go')", 15.0)
    got = browser.evaluate(BUTTON)
    assert got, "the address alone shows no button"
    assert got["text"] == "Sign in" and got["h"] >= 48 and got["w"] >= 200 and got["l"] >= 0 and got["r"] <= 390 and got["wide"] <= 390
    click(browser, "#go")
    assert wait_for(browser, "location.pathname === '/' && !!document.getElementById('sidebar')", 30.0), browser.evaluate("document.body.innerText")
    assert wait_for(browser, "fetch('/api/harness').then((r) => { window.__harness = r.status }), window.__harness === 200", 10.0)


@pytest.fixture
def no_proxy(silent_board, monkeypatch, tmp_path):
    """The sign-in gate switched off: no identity header, only the app sign-in's files; Google's keys are the test's."""
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER")
    (tmp_path / "client").write_text("1234-example.apps.example.invalid\n")
    (tmp_path / "secret").write_bytes(b"k" * 40)
    monkeypatch.setenv(AG.CLIENT_ID_ENV, str(tmp_path / "client"))
    monkeypatch.setenv(AG.SECRET_ENV, str(tmp_path / "secret"))
    monkeypatch.setattr(AG.AppGoogle, "key_for", lambda self, kid: KEY.public_key())


def test_with_no_proxy_the_page_sends_to_google_and_one_tap_opens_sala(browser, no_proxy, served):
    browser.send("Network.enable")
    # no real Google: the test is its answer
    browser.send("Network.setBlockedURLs", {"urls": ["*accounts.google.com*"]})
    browser.send("Page.enable")
    browser.open(served["url"] + ROUTE)
    tried = None
    for _ in range(100):                  # the page tries to leave for Google, which the block turns into an error page
        cookies = browser.send("Network.getAllCookies")["cookies"]
        tried = next((c["value"] for c in cookies if c["name"] == "__Host-sala_owner_try"), None)
        if tried and browser.evaluate(f"!location.href.startsWith({served['url']!r})"):
            break
        time.sleep(0.1)
    assert tried and browser.evaluate(f"!location.href.startsWith({served['url']!r})"), \
        "the page did not leave for Google"
    now = int(time.time())
    token = jwt.encode(
        {"iss": "https://accounts.google.com", "aud": "1234-example.apps.example.invalid", "email": OWNER,
         "email_verified": True,
         "nonce": base64.urlsafe_b64encode(hashlib.sha256(tried.encode()).digest()).rstrip(b"=").decode(),
         "iat": now, "exp": now + 600}, PEM, algorithm="RS256", headers={"kid": "k1"})
    browser.open(f"{served['url']}/oauth2/callback#id_token={token}")
    assert wait_for(browser, "location.pathname === '/app-signin/link' && !!document.getElementById('press')"
                             " && !!document.getElementById('press').value", 15.0), \
        browser.evaluate("document.body.innerText")
    assert browser.evaluate(BUTTON)["text"] == "Sign in"
    click(browser, "#go")
    assert wait_for(browser, "location.pathname === '/' && !!document.getElementById('sidebar')", 30.0), \
        browser.evaluate("document.body.innerText")
    # the way back: the menu names the owner, and Sign out ends the button's session
    ready = ("document.readyState === 'complete' && !!document.getElementById('v3-rail-open')"
             " && !!document.getElementById('v3-acc-pop')")
    assert wait_for(browser, ready, 15.0)
    open_menu(browser)
    named = ("(() => { const a = document.querySelector('#v3-acc-out');"
             " if (!a || !a.getClientRects().length) return false; a.scrollIntoView();"
             f" return document.getElementById('v3-sec-account').textContent.includes({OWNER!r}); }})()")
    assert wait_for(browser, named, 10.0), "no owner or no Sign out in the menu"
    click(browser, "#v3-acc-out")
    said = "document.body.innerText"
    assert wait_for(browser, said + ".includes('signed out')", 15.0), browser.evaluate(said)
    left = {c["name"] for c in browser.send("Network.getAllCookies")["cookies"]}
    assert not left & {"__Host-sala_owner", "__Host-sala_emergency"}
