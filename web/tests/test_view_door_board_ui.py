"""The sidebar's board chips through `sala view-door --board` in a headless Chromium (skipped when none is installed): the board here is a stub that holds none of
them, so the open count and the Runners entry are the door's samples, marked. All names are invented.
"""

from __future__ import annotations

import contextlib
import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from test_credit import wait_for

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("view_door_for_board_ui", ROOT / "lib" / "view-door.py")
VD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VD)


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture
def door(served, tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + "/")   # the page draws its Board group only with a board set
    stub = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    cdir = tmp_path / "c"
    cdir.mkdir()
    (cdir / "render-cookie").write_text("fake_ui=fake\n")
    route = VD.BoardRoute(f"http://127.0.0.1:{stub.server_address[1]}", str(cdir))
    d = VD.Door(("tcp", ("127.0.0.1", int(served["url"].rsplit(":", 1)[1]))), None, VD.Log(str(tmp_path / "s")), route, samples=True)
    threading.Thread(target=d.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    with contextlib.closing(d.socket):
        yield d
        d.shutdown()
    stub.shutdown()
    stub.server_close()


@pytest.mark.parametrize("size", [(390, 844), (1280, 800)], ids=["phone", "desktop"])
def test_the_open_count_and_the_runners_entry(door, browser, size):
    browser.width, browser.height = size
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.open(f"http://127.0.0.1:{door.port}/overview", dark=True)
    for selector in ("#v3-board-open-count", "#v3-go-runners"):
        expr = f"(() => {{ const n = document.querySelector('{selector}'); return !!n && getComputedStyle(n, '::after').content.includes('SAMPLE'); }})()"
        assert wait_for(browser, expr, 30.0), (selector, browser.evaluate("document.body.textContent.slice(0, 600)"))
    assert wait_for(browser, "document.querySelector('#v3-board-open-count').textContent.trim() === '7'", 30.0)
