"""The open record (README "Timing") says when the Overview and the Jobs page were shown, and that the browser was a headless one.

A headless Chromium (skipped when none is installed). All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_timing_debug import wait_log
from helpers_v3_bar_ui import open_at
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_jobs_page_ui import jobs_at


def open_record(served):
    (rec,) = [r for r in wait_log(served, lambda rs: any(x["name"] == "open" for x in rs)) if r["name"] == "open"]
    return rec


def check(rec, page, mark):
    assert (rec["why"], rec["page"], rec["headless"]) == ("painted", page, True), rec
    assert 0 < rec["at"]["app.js start"] <= rec["at"][mark] <= rec["t"], rec


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_jobs_page_records_when_it_was_shown(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    check(open_record(served), "jobs", "jobs:painted")


@pytest.mark.parametrize("advanced_saved", [False, True])
def test_the_overview_records_when_it_was_shown(served, browser, monkeypatch, request, advanced_saved):
    if advanced_saved:
        request.getfixturevalue("advanced")
    open_at(browser, served, monkeypatch, "/overview", PHONE, "light", ready="")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 20.0)
    check(open_record(served), "overview", "overview:painted")
