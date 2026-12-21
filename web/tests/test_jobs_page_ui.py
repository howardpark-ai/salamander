"""The Jobs page (/jobs: one table, one job a row), in a headless Chromium (skipped when none is installed; GitHub CI runs it).

Held, at a desktop and a phone size:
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
    assert wait_for(browser, "document.querySelectorAll('#jb-body .jb-xr .jb-rt tbody tr').length === 3", 15.0), browser.evaluate("document.getElementById('jb-body').textContent")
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
        assert wait_for(browser, "document.querySelectorAll('#jb-body .jb-xr .jb-rt tbody tr').length === 3", 15.0)
        head = browser.evaluate("[...document.querySelectorAll('#jb-body .jb-xr .jb-rt thead th')].map((e) => e.textContent)")
        assert head == ["Started", "Length", "Result", "Summary"], head
        assert browser.evaluate("document.querySelector('#jb-body .jb-xr .jb-rt tbody tr td:nth-child(2)').textContent") == "36 s"
        browser.evaluate("window.__same = 1; document.querySelector('#jb-body .jb-xr .jb-allrun').click(); ''")
        assert wait_for(browser, JOB_UP, 15.0), browser.evaluate("location.href")
        assert browser.evaluate("location.pathname").endswith("/jobs/nightly-backup") and browser.evaluate("window.__same") == 1, "no page reload"
        browser.evaluate("document.querySelector('#jb-job .jb-back').click(); ''")
        assert wait_for(browser, UP + " && !document.getElementById('jb-main').hidden", 15.0), "back to the list"
        assert browser.evaluate("location.pathname").endswith("/jobs")
    else:
        browser.evaluate("window.__same = 1; [...document.querySelectorAll('#jb-list .jb-pr')].find((e) => e.dataset.key === 'box-a/nightly-backup').querySelector('.jb-pn').click(); ''")
        assert wait_for(browser, "document.querySelectorAll('#jb-list .jb-pname .jb-allrun').length === 1", 5.0), "a tap on a line shows the link"
        browser.evaluate("document.querySelector('#jb-list .jb-pname .jb-allrun').click(); ''")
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
GAPS_UP = "document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-body .jb-row').length === 6"
NO_SIDEWAYS = "document.documentElement.scrollWidth <= window.innerWidth"
GROW = "document.querySelector('#jb-body .jb-row[data-key=\"%s\"]')"


def gaps_at(browser, served, monkeypatch, size, fake=GAPS, up=GAPS_UP, path="/jobs"):
    open_at(browser, served, monkeypatch, path, size, "light", scripts=[stub_for(fake)], ready="")
    assert wait_for(browser, up, 20.0), browser.evaluate("document.body.className + ' ' + location.href")


def _open(browser, key):
    # on a phone the rows are list lines whose arrow opens them too; both draw one .jb-chev
    browser.evaluate((GROW % key) + ".querySelector('.jb-chev').click(); ''")
    assert wait_for(browser, "document.querySelectorAll('#jb-body .jb-xr').length >= 1", 15.0), key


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
    assert "Also running on" in browser.evaluate("document.querySelector('#jb-body .jb-xr').innerText")
    assert "box-b" in browser.evaluate("document.querySelector('#jb-body .jb-xr').innerText")
    _open(browser, "box-a/held-alone")
    texts = browser.evaluate("[...document.querySelectorAll('#jb-body .jb-xr')].map((e) => e.innerText)")
    assert sum("Also running on" in t for t in texts) == 1, "the job with no twin makes no claim about another machine"
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_one_job_name_on_two_machines_stays_two_rows_and_the_switch_acts_here_only(served, browser, monkeypatch, size):
    gaps_at(browser, served, monkeypatch, size)
    keys = browser.evaluate("[...document.querySelectorAll('#jb-body .jb-row')].map((e) => e.dataset.key)")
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
    xr = browser.evaluate("document.querySelector('#jb-body .jb-xr').innerText")
    assert "The runs of a job on another machine are not read here." in xr, xr
    href = browser.evaluate("document.querySelector('#jb-body .jb-xr .jb-allrun').getAttribute('href')")
    assert href.endswith("/on/box-b") or "on=box-b" in href, href   # the link carries the machine: it never opens this machine's job of that name
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_the_lane_none_reads_as_a_phrase_and_an_unset_second_machine_is_noted(served, browser, monkeypatch, size):
    fake = dict(GAPS, machines=[{"machine": "box-a", "state": "ok"}, {"machine": "", "state": "off"}],
                jobs=[j for j in GAPS["jobs"] if j["machine"] == "box-a"])
    gaps_at(browser, served, monkeypatch, size, fake=fake, up="document.body.classList.contains('jobs-open') && document.querySelectorAll('#jb-body .jb-row').length === 4")
    assert "No other machine is set" in _visible_text(browser)
    _open(browser, "box-a/no-model-job")
    xr = browser.evaluate("document.querySelector('#jb-body .jb-xr').innerText")
    assert "No model call" in xr, xr
    assert "none" not in xr.lower().replace("no model call", ""), xr
    assert browser.evaluate(NO_SIDEWAYS)


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_a_jobs_own_page_is_the_one_of_the_machine_its_address_names(served, browser, monkeypatch, size):
    page = "document.getElementById('jb-job').innerText"
    gaps_at(browser, served, monkeypatch, size, path="/jobs/twin-job/on/box-b", up="document.body.classList.contains('jobs-open') && document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate("document.querySelector('#jb-job .jb-mach').textContent") == "box-b"
    assert "The runs of a job on another machine are not read here." in browser.evaluate(page), "it says why there are no runs"
    assert browser.evaluate(NO_SIDEWAYS)
    gaps_at(browser, served, monkeypatch, size, path="/jobs/twin-job", up="document.body.classList.contains('jobs-open') && document.querySelector('#jb-job .jb-mach')")
    assert browser.evaluate("document.querySelector('#jb-job .jb-mach').textContent") == "box-a", "an address with no machine still opens this machine's job"
