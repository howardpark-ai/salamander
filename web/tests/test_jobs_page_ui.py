"""The Jobs page (/jobs: one table, one job a row), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, at a desktop and a phone size:
  - the address opens the page with the shell's chrome (the rail's own row at a desktop width, the same row in the phone's menu), and the page is the open one;
  - the table has its columns (the arrow, On/off, Job, Schedule, Last result) at 600 px and at 1440 px; the Job cell holds the one-line description in bold with the
    name under it, and the name alone for a job with no description;
  - a press on a row's arrow opens it and shows the machine, the lane, the last run and the next run, and the All runs link;
  - the on/off switch sends the change and shows it;
  - a press on a column name opens its explanation, a second press shuts it, so does Escape, and hover alone never opens it; the table has no (?) icon;
  - at 390 px the table is gone, the list of lines is there and the page does not scroll sideways.
All names are invented."""

from __future__ import annotations

import json

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

FAKE = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "ok"}],
    "jobs": [
        {"name": "nightly-backup", "use": "Copies the notes folder every night", "use_ko": "", "machine": "box-a", "state": "on", "switchable": True, "lane": "api",
         "owner": "demo", "schedule": "every day at 03:00", "plain_parts": None, "next": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+04:00"},
         "last": {"result": "ok", "summary": "copied 12 files", "when": "today 03:00"}},
        {"name": "weekly-report", "use": "Sends the weekly report", "use_ko": "", "machine": "box-a", "state": "off", "switchable": True, "lane": None,
         "owner": "demo", "schedule": "every Monday at 09:00", "plain_parts": None, "next": None, "last": {"result": "failed", "summary": "exit status 2", "when": "today 09:00"}},
        {"name": "quiet-job", "use": "", "use_ko": "", "machine": "box-a", "state": "on", "switchable": True, "lane": "web",
         "owner": "demo", "schedule": "every hour", "plain_parts": None, "next": {"when": "today 10:00", "iso": "2030-01-02T10:00:00+04:00"}, "last": None},
        {"name": "far-sync", "use": "Syncs the far machine", "use_ko": "", "machine": "box-b", "state": "on", "switchable": False, "lane": "api",
         "owner": "demo", "schedule": "every day at 05:00", "plain_parts": None, "next": {"when": "today 05:00", "iso": "2030-01-02T05:00:00+04:00"},
         "last": {"result": "ok", "summary": "", "when": "today 05:00"}},
    ],
}
RUNS = {"job": "nightly-backup", "source": "record", "runs": [
    {"start": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+04:00"}, "end": None, "seconds": 4, "result": "ok", "exit": 0, "summary": "copied 12 files", "reason": "", "source": "record"},
    {"start": {"when": "yesterday 03:00", "iso": "2030-01-01T03:00:00+04:00"}, "end": None, "seconds": 5, "result": "failed", "exit": 2, "summary": "", "reason": "disk full", "source": "record"},
]}

# api/jobs, the switch and a job's runs answered here; every other call goes to the real server. The switch calls are kept in window.__sw
STUB = """(() => {
  const jobs = %s, runs = %s, real = window.fetch.bind(window);
  window.__sw = [];
  const st = {};
  const ok = (b) => Promise.resolve(new Response(JSON.stringify(b), { headers: { "Content-Type": "application/json" } }));
  window.fetch = (url, opts) => {
    const u = String(url), m = u.match(/^api\\/jobs\\/([^/?]+)\\/switch/);
    if (m) { const b = JSON.parse(opts.body); window.__sw.push([decodeURIComponent(m[1]), b.state]); st[decodeURIComponent(m[1])] = b.state; return ok({ ok: true, job: m[1], state: b.state, message: "" }); }
    if (/^api\\/jobs(\\?|$)/.test(u)) return ok({ ...jobs, jobs: jobs.jobs.map((j) => ({ ...j, state: st[j.name] || j.state })) });
    if (/^api\\/schedules\\/[^/]+\\/runs/.test(u)) return ok(runs);
    return real(url, opts);
  };
})();""" % (json.dumps(FAKE), json.dumps(RUNS))

UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-body .jb-row').length === 4"
DRAWN = """((sel) => { const e = document.querySelector(sel); if (!e) return false; const r = e.getBoundingClientRect();
  return e.getClientRects().length > 0 && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth + 1; })"""
HEADS = "[...document.querySelectorAll('#jb-head th')].map((e) => (e.querySelector('.jb-th') || e).textContent.trim())"
ROW = "document.querySelector('#jb-body .jb-row[data-key=\"box-a/%s\"]')"


def jobs_at(browser, served, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[STUB], ready="")
    assert wait_for(browser, UP, 20.0), browser.evaluate("document.body.className + ' ' + location.href")


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_jobs_address_opens_the_page_with_the_chrome(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    assert browser.evaluate("location.pathname").endswith("/jobs"), "the address was kept"
    if size == DESKTOP:
        assert browser.evaluate(f"({DRAWN})('#v3-go-jobs')"), "the rail's own row"
        assert browser.evaluate("document.getElementById('v3-go-jobs').getAttribute('aria-current')") == "page"
    else:
        assert browser.evaluate("document.getElementById('v3-go-jobs') !== null"), "the phone menu's own entry"
        assert browser.evaluate("document.getElementById('v3-go-jobs').getAttribute('aria-current')") == "page"
    assert browser.evaluate(f"({DRAWN})('#jobs-pane')")
    assert browser.evaluate("document.getElementById('overview-pane').offsetParent === null"), "it is not an Overview tab"


@pytest.mark.parametrize("size", [(600, 800), (1440, 900)])
def test_the_table_shows_its_columns_and_the_job_cell(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    assert browser.evaluate(f"({DRAWN})('#jb-table')")
    assert browser.evaluate("getComputedStyle(document.getElementById('jb-list')).display") == "none"
    heads = browser.evaluate(HEADS)
    assert heads[1:] == ["On/off", "Job", "Schedule", "Last result"] and len(heads) == 5, heads
    assert browser.evaluate("document.querySelectorAll('#jb-body .jb-row').length") == 4, "one job a row"
    cell = browser.evaluate("(() => { const c = document.querySelector('#jb-body .jb-row[data-key=\"box-a/nightly-backup\"] .jb-c-job'); "
                            "return [c.querySelector('.jb-ds').textContent, c.querySelector('.jb-nm').textContent, getComputedStyle(c.querySelector('.jb-ds')).fontWeight]; })()")
    assert cell[:2] == ["Copies the notes folder every night", "nightly-backup"] and int(cell[2]) >= 600, cell
    bare = browser.evaluate("(() => { const c = document.querySelector('#jb-body .jb-row[data-key=\"box-a/quiet-job\"] .jb-c-job'); return [c.textContent, c.querySelectorAll('.jb-nm').length]; })()")
    assert bare == ["quiet-job", 0], "no description: the name alone, nothing made up"
    wide = browser.evaluate("(() => { const t = document.getElementById('jb-table').getBoundingClientRect().width; "
                            "return document.querySelector('#jb-body .jb-c-job').getBoundingClientRect().width / t; })()")
    assert wide > 0.4, f"the Job column takes about half the width: {wide}"
    big = browser.evaluate("(() => { const r = document.querySelector('#jb-body .jb-chev').getBoundingClientRect(); return [r.width, r.height]; })()")
    assert big == [36, 36], big
    assert browser.evaluate("document.querySelectorAll('#jobs-pane [title], #jobs-pane .help, #jobs-pane .qm').length") == 0, "no (?) icons"


def test_a_row_opens_to_the_machine_the_lane_and_the_runs(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-body .jb-xr .jb-rt tbody tr').length === 2", 15.0), browser.evaluate("document.getElementById('jb-body').textContent")
    text = browser.evaluate("document.querySelector('#jb-body .jb-xr').textContent")
    for want in ("box-a", "Machine", "Lane", "Last run", "Next run", "03:00", "All runs"):
        assert want in text, (want, text)
    assert browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').getAttribute('aria-expanded')") == "true"
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
    assert browser.evaluate("document.querySelectorAll('#jb-body .jb-xr').length") == 0, "a second press shuts it"


def test_the_switch_sends_the_change_and_shows_it(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    sw = (ROW % "weekly-report") + ".querySelector('.jb-sw')"
    assert browser.evaluate(sw + ".getAttribute('aria-checked')") == "false"
    browser.evaluate(sw + ".click(); ''")
    assert wait_for(browser, "window.__sw.length === 1", 15.0)
    assert browser.evaluate("window.__sw[0]") == ["weekly-report", "on"]
    assert wait_for(browser, "(() => { const e = " + ROW % "weekly-report" + ".querySelector('.jb-sw'); return e && e.getAttribute('aria-checked') === 'true'; })()", 15.0)
    assert browser.evaluate("document.querySelector('#jb-body .jb-row[data-key=\"box-b/far-sync\"] .jb-sw').disabled"), "the other machine's job is read only"


def test_a_column_name_opens_its_help_on_a_click_and_a_second_click_or_escape_shuts_it(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    btn = "document.querySelector('#jb-head .jb-c-schedule .jb-th')"
    state = f"{btn}.getAttribute('aria-expanded')"
    shown = f"({DRAWN})('#jb-help-schedule')"
    assert browser.evaluate(state) == "false" and not browser.evaluate(shown)
    browser.evaluate(f"{btn}.dispatchEvent(new MouseEvent('mouseover', {{ bubbles: true }})); {btn}.focus(); ''")
    assert not browser.evaluate(shown), "hover or focus alone never open it"
    browser.evaluate(f"{btn}.click(); ''")
    assert wait_for(browser, shown, 5.0) and browser.evaluate(state) == "true"
    browser.evaluate(f"{btn}.click(); ''")
    assert wait_for(browser, f"!{shown}", 5.0) and browser.evaluate(state) == "false", "a second click shuts it"
    browser.evaluate(f"{btn}.click(); ''")
    assert wait_for(browser, shown, 5.0)
    browser.evaluate("document.querySelector('#jobs-pane .jb-title').click(); ''")
    assert wait_for(browser, f"!{shown}", 5.0), "a press elsewhere shuts it"
    browser.evaluate(f"{btn}.click(); ''")
    assert wait_for(browser, shown, 5.0)
    browser.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); ''")
    assert wait_for(browser, f"!{shown}", 5.0), "Escape shuts it"


def test_at_phone_width_the_table_gives_way_to_the_list_and_nothing_scrolls_sideways(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, PHONE)
    assert browser.evaluate("getComputedStyle(document.querySelector('#jobs-pane .jb-tablewrap')).display") == "none"
    assert browser.evaluate(f"({DRAWN})('#jb-list .jb-pr')")
    assert browser.evaluate("document.querySelectorAll('#jb-list .jb-pr').length") == 4
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth && document.getElementById('jobs-pane').scrollWidth <= document.getElementById('jobs-pane').clientWidth")
    browser.evaluate("document.querySelector('#jb-list .jb-pn[aria-expanded]').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-list .jb-pname').length === 1", 5.0), "a tap shows the name"


def test_a_switch_pressed_while_the_list_reloads_keeps_the_state_it_was_given(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    sw = (ROW % "weekly-report") + ".querySelector('.jb-sw')"
    browser.evaluate(sw + ".click(); document.getElementById('jb-reload').click(); ''")
    assert wait_for(browser, "window.__sw.length === 1", 15.0)
    assert wait_for(browser, "(() => { const e = " + ROW % "weekly-report" + ".querySelector('.jb-sw'); return e && !e.disabled && e.getAttribute('aria-checked') === 'true'; })()", 15.0)
