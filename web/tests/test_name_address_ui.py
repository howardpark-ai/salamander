"""Outside Advanced, a session's name is never the address in the tab, in a headless Chromium (static/address.js, app.js; the server's side and the
script's rules: test_name_address.py).

Held here:
  - /s/<an old name of the chat session>, Advanced off, ends on /chat with the chat session's current transcript, and no history entry of the tab holds the name;
  - a link to another session (the page's own link writer, `viewHref`) names its id, a click on it leaves an address with the id and never the name, and the chat
    session's link is /chat;
  - Advanced on keeps the name in the address, as before.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. Every name is invented; ids are made at run time."""

from __future__ import annotations

import json
import urllib.request
import uuid

from conftest import CHAT_READY, NAME, SID
from helpers_chat_session_view_ui import NO_LAYER, api_chat, stub
from helpers_board_items_ui import wait_for

OLD = "demo-old-name"
PEER = "demo-peer"
PEER_ID = str(uuid.uuid4())
CHAT_ID = str(uuid.uuid4())

OPEN = f"state.selected === {json.dumps(NAME)} && " + CHAT_READY


def registry(served) -> None:
    st = served["settings"].sala_state_dir
    st.mkdir(parents=True, exist_ok=True)
    rows = [{"id": CHAT_ID, "name": NAME, "aliases": [OLD], "project": "projects/demo-a", "role": "front", "state": "live", "created": "2026-01-01T00:00:00Z",
             "retired_at": None, "transcripts": [{"id": SID, "why": "add"}]},   # the chat view reads the registry's transcripts
            {"id": PEER_ID, "name": PEER, "aliases": [], "project": "projects/demo-a", "role": "back", "state": "live", "created": "2026-01-02T00:00:00Z",
             "retired_at": None, "transcripts": []}]
    (st / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {r["id"]: r for r in rows}}))


def advanced(served, on: bool) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": on}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def open_at(browser, served, path: str, ready: str) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NO_LAYER})   # the chat view's own answer is a stand-in and its thread is drawn by the shared script
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(api_chat())})
    browser.width, browser.height = 1280, 800
    browser.open(f"{served['url']}{path}", dark=True, keep_advanced=True)   # these tests set Advanced themselves
    browser.wait_ready(ready)


def entries(browser) -> list[str]:
    return [e["url"] for e in browser.send("Page.getNavigationHistory")["entries"]]


def test_an_old_name_outside_advanced_ends_on_the_chat_view_with_the_current_transcript(served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    registry(served)
    advanced(served, False)
    open_at(browser, served, f"/s/{OLD}", OPEN)
    assert browser.evaluate("location.pathname") == "/chat"
    assert browser.evaluate("SalaAddress.here()") == "#chat"
    assert not [u for u in entries(browser) if OLD in u or f"/s/{NAME}" in u], entries(browser)


def test_a_link_and_a_click_outside_advanced_write_the_id_or_the_chat_view_never_the_name(served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    registry(served)
    advanced(served, False)
    open_at(browser, served, "/chat", OPEN)
    browser.evaluate(f"state.byName.set({json.dumps(PEER)}, Object.assign({{}}, state.byName.get({json.dumps(NAME)}), {{ name: {json.dumps(PEER)}, agentId: {json.dumps(PEER_ID)}, chat: false }})); ''")
    link = browser.evaluate(f"[viewHref('#s=' + encodeURIComponent({json.dumps(PEER)}), 's/{PEER}'), viewHref('#s=' + encodeURIComponent({json.dumps(NAME)}), 's/{NAME}')]")
    assert link == [f"s/{PEER_ID}", "chat"], link
    browser.evaluate(f"(() => {{ const a = document.createElement('a'); a.id = 't-link'; a.href = viewHref('#s=' + encodeURIComponent({json.dumps(PEER)}), 's/{PEER}'); a.textContent = 'x'; document.body.append(a); a.click(); }})(); ''")
    assert wait_for(browser, f"location.pathname === '/s/{PEER_ID}'", 10.0), browser.evaluate("location.pathname")
    assert not [u for u in entries(browser) if f"/s/{PEER}" in u or f"/s/{NAME}" in u], entries(browser)


def test_with_advanced_on_the_name_stays_in_the_address(served, browser, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    registry(served)
    advanced(served, True)
    open_at(browser, served, f"/s/{NAME}", OPEN)
    assert browser.evaluate("location.pathname") == f"/s/{NAME}"
    assert browser.evaluate(f"viewHref('#s=' + encodeURIComponent({json.dumps(NAME)}), 'x')") == f"s/{NAME}"
