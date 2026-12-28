"""A test browser asks nothing of an outside server: a page that names one that does not answer would hold its load event, so `document.readyState`
stays 'interactive' and every wait for a ready page runs out (conftest.py: OFFLINE_ARGS).

Here the outside network is a proxy, named in the environment, that takes each connection and never answers it."""

from __future__ import annotations

import select
import socket
import time

import pytest

from conftest import CDP, chromium_binary, no_browser

OUTSIDE_HOST = b"outside.example"
# a style sheet of an outside server, in the head of the app's page: it holds the load event until it is answered
OUTSIDE_SHEET = """document.addEventListener('DOMContentLoaded', () => { const l = document.createElement('link'); l.rel = 'stylesheet';
  l.href = 'https://outside.example/late.css'; document.head.appendChild(l); });"""


@pytest.fixture
def silent_outside(monkeypatch):
    """A listening socket set as every Chromium's proxy (Linux reads it from the environment when no desktop is named). Yields a function
    that waits up to `timeout` s and says whether a request for OUTSIDE_HOST reached it."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(64)
        proxy = f"http://127.0.0.1:{server.getsockname()[1]}"
        for name in ("http_proxy", "https_proxy"):
            monkeypatch.setenv(name, proxy)
        for name in ("no_proxy", "NO_PROXY", "DESKTOP_SESSION", "XDG_CURRENT_DESKTOP", "GNOME_DESKTOP_SESSION_ID", "KDE_FULL_SESSION"):
            monkeypatch.delenv(name, raising=False)
        held: list[socket.socket] = []

        def asked(timeout: float) -> bool:
            end = time.time() + timeout
            while (left := end - time.time()) > 0:
                if select.select([server], [], [], left)[0]:
                    held.append(server.accept()[0])
                    held[-1].settimeout(5)
                    if OUTSIDE_HOST in held[-1].recv(4096):
                        return True
            return False

        yield asked
        for conn in held:
            conn.close()


def open_app(served, outside: bool) -> CDP:
    binary = chromium_binary()
    if not binary:
        no_browser("no headless Chromium")
    c = CDP(binary, 390, 844, outside=outside)   # a Chromium of its own: the proxy is read from the environment it starts in
    c.send("Page.enable")
    c.send("Page.addScriptToEvaluateOnNewDocument", {"source": OUTSIDE_SHEET})
    c.open(served["url"] + "/")
    return c


def test_the_page_is_ready_though_the_outside_server_never_answers(served, silent_outside):
    c = open_app(served, outside=False)
    try:
        c.wait_ready(timeout=20)
        assert not silent_outside(1), "the test browser asked the outside server"
    finally:
        c.close()


def test_the_silent_server_holds_a_browser_that_may_go_outside(served, silent_outside):
    """The control for the test above: here the same server is reached, so its silence there is the stub's doing."""
    c = open_app(served, outside=True)
    try:
        assert silent_outside(20), "the request never reached the silent server: the test above proves nothing on this machine"
        assert c.evaluate("document.readyState") != "complete"
    finally:
        c.close()
