"""A window with no numbered options on the session page, at phone width in both colour schemes: its words, one button
and no other, the waiting message that names it; a press closes it and the message goes in. The pane is a made-up
screen behind the app's real routes. Runs in a headless Chromium when one is installed, else is skipped. All names are
invented. SALA_SHOTS=<folder> keeps a picture of each."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import pytest

from helpers_board_items_ui import wait_for
from helpers_window_screens import AUTO_MODE, AUTO_TITLE, IDLE
from sala_web import tmuxio as T

CARD = ".q-card.q-window"


@pytest.fixture
def pane(monkeypatch):
    state = {"screen": AUTO_MODE, "box": "", "keys": [], "sent": []}

    async def pane_pid(_settings, _pane):
        return os.getpid()

    async def capture(_settings, _pane):
        if state["screen"] == IDLE and state["box"]:
            return IDLE.replace("❯ ", "❯ " + state["box"])
        return state["screen"]

    async def send_key(_settings, _pane, key):
        state["keys"].append(key)
        if key == "Escape":
            state["screen"] = IDLE

    async def paste(_settings, _pane, text):
        state["box"] += text

    async def send_enter(_settings, _pane):
        state["sent"].append(state["box"])
        state["box"] = ""

    for name, fake in (("pane_pid", pane_pid), ("capture", capture), ("send_key", send_key), ("paste", paste),
                       ("send_enter", send_enter)):
        monkeypatch.setattr(T, name, fake)
    return state


@pytest.mark.parametrize("served", [{"status": "waiting"}], indirect=True)
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_card_has_one_button_that_closes_the_window_and_the_message_goes_in(served, pane, browser, scheme):
    browser.open(f"{served['url']}/s/{served['name']}", dark=False)
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    browser.wait_ready()
    assert wait_for(browser, f"!!document.querySelector('{CARD}')", 20.0)
    assert browser.evaluate(f"document.querySelector('{CARD} .q-title').textContent") == AUTO_TITLE
    controls = f"[...document.querySelectorAll('{CARD} button, {CARD} input')].map((b) => b.textContent)"
    assert browser.evaluate(controls) == ["Close window (Esc)"]
    browser.evaluate("setText('look at the logs'); send(); ''")
    said = f"close the “{AUTO_TITLE}” window first"
    assert wait_for(browser, f"document.getElementById('chat').textContent.includes('{said}')", 20.0)
    assert browser.evaluate("document.scrollingElement.scrollWidth <= document.documentElement.clientWidth")
    assert browser.evaluate(f"document.querySelector('{CARD} button').getBoundingClientRect().height") >= 43.5
    if shots := os.environ.get("SALA_SHOTS"):
        browser.evaluate(f"document.querySelector('{CARD}').scrollIntoView({{ block: 'end' }}); ''")
        data = browser.send("Page.captureScreenshot", {"format": "png"})["data"]
        Path(shots, f"window-card-{scheme}.png").write_bytes(base64.b64decode(data))
    assert pane["keys"] == [] and pane["sent"] == []
    browser.evaluate(f"document.querySelector('{CARD} button').click(); ''")
    assert wait_for(browser, f"!document.querySelector('{CARD}')", 20.0)
    assert pane["keys"] == ["Escape"]
    for _ in range(100):
        if pane["sent"]:
            break
        browser.evaluate("new Promise((done) => setTimeout(done, 100))")
    assert len(pane["sent"]) == 1 and "look at the logs" in pane["sent"][0]
