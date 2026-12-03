"""The page at /v3 in a headless Chromium (skipped when none is installed; GitHub CI runs it): the version line is the last row of the open menu,
in a phone and a desktop width, inside the screen, and /v3 draws the page `/` draws. All names are invented."""

from __future__ import annotations

import stat

import pytest

from conftest import CHAT_READY
from v3_probe import PREDICATES

def set_width(browser, w: int) -> None:
    """The window's width, and two frames for the layout to follow it. (test_header_fold.set_width also measures the old header, which /v3 does not draw.)"""
    browser.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": 844, "deviceScaleFactor": 1, "mobile": w <= 760})
    browser.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert browser.evaluate("innerWidth") == w


FRONT = {"name": "demo", "role": "front", "lane": "subscription-1", "status": "idle"}


@pytest.fixture(autouse=True)
def sala_that_prints_a_version(tmp_path, monkeypatch):
    stub = tmp_path / "sala-version"
    stub.write_text("#!/bin/sh\n[ \"$1\" = \"--version\" ] && echo 'sala v0.1.0-39-g30121e9'\n")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(stub))


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("width", [390, 1280])
def test_v3_draws_the_chat_and_the_version_is_the_last_row_of_the_open_menu(served, browser, width):
    # bare /v3 opens the overview, as `/` does; the chat is at the session's address
    browser.open(f"{served['url']}/v3/s/demo")
    browser.wait_ready(CHAT_READY)
    set_width(browser, width)
    browser.wait_ready("document.querySelectorAll('#v3-side-foot .v3-version').length === 1")
    got = browser.evaluate(PREDICATES["pr1-version-line"])
    assert got["ui"] == "v3" and got["chat"] >= 1 and got["rows"] == 1 and got["text"] == "sala v0.1.0-39-g30121e9"
    assert got["foot"] and got["inside"] and got["scrollW"] <= got["innerW"]


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_old_page_has_no_version_row_and_no_v3_attribute(served, browser):
    browser.open(f"{served['url']}/old/s/demo")
    browser.wait_ready(CHAT_READY)
    got = browser.evaluate("({ ui: document.documentElement.dataset.ui || null, rows: document.querySelectorAll('.v3-version').length })")
    assert got == {"ui": "old", "rows": 0}


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_page_asks_for_the_config_no_more_often_at_v3_than_at_the_root(served, browser):
    counts = []
    for path in ("/s/demo", "/v3/s/demo"):
        browser.open(f"{served['url']}{path}")
        browser.wait_ready(CHAT_READY)
        counts.append(browser.evaluate("performance.getEntriesByType('resource').filter((e) => /api\\/config/.test(e.name)).length"))
    assert counts[1] <= counts[0]
