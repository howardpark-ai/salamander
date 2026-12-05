"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import socket
import threading
import time
import urllib.request
from sala_web import credit as CR
from sala_web import sessions as S
from sala_web.app import create_app
from sala_web.config import Settings

from test_credit import wait_for

TOKEN = "[masked secret]"

USAGE = {"limits": [{"kind": "session", "percent": 12, "severity": "normal", "resets_at": "2026-10-14T10:10:00Z"}]}

SINCE = "2026-01-05T03:00:00Z"   # 07:00 +04 Mon Jan 5th


def creds(d, sub="max", tier="tier_a_20x"):
    d.mkdir(parents=True, exist_ok=True)
    (d / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {
        "accessToken": TOKEN, "refreshToken": "fake-refresh", "expiresAt": int((time.time() + 3600) * 1000),
        "subscriptionType": sub, "rateLimitTier": tier}}))


def record(path, *rows):
    """sala's lane-state.tsv: lane, state, reason, since, posted, by."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join("\t".join(r) + "\n" for r in rows))


@pytest.fixture
def world(tmp_path, monkeypatch):
    claude, team = tmp_path / "claude", tmp_path / "claude-team"
    (claude / "sessions").mkdir(parents=True)
    creds(claude)
    creds(team, sub="team", tier="tier_b")
    monkeypatch.setattr(S, "LANE_DIRS", {"subscription-2": team})
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))   # this machine's API-credit record (apicredit.py) is never read
    sala_state = tmp_path / "sala-state"
    sala_state.mkdir()
    # sala's names for the lanes (`sala lane names --json` writes the same table to this file): the pills read them
    (sala_state / "lane-names.json").write_text(json.dumps({"lanes": [
        {"code": "subscription-1", "display": "Ultra", "aliases": ["max"]}, {"code": "subscription-2", "display": "Team", "aliases": ["team"]}]}))
    key = tmp_path / "admin-key"
    key.write_text("admin-key-not-real")
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-none", roles_cmd=["false"], sala_models=tmp_path / "none.tsv",
                        sala_state_dir=sala_state, admin_key=key)
    app = create_app(settings)
    calls, spend = [], []
    app.state.quota.fetch = lambda token: calls.append(token) or USAGE
    monkeypatch.setattr(CR, "compute", lambda k, fetch, now, reset=None: spend.append(k) or {
        "todayUsd": 1.0, "monthUsd": 2.0, "consoleUrl": CR.CONSOLE_URL, "unpriced": [], "estimatedFrom": None,
        "monthEstimatedUsd": 0, "usageThrough": None})
    return {"app": app, "settings": settings, "calls": calls, "spend": spend, "rec": sala_state / "lane-state.tsv",
            "tmp": tmp_path, "state": tmp_path / "state"}


def quota_lanes(client):
    for _ in range(200):
        r = client.get("/api/quota")
        assert r.status_code == 200 and TOKEN not in r.text
        got = {x["lane"]: x for x in r.json()["lanes"]}
        if not any(x.get("refreshing") for x in got.values()):
            return got
        time.sleep(0.02)
    raise AssertionError("the quota refresh never landed")

# ── the card on the page ─────────────────────────────────────────────────────
CARDS = """(() => [...document.querySelectorAll("#q-cards > *")].map((c) => ({
  cls: c.className, text: c.textContent.trim(), bars: c.querySelectorAll(".q-bar, [role=progressbar]").length,
  rows: c.querySelectorAll(".q-row").length, h: Math.round(c.getBoundingClientRect().height),
  w: Math.round(c.getBoundingClientRect().width), right: c.getBoundingClientRect().right,
  pills: [...c.querySelectorAll(".q-head .sp-pill:not(.lane-chip)")].map((p) => p.textContent.trim()),
  plan: (c.querySelector(".q-head .q-plan") || {}).textContent || null,
  line: (c.querySelector(".q-dormant-line") || {}).textContent || null,
  chips: [...c.querySelectorAll(".q-head .lane-chip")].map((x) => x.textContent),
  chipCls: (c.querySelector(".q-head .lane-chip") || {}).className || null,
  chipLeftOfDetails: (() => { const ch = c.querySelector(".q-head .lane-chip"), d = c.querySelector(".q-head .q-details");
    return !!ch && !!d && ch.nextElementSibling === d && ch.getBoundingClientRect().right <= d.getBoundingClientRect().left + 0.5; })(),
  headBottom: c.querySelector(".q-head") ? c.querySelector(".q-head").getBoundingClientRect().bottom : null,
  lineTop: c.querySelector(".q-dormant-line") ? c.querySelector(".q-dormant-line").getBoundingClientRect().top : null,
  billing: !!c.querySelector(".c-bill") })))()"""


@pytest.fixture
def page(world):
    import uvicorn

    servers = []

    def start():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(world["app"], host="127.0.0.1", port=port, log_level="warning"))
        t = threading.Thread(target=server.run, daemon=True)
        t.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        servers.append((server, t))
        return f"http://127.0.0.1:{port}"

    yield start
    for server, t in servers:
        server.should_exit = True
        t.join(timeout=10)


def adv(url):
    """The page's address with Advanced saved on: v3 draws a lane card's "Details ›" link and a lane's page only then (v3-advanced.js)."""
    req = urllib.request.Request(url + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()
    return url


def open_overview(browser, url, width=390):
    browser.width, browser.height = width, 844
    browser.open(f"{url}/#sessions")
    if width <= 760:   # a phone folds the lane cards into one chip strip: a tap opens them
        assert wait_for(browser, "document.readyState !== 'loading' && !!document.getElementById('q-strip') && getComputedStyle(document.getElementById('q-strip')).display !== 'none'")
        browser.evaluate("if (!document.getElementById('quota').classList.contains('q-open')) document.getElementById('q-strip').click(); ''")
        assert wait_for(browser, "document.getElementById('quota').classList.contains('q-open')")

FRI = "2026-01-05T20:30:00Z"   # 00:30 +04 Tue Jan 6th
