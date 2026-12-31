"""The open record (web/docs/spec/composer.md "Timing") says when the Overview and the Jobs page were shown, and that the browser was a headless one.

A headless Chromium (skipped when none is installed). All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_timing_debug import wait_log
from helpers_v3_bar_ui import open_at
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web import usage
from test_jobs_page_ui import jobs_at
from test_usage_ui import fake_replies, warm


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


@pytest.mark.parametrize("advanced_saved, path", [(False, "/usage"), (True, "/usage"), (True, "/agents")])
def test_the_usage_and_agents_pages_record_when_shown(served, browser, monkeypatch, request, advanced_saved, path):
    if advanced_saved:
        request.getfixturevalue("advanced")
    if path == "/usage":   # the usage analysis needs a count to have figures to show
        fake_replies(served)
        warm(served)
    open_at(browser, served, monkeypatch, path, PHONE, "light", ready="")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 20.0)
    check(open_record(served), path[1:], "usage:painted" if path == "/usage" else "overview:painted")


@pytest.mark.parametrize("error", ["", "The count failed."])
def test_the_usage_page_is_not_recorded_as_shown_without_figures(served, browser, monkeypatch, error):
    """Advanced off: an answer with no count yet, or with only an error, has no figures to draw."""
    if error:
        monkeypatch.setattr(usage.UsageCache, "get", lambda self, week=0, fresh=False: {"week": week, "weeks": [], "rows": [], "error": error})
    open_at(browser, served, monkeypatch, "/usage", PHONE, "light", ready="")
    assert wait_for(browser, "performance.getEntriesByType('resource').some((e) => e.name.includes('api/usage?'))", 20.0)
    # the answer is in: past its drawing and the two frames perfShown waits for before it marks
    marks = browser.evaluate("new Promise((res) => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame("
                             "() => res(performance.getEntriesByName('usage:painted').length)))), 500))")
    assert marks == 0
