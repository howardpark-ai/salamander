"""The Jobs page (/jobs: one table, one job a row), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, at a desktop and a phone size:
  - the jobs are in one section a category (the heading with its job count, its own table, the jobs the owner's groups do not name under Other);
  - a click on a column name sorts the rows by it in every section and a second click reverses them (aria-sort follows, the keyboard does it too); a filter
    control a column hides the rows that do not match, drops a section with no row left and shows its count; a clear button brings the rows back;
  - a Korean view of a job with no Korean line shows its name and the English text marked as English;
  - the address opens the page with the shell's chrome (the rail's own row at a desktop width, the same row in the phone's menu), and the page is the open one;
  - the table has its columns (the arrow, On/off, Job, Schedule, Last result) at 600 px and at 1440 px; the Job cell holds the one-line description in bold with the
    name under it, and the name alone for a job with no description;
  - a press on a row's arrow opens it and shows the machine, the lane, the last run and the next run, and the All runs link;
  - the on/off switch sends the change and shows it;
  - a press on a column name opens its explanation, a second press shuts it, so does Escape, and hover alone never opens it; the table has no (?) icon;
  - at 390 px the table is gone, the list of lines is there and the page does not scroll sideways;
  - a job's own page (/jobs/<name>): its facts and every run with the time, the length in words and the result in words, the one line of what a run
    processed only for a run whose record has it, and a failed run with its result and the reason; a table at a desktop width, a card a run at 390 px;
  - the open row has the same columns, and its All runs link opens that page in place (no reload), with a link back to the list.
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
    "groups": [{"title": "Care", "title_ko": None}, {"title": "Remote", "title_ko": None}],
    "jobs": [
        {"name": "nightly-backup", "group": "Care", "use": "Copies the notes folder every night", "use_ko": "", "machine": "box-a", "state": "on", "switchable": True, "lane": "api",
         "owner": "demo", "schedule": "every day at 03:00", "plain_parts": None, "next": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+04:00"},
         "last": {"result": "ok", "summary": "copied 12 files", "when": "today 03:00"}},
        {"name": "weekly-report", "group": "Care", "use": "Sends the weekly report", "use_ko": "", "machine": "box-a", "state": "off", "switchable": True, "lane": None,
         "owner": "demo", "schedule": "every Monday at 09:00", "plain_parts": None, "next": None, "last": {"result": "failed", "summary": "exit status 2", "when": "today 09:00"}},
        {"name": "quiet-job", "group": None, "use": "", "use_ko": "", "machine": "box-a", "state": "on", "switchable": True, "lane": "web",
         "owner": "demo", "schedule": "every hour", "plain_parts": None, "next": {"when": "today 10:00", "iso": "2030-01-02T10:00:00+04:00"}, "last": None},
        {"name": "far-sync", "group": "Remote", "use": "Syncs the far machine", "use_ko": "", "machine": "box-b", "state": "on", "switchable": False, "lane": "api",
         "owner": "demo", "schedule": "every day at 05:00", "plain_parts": None, "next": {"when": "today 05:00", "iso": "2030-01-02T05:00:00+04:00"},
         "last": {"result": "ok", "summary": "", "when": "today 05:00"}},
    ],
}
RUNS = {"job": "nightly-backup", "source": "record", "runs": [
    {"start": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+04:00"}, "end": None, "seconds": 36, "result": "ok", "exit": 0, "summary": "copied 12 files", "reason": "", "source": "record"},
    {"start": {"when": "yesterday 03:00", "iso": "2030-01-01T03:00:00+04:00"}, "end": None, "seconds": 5, "result": "failed", "exit": 2, "summary": "", "reason": "disk full", "source": "record"},
    {"start": {"when": "Fri 03:00", "iso": "2029-12-30T03:00:00+04:00"}, "end": None, "seconds": 125, "result": "ok", "exit": 0, "summary": "", "reason": "", "source": "record"},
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

UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 4"
DRAWN = """((sel) => { const e = document.querySelector(sel); if (!e) return false; const r = e.getBoundingClientRect();
  return e.getClientRects().length > 0 && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth + 1; })"""
HEADS = "[...document.querySelector('#jb-sections thead').querySelectorAll('th')].map((e) => (e.querySelector('.jb-sort') || e).textContent.trim())"
ROW = "document.querySelector('#jb-sections .jb-row[data-key=\"box-a/%s\"]')"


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
    assert browser.evaluate(f"({DRAWN})('#jb-sections .jb-table')")
    assert browser.evaluate("getComputedStyle(document.querySelector('#jb-sections .jb-list')).display") == "none"
    heads = browser.evaluate(HEADS)
    assert heads[1:] == ["On/off", "Job", "Schedule", "Last result"] and len(heads) == 5, heads
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-row').length") == 4, "one job a row"
    cell = browser.evaluate("(() => { const c = document.querySelector('#jb-sections .jb-row[data-key=\"box-a/nightly-backup\"] .jb-c-job'); "
                            "return [c.querySelector('.jb-ds').textContent, c.querySelector('.jb-nm').textContent, getComputedStyle(c.querySelector('.jb-ds')).fontWeight]; })()")
    assert cell[:2] == ["Copies the notes folder every night", "nightly-backup"] and int(cell[2]) >= 600, cell
    bare = browser.evaluate("(() => { const c = document.querySelector('#jb-sections .jb-row[data-key=\"box-a/quiet-job\"] .jb-c-job'); return [c.textContent, c.querySelectorAll('.jb-nm').length]; })()")
    assert bare == ["quiet-job", 0], "no description: the name alone, nothing made up"
    wide = browser.evaluate("(() => { const t = document.querySelector('#jb-sections .jb-table').getBoundingClientRect().width; "
                            "return document.querySelector('#jb-sections .jb-c-job').getBoundingClientRect().width / t; })()")
    assert wide > 0.4, f"the Job column takes about half the width: {wide}"
    big = browser.evaluate("(() => { const r = document.querySelector('#jb-sections .jb-chev').getBoundingClientRect(); return [r.width, r.height]; })()")
    assert big == [36, 36], big
    assert browser.evaluate("document.querySelectorAll('#jobs-pane [title], #jobs-pane .help, #jobs-pane .qm').length") == 0, "no (?) icons"


def test_a_row_opens_to_the_machine_the_lane_and_the_runs(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr .jb-rt tbody tr').length === 3", 15.0), browser.evaluate("document.getElementById('jb-sections').textContent")
    text = browser.evaluate("document.querySelector('#jb-sections .jb-xr').textContent")
    for want in ("box-a", "Machine", "Lane", "Last run", "Next run", "03:00", "All runs"):
        assert want in text, (want, text)
    assert browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').getAttribute('aria-expanded')") == "true"
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-xr').length") == 0, "a second press shuts it"


def test_the_switch_sends_the_change_and_shows_it(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    sw = (ROW % "weekly-report") + ".querySelector('.jb-sw')"
    assert browser.evaluate(sw + ".getAttribute('aria-checked')") == "false"
    browser.evaluate(sw + ".click(); ''")
    assert wait_for(browser, "window.__sw.length === 1", 15.0)
    assert browser.evaluate("window.__sw[0]") == ["weekly-report", "on"]
    assert wait_for(browser, "(() => { const e = " + ROW % "weekly-report" + ".querySelector('.jb-sw'); return e && e.getAttribute('aria-checked') === 'true'; })()", 15.0)
    assert browser.evaluate("document.querySelector('#jb-sections .jb-row[data-key=\"box-b/far-sync\"] .jb-sw').disabled"), "the other machine's job is read only"


def test_a_column_name_opens_its_help_on_a_click_and_a_second_click_or_escape_shuts_it(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    btn = "document.querySelector('#jb-sections .jb-c-schedule .jb-th')"
    state = f"{btn}.getAttribute('aria-expanded')"
    shown = f"({DRAWN})('#jb-help-schedule-0')"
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
    assert browser.evaluate(f"({DRAWN})('#jb-sections .jb-list .jb-pr')")
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-list .jb-pr').length") == 4
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth && document.getElementById('jobs-pane').scrollWidth <= document.getElementById('jobs-pane').clientWidth")
    browser.evaluate("document.querySelector('#jb-sections .jb-list .jb-pn[aria-expanded]').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-list .jb-pname').length === 1", 5.0), "a tap shows the name"


def test_a_switch_pressed_while_the_list_reloads_keeps_the_state_it_was_given(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    sw = (ROW % "weekly-report") + ".querySelector('.jb-sw')"
    browser.evaluate(sw + ".click(); document.getElementById('jb-reload').click(); ''")
    assert wait_for(browser, "window.__sw.length === 1", 15.0)
    assert wait_for(browser, "(() => { const e = " + ROW % "weekly-report" + ".querySelector('.jb-sw'); return e && !e.disabled && e.getAttribute('aria-checked') === 'true'; })()", 15.0)


JOB_UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-job .jb-rt tbody tr').length === 3"
JOB_TEXT = "document.getElementById('jb-job').innerText"


def job_page_at(browser, served, monkeypatch, size, name="nightly-backup"):
    open_at(browser, served, monkeypatch, "/jobs/" + name, size, "light", scripts=[STUB], ready="")
    assert wait_for(browser, JOB_UP, 20.0), browser.evaluate("document.body.className + ' ' + location.href + ' ' + document.getElementById('jb-job').innerText")


def test_a_job_page_at_a_desktop_width_lists_every_run_in_plain_words(served, browser, monkeypatch):
    job_page_at(browser, served, monkeypatch, DESKTOP)
    assert browser.evaluate("location.pathname").endswith("/jobs/nightly-backup"), "the address was kept"
    assert browser.evaluate("document.getElementById('jb-main').hidden") is True and browser.evaluate(f"({DRAWN})('#jb-job')")
    assert browser.evaluate("document.getElementById('v3-go-jobs').getAttribute('aria-current')") == "page", "the Jobs row of the rail stays the open one"
    text = browser.evaluate(JOB_TEXT)
    for want in ("Copies the notes folder every night", "nightly-backup", "Machine", "Run history", "box-a"):
        assert want in text, (want, text)
    assert browser.evaluate("[...document.querySelectorAll('#jb-job .jb-rt thead th')].map((e) => e.textContent)") == ["Started", "Length", "Result", "Summary"]
    rows = browser.evaluate("[...document.querySelectorAll('#jb-job .jb-rt tbody tr')].map((tr) => [...tr.children].map((td) => td.innerText.trim()))")
    assert rows[0] == ["today 03:00", "36 s", "ok", "copied 12 files"], rows
    assert rows[1][1:3] == ["5 s", "failed"] and "disk full" in rows[1][3], "a failed run shows its result in words and why"
    assert rows[2] == ["Fri 03:00", "2 min 5 s", "ok", ""], "a run whose record has no summary shows none, nothing made up"
    assert browser.evaluate("getComputedStyle(document.querySelector('#jb-job .jb-rnarrow')).display") == "none"
    assert browser.evaluate("getComputedStyle(document.querySelector('#jb-job .jb-rt .jb-fail td')).boxShadow") != "none", "the failed run is marked"
    assert browser.evaluate("document.querySelectorAll('#jobs-pane [title], #jobs-pane .qm').length") == 0


def test_a_job_page_at_phone_width_is_a_card_a_run_and_does_not_scroll_sideways(served, browser, monkeypatch):
    job_page_at(browser, served, monkeypatch, PHONE)
    assert browser.evaluate("getComputedStyle(document.querySelector('#jb-job .jb-rwide')).display") == "none"
    assert browser.evaluate(f"({DRAWN})('#jb-job .jb-rcard')")
    cards = browser.evaluate("[...document.querySelectorAll('#jb-job .jb-rcard')].map((c) => c.innerText)")
    assert len(cards) == 3
    assert "copied 12 files" in cards[0] and "36 s" in cards[0] and "ok" in cards[0], cards[0]
    assert "failed" in cards[1] and "disk full" in cards[1] and "5 s" in cards[1], cards[1]
    assert "2 min 5 s" in cards[2], cards[2]
    assert browser.evaluate("document.querySelectorAll('#jb-job .jb-rcard.jb-fail').length") == 1
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth && document.getElementById('jobs-pane').scrollWidth <= document.getElementById('jobs-pane').clientWidth")


def test_a_job_that_is_not_in_the_list_says_so(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/jobs/no-such-job", DESKTOP, "light", scripts=[STUB], ready="")
    assert wait_for(browser, "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-job .jb-empty').length === 1", 20.0)
    assert "not in the list" in browser.evaluate(JOB_TEXT)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_all_runs_link_opens_the_job_page_in_place_and_back_returns(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    if size == DESKTOP:
        browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
        assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr .jb-rt tbody tr').length === 3", 15.0)
        head = browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-xr .jb-rt thead th')].map((e) => e.textContent)")
        assert head == ["Started", "Length", "Result", "Summary"], head
        assert browser.evaluate("document.querySelector('#jb-sections .jb-xr .jb-rt tbody tr td:nth-child(2)').textContent") == "36 s"
        browser.evaluate("window.__same = 1; document.querySelector('#jb-sections .jb-xr .jb-allrun').click(); ''")
        assert wait_for(browser, JOB_UP, 15.0), browser.evaluate("location.href")
        assert browser.evaluate("location.pathname").endswith("/jobs/nightly-backup") and browser.evaluate("window.__same") == 1, "no page reload"
        browser.evaluate("document.querySelector('#jb-job .jb-back').click(); ''")
        assert wait_for(browser, UP + " && !document.getElementById('jb-main').hidden", 15.0), "back to the list"
        assert browser.evaluate("location.pathname").endswith("/jobs")
    else:
        browser.evaluate("window.__same = 1; [...document.querySelectorAll('#jb-sections .jb-list .jb-pr')].find((e) => e.dataset.key === 'box-a/nightly-backup').querySelector('.jb-pn').click(); ''")
        assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-list .jb-pname .jb-allrun').length === 1", 5.0), "a tap on a line shows the link"
        browser.evaluate("document.querySelector('#jb-sections .jb-list .jb-pname .jb-allrun').click(); ''")
        assert wait_for(browser, JOB_UP, 15.0), browser.evaluate("location.href")
        assert browser.evaluate("window.__same") == 1, "no page reload"
        assert browser.evaluate(f"({DRAWN})('#jb-job .jb-rcard')")


HEAD_BTN = "document.querySelector('#jb-sections .jb-c-%s .jb-sort')"
KEYS = "[...document.querySelectorAll('#jb-sections .jb-row')].map((e) => e.dataset.key.split('/')[1])"
SECTIONS = "[...document.querySelectorAll('#jb-sections .jb-sec')].map((s) => [s.dataset.group, s.querySelector('.jb-sechd').textContent, s.querySelectorAll('table').length, s.querySelectorAll('tbody .jb-row').length])"


def test_the_jobs_are_in_one_section_and_one_table_a_category(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    got = browser.evaluate(SECTIONS)
    assert got == [["Care", "Care (2)", 1, 2], ["Remote", "Remote (1)", 1, 1], ["", "Other (1)", 1, 1]], got
    assert browser.evaluate("document.querySelectorAll('#jb-sections > .jb-sec > .jb-tablewrap > table').length") == 3, "each section owns its table"
    assert browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-sec')].every((s) => s.querySelector('thead th'))"), "a header on each table"
    assert browser.evaluate(f"({DRAWN})('#jb-filters')")


def test_a_click_on_a_column_name_sorts_and_a_second_click_reverses(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    assert browser.evaluate(KEYS) == ["weekly-report", "nightly-backup", "far-sync", "quiet-job"], "the default order: off jobs first, then by name, a section at a time"
    assert browser.evaluate("document.querySelector('#jb-sections .jb-c-job').getAttribute('aria-sort')") == "none"
    browser.evaluate((HEAD_BTN % "job") + ".click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-job').getAttribute('aria-sort') === 'ascending'", 5.0)
    assert browser.evaluate(KEYS) == ["nightly-backup", "weekly-report", "far-sync", "quiet-job"], "by the description, inside each section"
    assert browser.evaluate("document.activeElement.classList.contains('jb-sort') && document.activeElement.dataset.col") == "job", "the focus stays on the button"
    browser.evaluate((HEAD_BTN % "job") + ".click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-job').getAttribute('aria-sort') === 'descending'", 5.0)
    assert browser.evaluate(KEYS)[:2] == ["weekly-report", "nightly-backup"], "a second click reverses"
    assert browser.evaluate("document.querySelectorAll('#jb-sections [aria-sort]:not([aria-sort=none])').length") == 3, "one sorted column on each table"
    browser.evaluate((HEAD_BTN % "result") + ".click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-result').getAttribute('aria-sort') === 'ascending'", 5.0)
    assert browser.evaluate("document.querySelector('#jb-sections .jb-c-job').getAttribute('aria-sort')") == "none"
    assert browser.evaluate(KEYS)[:2] == ["weekly-report", "nightly-backup"], "failed results first"
    for col in ("onoff", "job", "schedule", "result"):
        assert browser.evaluate("document.querySelector('#jb-sections .jb-c-%s .jb-sort').tagName" % col) == "BUTTON", "every column sorts, by keyboard too"


def test_a_filter_hides_the_rows_that_do_not_match_and_the_section_with_none_left(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("(() => { const i = document.getElementById('jb-f-job'); i.value = 'backup'; i.dispatchEvent(new Event('input', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 1", 5.0)
    assert browser.evaluate(KEYS) == ["nightly-backup"]
    assert browser.evaluate(SECTIONS) == [["Care", "Care (1 of 2)", 1, 1]], "sections with no row left are gone; the count shows the filter"
    assert browser.evaluate("document.getElementById('jb-line').textContent").endswith("1 of 4")
    browser.evaluate("document.getElementById('jb-fclear').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 4", 5.0)
    assert browser.evaluate("document.getElementById('jb-f-job').value") == "" and browser.evaluate("document.getElementById('jb-fclear').hidden")
    browser.evaluate("(() => { const s = document.getElementById('jb-f-result'); s.value = 'failed'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 1", 5.0)
    assert browser.evaluate(KEYS) == ["weekly-report"]
    browser.evaluate("(() => { const s = document.getElementById('jb-f-onoff'); s.value = 'on'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 0 && !document.getElementById('jb-empty').hidden", 5.0), "nothing left says so"


def test_at_phone_width_each_section_has_its_list_the_filters_fit_and_a_select_sorts(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, PHONE)
    assert browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-sec')].map((s) => s.querySelectorAll('.jb-list .jb-pr').length)") == [2, 1, 1]
    assert browser.evaluate("getComputedStyle(document.querySelector('#jb-sections .jb-tablewrap')).display") == "none"
    assert browser.evaluate(f"({DRAWN})('#jb-f-job')") and browser.evaluate(f"({DRAWN})('#jb-sortsel')")
    browser.evaluate("(() => { const s = document.getElementById('jb-sortsel'); s.value = 'job'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-list .jb-pr').dataset.key === 'box-a/nightly-backup'", 5.0)
    browser.evaluate("document.getElementById('jb-sortdir').click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-list .jb-pr').dataset.key === 'box-a/weekly-report'", 5.0)
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth && document.getElementById('jobs-pane').scrollWidth <= document.getElementById('jobs-pane').clientWidth")


def test_a_job_with_no_korean_line_shows_its_name_and_the_english_text_marked_as_english(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    cell = (ROW % "weekly-report") + ".querySelector('.jb-c-job')"
    assert wait_for(browser, f"{cell}.querySelector('.jb-nm') && {cell}.querySelector('.jb-nm').lang === 'en'", 15.0), browser.evaluate(f"{cell}.textContent")
    assert browser.evaluate(f"[{cell}.querySelector('.jb-ds').textContent, {cell}.querySelector('.jb-nm').textContent]") == ["weekly-report", "Sends the weekly report"]
