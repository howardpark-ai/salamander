"""The Jobs page's rows of its read-only sources (jobsources.py), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, at a desktop and a phone size: a view only job has no switch and no run list but keeps its status, schedule and last result; a job of a machine
that was not reached says so and never "ok"; a second user's job of a login user's name is a row of its own. All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from sala_web import jobs as JB
from sala_web import jobsources as JS
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_i18n import KO
from test_jobs_page_ui import DRAWN_JOBS, GROW, NO_SIDEWAYS, _details, _job, _open, _visible_text, gaps_at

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
        _job("broke-task", "win-box", last=FAILED, stale=True, **VIEW),
        _job("event-task", SECOND, state="off", next=None, schedule="on an event", plain_parts=[{"kind": "event"}], **VIEW),
    ],
}
# a row of the table or a line of the phone's list, whichever the width shows
UP = f"document.body.classList.contains('jobs-open') && {DRAWN_JOBS} === 5"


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
    assert "failed" in text("win-box/broke-task") and "not reached" in text("win-box/broke-task"), "an old failure says it is not current"
    assert "failed" in text(SECOND + "/shared-name") and "failed" not in text("box-a/shared-name"), "one name, two users, two rows"
    if size == DESKTOP:
        assert "View only" in text(SECOND + "/event-task") and "Off" in text(SECOND + "/event-task") and "on an event" in text(SECOND + "/event-task")
        assert browser.evaluate((GROW % "win-box/lost-task") + ".querySelector('.jb-c-machine').textContent") == "win-box (not reached)"
    box, _href = _details(browser, size, "win-box/lost-task")
    xr = browser.evaluate(f"document.querySelector('{box}').innerText")
    assert "no list of runs" in xr and "Lane" not in xr, xr
    assert browser.evaluate("window.__peerRuns") == [], "no run list is asked for"
    assert browser.evaluate(NO_SIDEWAYS)


def test_the_result_filter_finds_the_jobs_that_were_not_reached(served, browser, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=ROWS, up=UP)
    browser.evaluate("(() => { const s = document.getElementById('jb-f-result'); s.value = 'stale'; s.dispatchEvent(new Event('change')); })()")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 1", 5.0)
    assert _result(browser, "win-box/lost-task") == "not reached"


def test_a_running_job_and_a_stopped_one_say_so(served, browser, monkeypatch):
    fake = {**ROWS, "jobs": [_job("busy-job", "box-a", last={"result": "running", "summary": "", "when": "today 09:00"}),
                             _job("halted-task", "win-box", last={"result": "stopped", "summary": "", "when": "today 09:00"}, **VIEW)]}
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=fake, up=UP.replace("=== 5", "=== 2"))
    assert (_result(browser, "box-a/busy-job"), _result(browser, "win-box/halted-task")) == ("running now", "stopped")
    for value, key in (("running", "box-a/busy-job"), ("stopped", "win-box/halted-task")):
        browser.evaluate(f"(() => {{ const s = document.getElementById('jb-f-result'); s.value = '{value}'; s.dispatchEvent(new Event('change')); }})()")
        assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 1", 5.0)
        assert browser.evaluate("document.querySelector('#jb-sections .jb-row').dataset.key") == key
    assert not browser.evaluate("document.querySelector('#jb-sections .jb-fail')")


# ---- a status file with values of the wrong shape ---------------------------------------------------------------------

def _from_a_bad_file():
    """The answer the server makes of a file whose values have the wrong shapes (jobsources.status_rows, then jobs.arrange)."""
    job = lambda name, **kw: {"name": name, "state": "on", "schedule": "every hour", **kw}
    text = json.dumps({"format": 1, "written": int(time.time()), "machine": "box-b", "user": "second", "jobs": [
        job("good-job", plain_parts=[{"kind": "event"}]), job("null-part", plain_parts=[None]), job("days-part", plain_parts=[{"kind": "days"}]),
        job("number-schedule", schedule=5), job("null-flag", flags=[None])]})
    rows = JS.status_rows(JS.parse_status(text), time.time())
    return JB.arrange({"machines": [{"machine": "box-a", "state": "ok"}, {"machine": SECOND, "state": "ok"}], "jobs": rows, "groups": []}, {})


def _bad_file_at(browser, served, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=_from_a_bad_file(), up=UP)


def test_the_korean_view_draws_a_bad_file_s_rows(served, browser, monkeypatch):
    _bad_file_at(browser, served, monkeypatch)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    cell = (GROW % (SECOND + "/good-job")) + ".querySelector('.jb-c-schedule').textContent"
    assert wait_for(browser, f"{cell} === {json.dumps(KO['sch.p.event'])}", 10.0), browser.evaluate(cell)


def test_the_schedule_filter_works_over_a_bad_file_s_rows(served, browser, monkeypatch):
    _bad_file_at(browser, served, monkeypatch)
    browser.evaluate("(() => { const s = document.getElementById('jb-f-schedule'); s.value = 'every hour'; s.dispatchEvent(new Event('input')); })()")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 4", 5.0)


def test_a_row_of_a_bad_file_opens(served, browser, monkeypatch):
    _bad_file_at(browser, served, monkeypatch)
    _open(browser, SECOND + "/null-flag")
