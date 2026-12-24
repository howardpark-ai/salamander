"""The chat session is named by its display name from the first frame that names it (static/app.js, v3-names.js; the served page carries the name), in a headless
Chromium (skipped when none is installed).

api/chat and api/config answer late, as on a slow network, while the session list answers early. Every node the page writes, whether or not a later
write replaces it before a frame, is recorded; none may hold the chat session's own name: not the header, the tab's title, a phone's pill, the
sidebar, the sender line with its avatar letter, or a "not running" or asleep notice. Another session keeps its name."""

from __future__ import annotations

import json
import shutil

import pytest

from conftest import NAME, register_session
from helpers_board_items_ui import wait_for
from helpers_chat_boot_ui import second_session
from helpers_chat_layer_ui import write
from test_chatturns import assistant, human

DISPLAY = "Zed"
OTHER = "demo-other"
PHONE, DESKTOP = (390, 844), (1280, 800)

# what the page writes, from the document's first node on: the text of every node added or changed, and document.title
RECORD = """(() => {
  const all = window.__drawn = [];
  const skip = (n) => !!(n.nodeType === 1 ? n : n.parentElement)?.closest("script, style");
  const take = (n) => { if (!n || skip(n)) return; const t = (n.textContent || "").trim(); if (t) all.push(t); };
  new MutationObserver((ms) => { for (const m of ms) { if (m.type === "characterData") take(m.target); else m.addedNodes.forEach(take); }
    if (document.title) all.push(document.title); })
    .observe(document, { subtree: true, childList: true, characterData: true });
})()"""

# api/config answers CONFIG_MS late and api/chat later still, as on a slow network. The page reads the session list only after api/config, so this is what
# holds the list on screen ahead of api/chat's name. __config and __chat say which has answered
CONFIG_MS, CHAT_MS = 1500, 6000
LATE = """(() => {
  const real = window.fetch.bind(window), late = { "api/config": ["__config", %d], "api/chat": ["__chat", %d] };
  for (const [flag] of Object.values(late)) window[flag] = false;
  window.fetch = (url, o) => {
    const hit = late[String(url)];
    if (!hit) return real(url, o);
    return new Promise((r) => setTimeout(r, hit[1])).then(() => real(url, o)).then((a) => { window[hit[0]] = true; return a; });
  };
})()""" % (CONFIG_MS, CHAT_MS)

UP = "location.protocol === 'http:' && typeof state !== 'undefined'"
LISTED = UP + " && !!state.selected && state.listRead"


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_CHAT_NAME", DISPLAY)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def start(browser, served, size) -> None:
    browser.send("Page.enable")
    for source in (RECORD, LATE):
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Page.navigate", {"url": f"{served['url']}/chat"})


def never_bare(browser) -> None:
    bare = browser.evaluate(f"window.__drawn.filter((t) => t.includes({json.dumps(NAME)})).slice(0, 8)")
    assert bare == [], f"the session's own name was drawn: {bare}"


HEAD = "document.querySelector('#title .name').textContent"
PILL = "[document.querySelector('.v3-pill-face').textContent, document.querySelector('.v3-pill-name').textContent]"


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_the_chat_session_is_never_named_by_its_session_name_on_a_cold_start_or_a_reload(browser, served, size):
    second_session(served)
    write(served, human("are you there", 1), assistant("yes", 2))   # a reply, so a sender line is drawn
    start(browser, served, size)
    for load in ("cold", "reload"):
        # the list is in and the chat session selected, api/chat not yet answered
        assert wait_for(browser, f"{LISTED} && !window.__chat && {HEAD} !== 'Select a session'", 60.0), load
        never_bare(browser)
        early = browser.evaluate(f"[window.__chat, {HEAD}, document.title, {PILL}]")
        assert early == [False, DISPLAY, DISPLAY + " \u00b7 sala", ["Z", DISPLAY]], (load, early)
        assert wait_for(browser, "document.querySelector('#chat .v3-name')?.textContent === " + json.dumps(DISPLAY), 30.0), load
        assert wait_for(browser, "window.__chat && window.__config", 30.0), load
        never_bare(browser)
        assert browser.evaluate(f"[{HEAD}, document.title]") == [DISPLAY, DISPLAY + " \u00b7 sala"]
        browser.send("Page.reload")
        assert wait_for(browser, "window.__chat === false", 30.0), load


def test_a_chat_session_that_is_not_running_is_named_by_its_display_name(browser, served):
    for f in (served["settings"].claude_dir / "sessions").glob("*.json"):
        f.unlink()
    start(browser, served, DESKTOP)
    assert wait_for(browser, f"{UP} && window.__chat && window.__config && state.listRead", 60.0)
    never_bare(browser)
    assert wait_for(browser, f"{HEAD}.includes({json.dumps(DISPLAY)})", 30.0), browser.evaluate(HEAD)
    never_bare(browser)


def test_another_session_keeps_its_own_name(browser, served):
    second_session(served)
    sid = register_session(served, OTHER, "bbbbbbbb-0000-4000-8000-000000000002")
    start(browser, served, DESKTOP)
    assert wait_for(browser, f"{UP} && window.__chat && state.listRead", 60.0)
    browser.send("Page.navigate", {"url": f"{served['url']}/s/{sid}"})
    assert wait_for(browser, f"{UP} && {HEAD} === {json.dumps(OTHER)} && document.title === {json.dumps(OTHER + ' \u00b7 sala')}", 60.0)
