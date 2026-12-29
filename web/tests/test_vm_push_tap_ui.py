"""The tap on a notification for another machine's session (vmpush.py, notify.py), in headless Chromium: the address
the notifier writes opens that session, never this machine's session of the same name, and never the chat. The other
machine is test_remote_host_ui.py's stub of fetch and EventSource in the page; all values are invented."""

from __future__ import annotations

import http.client
import time

import pytest

from conftest import SID, advanced_on, register_session
from helpers_board_items_ui import wait_for
from sala_web import notify as NF
from sala_web import vmpush as VP
from sala_web import webpush as WP
from test_remote_host_ui import HOST, STUB


def tapped_address(settings, name: str, agent: str) -> str:
    """The url of the notification for one reply of the session `name` on HOST, as the notifier makes it."""
    now = time.time()
    notifier = NF.Notifier(settings, WP.Store(settings.state_dir), NF.Presence(), now=lambda: now, grace=0)
    said = {"id": "r-1", "agent": agent, "kind": "reply", "ts": int(now * 1000), "who": name, "chat": False}
    state = {"since": now - 60, "done": {}, "vms": {HOST: now - 60}}
    prefs = NF.Prefs(yourmove=False, replies="chat", scheduled=True, preview="line", quiet=None)
    (event,) = notifier._vm_events(state, {HOST: VP.clean({"events": [said]})}, prefs)
    return event["url"]


@pytest.mark.parametrize("advanced", [False, True], ids=["plain", "advanced"])
def test_the_tap_opens_the_session_on_the_other_machine(served, browser, monkeypatch, advanced):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", HOST)
    name = served["name"]
    agent = register_session(served, name, SID)   # this machine's session has the same name and id
    if advanced:
        advanced_on(served)
    url = tapped_address(served["settings"], name, agent)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.width = 1280
    browser.open(f"{served['url']}/{url}")
    browser.wait_ready()
    far = "document.querySelector('#chat').textContent.includes('words from the other machine')"
    shown = "location.pathname + ' | ' + document.querySelector('#chat').textContent"
    assert wait_for(browser, far), browser.evaluate(shown)
    assert browser.evaluate("state.selected") == f"{name}@{HOST}"
    assert browser.evaluate("document.querySelector('#title .name').textContent") == name + HOST

    browser.open(browser.evaluate("location.href"))   # the address the page left behind opens it again
    browser.wait_ready()
    assert wait_for(browser, far), browser.evaluate("location.pathname")


def test_a_name_at_a_machine_that_is_not_linked_still_goes_to_the_chat(served, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", HOST)
    to = http.client.HTTPConnection("127.0.0.1", int(served["url"].rsplit(":", 1)[1]), timeout=10)
    try:
        for ref, status in ((f"other%40{HOST}", 200), ("other%40elsewhere", 302), (HOST, 302)):
            to.request("GET", f"/s/{ref}")
            answer = to.getresponse()
            answer.read()
            assert (ref, answer.status) == (ref, status)
    finally:
        to.close()
