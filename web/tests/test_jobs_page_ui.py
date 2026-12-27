"""The Jobs page (/jobs: one table, one job a row), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, at a desktop and a phone size:
  - the jobs are in one section a category (the heading with its job count, its own table, the jobs the owner's groups do not name under Other);
  - a click on a column name sorts the rows by it in every section and a second click reverses them (aria-sort follows, the keyboard does it too); a filter
    control a column hides the rows that do not match, drops a section with no row left and shows its count; a clear button brings the rows back;
  - a Korean view of a job with no Korean line shows its name and the English text marked as English;
  - the address opens the page with the shell's chrome (the rail's own row at a desktop width, the same row in the phone's menu), and the page is the open one;
  - the table has its columns (the arrow, Status, Job, Schedule, Machine, Latest result) at 800 px and at 1440 px; the Job cell holds the one-line description in bold with the
    name under it, and the name alone for a job with no description;
  - a press on a row's arrow opens it and shows the machine, the lane, the last run and the next run, and the All runs link;
  - the on/off switch sends the change and shows it;
  - a press on a column name opens its explanation, a second press shuts it, so does Escape, and hover alone never opens it; the table has no (?) icon;
  - at 390 px the table is gone, the list of lines is there and the page does not scroll sideways;
  - a job's own page (/jobs/<name>): its facts and every run with the time, the length in words and the result in words, the one line of what a run
    processed only for a run whose record has it, and a failed run with its result and the reason; a table at a desktop width, a card a run at 390 px;
  - the open row has the same columns, and its All runs link opens that page in place (no reload), with a link back to the list.
  - two views and four tabs list their own jobs, a failed one-off has a red border, explanations open on a click and the words follow the language.
All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web import jobs as JB

FAKE = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "ok"}],
    "groups": [{"title": "Care", "title_ko": None}, {"title": "Remote", "title_ko": None}],
    "jobs": [
        {"name": "nightly-backup", "group": "Care", "use": "Copies the notes folder every night", "use_ko": "", "machine": "box-a", "machines": ["box-a"], "board": "board-a", "state": "on", "switchable": True, "lane": "api",
         "owner": "demo", "schedule": "every day at 03:00", "plain_parts": None, "next": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+04:00"},
         "last": {"result": "ok", "summary": "copied 12 files", "when": "today 03:00"}},
        {"name": "weekly-report", "group": "Care", "use": "Sends the weekly report", "use_ko": "", "machine": "box-a", "machines": ["box-a"], "board": "board-a", "state": "off", "switchable": True, "lane": None,
         "owner": "demo", "schedule": "every Monday at 09:00", "plain_parts": None, "next": None, "last": {"result": "failed", "summary": "exit status 2", "when": "today 09:00"}},
        {"name": "quiet-job", "group": None, "use": "", "use_ko": "", "machine": "box-a", "machines": ["box-a"], "board": "", "state": "on", "switchable": True, "lane": "web",
         "owner": "demo", "schedule": "every hour", "plain_parts": None, "next": {"when": "today 10:00", "iso": "2030-01-02T10:00:00+04:00"}, "last": None},
        {"name": "far-sync", "group": "Remote", "use": "Syncs the far machine", "use_ko": "", "machine": "box-b", "machines": ["box-b"], "board": "board-b", "state": "on", "switchable": False, "lane": "api",
         "owner": "demo", "schedule": "every day at 05:00", "plain_parts": None, "next": {"when": "today 05:00", "iso": "2030-01-02T05:00:00+04:00"},
         "last": {"result": "ok", "summary": "", "when": "today 05:00"}},
    ],
}
RUNS = {"job": "nightly-backup", "source": "record", "runs": [
    {"start": {"when": "today 03:00", "iso": "2030-01-02T03:00:00+04:00"}, "end": None, "seconds": 36, "result": "ok", "exit": 0, "summary": "copied 12 files", "reason": "", "source": "record"},
    {"start": {"when": "yesterday 03:00", "iso": "2030-01-01T03:00:00+04:00"}, "end": None, "seconds": 5, "result": "failed", "exit": 2, "summary": "", "reason": "disk full", "source": "record"},
    {"start": {"when": "Fri 03:00", "iso": "2029-12-30T03:00:00+04:00"}, "end": None, "seconds": 125, "result": "ok", "exit": 0, "summary": "", "reason": "", "source": "record"},
]}

# api/jobs, the switch and a job's runs answered here (api/schedules/<job>/runs: this machine's copy; api/jobs/<job>/runs: the copy that runs on the second
# machine, read by the server over ssh; the names asked are kept in window.__peerRuns); every other call goes to the real server. The switch calls are kept in
# window.__sw. The switch acts on this machine's job only (the first of `machines`), as the server does
STUB_JS = """(() => {
  const jobs = %s, runs = %s, real = window.fetch.bind(window);
  window.__sw = []; window.__peerRuns = [];
  const st = {}, mine = jobs.machines[0].machine;
  const ok = (b) => Promise.resolve(new Response(JSON.stringify(b), { headers: { "Content-Type": "application/json" } }));
  window.fetch = (url, opts) => {
    const u = String(url), m = u.match(/^api\\/jobs\\/([^/?]+)\\/switch/);
    if (m) { const b = JSON.parse(opts.body); window.__sw.push([decodeURIComponent(m[1]), b.state]); st[decodeURIComponent(m[1])] = b.state; return ok({ ok: true, job: m[1], state: b.state, message: "" }); }
    if (/^api\\/jobs(\\?|$)/.test(u)) return ok({ ...jobs, jobs: jobs.jobs.map((j) => ({ ...j, state: (j.machine === mine && st[j.name]) || j.state })) });
    const pr = u.match(/^api\\/jobs\\/([^/?]+)\\/runs/);
    if (pr) { window.__peerRuns.push(decodeURIComponent(pr[1])); return ok({ state: "ok", runs: runs.runs }); }
    if (/^api\\/schedules\\/[^/]+\\/runs/.test(u)) return ok(runs);
    return real(url, opts);
  };
})();"""


def stub_for(fake):
    return STUB_JS % (json.dumps(fake), json.dumps(RUNS))


STUB = stub_for(FAKE)

# one job a row of the table or a line of the phone's list, whichever the width shows
DRAWN_JOBS = "Math.max(document.querySelectorAll('#jb-sections .jb-row').length, document.querySelectorAll('#jb-sections .jb-pr').length)"
BUILT = "[document.querySelectorAll('#jb-sections .jb-row').length, document.querySelectorAll('#jb-sections .jb-pr').length]"
UP = f"document.body.classList.contains('jobs-open') && {DRAWN_JOBS} === 4"
DRAWN = """((sel) => { const e = document.querySelector(sel); if (!e) return false; const r = e.getBoundingClientRect();
  return e.getClientRects().length > 0 && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth + 1; })"""
HEADS = "[...document.querySelector('#jb-sections thead').querySelectorAll('th')].map((e) => (e.querySelector('.jb-sort') || e).textContent.trim())"
ROW = "document.querySelector('#jb-sections .jb-row[data-key=\"box-a/%s\"]')"


def rows_of(size):
    """What a job is on screen at this width: a row of the table, or a line of the phone's list (the other one is not built)."""
    return "#jb-sections .jb-row" if size == DESKTOP else "#jb-sections .jb-pr"


def row_at(size, key):
    return "document.querySelector('%s[data-key=\"%s\"]')" % (rows_of(size), key)


def count_at(size, n):
    return f"document.querySelectorAll('{rows_of(size)}').length === {n}"


def keys_at(size):
    return f"[...document.querySelectorAll('{rows_of(size)}')].map((e) => e.dataset.key)"


def names_at(size):
    return f"{keys_at(size)}.map((k) => k.split('/')[1])"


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


@pytest.mark.parametrize("size", [(1152, 800), (1440, 900)])
def test_the_table_shows_its_columns_and_the_job_cell(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    assert browser.evaluate(f"({DRAWN})('#jb-sections .jb-table')")
    assert browser.evaluate("getComputedStyle(document.querySelector('#jb-sections .jb-list')).display") == "none"
    heads = browser.evaluate(HEADS)
    assert heads[1:] == ["Status", "Job", "Schedule", "Machine", "Latest result"] and len(heads) == 6, heads
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-row').length") == 4, "one job a row"
    cell = browser.evaluate("(() => { const c = document.querySelector('#jb-sections .jb-row[data-key=\"box-a/nightly-backup\"] .jb-c-job'); "
                            "return [c.querySelector('.jb-ds').textContent, c.querySelector('.jb-nm').textContent, getComputedStyle(c.querySelector('.jb-ds')).fontWeight]; })()")
    assert cell[:2] == ["Copies the notes folder every night", "nightly-backup"] and int(cell[2]) >= 600, cell
    bare = browser.evaluate("(() => { const c = document.querySelector('#jb-sections .jb-row[data-key=\"box-a/quiet-job\"] .jb-c-job'); return [c.textContent, c.querySelectorAll('.jb-nm').length]; })()")
    assert bare == ["quiet-job", 0], "no description: the name alone, nothing made up"
    wide = browser.evaluate("(() => { const t = document.querySelector('#jb-sections .jb-table').getBoundingClientRect().width; "
                            "return document.querySelector('#jb-sections .jb-c-job').getBoundingClientRect().width / t; })()")
    assert wide > 0.25, f"the Job column takes what the fixed columns leave: {wide}"
    big = browser.evaluate("(() => { const r = document.querySelector('#jb-sections .jb-chev').getBoundingClientRect(); return [r.width, r.height]; })()")
    assert big == [36, 36], big
    assert browser.evaluate("document.querySelectorAll('#jobs-pane [title], #jobs-pane .help, #jobs-pane .qm').length") == 0, "no (?) icons"


@pytest.mark.parametrize("first, then", [(PHONE, DESKTOP), (DESKTOP, PHONE)], ids=["phone-first", "desktop-first"])
def test_only_the_layout_the_width_shows_is_built_and_a_width_that_crosses_over_gets_the_other(served, browser, monkeypatch, first, then):
    """Building both was twice the page's elements on the machine that shows only one of them."""
    jobs_at(browser, served, monkeypatch, first)
    rows, lines = [4, 0], [0, 4]
    assert browser.evaluate(BUILT) == (lines if first == PHONE else rows)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": then[0], "height": then[1], "deviceScaleFactor": 1, "mobile": then[0] < 700})
    shown = "#jb-sections .jb-pr" if then == PHONE else "#jb-sections .jb-row"
    assert wait_for(browser, f"({DRAWN})('{shown}')", 10.0), browser.evaluate(BUILT)
    assert browser.evaluate(BUILT) == [4, 4], "the other one is built into the same sections"


def test_a_row_opens_to_the_machine_the_lane_and_the_runs(served, browser, monkeypatch):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr .jb-rt tbody tr').length === 3", 15.0), browser.evaluate("document.getElementById('jb-sections').textContent")
    text = browser.evaluate("document.querySelector('#jb-sections .jb-xr').textContent")
    for want in ("box-a", "Machine", "Board", "board-a", "Lane", "Last run", "Next run", "03:00", "All runs"):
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
    far = "document.querySelector('#jb-sections .jb-row[data-key=\"box-b/far-sync\"] .jb-sw')"
    assert not browser.evaluate(far + ".disabled"), "a job that runs on the second machine keeps a switch that can be pressed"
    browser.evaluate(far + ".click(); ''")
    assert browser.evaluate("window.__sw.length") == 1, "nothing is sent for it"


def test_a_job_waiting_for_its_retry_sorts_beside_the_failed_ones_and_has_its_own_filter(served, browser, monkeypatch):
    extra = {**FAKE["jobs"][0], "name": "flaky-pull", "use": "Pulls the feed", "last": {"result": "retry", "summary": "", "when": "today 08:00"}}
    fake = {**FAKE, "jobs": [*FAKE["jobs"], extra]}
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[stub_for(fake)], ready="")
    assert wait_for(browser, count_at(DESKTOP, 5), 20.0)
    care = "[...document.querySelector('#jb-sections .jb-table').querySelectorAll('.jb-row')].map((e) => e.dataset.key.split('/')[1])"
    browser.evaluate("document.querySelector('#jb-sections .jb-sort[data-col=\\\"result\\\"]').click(); ''")
    assert browser.evaluate(care) == ["weekly-report", "flaky-pull", "nightly-backup"], "failed, then the retry, then ok"
    browser.evaluate("document.querySelector('#jb-sections .jb-sort[data-col=\\\"result\\\"]').click(); ''")
    assert browser.evaluate(care) == ["nightly-backup", "flaky-pull", "weekly-report"]
    browser.evaluate("(() => { const s = document.getElementById('jb-f-result'); s.value = 'retry'; s.dispatchEvent(new Event('change')); })(); ''")
    assert browser.evaluate(names_at(DESKTOP)) == ["flaky-pull"], "the filter offers the retry and shows only those jobs"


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


# The server's Reload answer: the old reading at once, with `refreshing`; every later ask (no fresh=1) gets the new reading, whose one change is the
# description of nightly-backup. window.__asks keeps every address the page asked for.
RELOAD_JS = """(() => {
  const prev = window.fetch.bind(window), json = (b) => new Response(JSON.stringify(b), { headers: { "Content-Type": "application/json" } });
  window.__asks = [];
  let reloaded = false;
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (!/^api\\/jobs(\\?|$)/.test(u)) return prev(url, opts);
    window.__asks.push(u);
    const d = await (await prev(url, opts)).json(), fresh = /fresh=1/.test(u);
    if (fresh) { reloaded = true; return json({ ...d, refreshing: true }); }
    if (!reloaded) return json(d);
    return json({ ...d, jobs: d.jobs.map((j) => (j.name === "nightly-backup" ? { ...j, use: "Copies the notes folder every morning" } : j)) });
  };
})();"""
NEW_READING = "((e) => !!e && e.textContent.includes('every morning'))(" + ROW % "nightly-backup" + ")"
OLD_READING = "((e) => !!e && e.textContent.includes('every night'))(" + ROW % "nightly-backup" + ")"


def test_reload_draws_the_old_reading_then_the_new_one_with_no_second_click(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[STUB, RELOAD_JS], ready="")
    assert wait_for(browser, UP, 20.0), browser.evaluate("document.body.className + ' ' + location.href")
    assert browser.evaluate(OLD_READING), "the first reading is the old one"
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); document.getElementById('jb-reload').click(); ''")
    assert wait_for(browser, NEW_READING, 15.0), (browser.evaluate("window.__asks"), browser.evaluate("document.getElementById('jb-sections').textContent"))
    asks = browser.evaluate("window.__asks")
    assert [a for a in asks if "fresh=1" in a] == ["api/jobs?fresh=1"], "only the click asks for a fresh reading"
    assert asks[-1] == "api/jobs", asks
    assert browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').getAttribute('aria-expanded')") == "true", "the open row stays open"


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


# ---- the design gaps: the phone bar's Jobs tab, a job on standby, the lane word, the note for "off", and one name on two machines ----
# One name on two machines is ONE row (the server merges them, jobs.py `arrange`): the copy that runs gives the row's machine, result and runs, `machines` lists
# every machine that runs it, and a copy held in reserve never gives a result of its own.

def _job(name, machine, **kw):
    row = {"name": name, "use": "", "use_ko": "", "machine": machine, "machines": [machine], "board": "board-a", "state": "on", "switchable": machine == "box-a", "lane": "api", "owner": "demo",
           "schedule": "every hour", "plain_parts": None, "next": {"when": "today 10:00", "iso": "2030-01-02T10:00:00+04:00"}, "last": None, "held": False}
    row.update(kw)
    return row


GAPS = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "ok"}],
    "jobs": [
        _job("twin-job", "box-a", machines=["box-a", "box-b"], last={"result": "ok", "summary": "", "when": "today 09:00"}),
        _job("standby-twin", "box-b", last={"result": "ok", "summary": "", "when": "today 09:00"}),   # box-a holds a standby copy of it: the row is box-b's
        _job("held-alone", "box-a", next=None, last=None, held=True),
        _job("no-model-job", "box-a", lane="none"),
    ],
}
GAPS_UP = UP
NO_SIDEWAYS = "document.documentElement.scrollWidth <= window.innerWidth"
GROW = "document.querySelector('#jb-sections .jb-row[data-key=\"%s\"]')"


def gaps_at(browser, served, monkeypatch, size, fake=GAPS, up=GAPS_UP, path="/jobs"):
    open_at(browser, served, monkeypatch, path, size, "light", scripts=[stub_for(fake)], ready="")
    assert wait_for(browser, up, 20.0), browser.evaluate("document.body.className + ' ' + location.href")


def _tap(browser, key):
    browser.evaluate("document.querySelector('#jb-sections .jb-pr[data-key=\"%s\"] .jb-pn').click(); ''" % key)
    assert wait_for(browser, "!!document.querySelector('#jb-sections .jb-pname .jb-mach')", 5.0), key


def _details(browser, size, key):
    """Where a job's facts are read at this width: the table's open row, or on a phone the job's own page. Returns its selector and the link to that page."""
    link = "document.querySelector('#jb-sections %s .jb-allrun')"
    if size == DESKTOP:
        _open(browser, key)
        return "#jb-sections .jb-xr", browser.evaluate(link % ".jb-xr" + ".getAttribute('href')")
    _tap(browser, key)
    href = browser.evaluate(link % ".jb-pname" + ".getAttribute('href')")
    browser.evaluate(link % ".jb-pname" + ".click(); ''")
    assert wait_for(browser, "!!document.querySelector('#jb-job .jb-mach')", 15.0), key
    return "#jb-job", href


def _open(browser, key):   # the table's row
    browser.evaluate((GROW % key) + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr').length >= 1", 15.0), key


def _visible_text(browser):
    return browser.evaluate("document.getElementById('jobs-pane').innerText")


def test_a_tap_on_the_phone_bars_jobs_tab_opens_the_page(served, browser, monkeypatch):
    open_at(browser, served, monkeypatch, "/", PHONE, "light", scripts=[stub_for(GAPS)], ready="")
    assert wait_for(browser, "document.getElementById('v3-tab-jobs') !== null", 20.0), "the bar has a Jobs tab"
    ids = browser.evaluate("[...document.querySelectorAll('#v3-tabs > *')].map((e) => e.id)")
    assert ids[:3] == ["v3-tab-chat", "v3-tab-overview", "v3-tab-jobs"], ids
    assert browser.evaluate("document.getElementById('v3-tab-jobs').getAttribute('aria-current')") is None
    browser.evaluate("document.getElementById('v3-tab-jobs').click(); ''")
    assert wait_for(browser, GAPS_UP, 20.0), browser.evaluate("document.body.className + ' ' + location.href")
    assert browser.evaluate("document.getElementById('v3-tab-jobs').getAttribute('aria-current')") == "page"
    assert browser.evaluate("document.getElementById('v3-tab-overview').getAttribute('aria-current')") is None
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_job_that_runs_nowhere_says_standby_and_a_merged_row_never_does(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    alone = browser.evaluate("(() => " + row_at(size, "box-a/held-alone") + ".innerText)()")
    assert "On standby" in alone and "no run record" not in alone, alone
    assert browser.evaluate(row_at(size, "box-a/held-alone") + ".querySelector('.jb-sw').getAttribute('aria-checked')") == "true", "the switch still reads on"
    merged = browser.evaluate("(() => " + row_at(size, "box-b/standby-twin") + ".innerText)()")
    assert "ok" in merged and "on standby" not in merged.lower() and "paused" not in merged.lower(), merged
    assert browser.evaluate(row_at(size, "box-b/standby-twin") + ".querySelector('.jb-sw').getAttribute('aria-checked')") == "true"
    assert "paused" not in _visible_text(browser).lower(), "no row of the page says it is paused on a machine"
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_one_job_name_on_two_machines_is_one_row_that_lists_the_machines_that_run_it(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    keys = browser.evaluate(keys_at(size))
    assert keys.count("box-a/twin-job") == 1 and not any(k.endswith("/twin-job") and k != "box-a/twin-job" for k in keys), keys
    if size == DESKTOP:
        assert browser.evaluate((GROW % "box-a/twin-job") + ".querySelector('.jb-c-machine').textContent") == "box-a, box-b", "the machine column lists them"
        _open(browser, "box-a/twin-job")
        assert "box-a, box-b" in browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText")
    else:
        _tap(browser, "box-a/twin-job")
        assert browser.evaluate("document.querySelector('#jb-sections .jb-pname .jb-mach').textContent") == "box-a, box-b", "the line's details list them"
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_job_on_the_second_machine_shows_its_own_runs_and_its_switch_acts_nowhere(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    far = row_at(size, "box-b/standby-twin") + ".querySelector('.jb-sw')"
    near = row_at(size, "box-a/twin-job") + ".querySelector('.jb-sw')"
    browser.evaluate(far + ".click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jobs-pane [role=note]:not(.jb-pop)').length >= 1", 5.0), "a press opens the note"
    assert "switched on the machine that runs it" in browser.evaluate("document.querySelector('#jobs-pane [role=note]:not(.jb-pop)').innerText")
    assert browser.evaluate("window.__sw") == [], "nothing is sent"
    browser.evaluate(far + ".click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jobs-pane [role=note]:not(.jb-pop)').length === 0", 5.0), "a second press shuts it"
    browser.evaluate(far + ".click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jobs-pane [role=note]:not(.jb-pop)').length >= 1", 5.0)
    browser.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); ''")
    assert wait_for(browser, "document.querySelectorAll('#jobs-pane [role=note]:not(.jb-pop)').length === 0", 5.0), "Escape shuts it"
    browser.evaluate(far + ".click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jobs-pane [role=note]:not(.jb-pop)').length >= 1", 5.0)
    browser.evaluate("document.querySelector('#jobs-pane .jb-title').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jobs-pane [role=note]:not(.jb-pop)').length === 0", 5.0), "a press elsewhere shuts it"
    browser.evaluate(near + ".click(); ''")
    assert wait_for(browser, "window.__sw.length === 1", 15.0)
    assert browser.evaluate("window.__sw") == [["twin-job", "off"]], "one change, for the job this machine runs"
    box, href = _details(browser, size, "box-b/standby-twin")
    said = f"document.querySelector('{box}').innerText"
    assert wait_for(browser, f"document.querySelectorAll('{box} .jb-rt tbody tr').length === 3", 15.0), browser.evaluate(said)
    assert browser.evaluate("window.__peerRuns") == ["standby-twin"], "its runs are read through the server, over the read-only peer path"
    assert "not read here" not in browser.evaluate(said)
    assert href.endswith("/on/box-b") or "on=box-b" in href, href   # the link carries the machine that runs it
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_lane_none_reads_as_a_phrase_and_an_unset_second_machine_is_noted(served, browser, monkeypatch, size):
    fake = dict(GAPS, machines=[{"machine": "box-a", "state": "ok"}, {"machine": "", "state": "off"}],
                jobs=[j for j in GAPS["jobs"] if j["machine"] == "box-a"])
    gaps_at(browser, served, monkeypatch, size, fake=fake, up=f"document.body.classList.contains('jobs-open') && {DRAWN_JOBS} === 3")
    assert "No second machine is set" in _visible_text(browser)
    box, _href = _details(browser, size, "box-a/no-model-job")
    xr = browser.evaluate(f"document.querySelector('{box}').innerText")
    assert "No model call" in xr, xr
    assert "none" not in xr.lower().replace("no model call", ""), xr
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_jobs_own_page_is_the_one_of_the_machine_its_address_names(served, browser, monkeypatch, size):
    page = "document.getElementById('jb-job').innerText"
    gaps_at(browser, served, monkeypatch, size, path="/jobs/standby-twin/on/box-b", up="document.body.classList.contains('jobs-open') && !!document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate("document.querySelector('#jb-job .jb-mach').textContent") == "box-b"
    assert wait_for(browser, "document.querySelectorAll('#jb-job .jb-rt tbody tr, #jb-job .jb-rcard').length >= 3", 15.0), "the runs of the machine that runs it are there"
    assert "not read here" not in browser.evaluate(page)
    assert browser.evaluate(NO_SIDEWAYS)
    gaps_at(browser, served, monkeypatch, size, path="/jobs/twin-job", up="document.body.classList.contains('jobs-open') && !!document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate("document.querySelector('#jb-job .jb-mach').textContent") == "box-a, box-b", "an address with no machine opens the job, with the machines that run it"


# one job with a copy on each machine, the other machine's last run failed. The answers are what jobs.py `arrange` makes of the two copies, with this
# machine's copy on and off; the stub hands out the one the last switch call asked for, and each machine's runs from its own path
def _two_copies(state, theirs="failed"):
    def copy(machine, st, result):
        hour = "04" if machine == "box-a" else "05"
        return _job("pair-job", machine, state=st, group=None, next=None if st == "off" else {"when": f"today {hour}:00", "iso": f"2030-01-02T{hour}:00:00+04:00"},
                    last={"result": result, "summary": "", "when": "today 09:00"})
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(JB.socket, "gethostname", lambda: "box-a")
        return JB.arrange({"machines": GAPS["machines"], "jobs": [copy("box-a", state, "ok"), copy("box-b", "on", theirs)], "groups": []}, {})


PAIR_JS = """(() => {
  const answers = %s, prev = window.fetch.bind(window), json = (b) => Promise.resolve(new Response(JSON.stringify(b), { headers: { "Content-Type": "application/json" } }));
  const run = (summary) => ({ start: { when: "today 09:00" }, seconds: 5, result: "ok", summary, reason: "", source: "record" });
  let state = "on";
  window.__sw = [];
  window.fetch = (url, opts) => {
    const u = String(url);
    if (/^api\\/jobs\\/pair-job\\/switch/.test(u)) { state = JSON.parse(opts.body).state; window.__sw.push(state); return json({ ok: true }); }
    if (/^api\\/jobs(\\?|$)/.test(u)) return window.__hang && window.__sw.length ? new Promise(() => {}) : json(answers[state]);
    if (/^api\\/schedules\\/pair-job\\/runs/.test(u)) return json({ runs: [run("run of the first")] });
    if (/^api\\/jobs\\/pair-job\\/runs/.test(u)) return json({ state: "ok", runs: [run("run of the second")] });
    return prev(url, opts);
  };
})();"""


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_job_with_two_copies_switches_this_machines_copy_and_shows_the_other_ones_failure(served, browser, monkeypatch, size):
    script = PAIR_JS % json.dumps({s: _two_copies(s) for s in ("on", "off")})
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[script], ready="")
    row = row_at(size, "box-a/pair-job")
    result = row + ".querySelector('.jb-res').textContent"
    if size == DESKTOP:
        sw = row + ".querySelector('.jb-sw')"
        machines = "document.querySelector('#jb-sections .jb-row .jb-c-machine').textContent"
    else:   # the phone's line keeps each copy's controls under it, and names the machines when it is tapped
        sw = "document.querySelector('#jb-sections [data-copy=\"box-a/pair-job\"] .jb-sw')"
        machines = "document.querySelector('#jb-sections .jb-pname .jb-mach').textContent"
    checked = "(() => { const e = " + sw + "; return !!e && !e.disabled && e.getAttribute('aria-checked') === '%s'; })()"
    assert wait_for(browser, "!!" + row, 20.0), browser.evaluate("document.body.textContent")
    if size != DESKTOP:
        _tap(browser, "box-a/pair-job")
    assert browser.evaluate(result) == "failed on box-b"
    assert browser.evaluate(machines) == "box-a, box-b"
    browser.evaluate(sw + ".click(); ''")
    assert wait_for(browser, checked % "false", 15.0), browser.evaluate("document.getElementById('jb-sections').textContent")
    assert wait_for(browser, machines + " === 'box-a: Off, box-b: On'", 15.0), browser.evaluate(machines)
    assert browser.evaluate(result) == "failed on box-b"
    browser.evaluate(sw + ".click(); ''")
    assert wait_for(browser, checked % "true", 15.0), browser.evaluate("document.getElementById('jb-sections').textContent")
    assert browser.evaluate("window.__sw") == ["off", "on"]
    if size == DESKTOP:
        _open(browser, "box-a/pair-job")
        blocks = "[...document.querySelectorAll('#jb-sections .jb-xr .jb-runs')].map((e) => e.innerText)"
        assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr .jb-rt').length === 2", 15.0), browser.evaluate(blocks)
        first, second = browser.evaluate(blocks)
        assert "box-a" in first and "run of the first" in first and "box-b" in second and "run of the second" in second and "failed" in second, (first, second)
    assert browser.evaluate(NO_SIDEWAYS)


NEXT_RUN = "[...document.querySelectorAll('%s .jb-kv > div')].filter((d) => d.querySelector('dt').textContent === tl('jobs.f.next')).map((d) => d.querySelector('dd').textContent).join()"


def test_a_retry_on_the_other_machines_copy_shows_on_the_row_and_the_retry_filter_keeps_it(served, browser, monkeypatch):
    script = PAIR_JS % json.dumps({s: _two_copies(s, theirs="retry") for s in ("on", "off")})
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[script], ready="")
    row = row_at(DESKTOP, "box-a/pair-job")
    assert wait_for(browser, "!!" + row, 20.0), browser.evaluate("document.body.textContent")
    assert browser.evaluate(row + ".querySelector('.jb-res').classList.contains('jb-res-retry')"), "this machine's ok does not hide the retry"
    _pick(browser, "result", "retry")
    assert wait_for(browser, count_at(DESKTOP, 1), 5.0)
    assert browser.evaluate(keys_at(DESKTOP)) == ["box-a/pair-job"]


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_job_off_on_this_machine_still_shows_the_next_run_of_the_copy_that_runs(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size, fake=_two_copies("off"), path="/jobs/pair-job", up="document.body.classList.contains('jobs-open') && !!document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate(NEXT_RUN % "#jb-job") == "today 05:00"
    gaps_at(browser, served, monkeypatch, size, fake=_two_copies("off"), up=f"document.body.classList.contains('jobs-open') && !!document.querySelector('{rows_of(size)}')")
    box, _href = _details(browser, size, "box-a/pair-job")
    assert browser.evaluate(NEXT_RUN % box) == "today 05:00"


def test_a_switch_turned_off_here_shows_the_other_copys_next_run_before_the_list_is_read_again(served, browser, monkeypatch):
    script = PAIR_JS % json.dumps({s: _two_copies(s) for s in ("on", "off")})
    open_at(browser, served, monkeypatch, "/jobs", DESKTOP, "light", scripts=[script], ready="")
    row = GROW % "box-a/pair-job"
    assert wait_for(browser, "!!" + row, 20.0), browser.evaluate("document.body.textContent")
    _open(browser, "box-a/pair-job")
    assert browser.evaluate(NEXT_RUN % "#jb-sections .jb-xr") == "today 04:00"
    browser.evaluate("window.__hang = true; " + row + ".querySelector('.jb-sw').click(); ''")
    assert wait_for(browser, "(() => { const e = " + row + ".querySelector('.jb-sw'); return !e.disabled && e.getAttribute('aria-checked') === 'false'; })()", 15.0)
    assert browser.evaluate(NEXT_RUN % "#jb-sections .jb-xr") == "today 05:00"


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
    for col in ("onoff", "job", "schedule", "machine", "result"):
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


@pytest.mark.parametrize("lang,marked", [("en", ""), ("ko", "en")])
def test_a_job_with_no_korean_line_leads_with_its_description_and_keeps_its_name_small(served, browser, monkeypatch, lang, marked):
    jobs_at(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(f"SalaI18n.setLang('{lang}'); ''")
    want = ["Sends the weekly report", marked, "weekly-report"]
    pair = "[{0}.querySelector('.jb-ds').textContent, {0}.querySelector('.jb-ds').lang, {0}.querySelector('.jb-nm').textContent]"
    cell = (ROW % "weekly-report") + ".querySelector('.jb-c-job')"
    assert wait_for(browser, f"{cell}.querySelector('.jb-ds') && {cell}.querySelector('.jb-ds').lang === '{marked}'", 15.0), browser.evaluate(f"{cell}.textContent")
    assert browser.evaluate(pair.format(cell)) == want
    browser.evaluate(f"{ROW % 'weekly-report'}.querySelector('.jb-chev').click(); ''")
    browser.evaluate("document.querySelector('#jb-sections .jb-allrun').click(); ''")
    head = "document.querySelector('#jb-job .jb-jobhead')"
    assert wait_for(browser, f"!!{head}", 10.0)
    assert browser.evaluate(pair.format(head)) == want


@pytest.mark.parametrize("lang,marked", [("en", ""), ("ko", "en")])
def test_a_phone_line_of_a_job_with_no_korean_line_is_its_description_and_a_tap_shows_the_name(served, browser, monkeypatch, lang, marked):
    jobs_at(browser, served, monkeypatch, PHONE)
    browser.evaluate(f"SalaI18n.setLang('{lang}'); ''")
    row = "document.querySelector('#jb-sections .jb-list .jb-pr[data-key=\"box-a/weekly-report\"]')"
    assert wait_for(browser, f"{row} && {row}.querySelector('.jb-pn').lang === '{marked}'", 15.0)
    assert browser.evaluate(f"{row}.querySelector('.jb-pn').textContent") == "Sends the weekly report"
    browser.evaluate(f"{row}.querySelector('.jb-pn').click(); ''")
    under = f"{row}.nextElementSibling"
    assert wait_for(browser, f"{under} && {under}.classList.contains('jb-pname')", 5.0)
    assert "weekly-report" in browser.evaluate(f"{under}.firstElementChild.textContent")


# ---- where the sections, the sort and the filters meet the standby job, the second machine's rows and the note ----

def _row(name, machine, group, iso=None, **kw):
    return _job(name, machine, group=group, next=({"when": "x", "iso": iso} if iso else None), **kw)


MEET = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "ok"}],
    "groups": [{"title": "Care", "title_ko": None}, {"title": "Remote", "title_ko": None}],
    "jobs": [
        _row("twin-job", "box-a", "Care", "2030-01-02T10:00:00+04:00", machines=["box-a", "box-b"], last={"result": "ok", "summary": "", "when": "today 09:00"}),
        _row("held-job", "box-a", "Care", None, last={"result": "ok", "summary": "", "when": "yesterday"}, held=True),
        _row("far-only", "box-b", "Remote", "2030-01-02T04:00:00+04:00", last={"result": "ok", "summary": "", "when": "today 04:00"}),
        _row("far-failed", "box-b", "Remote", "2030-01-02T06:00:00+04:00", last={"result": "failed", "summary": "", "when": "today 09:00"}),
    ],
}
MEET_UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 4"
ALL_KEYS = "[...document.querySelectorAll('#jb-sections .jb-row')].map((e) => e.dataset.key)"


def _pick(browser, fil, value):
    browser.evaluate("(() => { const s = document.getElementById('jb-f-%s'); s.value = '%s'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''" % (fil, value))


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_standby_job_has_its_own_filter_value_and_is_neither_ok_nor_failed(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size, fake=MEET, up=f"document.body.classList.contains('jobs-open') && {DRAWN_JOBS} === 4")
    _pick(browser, "result", "held")
    assert wait_for(browser, count_at(size, 1), 5.0)
    assert browser.evaluate(keys_at(size)) == ["box-a/held-job"]
    for value, want in (("ok", ["box-b/far-only", "box-a/twin-job"]), ("failed", ["box-b/far-failed"])):
        _pick(browser, "result", value)
        assert wait_for(browser, count_at(size, len(want)), 5.0)
        assert sorted(browser.evaluate(keys_at(size))) == sorted(want), (value, browser.evaluate(keys_at(size)))
    assert browser.evaluate(NO_SIDEWAYS)


def test_the_latest_result_sort_puts_a_standby_job_between_the_failed_and_the_ok_ones(served, browser, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=MEET, up=MEET_UP)
    browser.evaluate("document.querySelector('#jb-sections .jb-c-result .jb-sort').click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-result').getAttribute('aria-sort') === 'ascending'", 5.0)
    res = browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-row')].map((e) => [e.dataset.key, e.querySelector('.jb-c-result').textContent])")
    care = [r for r in res if r[0].startswith("box-a/")]
    assert [r[1] for r in care] == ["On standby", "ok"], care
    far = [r for r in res if r[0].startswith("box-b/")]
    assert far[0][1] == "failed", far


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_second_machines_rows_keep_their_place_and_weight_after_a_sort(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size, fake=MEET, up=f"document.body.classList.contains('jobs-open') && {DRAWN_JOBS} === 4")
    browser.evaluate("document.querySelector('#jb-sections .jb-c-job .jb-sort').click(); ''" if size == DESKTOP else
                     "(() => { const s = document.getElementById('jb-sortsel'); s.value = 'job'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''")
    assert wait_for(browser, f"document.querySelector('{rows_of(size)}') !== null && document.querySelector('#jb-sortsel').value === 'job'", 5.0)
    keys = browser.evaluate(keys_at(size))
    assert len(set(keys)) == 4 and "box-a/twin-job" in keys, keys
    assert not browser.evaluate(row_at(size, "box-b/far-failed") + ".querySelector('.jb-sw').disabled")
    assert browser.evaluate(row_at(size, "box-a/twin-job") + ".closest('section').dataset.group") == "Care"
    assert browser.evaluate(row_at(size, "box-b/far-failed") + ".closest('section').dataset.group") == "Remote"


def test_the_schedule_sort_orders_both_machines_by_their_next_run(served, browser, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=MEET, up=MEET_UP)
    browser.evaluate("document.querySelector('#jb-sections .jb-c-schedule .jb-sort').click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-schedule').getAttribute('aria-sort') === 'ascending'", 5.0)
    assert browser.evaluate(ALL_KEYS) == ["box-a/twin-job", "box-a/held-job", "box-b/far-only", "box-b/far-failed"], "inside a section by next run; a job with none last"


def test_the_machine_note_stays_while_a_filter_hides_every_row(served, browser, monkeypatch):
    fake = dict(MEET, machines=[{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "unreachable"}], jobs=[j for j in MEET["jobs"] if j["machine"] == "box-a"])
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=fake, up="document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 2")
    browser.evaluate("(() => { const i = document.getElementById('jb-f-job'); i.value = 'no-such'; i.dispatchEvent(new Event('input', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 0 && !document.getElementById('jb-empty').hidden", 5.0)
    assert not browser.evaluate("document.getElementById('jb-note').hidden"), "the note about the second machine does not depend on the filters"


# ---- a reading that failed, and the page asking again (the follow-up) ----
# Every api/jobs ask is answered with FAKE plus whatever window.__extra(n) returns (n counts the asks); window.__asks keeps the addresses. The follow-up's
# 1500 ms wait is cut to window.__delay (5 ms unless a test sets more), so no test waits the real time.
SEQ_JS = """(() => {
  const prev = window.fetch.bind(window), later = window.setTimeout.bind(window);
  window.__delay = 5; window.__asks = []; window.__extra = () => ({});
  window.setTimeout = (f, ms, ...rest) => later(f, ms === 1500 ? window.__delay : ms, ...rest);
  window.fetch = async (url, opts) => {
    const u = String(url);
    if (!/^api\\/jobs(\\?|$)/.test(u)) return prev(url, opts);
    window.__asks.push(u);
    const d = await (await prev(url, opts)).json();
    return new Response(JSON.stringify({ ...d, ...window.__extra(window.__asks.length) }), { headers: { "Content-Type": "application/json" } });
  };
})();"""
FAILED = "window.__extra = () => ({ error: 'could not be read (OSError)', generated: { text: 'Tue Dec 22nd 03:00 KST' } });"
SAID = "Could not read the schedules just now; showing the reading from Tue Dec 22nd 03:00 KST."
NOTE = "document.getElementById('jb-note')"


def seq_at(browser, served, monkeypatch, path, *more):
    open_at(browser, served, monkeypatch, path, DESKTOP, "light", scripts=[STUB, SEQ_JS, *more], ready="")


def test_a_failed_reading_keeps_the_old_rows_and_says_so_until_a_good_one_comes(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs")
    assert wait_for(browser, UP, 20.0)
    assert browser.evaluate(NOTE + ".hidden") is True
    browser.evaluate(FAILED + " document.getElementById('jb-reload').click(); ''")
    assert wait_for(browser, f"!{NOTE}.hidden && {NOTE}.textContent.includes({json.dumps(SAID)})", 15.0), browser.evaluate(NOTE + ".textContent")
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-row').length") == 4, "the old rows stay"
    assert "could not be read (OSError)" not in browser.evaluate(NOTE + ".textContent"), "the sentence has no error text"
    browser.evaluate("window.__extra = () => ({}); document.getElementById('jb-reload').click(); ''")
    assert wait_for(browser, NOTE + ".hidden", 15.0), browser.evaluate(NOTE + ".textContent")
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-row').length") == 4


def test_a_follow_up_that_differs_only_by_the_failure_redraws(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs")
    assert wait_for(browser, UP, 20.0)
    browser.evaluate("(() => { const base = window.__asks.length; window.__extra = (n) => (n === base + 1 ? { refreshing: true } : { error: 'x', generated: null }); })(); document.getElementById('jb-reload').click(); ''")
    want = "Could not read the schedules just now; showing the reading from earlier."
    assert wait_for(browser, f"!{NOTE}.hidden && {NOTE}.textContent.includes({json.dumps(want)})", 15.0), browser.evaluate("[window.__asks, document.getElementById('jb-note').textContent]")


def test_a_failed_reading_with_no_earlier_rows_is_no_empty_list_and_ends_the_follow_up(served, browser, monkeypatch):
    only_far = "window.__extra = () => ({ pending: true, error: 'could not be read (OSError)', jobs: [] });"
    seq_at(browser, served, monkeypatch, "/jobs", only_far)
    assert wait_for(browser, f"!{NOTE}.hidden && {NOTE}.textContent.includes('Could not read the jobs: could not be read (OSError)')", 20.0), browser.evaluate("document.getElementById('jb-sections').textContent + document.getElementById('jb-empty').textContent")
    assert browser.evaluate("document.getElementById('jb-empty').hidden") is True, "no 'no jobs' line over a reading that failed"
    n = browser.evaluate("window.__asks.length")
    time.sleep(0.6)
    assert browser.evaluate("window.__asks.length") == n == 1, "a failed reading is not asked for again by the page"
    browser.evaluate("window.__extra = () => ({}); document.getElementById('jb-reload').click(); ''")
    assert wait_for(browser, NOTE + ".hidden && document.querySelectorAll('#jb-sections .jb-row').length === 4", 15.0), "a good reading clears it"


def test_a_job_page_says_a_reading_failed_and_clears_it_after_a_good_one(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs/nightly-backup")
    assert wait_for(browser, JOB_UP, 20.0)
    assert SAID not in browser.evaluate(JOB_TEXT)
    browser.evaluate(FAILED + " document.querySelector('#jb-job .jb-reload').click(); ''")
    assert wait_for(browser, f"document.getElementById('jb-job').innerText.includes({json.dumps(SAID)})", 15.0), browser.evaluate(JOB_TEXT)
    assert browser.evaluate("document.querySelectorAll('#jb-job .jb-rt tbody tr').length") == 3, "the job's facts and runs stay"
    browser.evaluate("window.__extra = () => ({}); document.querySelector('#jb-job .jb-reload').click(); ''")
    assert wait_for(browser, f"!document.getElementById('jb-job').innerText.includes({json.dumps(SAID)}) && {JOB_UP}", 15.0)


def test_the_follow_up_stops_at_its_cap_of_forty(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs", "window.__extra = () => ({ refreshing: true });")
    assert wait_for(browser, "window.__asks.length >= 41", 30.0), browser.evaluate("window.__asks.length")
    time.sleep(0.8)
    assert browser.evaluate("window.__asks.length") == 41, "the first ask and forty after it, then no more"


def test_the_follow_up_stops_when_the_page_is_left(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs", "window.__delay = 150; window.__extra = () => ({ refreshing: true });")
    assert wait_for(browser, "window.__asks.length >= 3", 15.0)
    browser.evaluate("document.getElementById('v3-go-chat').click(); ''")
    assert wait_for(browser, "!document.body.classList.contains('jobs-open')", 10.0)
    time.sleep(0.3)
    n = browser.evaluate("window.__asks.length")
    assert n < 41
    time.sleep(0.8)
    assert browser.evaluate("window.__asks.length") == n, "no ask after the page was left"


def test_an_unchanged_answer_does_not_redraw_so_an_open_row_stays_as_it_is(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs", "window.__delay = 150; window.__extra = (n) => (n <= 3 ? { refreshing: true } : {});")
    assert wait_for(browser, UP, 20.0)
    browser.evaluate((ROW % "nightly-backup") + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-xr .jb-rt tbody tr').length === 3", 15.0), "the row's runs are in (opening a row draws the list again)"
    browser.evaluate("window.__row = " + ROW % "nightly-backup" + "; ''")
    assert wait_for(browser, "window.__asks.length >= 4", 15.0)
    time.sleep(0.3)
    assert browser.evaluate(ROW % "nightly-backup" + " === window.__row"), "the row's node is the one that was drawn: nothing was redrawn"
    assert browser.evaluate("window.__row.querySelector('.jb-chev').getAttribute('aria-expanded')") == "true"


STRAY = "[...document.getElementById('jb-job').childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent)"


def test_a_job_page_holds_no_stray_text_when_healthy_missing_or_after_a_failure_clears(served, browser, monkeypatch):
    seq_at(browser, served, monkeypatch, "/jobs/nightly-backup")
    assert wait_for(browser, JOB_UP, 20.0)
    assert browser.evaluate(STRAY) == [] and "null" not in browser.evaluate(JOB_TEXT).split(), browser.evaluate(JOB_TEXT)
    browser.evaluate(FAILED + " document.querySelector('#jb-job .jb-reload').click(); ''")
    assert wait_for(browser, f"document.getElementById('jb-job').innerText.includes({json.dumps(SAID)})", 15.0)
    browser.evaluate("window.__extra = () => ({}); document.querySelector('#jb-job .jb-reload').click(); ''")
    assert wait_for(browser, f"!document.getElementById('jb-job').innerText.includes({json.dumps(SAID)}) && {JOB_UP}", 15.0)
    assert browser.evaluate(STRAY) == [], "a cleared failure leaves no text behind"
    seq_at(browser, served, monkeypatch, "/jobs/no-such-job")
    assert wait_for(browser, "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-job .jb-empty').length === 1", 20.0)
    assert browser.evaluate(STRAY) == [] and "null" not in browser.evaluate(JOB_TEXT).split(), browser.evaluate(JOB_TEXT)


# ---- the labels, the one-line column names, no machine-shaped scope, the board chips ----

STATUS_KO = chr(0xC0C1) + chr(0xD0DC)
LATEST_KO = chr(0xCD5C) + chr(0xADFC) + " " + chr(0xACB0) + chr(0xACFC)
HEAD_LINES = """(() => [...document.querySelectorAll('#jb-sections .jb-table')].flatMap((t) => [...t.querySelectorAll('thead th')].map((th) => {
  const cell = th.getBoundingClientRect();
  const lines = [...th.querySelectorAll('.jb-sort > span:first-child')].map((n) => { const r = document.createRange(); r.selectNodeContents(n);
    return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size; });
  return { label: th.textContent.trim(), cellHeight: Math.round(cell.height), lines, over: th.scrollWidth - th.clientWidth,
           inside: [...th.querySelectorAll('button')].every((b) => b.getBoundingClientRect().right <= cell.right + 1) };
})))()"""


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [1152, 1440])
def test_no_column_name_of_any_section_wraps_to_a_second_line(served, browser, monkeypatch, width, lang):
    jobs_at(browser, served, monkeypatch, (width, 900))
    if lang == "ko":
        browser.evaluate("SalaI18n.setLang('ko'); ''")
        assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-onoff .jb-sort').textContent.trim().startsWith(%s)" % json.dumps(STATUS_KO), 15.0)
    assert browser.evaluate(f"({DRAWN})('#jb-sections .jb-table')")
    heads = browser.evaluate(HEAD_LINES)
    assert len(heads) == 3 * 6, "three sections of six columns"
    for h in heads:
        assert all(n <= 1 for n in h["lines"]), ("a name on two lines", h)
        assert h["cellHeight"] <= 40, ("a header cell as tall as two lines", h)
        assert h["over"] <= 0 and h["inside"], ("a name or its buttons run out of the cell", h)


def test_at_phone_width_no_header_is_drawn_so_none_can_wrap(served, browser, monkeypatch):
    """At 390 px five columns cannot fit: the tables give way to one line a job (the width where they do fit is the container query's 760 px), so there is no
    header to wrap; the select above the list carries the same column names."""
    jobs_at(browser, served, monkeypatch, PHONE)
    assert browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-tablewrap')].every((e) => getComputedStyle(e).display === 'none')")
    opts = browser.evaluate("[...document.querySelectorAll('#jb-sortsel option')].map((o) => o.textContent)")
    assert opts[1:] == ["Status", "Job", "Schedule", "Machine", "Latest result"], opts
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_status_and_latest_result_labels_name_the_columns_and_their_filters(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    labels = browser.evaluate("[...document.querySelectorAll('#jb-filters .jb-fl')].map((e) => e.textContent)")
    assert "Status" in labels and "Latest result" in labels, labels
    assert not any(x in labels for x in ("On/off", "Last result")), labels
    text = _visible_text(browser)
    assert "On/off" not in text and "Last result" not in text
    if size == DESKTOP:
        assert browser.evaluate(HEADS)[1:] == ["Status", "Job", "Schedule", "Machine", "Latest result"]
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    assert wait_for(browser, "[...document.querySelectorAll('#jb-filters .jb-fl')].some((e) => e.textContent === %s)" % json.dumps(STATUS_KO), 15.0)
    labels = browser.evaluate("[...document.querySelectorAll('#jb-filters .jb-fl')].map((e) => e.textContent)")
    assert LATEST_KO in labels and STATUS_KO in labels, labels


FAR_NAMES = ("another machine", "other machine", "another computer", "other computer", "read only here")


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_job_that_runs_on_the_second_machine_is_not_greyed_and_no_text_calls_that_machine_other(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    quiet = "(() => { const row = " + row_at(size, "box-b/far-sync") + "; const sw = row.querySelector('.jb-sw'); " \
            "const op = (e) => { let o = 1; for (let n = e; n && n !== document.body; n = n.parentElement) o *= parseFloat(getComputedStyle(n).opacity); return o; }; " \
            "return [op(row), op(sw), sw.disabled, getComputedStyle(sw).cursor]; })()"
    opacity_row, opacity_switch, disabled, cursor = browser.evaluate(quiet)
    assert opacity_row == 1 and opacity_switch == 1 and disabled is False and cursor == "pointer", (opacity_row, opacity_switch, disabled, cursor)
    same = browser.evaluate("(() => { const q = (k) => getComputedStyle(document.querySelector('" + rows_of(size) + "[data-key=\"' + k + '\"] .jb-sw')).backgroundColor; "
                            "return [q('box-b/far-sync'), q('box-a/nightly-backup')]; })()")
    assert same[0] == same[1], "the switch looks as the other on switches do"
    press = row_at(size, "box-b/far-sync") + ".querySelector('.jb-sw').click(); ''"
    if size == DESKTOP:
        browser.evaluate(press)
        _open(browser, "box-b/far-sync")
    else:   # the line first: a press outside a switch's note shuts it
        _tap(browser, "box-b/far-sync")
        browser.evaluate(press)
    text = _visible_text(browser).lower()
    for bad in FAR_NAMES:
        assert bad not in text, (bad, text)
    assert "switched on the machine that runs it" in text


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_chips_are_the_boards_not_the_machines(served, browser, monkeypatch, size):
    jobs_at(browser, served, monkeypatch, size)
    chips = browser.evaluate("[...document.querySelectorAll('#jb-chips .jb-chip')].map((e) => e.textContent)")
    assert chips == ["All (4)", "board-a (2)", "board-b (1)", "No board (1)"], chips
    assert not any("box-a" in c or "box-b" in c for c in chips), "no chip names a machine"
    browser.evaluate("[...document.querySelectorAll('#jb-chips .jb-chip')].find((e) => e.dataset.f === 'b:board-a').click(); ''")
    assert wait_for(browser, count_at(size, 2), 5.0)
    assert sorted(browser.evaluate(names_at(size))) == ["nightly-backup", "weekly-report"]
    assert browser.evaluate("document.querySelector('#jb-chips .jb-chip[data-f=\"b:board-a\"]').getAttribute('aria-pressed')") == "true"
    browser.evaluate("document.querySelector('#jb-chips .jb-chip[data-f=\"none\"]').click(); ''")
    assert wait_for(browser, count_at(size, 1), 5.0)
    assert browser.evaluate(names_at(size)) == ["quiet-job"], "the job with no board is under No board"
    browser.evaluate("document.querySelector('#jb-chips .jb-chip[data-f=\"all\"]').click(); ''")
    assert wait_for(browser, count_at(size, 4), 5.0)
    assert browser.evaluate(NO_SIDEWAYS)


# ---- a job on both machines: a switch and a run button a copy; a safety job asks once more --------------------------------------------

def _copy(machine, state):
    return {"machine": machine, "state": state, "held": False, "next": None, "last": None, "stale": False, "readonly": False, "switchable": True}


TWIN = {**FAKE, "jobs": [{**FAKE["jobs"][0], "machines": ["box-a", "box-b"], "safety": "backup", "copies": [_copy("box-a", "on"), _copy("box-b", "on")]}, *FAKE["jobs"][1:]]}
# every write is kept in window.__posts as [path, body]; window.__reply, when set, is the status and body of the next answer
POSTS = """(() => {
  const real = window.fetch;
  window.__posts = []; window.__reply = null;
  window.fetch = (url, opts) => {
    if (!opts || opts.method !== "POST" || !/^api\\/jobs\\//.test(String(url))) return real(url, opts);
    window.__posts.push([String(url), JSON.parse(opts.body)]);
    const [status, body] = window.__reply || [200, { ok: true }];
    return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
  };
})();"""


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_each_copy_has_its_own_controls_and_a_safety_job_asks_before_it_is_switched_off(served, browser, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[stub_for(TWIN), POSTS], ready="")
    assert wait_for(browser, UP, 20.0)
    box = (ROW % "nightly-backup") if size == DESKTOP else "document.querySelector('#jb-sections .jb-list .jb-pcopies')"
    part = lambda machine, what: f"{box}.querySelector('[data-copy=\"{machine}/nightly-backup\"] {what}')"  # noqa: E731
    assert browser.evaluate(f"({DRAWN})('#jobs-pane') && {box}.querySelectorAll('.jb-sw').length") == 2
    browser.evaluate(part("box-b", ".jb-sw") + ".click(); ''")
    assert wait_for(browser, part("box-b", ".jb-ask") + " !== null", 10.0)
    assert browser.evaluate("window.__posts.length") == 0, "nothing is sent before the second yes"
    browser.evaluate(part("box-b", ".jb-ask-no") + ".click(); ''")
    assert browser.evaluate(part("box-b", ".jb-ask") + " === null") and browser.evaluate("window.__posts.length") == 0
    browser.evaluate(part("box-b", ".jb-sw") + ".click(); ''")
    assert wait_for(browser, part("box-b", ".jb-ask-yes") + " !== null", 10.0)
    browser.evaluate(part("box-b", ".jb-ask-yes") + ".click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert browser.evaluate("window.__posts[0]") == ["api/jobs/nightly-backup/switch", {"state": "off", "machine": "box-b", "confirm": True}]
    assert wait_for(browser, part("box-a", ".jb-run") + " !== null && !" + part("box-a", ".jb-run") + ".disabled", 10.0)
    browser.evaluate("window.__reply = [502, { ok: false, code: 'unreachable', error: 'x' }]; " + part("box-a", ".jb-run") + ".click(); ''")
    assert wait_for(browser, part("box-a", ".jb-swerr") + " !== null", 10.0)
    assert "did not answer" in browser.evaluate(part("box-a", ".jb-swerr") + ".textContent")
    assert browser.evaluate("window.__posts[1]") == ["api/jobs/nightly-backup/run", {"machine": "box-a"}]


# ---- the views and the tabs -------------------------------------------------------------------------------------------------------

def tabbed(name, view="mine", tab="recurring", result="ok", **more):
    row = {**FAKE["jobs"][0], "name": name, "use": "", "group": None, "view": view, "tab": tab, "last": {"result": result, "summary": "", "when": "today 03:00"}}
    return {**row, **more}


TABBED = {"machines": FAKE["machines"], "groups": [], "jobs": [
    tabbed("often"), tabbed("on-change", tab="condition"), tabbed("once-broke", tab="oneoff", result="failed"), tabbed("once-fine", tab="oneoff"),
    tabbed("done-once", tab="history", state="off"), tabbed("keeper", view="server"),
    tabbed("far-only", machine="box-b", machines=["box-b"], switchable=False, readonly=True, copies=[]),
]}

def tabbed_at(browser, served, monkeypatch, size):
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[stub_for(TABBED)], ready="")
    assert wait_for(browser, f"{DRAWN_JOBS} === 2", 20.0), browser.evaluate("document.getElementById('jobs-pane').textContent")


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_each_view_and_tab_lists_its_own_jobs(served, browser, monkeypatch, size):
    tabbed_at(browser, served, monkeypatch, size)
    words = lambda sel: browser.evaluate(f"[...document.querySelectorAll('{sel}')].map((e) => e.textContent)")
    assert words(".jb-view") == ["My jobs (6)1", "Server (admin only) (1)"]
    assert words(".jb-tab") == ["Recurring (2)", "Condition (1)", "One-off (2)1", "History (1)"]
    names_now = f"{names_at(size)}.sort()"
    assert browser.evaluate(names_now) == ["far-only", "often"]
    for tab, names in (("condition", ["on-change"]), ("oneoff", ["once-broke", "once-fine"]), ("history", ["done-once"])):
        browser.evaluate(f"document.querySelector('.jb-tab[data-tab=\"{tab}\"]').click(); ''")
        assert browser.evaluate(names_now) == names, tab
        assert browser.evaluate(f"document.querySelector('.jb-chip[data-f=all]').textContent") == f"All ({len(names)})"
    assert browser.evaluate("document.querySelectorAll('#jb-sections .jb-sw, #jb-sections .jb-run').length") == 0, "a finished job has no switch"
    if size == DESKTOP:
        assert "Finished" in browser.evaluate("document.querySelector('#jb-sections .jb-row .jb-c-onoff').textContent")
    else:
        _tap(browser, "box-a/done-once")
        assert "Finished" in browser.evaluate("document.querySelector('#jb-sections .jb-pname').textContent")
    browser.evaluate("document.querySelector('.jb-view[data-view=server]').click(); document.querySelector('.jb-tab[data-tab=recurring]').click(); ''")
    assert browser.evaluate(names_now) == ["keeper"]
    assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth"), "no sideways scroll"


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_failed_one_off_has_a_red_border_and_explanations_open_on_a_click(served, browser, monkeypatch, size):
    tabbed_at(browser, served, monkeypatch, size)
    shown = "[...document.querySelectorAll('#jobs-pane .jb-pop')].filter((e) => !e.hidden).map((e) => e.id)"
    assert browser.evaluate(shown) == []
    browser.evaluate("document.querySelector('#jb-tabs .jb-th').click(); ''")
    assert browser.evaluate(shown) == ["jb-help-tabs"]
    assert "red border" in browser.evaluate("document.getElementById('jb-help-tabs').textContent")
    assert browser.evaluate("(() => { const r = document.getElementById('jb-help-tabs').getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })()")
    browser.evaluate("document.querySelector('#jb-views .jb-th').click(); ''")
    assert browser.evaluate(shown) == ["jb-help-views"]
    browser.evaluate("document.querySelector('.jb-tab[data-tab=oneoff]').click(); ''")
    where = "#jb-sections .jb-row" if size == DESKTOP else "#jb-sections .jb-pr"
    outline = browser.evaluate(f"[...document.querySelectorAll('{where}')].map((e) => [e.dataset.key, getComputedStyle(e).outlineStyle, getComputedStyle(e).outlineColor])")
    by = {k.split("/")[1]: (style, color) for k, style, color in outline}
    red = browser.evaluate("(() => { const p = document.createElement('i'); p.style.color = 'var(--error)'; document.getElementById('jobs-pane').append(p); const c = getComputedStyle(p).color; p.remove(); return c; })()")
    assert by["once-broke"] == ("solid", red) and by["once-fine"][0] == "none", by


def test_view_only_says_why_on_a_click_and_the_words_follow_the_language(served, browser, monkeypatch):
    tabbed_at(browser, served, monkeypatch, DESKTOP)
    row = "#jb-sections .jb-row[data-key=\"box-b/far-only\"]"
    assert browser.evaluate(f"document.querySelectorAll('{row} .jb-sw').length") == 0
    browser.evaluate(f"document.querySelector('{row} .jb-ro').click(); ''")
    assert browser.evaluate(f"(() => {{ const p = document.querySelector('{row} .jb-pop'); return !p.hidden && p.textContent.length > 20; }})()")
    assert browser.evaluate(f"document.querySelectorAll('#jb-sections .jb-xr').length") == 0, "the click does not open the row"
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    for sel in (".jb-view", ".jb-tab"):
        assert all(any("\uac00" <= c <= "\ud7a3" for c in w) for w in browser.evaluate(f"[...document.querySelectorAll('{sel}')].map((e) => e.textContent)"))


NO_RECORD = """(() => { const inner = window.fetch;
  window.fetch = (url, o) => (String(url).startsWith("api/schedules/done-once/runs")
    ? Promise.resolve(new Response('{"ok": false, "error": "no such job"}', { status: 404 })) : inner(url, o)); })()"""


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_record_row_with_no_run_record_says_no_run_yet(served, browser, monkeypatch, size):
    copy = {"machine": "box-a", "state": "off", "readonly": False, "switchable": False, "last": None}   # this machine's, as jobrecords.py makes it
    row = tabbed("done-once", tab="history", state="off", readonly=True, switchable=False, last=None, copies=[copy])
    fake = {**TABBED, "jobs": [tabbed("often"), tabbed("often-too"), row]}
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[stub_for(fake), NO_RECORD], ready="")
    assert wait_for(browser, f"{DRAWN_JOBS} === 2", 20.0)
    browser.evaluate("document.querySelector('.jb-tab[data-tab=history]').click(); ''")
    if size == DESKTOP:
        browser.evaluate("document.querySelector('#jb-sections .jb-row .jb-chev').click(); ''")
        box = "document.querySelector('#jb-sections .jb-xr')"
    else:   # the phone's list has no runs: the row's link opens the job's page
        browser.evaluate("document.querySelector('#jb-sections .jb-pn').click(); ''")
        browser.evaluate("document.querySelector('#jb-sections .jb-allrun').click(); ''")
        box = "(document.querySelector('.jb-jobhead') && document.getElementById('jobs-pane'))"
    assert wait_for(browser, f"!!{box} && !/Loading/.test({box}.textContent)", 10.0)
    said = browser.evaluate(f"{box}.textContent")
    assert "This job has no run record yet." in said and "404" not in said, said


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_failure_out_of_sight_is_counted_on_its_tab_and_view(served, browser, monkeypatch, size):
    fake = {**TABBED, "jobs": TABBED["jobs"] + [tabbed("server-broke", view="server", tab="condition", result="failed")]}
    open_at(browser, served, monkeypatch, "/jobs", size, "light", scripts=[stub_for(fake)], ready="")
    assert wait_for(browser, f"{DRAWN_JOBS} === 2", 20.0)
    marks = ("Object.fromEntries([...document.querySelectorAll('#jobs-pane .jb-view, #jobs-pane .jb-tab')]"
             ".filter((b) => b.querySelector('.jb-failn')).map((b) => [b.dataset.view || b.dataset.tab, b.querySelector('.jb-failn').textContent]))")
    assert browser.evaluate(marks) == {"mine": "1", "server": "1", "oneoff": "1"}, "the default view and tab show where to look"
    assert browser.evaluate("document.querySelector('.jb-tab .jb-failn').getAttribute('aria-label')") == "1 failed"
    browser.evaluate("document.querySelector('.jb-view[data-view=server]').click(); ''")
    assert browser.evaluate(marks) == {"mine": "1", "server": "1", "condition": "1"}
    assert browser.evaluate("(() => { const t = document.getElementById('jb-tabs'); return t.scrollWidth <= t.clientWidth && document.documentElement.scrollWidth <= innerWidth; })()")


def test_the_phone_keeps_every_tab_in_reach_when_all_of_them_count_a_failure(served, browser, monkeypatch):
    broke = [tabbed(f"{t}-{i}", tab=t, result="failed") for t in ("recurring", "condition", "oneoff", "history") for i in range(12)]
    open_at(browser, served, monkeypatch, "/jobs", PHONE, "light", scripts=[stub_for({**TABBED, "jobs": broke})], ready="")
    assert wait_for(browser, f"{DRAWN_JOBS} === 12", 20.0)
    for lang in ("en", "ko"):
        browser.evaluate(f"SalaI18n.setLang('{lang}'); ''")
        assert browser.evaluate("[...document.querySelectorAll('#jb-tabs button')].every((e) => { const r = e.getBoundingClientRect(); return r.left >= 0 && r.right <= innerWidth; })"), lang
        assert browser.evaluate("document.documentElement.scrollWidth <= innerWidth"), lang
