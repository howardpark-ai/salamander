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
import time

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

# api/jobs, the switch and a job's runs answered here; every other call goes to the real server. The switch calls are kept in window.__sw. The switch acts on
# this machine's job only (the first of `machines`), as the server does: another machine's row of the same name keeps its state
STUB_JS = """(() => {
  const jobs = %s, runs = %s, real = window.fetch.bind(window);
  window.__sw = [];
  const st = {}, mine = jobs.machines[0].machine;
  const ok = (b) => Promise.resolve(new Response(JSON.stringify(b), { headers: { "Content-Type": "application/json" } }));
  window.fetch = (url, opts) => {
    const u = String(url), m = u.match(/^api\\/jobs\\/([^/?]+)\\/switch/);
    if (m) { const b = JSON.parse(opts.body); window.__sw.push([decodeURIComponent(m[1]), b.state]); st[decodeURIComponent(m[1])] = b.state; return ok({ ok: true, job: m[1], state: b.state, message: "" }); }
    if (/^api\\/jobs(\\?|$)/.test(u)) return ok({ ...jobs, jobs: jobs.jobs.map((j) => ({ ...j, state: (j.machine === mine && st[j.name]) || j.state })) });
    if (/^api\\/schedules\\/[^/]+\\/runs/.test(u)) return ok(runs);
    return real(url, opts);
  };
})();"""


def stub_for(fake):
    return STUB_JS % (json.dumps(fake), json.dumps(RUNS))


STUB = stub_for(FAKE)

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


# ---- the design gaps: the phone bar's Jobs tab, a held-back job, the lane word, the note for "off", and one name on two machines ----

def _job(name, machine, **kw):
    row = {"name": name, "use": "", "use_ko": "", "machine": machine, "state": "on", "switchable": machine == "box-a", "lane": "api", "owner": "demo",
           "schedule": "every hour", "plain_parts": None, "next": {"when": "today 10:00", "iso": "2030-01-02T10:00:00+04:00"}, "last": None, "held": False}
    row.update(kw)
    return row


GAPS = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "ok"}],
    "jobs": [
        _job("twin-job", "box-a", last={"result": "ok", "summary": "", "when": "today 09:00"}),
        _job("twin-job", "box-b", last={"result": "failed", "summary": "", "when": "today 09:00"}),
        _job("held-with-twin", "box-a", next=None, last={"result": "ok", "summary": "", "when": "yesterday"}, held=True),
        _job("held-with-twin", "box-b", last={"result": "ok", "summary": "", "when": "today 09:00"}),
        _job("held-alone", "box-a", next=None, last=None, held=True),
        _job("no-model-job", "box-a", lane="none"),
    ],
}
GAPS_UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 6"
NO_SIDEWAYS = "document.documentElement.scrollWidth <= window.innerWidth"
GROW = "document.querySelector('#jb-sections .jb-row[data-key=\"%s\"]')"


def gaps_at(browser, served, monkeypatch, size, fake=GAPS, up=GAPS_UP, path="/jobs"):
    open_at(browser, served, monkeypatch, path, size, "light", scripts=[stub_for(fake)], ready="")
    assert wait_for(browser, up, 20.0), browser.evaluate("document.body.className + ' ' + location.href")


def _open(browser, key):
    # on a phone the rows are list lines whose arrow opens them too; both draw one .jb-chev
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
def test_a_held_back_job_says_it_is_paused_here_and_stays_switched_on(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    for name in ("held-with-twin", "held-alone"):
        cell = browser.evaluate("(() => { const r = " + GROW % ("box-a/" + name) + "; return r.innerText; })()")
        assert "Paused on this machine" in cell, (name, cell)
        assert "no run record" not in cell, (name, cell)
        assert browser.evaluate((GROW % ("box-a/" + name)) + ".querySelector('.jb-sw').getAttribute('aria-checked')") == "true", "the switch still reads on"
    assert "Paused on this machine" not in browser.evaluate((GROW % "box-b/held-with-twin") + ".innerText")
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_held_job_names_the_other_machine_only_when_that_one_runs_it(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    _open(browser, "box-a/held-with-twin")
    assert "Also running on" in browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText")
    assert "box-b" in browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText")
    _open(browser, "box-a/held-alone")
    texts = browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-xr')].map((e) => e.innerText)")
    assert sum("Also running on" in t for t in texts) == 1, "the job with no twin makes no claim about another machine"
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_one_job_name_on_two_machines_stays_two_rows_and_the_switch_acts_here_only(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    keys = browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-row')].map((e) => e.dataset.key)")
    assert "box-a/twin-job" in keys and "box-b/twin-job" in keys and len(set(keys)) == len(keys), keys
    far = (GROW % "box-b/twin-job") + ".querySelector('.jb-sw')"
    assert browser.evaluate(far + ".disabled"), "the other machine's job cannot be switched here"
    browser.evaluate(far + ".click(); ''")
    near = (GROW % "box-a/twin-job") + ".querySelector('.jb-sw')"
    browser.evaluate(near + ".click(); ''")
    assert wait_for(browser, "window.__sw.length === 1", 15.0)
    assert browser.evaluate("window.__sw") == [["twin-job", "off"]], "one change, for this machine's job"
    assert wait_for(browser, "(() => { const e = " + near + "; return e && e.getAttribute('aria-checked') === 'false'; })()", 15.0)
    assert browser.evaluate(far + ".getAttribute('aria-checked')") == "true", "the other machine's row is untouched"
    _open(browser, "box-b/twin-job")
    xr = browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText")
    assert "The runs of a job on another machine are not read here." in xr, xr
    href = browser.evaluate("document.querySelector('#jb-sections .jb-xr .jb-allrun').getAttribute('href')")
    assert href.endswith("/on/box-b") or "on=box-b" in href, href   # the link carries the machine: it never opens this machine's job of that name
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_lane_none_reads_as_a_phrase_and_an_unset_second_machine_is_noted(served, browser, monkeypatch, size):
    fake = dict(GAPS, machines=[{"machine": "box-a", "state": "ok"}, {"machine": "", "state": "off"}],
                jobs=[j for j in GAPS["jobs"] if j["machine"] == "box-a"])
    gaps_at(browser, served, monkeypatch, size, fake=fake, up="document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 4")
    assert "No other machine is set" in _visible_text(browser)
    _open(browser, "box-a/no-model-job")
    xr = browser.evaluate("document.querySelector('#jb-sections .jb-xr').innerText")
    assert "No model call" in xr, xr
    assert "none" not in xr.lower().replace("no model call", ""), xr
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_jobs_own_page_is_the_one_of_the_machine_its_address_names(served, browser, monkeypatch, size):
    page = "document.getElementById('jb-job').innerText"
    gaps_at(browser, served, monkeypatch, size, path="/jobs/twin-job/on/box-b", up="document.body.classList.contains('jobs-open') && !!document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate("document.querySelector('#jb-job .jb-mach').textContent") == "box-b"
    assert "The runs of a job on another machine are not read here." in browser.evaluate(page), "it says why there are no runs"
    assert browser.evaluate(NO_SIDEWAYS)
    gaps_at(browser, served, monkeypatch, size, path="/jobs/twin-job", up="document.body.classList.contains('jobs-open') && !!document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate("document.querySelector('#jb-job .jb-mach').textContent") == "box-a", "an address with no machine still opens this machine's job"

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


# ---- where the sections, the sort and the filters meet the held job, two machines with one name and the note ----

def _row(name, machine, group, iso=None, **kw):
    return _job(name, machine, group=group, next=({"when": "x", "iso": iso} if iso else None), **kw)


MEET = {
    "machines": [{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "ok"}],
    "groups": [{"title": "Care", "title_ko": None}, {"title": "Remote", "title_ko": None}],
    "jobs": [
        _row("twin-job", "box-a", "Care", "2030-01-02T10:00:00+04:00", last={"result": "ok", "summary": "", "when": "today 09:00"}),
        _row("twin-job", "box-b", "Remote", "2030-01-02T06:00:00+04:00", last={"result": "failed", "summary": "", "when": "today 09:00"}),
        _row("held-job", "box-a", "Care", None, last={"result": "ok", "summary": "", "when": "yesterday"}, held=True),
        _row("far-only", "box-b", "Remote", "2030-01-02T04:00:00+04:00", last={"result": "ok", "summary": "", "when": "today 04:00"}),
    ],
}
MEET_UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 4"
ALL_KEYS = "[...document.querySelectorAll('#jb-sections .jb-row')].map((e) => e.dataset.key)"


def _pick(browser, fil, value):
    browser.evaluate("(() => { const s = document.getElementById('jb-f-%s'); s.value = '%s'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''" % (fil, value))


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_held_job_has_its_own_filter_value_and_is_neither_ok_nor_failed(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size, fake=MEET, up=MEET_UP)
    _pick(browser, "result", "held")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 1", 5.0)
    assert browser.evaluate(ALL_KEYS) == ["box-a/held-job"]
    for value, want in (("ok", ["box-b/far-only", "box-a/twin-job"]), ("failed", ["box-b/twin-job"])):
        _pick(browser, "result", value)
        assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === %d" % len(want), 5.0)
        assert sorted(browser.evaluate(ALL_KEYS)) == sorted(want), (value, browser.evaluate(ALL_KEYS))
    assert browser.evaluate(NO_SIDEWAYS)


def test_the_last_result_sort_puts_a_held_job_between_the_failed_and_the_ok_ones(served, browser, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=MEET, up=MEET_UP)
    browser.evaluate("document.querySelector('#jb-sections .jb-c-result .jb-sort').click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-result').getAttribute('aria-sort') === 'ascending'", 5.0)
    res = browser.evaluate("[...document.querySelectorAll('#jb-sections .jb-row')].map((e) => [e.dataset.key, e.querySelector('.jb-c-result').textContent])")
    care = [r for r in res if r[0].startswith("box-a/")]
    assert [r[1] for r in care] == ["Paused on this machine", "ok"], care
    far = [r for r in res if r[0].startswith("box-b/")]
    assert far[0][1] == "failed", far


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_one_name_on_two_machines_keeps_two_rows_after_a_sort_and_the_other_ones_switch_stays_off(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size, fake=MEET, up=MEET_UP)
    browser.evaluate("document.querySelector('#jb-sections .jb-c-job .jb-sort').click(); ''" if size == DESKTOP else
                     "(() => { const s = document.getElementById('jb-sortsel'); s.value = 'job'; s.dispatchEvent(new Event('change', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.getElementById('jb-sections').querySelector('.jb-row') !== null && " + "(document.querySelector('#jb-sortsel').value === 'job')", 5.0)
    keys = browser.evaluate(ALL_KEYS)
    assert len(set(keys)) == 4 and "box-a/twin-job" in keys and "box-b/twin-job" in keys, keys
    assert browser.evaluate("document.querySelector('#jb-sections .jb-row[data-key=\"box-b/twin-job\"] .jb-sw').disabled")
    assert browser.evaluate("document.querySelector('#jb-sections .jb-row[data-key=\"box-a/twin-job\"]').closest('section').dataset.group") == "Care"
    assert browser.evaluate("document.querySelector('#jb-sections .jb-row[data-key=\"box-b/twin-job\"]').closest('section').dataset.group") == "Remote"


def test_the_schedule_sort_orders_both_machines_by_their_next_run(served, browser, monkeypatch):
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=MEET, up=MEET_UP)
    browser.evaluate("document.querySelector('#jb-sections .jb-c-schedule .jb-sort').click(); ''")
    assert wait_for(browser, "document.querySelector('#jb-sections .jb-c-schedule').getAttribute('aria-sort') === 'ascending'", 5.0)
    assert browser.evaluate(ALL_KEYS) == ["box-a/twin-job", "box-a/held-job", "box-b/far-only", "box-b/twin-job"], "inside a section by next run; a job with none last"


def test_the_machine_note_stays_while_a_filter_hides_every_row(served, browser, monkeypatch):
    fake = dict(MEET, machines=[{"machine": "box-a", "state": "ok"}, {"machine": "box-b", "state": "unreachable"}], jobs=[j for j in MEET["jobs"] if j["machine"] == "box-a"])
    gaps_at(browser, served, monkeypatch, DESKTOP, fake=fake, up="document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-sections .jb-row').length === 2")
    browser.evaluate("(() => { const i = document.getElementById('jb-f-job'); i.value = 'no-such'; i.dispatchEvent(new Event('input', { bubbles: true })); })(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-sections .jb-row').length === 0 && !document.getElementById('jb-empty').hidden", 5.0)
    assert not browser.evaluate("document.getElementById('jb-note').hidden"), "the note about the other machine does not depend on the filters"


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
