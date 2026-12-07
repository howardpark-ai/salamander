"""The sidebar's saved state and its phone drawer.

The old page (under /old/) closed the sidebar on every load and slid it in over the page by the pointer (a hover strip, a peek, a pin). The
default page has none of that: its sidebar is docked or, on a phone, a drawer (test_v3_sidebar_ui.py holds both). What is held here:
- no sidebar pref is read or written: `sideHidden` is gone from the page's state, from the prefs endpoint, and from every request the
  page makes; a leftover one in prefs.json changes nothing (the fold choice is kept in this browser, not on the server);
- a phone keeps its drawer: no edge strip, the pointer does nothing, a tap on the bar's button opens the drawer;
- (no browser) the prefs endpoint refuses the key, the page source has no trace of it, and the old stylesheet's wide rules are still there.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else skipped.
What a wrong answer costs: a state the server keeps and the next load opens with."""

from __future__ import annotations

import json
import time
from pathlib import Path

from starlette.testclient import TestClient

from sala_web.app import create_app
from sala_web.config import Settings
from conftest import CHAT_READY
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import open_at
from helpers_v3_menu_ui import click
from helpers_v3_rail_ui import SESSIONS_STUB, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_v3_sidebar_ui import side_at

STATIC = Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static"

RECORD_PREFS = """(() => { window.__prefsCalls = []; const real = window.fetch.bind(window);
  window.fetch = (u, o) => { if (/api\\/prefs/.test(String(u && u.url ? u.url : u))) window.__prefsCalls.push({ method: (o && o.method) || "GET", body: (o && o.body) || null });
    return real(u, o); }; })();"""
CLOSED = "document.getElementById('sidebar').getBoundingClientRect().right <= 0"
BODY = "[...document.body.classList].filter((c) => c.startsWith('side-')).sort()"
STATE = "document.documentElement.getAttribute('data-v3-side')"


def move(browser, x, y):
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})


def test_no_pref_is_read_or_written(served, browser, monkeypatch):
    # a leftover sideHidden in the saved prefs, from before: it opens nothing and is not served
    state = served["settings"].state_dir
    state.mkdir(parents=True, exist_ok=True)
    (state / "prefs.json").write_text(json.dumps({"sideHidden": True, "showAll": False}))
    open_at(browser, served, monkeypatch, "/chat", DESKTOP, "light", doc=api_chat(), scripts=[SESSIONS_STUB, RECORD_PREFS], ready=CHAT_READY)
    assert wait_for(browser, "!!document.getElementById('v3-wordmark') && document.documentElement.hasAttribute('data-v3-side')", 20.0)
    assert browser.evaluate(STATE) == "open"                                                  # the leftover hides nothing
    browser.evaluate("document.getElementById('v3-side-fold').click(); ''")                  # fold it, and open it again
    assert wait_for(browser, f"{STATE} === 'folded'", 5.0)
    browser.evaluate("document.getElementById('v3-side-fold').click(); ''")
    assert wait_for(browser, f"{STATE} === 'open'", 5.0)
    got = browser.evaluate("({ calls: window.__prefsCalls, hasKey: 'sideHidden' in state.prefs })")
    assert got["hasKey"] is False, got                                                       # not read into the page's state
    assert [c for c in got["calls"] if c["method"] != "GET"] == [], got                      # and nothing written: no PUT at all
    assert all("sideHidden" not in (c["body"] or "") for c in got["calls"]), got
    assert json.loads((state / "prefs.json").read_text()) == {"sideHidden": True, "showAll": False}   # the file was not touched either


def test_the_prefs_endpoint_no_longer_has_the_key(tmp_path):
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
    settings.state_dir.mkdir(parents=True)
    (settings.state_dir / "prefs.json").write_text(json.dumps({"sideHidden": True, "showAll": True}))
    c = TestClient(create_app(settings))
    assert "sideHidden" not in c.get("/api/prefs").json() and c.get("/api/prefs").json()["showAll"] is True
    r = c.put("/api/prefs", json={"sideHidden": True})
    assert r.status_code == 400 and "sideHidden" in r.json()["error"]                       # an old page's write is refused, not kept
    assert c.put("/api/prefs", json={"showTools": True}).status_code == 200
    assert "sideHidden" not in json.loads((settings.state_dir / "prefs.json").read_text())  # the leftover is dropped on the next write


def test_the_page_source_has_no_sidehidden_and_no_hide_button():
    for f in ("app.js", "index.html", "style.css", "shared.js", "sessions.js"):
        text = (STATIC / f).read_text()
        assert "sideHidden" not in text and "side-hidden" not in text and "side-hide" not in text, f


def test_a_phone_keeps_its_drawer(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", PHONE)
    assert browser.evaluate("getComputedStyle(document.getElementById('side-edge')).display") == "none"
    move(browser, 3, 400)
    time.sleep(0.4)
    assert browser.evaluate(CLOSED) and browser.evaluate(BODY) == []                          # the pointer does nothing
    click(browser, "#v3-rail-open")
    assert wait_for(browser, "(document.getAnimations().forEach((a) => a.finish()), document.getElementById('sidebar').getBoundingClientRect().left === 0)", 5.0)
    assert browser.evaluate(BODY) == ["side-open"]                                            # the drawer, as before


def test_the_keyboard_brings_it_and_the_wide_rules_are_in_the_stylesheet():
    css = (STATIC / "style.css").read_text()
    assert ":has(:focus-visible)" in css and "#side-edge" in css and "body.side-peek #sidebar" in css and "body.side-pin #sidebar" in css
    wide = css[css.index("@media (min-width: 761px) {\n  :root { --top-h"):]
    assert "#sidebar { position: fixed" in wide.split("@media (max-width")[0]
    assert "#side-open { position: fixed" in wide and ".side-head { position: fixed" in wide   # the one fixed block
