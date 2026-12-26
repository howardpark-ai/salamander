"""The Overview has no Schedules tab: Jobs is a page of its own, and what the old tab listed is on it (headless Chromium, skipped when none is installed;
GitHub CI runs it).

Held, at 390 and 1280 px:
  - an old /schedules address, and the older /#schedules form, and a tap on a link to it, land on the Jobs page;
  - the Overview has three tabs (Agents, Machines, Usage analysis), no Schedules panel, no Schedules Reload and no Schedules row in the rail;
  - a crontab line is a row of the one table, with no switch and the plain words that it has no switch and no run history;
  - a job's open row and its own page show its flags, failure flow and lane note, each only when the job has it, as label and value rows;
    the reason behind a flag or a failure flow opens on a click, never inline.
All names are invented."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from test_jobs_page_ui import DRAWN, DRAWN_JOBS, FAKE, ROW, _tap, row_at, rows_of, stub_for

CRON = {"name": "cron-backup.sh", "kind": "cron", "use": "bash /srv/demo/backup.sh", "use_ko": "", "machine": "box-a", "state": "on", "switchable": False, "held": False,
        "lane": None, "owner": None, "schedule": "*/10 * * * *", "plain_parts": None, "next": None, "last": None,
        "flags": [{"code": "cron", "text": "cron: move to a timer"}], "flow": None, "lane_note": None}
FLAGGED = {"name": "weekly-report", "kind": "timer", "flags": [{"code": "not-git", "text": "service unit: the file is not in git"}, {"code": "failed", "text": "last run exit status 2"}],
           "flow": {"alert": True, "retry": False, "cause": "type", "why": "", "why_ko": ""}, "lane_note": "kept for the weekly report only"}
DATA = {**FAKE, "jobs": [{**j, **(FLAGGED if j["name"] == "weekly-report" else {}), "owner": j["owner"]} for j in FAKE["jobs"]] + [CRON]}
STUB = stub_for(DATA)
# a row of the table or a line of the phone's list, whichever the width shows
UP = f"document.body.classList.contains('jobs-open') && {DRAWN_JOBS} === 5"
ROWS_OF = "[...document.querySelectorAll('#jb-sections .jb-xr dt')].map((e) => e.textContent)"
SIZES = [PHONE, DESKTOP]


def land(browser, size, path="/jobs"):
    assert wait_for(browser, UP, 25.0), browser.evaluate("document.body.className + ' ' + location.href")
    assert browser.evaluate("location.pathname").endswith("/jobs"), (path, size, browser.evaluate("location.href"))
    assert browser.evaluate(f"({DRAWN})('#jobs-pane')")
    assert browser.evaluate("document.getElementById('overview-pane').offsetParent === null"), "the Overview is not what opened"


@pytest.mark.parametrize("size", SIZES)
def test_an_old_schedules_address_lands_on_the_jobs_page(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/schedules", size, "light", scripts=[STUB], ready="")
    land(browser, size, "/schedules")


@pytest.mark.parametrize("size", SIZES)
def test_the_older_hash_form_lands_on_the_jobs_page(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/#schedules", size, "light", scripts=[STUB], ready="")
    land(browser, size, "/#schedules")


@pytest.mark.parametrize("size", SIZES)
def test_a_tap_on_a_link_to_schedules_opens_the_jobs_page(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/overview", size, "light", scripts=[STUB], ready="")
    assert wait_for(browser, "document.body.classList.contains('overview-open')", 25.0)
    browser.evaluate("(() => { const a = document.createElement('a'); a.id = 'old-link'; a.href = 'schedules'; a.textContent = 'old'; a.style.cssText = 'position:fixed;top:0;left:0;z-index:99999'; "
                     "document.body.append(a); a.click(); })(); ''")
    land(browser, size, "/schedules")


@pytest.mark.parametrize("size", SIZES)
def test_the_overview_has_three_tabs_and_no_schedules(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/overview", size, "light", scripts=[STUB], ready="", advanced=True)
    assert wait_for(browser, "document.body.classList.contains('overview-open') && document.querySelectorAll('#overview-pane .ov-tab').length > 0", 25.0)
    tabs = browser.evaluate("[...document.querySelectorAll('#overview-pane .ov-tab')].map((e) => e.id)")
    assert tabs == ["ov-tab-sessions", "ov-tab-machines", "ov-tab-usage"], tabs
    assert browser.evaluate("['ov-schedules', 'sc-reload', 'sc-table', 'ov-n-schedules', 'v3-go-schedules'].filter((i) => document.getElementById(i)).length") == 0
    assert browser.evaluate("document.querySelectorAll('#overview-pane a[href=\"schedules\"]').length") == 0


@pytest.mark.parametrize("size", SIZES)
def test_a_crontab_line_is_a_row_with_no_switch(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[STUB], ready="")
    assert wait_for(browser, UP, 25.0), browser.evaluate("document.body.className + ' ' + location.href")
    row = row_at(size, "box-a/cron-backup.sh")
    assert browser.evaluate(row + " !== null")
    assert browser.evaluate(row + ".querySelectorAll('.jb-sw').length") == 0, "no switch that does nothing"
    if size == DESKTOP:
        cells = browser.evaluate("[...(" + row + ").querySelectorAll('td')].map((e) => e.textContent.trim())")
        assert "bash /srv/demo/backup.sh" in cells[2] and cells[3] == "*/10 * * * *", cells
        assert "cron" in cells[1].lower(), "the switch place says plainly that it runs from cron"
    else:
        assert "bash /srv/demo/backup.sh" in browser.evaluate(row + ".textContent")
        _tap(browser, "box-a/cron-backup.sh")
        assert "cron" in browser.evaluate("document.querySelector('#jb-sections .jb-pname .jb-k').textContent").lower(), "the line's details say plainly that it runs from cron"
    assert browser.evaluate(f"document.querySelectorAll('{rows_of(size)} .jb-sw').length") == 4, "every timer row keeps its switch, the cron row has none"


def test_an_open_cron_row_has_its_flag_and_says_it_has_no_history(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[STUB], ready="")
    assert wait_for(browser, UP, 25.0)
    browser.evaluate((ROW % "cron-backup.sh") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr').length === 1", 10.0)
    labels = browser.evaluate(ROWS_OF)
    assert "Flags" in labels and "Machine" in labels, labels
    text = browser.evaluate("document.querySelector('#jb-sections .jb-xr').textContent")
    assert "cron" in text and "no run history" in text.lower(), text
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-xr .jb-rt').length") == 0, "no run table for a line that keeps no history"
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-xr .jb-sw').length") == 0


def test_an_open_timer_row_shows_flags_flow_and_lane_note_when_it_has_them(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[STUB], ready="")
    assert wait_for(browser, UP, 25.0)
    browser.evaluate((ROW % "weekly-report") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr').length === 1", 10.0)
    labels = browser.evaluate(ROWS_OF)
    for want in ("Flags", "Failure flow", "Lane note"):
        assert want in labels, (want, labels)
    text = browser.evaluate("document.querySelector('#jb-sections .jb-xr').textContent")
    assert "not in git" in text and "kept for the weekly report only" in text, text
    assert "service unit: the file is not in git" not in browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText"), "the reason is not inline"
    # a job with none of these shows none of the rows
    browser.evaluate((ROW % "weekly-report") + ".querySelector('.jb-chev').click(); ''")
    browser.evaluate((ROW % "quiet-job") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr').length === 1", 10.0)
    labels = browser.evaluate(ROWS_OF)
    for none in ("Flags", "Failure flow", "Lane note"):
        assert none not in labels, (none, labels)


def test_the_reason_behind_a_flag_opens_on_a_click_and_shuts_on_a_second(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[STUB], ready="")
    assert wait_for(browser, UP, 25.0)
    browser.evaluate((ROW % "weekly-report") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr .jb-flagb').length === 2", 10.0)
    btn = "document.querySelector('#jb-sections .jb-xr .jb-flagb')"
    shown = f"(() => {{ const p = document.getElementById({btn}.getAttribute('aria-controls')); return !p.hidden && p.getClientRects().length > 0; }})()"
    assert not browser.evaluate(shown), "hover or focus alone shows nothing"
    browser.evaluate(f"{btn}.click(); ''")
    assert wait_for(browser, shown, 5.0)
    assert "not in git" in browser.evaluate("document.getElementById(" + btn + ".getAttribute('aria-controls')).textContent")
    browser.evaluate(f"{btn}.click(); ''")
    assert wait_for(browser, f"!{shown}", 5.0), "a second click shuts it"


@pytest.mark.parametrize("size", SIZES)
def test_a_job_page_shows_the_same_facts_and_a_cron_line_has_a_page_with_no_runs(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/jobs/weekly-report", size, "light", scripts=[STUB], ready="")
    assert wait_for(browser, "document.querySelectorAll('#jb-job .jb-kv dt').length > 0", 25.0), browser.evaluate("location.href")
    labels = browser.evaluate("[...document.querySelectorAll('#jb-job dt')].map((e) => e.textContent)")
    for want in ("Flags", "Failure flow", "Lane note"):
        assert want in labels, (want, labels)
    open_at(browser, served, monkeypatch, "/jobs/cron-backup.sh", size, "light", scripts=[STUB], ready="")
    assert wait_for(browser, "document.querySelectorAll('#jb-job .jb-kv dt').length > 0", 25.0), browser.evaluate("location.href")
    text = browser.evaluate("document.getElementById('jb-job').textContent")
    assert "no run history" in text.lower() and "*/10 * * * *" in text, text
    assert browser.evaluate("document.querySelectorAll('#jb-job .jb-rt, #jb-job .jb-rcard').length") == 0
