"""/chat on this machine while the chat session lives in a VM (SALA_CHAT_HOST), in headless Chromium against two real
apps: the VM's thread is drawn, a line typed there is typed into the VM's session once, and the session's old address
opens the same chat. All values are invented."""

from __future__ import annotations

import time

import pytest

from helpers_serve import serve_app
from test_chat_host import AGENT, FAR, OLD, apps  # noqa: F401  (the fixture)
from test_peers import ADDRESS, certificate, clean  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER

THREAD = "document.querySelector('#chat').textContent"


@pytest.fixture
def served_apps(apps, browser):
    here = apps[0]
    server, thread, port = serve_app(here)
    browser.send("Network.enable")
    browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
    try:
        yield browser, f"http://127.0.0.1:{port}", apps[3]
    finally:
        here.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.parametrize("path", ["/chat", f"/s/{AGENT}"])
def test_the_page_draws_the_vm_s_chat_and_sends_to_it(served_apps, path):
    browser, url, pane = served_apps
    browser.open(url + path)
    browser.wait_ready()
    until(browser, f"{THREAD}.includes('{FAR}')")
    until(browser, "location.pathname === '/chat' && state.current && state.current.name === 'ada@vm-a'")
    assert browser.evaluate(f"!{THREAD}.includes('{OLD}') && !document.querySelector('.ref-page')")
    browser.evaluate("setText('typed on the page'); refreshSendButton(); document.querySelector('#send').click()")
    end = time.monotonic() + 40
    while not pane.submitted and time.monotonic() < end:
        time.sleep(0.2)
    assert pane.submitted, browser.evaluate("document.body.innerText.slice(-1500)")
    time.sleep(3)
    assert pane.submitted == ["typed on the page"]
    # still the VM's chat after the lists and the stream have been read again
    seen = f"[state.selected, state.current && state.current.name, [...state.byName.keys()], {THREAD}.slice(0, 600)]"
    assert browser.evaluate(f"state.current.name === 'ada@vm-a' && {THREAD}.includes('{FAR}')"), browser.evaluate(
        f"JSON.stringify({seen})")
