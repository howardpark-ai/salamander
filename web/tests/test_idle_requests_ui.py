"""What an idle page asks the server for, screen by screen, in a real page.

A page is loaded with made-up data, then its clock is stopped and moved by hand: ten idle minutes pass in a few seconds. The
requests are counted as the browser sends them (DevTools), by path template, visible and then hidden.

- a hidden page sends no request at all, and asks for the config and the open count at once when it is shown again;
- a card the server's configuration turns off is never asked for; one that is on still appears;
- the account is read at load and when the account menu opens, not on every sidebar repaint;
- the Machines and Usage tabs do not poll the Agents list, whose tab count and fleet line stay current.

The page's clock is a small one of this file's own (CI has a Chromium but no Playwright): setTimeout, setInterval and Date, which
run with real time until the test pauses them. Runs in a headless Chromium when one is installed, else skipped (conftest.py).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections import Counter
from urllib.parse import urlsplit

import pytest

from conftest import NAME, advanced_on
from sala_web import app as A
from sala_web import routes_logincard, usagecard
from sala_web import sessions as S

IDLE_S, STEP_S = 600, 5

CLOCK = """(() => {
  const RealDate = Date, every = setInterval.bind(window), later = setTimeout.bind(window);
  const timers = new Map();   // id -> { due, gap, fn, args }
  let now = RealDate.now(), real = now, seq = 1, paused = false;
  function run(until) {
    for (;;) {
      let id = null, t = null;
      for (const [k, v] of timers) if (v.due <= until && (!t || v.due < t.due)) { id = k; t = v; }
      if (!t) break;
      now = Math.max(now, t.due);
      if (t.gap) t.due += t.gap; else timers.delete(id);
      try { t.fn(...t.args); } catch (e) { later(() => { throw e; }); }
    }
    now = until;
  }
  const add = (fn, ms, repeat, args) => {
    const gap = Math.max(Number(ms) || 0, repeat ? 1 : 0);
    timers.set(seq, { due: now + gap, gap: repeat ? gap : 0, fn, args });
    return seq++;
  };
  window.setTimeout = (fn, ms, ...args) => add(fn, ms, false, args);
  window.setInterval = (fn, ms, ...args) => add(fn, ms, true, args);
  window.clearTimeout = window.clearInterval = (id) => { timers.delete(id); };
  window.Date = class extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(now); }
    static now() { return now; }
  };
  every(() => { const t = RealDate.now(); if (!paused) run(now + t - real); real = t; }, 10);
  window.__clock = { pause() { paused = true; }, advance(ms) { run(now + ms); } };
  window.__hidden = false;
  Object.defineProperty(document, 'hidden', { get: () => window.__hidden, configurable: true });
  Object.defineProperty(document, 'visibilityState', { get: () => window.__hidden ? 'hidden' : 'visible', configurable: true });
})()"""

# the server says push is on for this device (the page then beats its presence)
PUSH_ON = """(() => { const real = window.fetch.bind(window);
  window.fetch = async (u, o) => { const r = await real(u, o); return String(u) === 'api/push' ? new Response('{"active":true}') : r; }; })()"""


def template(url: str) -> str:
    path = urlsplit(url).path
    path = re.sub(r"/api/s/\d+/", "/api/s/{pid}/", path)
    return re.sub(r"/api/lanes/[^/]+", "/api/lanes/{lane}", path)


class Page:
    """The app's page on the fixture's Chromium, with the clock above and its requests counted."""

    def __init__(self, c, served: dict, path: str, push: bool = False):
        self.c, self.origin = c, served["url"] + "/"
        advanced_on(served)
        c.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        c.send("Page.enable")
        c.send("Network.enable")
        c.send("Network.setBypassServiceWorker", {"bypass": True})
        for script in (CLOCK, *([PUSH_ON] if push else [])):
            c.send("Page.addScriptToEvaluateOnNewDocument", {"source": script})
        c.events.clear()
        c.send("Page.navigate", {"url": served["url"] + path})
        if path == "/terminal":   # its own page, with no app.js to wait for
            self.until("document.readyState === 'complete' && !!window.__clock")
        else:
            c.wait_ready()
        time.sleep(1.0)
        c.evaluate("__clock.pause()")
        time.sleep(0.3)
        self.loaded = self.taken()

    def taken(self) -> Counter:
        """The requests sent to the app's origin since the last call (a web font from elsewhere is not the app asking)."""
        self.c.evaluate("0")   # the DevTools events waiting in the pipe are read with the answer
        sent = Counter(template(e["params"]["request"]["url"]) for e in self.c.events
                       if e.get("method") == "Network.requestWillBeSent" and e.get("sessionId") == self.c.session
                       and e["params"]["request"]["url"].startswith(self.origin))
        self.c.events.clear()
        return sent

    def idle(self, seconds: int = IDLE_S) -> Counter:
        for _ in range(seconds // STEP_S):
            self.c.evaluate(f"__clock.advance({STEP_S * 1000})")
            time.sleep(0.02)   # what was asked is answered, so a timer set by the answer is set
        time.sleep(0.2)
        return self.taken()

    def visibility(self, hidden: bool) -> Counter:
        """Hide or show the page; what that change itself sends."""
        self.c.evaluate(f"window.__hidden = {json.dumps(hidden)}; document.dispatchEvent(new Event('visibilitychange'))")
        time.sleep(0.5)
        return self.taken()

    def until(self, condition: str, timeout: float = 20.0):
        end = time.time() + timeout
        while True:
            try:
                got = self.c.evaluate(condition)
            except RuntimeError:
                got = None
            if got:
                return got
            assert time.time() < end, f"never true: {condition}"
            time.sleep(0.1)


@pytest.fixture
def same_origin_board(served, monkeypatch):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"])   # the board on the page's own origin, as behind one front door
    monkeypatch.delenv("SALA_LOGIN_CARD", raising=False)
    monkeypatch.delenv("SALA_USAGE_CARD", raising=False)


SCREENS = [
    ("root", "/", "idle", ""),
    ("lane", "/lane/subscription-2", "idle", ""),
    ("machines", "/machines", "idle", ""),
    ("usage", "/usage", "idle", ""),
    ("jobs", "/jobs", "idle", ""),
    ("new-session", "/new", "idle", ""),
    ("search", "/search", "idle", ""),
    ("terminal", "/terminal", "idle", ""),
    ("session-busy", "/s/" + NAME, "busy", ""),
    ("session-waiting", "/s/" + NAME, "waiting", ""),
    ("chat", "/chat", "idle", "chat"),
    ("chat-push-on", "/chat", "idle", "chat push"),
]


@pytest.mark.parametrize("served,screen", [pytest.param({"status": s[2]}, s, id=s[0]) for s in SCREENS], indirect=["served"])
def test_idle_screen(served, screen, same_origin_board, monkeypatch, browser):
    label, path, _status, opts = screen
    if "chat" in opts:
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    page = Page(browser, served, path, push="push" in opts)
    visible = page.idle()
    page.visibility(hidden=True)
    hidden = page.idle()
    shown = page.visibility(hidden=False)
    print("\nIDLE " + json.dumps({"screen": label, "visible": sum(visible.values()), "hidden": sum(hidden.values()),
                                  "visible_by_path": dict(sorted(visible.items())), "hidden_by_path": dict(sorted(hidden.items()))}), flush=True)

    assert not hidden, f"a hidden page asked: {dict(hidden)}"
    every = page.loaded + visible
    assert not every["/api/s/{pid}/logincard"] and not every["/api/s/{pid}/usagecard"], f"a card that is off was asked for: {dict(every)}"
    assert not visible["/api/account"], f"the account was read again by an idle page: {visible['/api/account']}"
    if label in ("machines", "usage"):
        assert not visible["/api/overview"], f"the hidden Agents list was polled: {visible['/api/overview']}"
        assert visible["/api/quota"], "the lane cards above the tab are still read"
    if label != "terminal":
        assert page.loaded["/api/account"] == 1, page.loaded
        assert visible["/api/config"], "a visible page still checks for a new version"
        assert shown["/api/config"] and shown["/open-counts.json"], f"a page shown again catches up at once: {dict(shown)}"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_card_turned_on_still_appears(served, same_origin_board, monkeypatch, browser):
    async def login_card(_settings, *_args, **_kw):
        return 0, json.dumps({"card": {"state": "open"}})

    monkeypatch.setattr(routes_logincard, "_run", login_card)
    monkeypatch.setattr(usagecard, "card", lambda *_a: {"card": {"state": "limit", "limit": "session", "resetsAt": None, "passed": False}})
    page = Page(browser, served, "/s/" + NAME)
    assert not browser.evaluate("!!document.querySelector('.lc-card')"), "no card while both are off"
    monkeypatch.setenv("SALA_LOGIN_CARD", "on")
    monkeypatch.setenv("SALA_USAGE_CARD", "on")
    sent = page.idle(90)   # the next version check reads the switches, the next list poll syncs the cards
    assert sent["/api/s/{pid}/logincard"] and sent["/api/s/{pid}/usagecard"], sent
    page.until("!!document.querySelector('.lc-card:not(.uc-card)') && !!document.querySelector('.uc-card')")
    monkeypatch.setenv("SALA_LOGIN_CARD", "off")
    monkeypatch.setenv("SALA_USAGE_CARD", "off")
    page.idle(90)
    assert not browser.evaluate("!!document.querySelector('.lc-card')"), "a card turned off goes away"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_account_is_read_when_its_menu_opens(served, same_origin_board, browser):
    page = Page(browser, served, "/")
    assert page.loaded["/api/account"] == 1
    assert not page.idle(120)["/api/account"]
    browser.evaluate("document.getElementById('v3-acc-row').click()")
    time.sleep(0.5)
    assert page.taken()["/api/account"] == 1


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_agents_count_and_fleet_line_stay_current_on_the_machines_tab(served, same_origin_board, browser):
    registry = served["settings"].claude_dir / "sessions"
    page = Page(browser, served, "/machines")
    page.until("document.getElementById('ov-n-agents').textContent === '1'")
    other = subprocess.Popen(["sleep", "600"])
    try:
        first = json.loads((registry / f"{os.getpid()}.json").read_text())
        (registry / f"{other.pid}.json").write_text(json.dumps(
            {**first, "pid": other.pid, "sessionId": "other", "name": "other-fake", "status": "waiting", "procStart": S.proc_start(other.pid)}))
        sent = page.idle(30)
        assert not sent["/api/overview"] and sent["/api/sessions"], sent
        page.until("document.getElementById('ov-n-agents').textContent === '2'")
        assert "1" in browser.evaluate("document.getElementById('v3-fleet').textContent")
        browser.evaluate("document.getElementById('ov-tab-sessions').click()")
        time.sleep(1.0)
        assert page.taken()["/api/overview"] == 1, "back on the Agents tab its list is read at once"
        page.until("document.getElementById('sp-table').textContent.includes('other-fake')")
    finally:
        other.kill()
        other.wait()


@pytest.fixture
def static_copy(tmp_path, monkeypatch):
    """The app serves this copy of static/, which the test changes the way a release does (it must come before `served`)."""
    dst = tmp_path / "static"
    shutil.copytree(A.STATIC, dst)
    monkeypatch.setattr(A, "STATIC", dst)
    return dst


def test_a_page_shown_again_learns_of_a_new_version(static_copy, served, same_origin_board, browser):
    page = Page(browser, served, "/")
    page.idle(60)   # the first load's own follow-up asks are done
    page.visibility(hidden=True)
    app_js = static_copy / "app.js"
    app_js.write_text(app_js.read_text() + "\n// a release changed the page\n")
    assert not page.idle()
    assert browser.evaluate("upd.available") is False
    page.visibility(hidden=False)
    page.until("upd.available && !document.getElementById('update-banner').hidden")
