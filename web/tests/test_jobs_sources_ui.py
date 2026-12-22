"""The Jobs page's rows of its read-only sources (jobsources.py), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, at a desktop and a phone size: a view only job has no switch and no run list but keeps its status, schedule and last result; a job of a machine
that was not reached says so and never "ok"; a second user's job of a login user's name is a row of its own. All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_jobs_page_ui import GROW, NO_SIDEWAYS, _job, _open, _visible_text, gaps_at

OK = {"result": "ok", "summary": "", "when": "today 09:00"}
FAILED = {"result": "failed", "summary": "exit 1", "when": "today 08:00"}
VIEW = {"readonly": True, "switchable": False, "lane": None}
SECOND = "box-b (second)"
ROWS = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": SECOND, "state": "ok"}, {"machine": "win-box", "state": "unreachable", "kept": True}],
    "jobs": [
        _job("shared-name", "box-a", last=OK),
        _job("shared-name", SECOND, last=FAILED, **VIEW),
        _job("lost-task", "win-box", last=OK, stale=True, **VIEW),
        _job("event-task", SECOND, state="off", next=None, schedule="on an event", plain_parts=[{"kind": "event"}], **VIEW),
    ],
}
UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 4"


def _result(browser, key):
    return browser.evaluate((GROW % key) + ".querySelector('.jb-res').textContent")


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_view_only_job_and_a_machine_that_was_not_reached(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size, fake=ROWS, up=UP)
    assert "win-box could not be read just now" in _visible_text(browser)
    lines = "#jb-sections .jb-row" if size == DESKTOP else "#jb-sections .jb-pr"
    switches = browser.evaluate(f"[...document.querySelectorAll('{lines} .jb-sw')].map((e) => e.dataset.sw)")
    assert switches == ["box-a/shared-name"], "only the login user's job has a switch"
    text = lambda key: browser.evaluate(f"[...document.querySelectorAll('{lines}')].find((e) => e.dataset.key === '{key}').innerText")
    assert "not reached" in text("win-box/lost-task"), "the old ok is not shown as the result"
    assert "failed" in text(SECOND + "/shared-name") and "failed" not in text("box-a/shared-name"), "one name, two users, two rows"
    if size == DESKTOP:
        assert "View only" in text(SECOND + "/event-task") and "Off" in text(SECOND + "/event-task") and "on an event" in text(SECOND + "/event-task")
        assert browser.evaluate((GROW % "win-box/lost-task") + ".querySelector('.jb-c-machine').textContent") == "win-box (not reached)"
    _open(browser, "win-box/lost-task")
    xr = browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText")
    assert "no list of runs" in xr and "Lane" not in xr, xr
    assert browser.evaluate("window.__peerRuns") == [], "no run list is asked for"
    assert browser.evaluate(NO_SIDEWAYS)


def test_the_result_filter_finds_the_jobs_that_were_not_reached(served, browser, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=ROWS, up=UP)
    browser.evaluate("(() => { const s = document.getElementById('jb-f-result'); s.value = 'stale'; s.dispatchEvent(new Event('change')); })()")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 1", 5.0)
    assert _result(browser, "win-box/lost-task") == "not reached"
