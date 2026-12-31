"""The Overview draws before the composer and the markdown libraries have arrived (app.js SalaLate); a view gone on to before they are in is drawn in place
when they are, or as its own page if they never come; and the rows the server kept from its last read say their time until the fresh read replaces them."""

from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path

import pytest
from helpers_back_button import tap
from helpers_chat_boot_ui import until
from starlette.responses import Response

from sala_web import first_rows, minify, routes_reads

LIBRARY = "*static/vendor/cm6-composer.min.js*"
LATE = (LIBRARY, "*static/vendor/marked.min.js*", "*static/vendor/purify.min.js*", "*static/i18n-ko.js*")
ROW = "#sp-table tbody tr td:first-child a"
# rows that app.js has drawn: the first ones are up before it (test_first_rows_ui.py)
ROWS = "performance.getEntriesByName('overview:painted').length > 0 && document.querySelectorAll('#sp-table tbody tr td:first-child a').length > 0"
EDITOR = "!!document.querySelector('#composer-editor .cm-editor')"
LANE = "subscription-2"
# where the session rows show: the address, the rows, the count over them and the line that says a read failed
AGENTS = ("/agents", "#sp-table tbody tr", "sp-count", "sp-note")
LANE_PAGE = (f"/lane/{LANE}", "#ld-table tbody tr", "ld-count", "ld-note")
# the fresh read fails; the first ask, for what the server kept (?cached=1), goes through
NO_FRESH_READ = """(() => { const real = window.fetch.bind(window);
  window.fetch = (u, o) => (String(u) === 'api/overview' ? Promise.reject(new Error('demo')) : real(u, o)); })()"""


def says(ident: str, words: str) -> str:
    return f"(document.getElementById('{ident}') || {{textContent: ''}}).textContent.includes('{words}')"


def refused(browser, part: str) -> bool:
    """Whether a request for an address holding `part` was made and has failed."""
    browser.evaluate("1")   # reads what the browser has sent
    asked = {e["params"]["requestId"] for e in browser.events
             if e.get("method") == "Network.requestWillBeSent" and part in e["params"]["request"]["url"]}
    return any(e.get("method") == "Network.loadingFailed" and e["params"]["requestId"] in asked for e in browser.events)


def arrive(browser, url):
    """Goes to `url` without browser.open's wait for the whole page: these tests hold back a part of it."""
    browser.send("Page.navigate", {"url": url})


def test_the_overview_draws_while_the_composer_bundle_has_not_arrived(served, browser, advanced):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": LIBRARY}]})   # held: nothing answers it
    try:
        arrive(browser, f"{served['url']}/agents")
        until(browser, ROWS, 30.0)
        assert not browser.evaluate(EDITOR)
    finally:
        browser.send("Fetch.disable")   # lets the held request go on
    until(browser, EDITOR, 30.0)


def test_a_session_pressed_while_the_late_scripts_are_held_is_drawn_in_place_once_they_arrive(served, browser, advanced):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": pattern} for pattern in LATE]})   # all four held
    try:
        arrive(browser, f"{served['url']}/agents")
        until(browser, ROWS, 30.0)
        browser.evaluate("(window.__overviewDocument = true, window.__errors = [], addEventListener('error', (e) => window.__errors.push(String(e.message))), '')")
        href = browser.evaluate(f"document.querySelector('{ROW}').getAttribute('href')")
        tap(browser, ROW)   # a real press, while nothing late is in
        until(browser, f"location.pathname.endsWith('/{href}')", 10.0)
        assert browser.evaluate("window.SalaLate.waiting() && !window.marked && document.body.classList.contains('overview-open')"), "the Overview stays until they are in"
    finally:
        browser.send("Fetch.disable")
    until(browser, f"!document.body.classList.contains('overview-open') && {EDITOR}", 30.0)
    until(browser, "!!state.selected && state.selected === hashName() && document.getElementById('chat-pane').getClientRects().length > 0", 30.0)
    assert browser.evaluate(f"location.pathname.endsWith('/{href}') && window.__overviewDocument === true && !!window.marked && !!window.DOMPurify"), "in place, no reload"
    assert browser.evaluate("window.__errors") == []


@pytest.mark.parametrize("page", ["overview", "jobs"])
def test_the_late_scripts_are_asked_for_after_the_page_is_marked_as_shown(served, browser, advanced, page):
    """Asked for sooner, the composer's editor can run between the rows being drawn and the screen showing them."""
    end = time.time() + 60.0
    while json.load(urllib.request.urlopen(served["url"] + "/api/jobs", timeout=60)).get("pending"):   # a first reading draws no rows
        assert time.time() < end
        time.sleep(0.2)
    # the sessions table, and its "overview" marks, are the Agents page's
    browser.open(f"{served['url']}/{'agents' if page == 'overview' else page}")
    mark = f"performance.getEntriesByName('{page}:painted')[0]"
    until(browser, f"!!{mark} && !window.SalaLate.waiting()", 30.0)
    shown, asked = browser.evaluate(f"[{mark}.startTime, performance.getEntriesByType('resource').find((r) => r.name.includes('cm6-composer')).startTime]")
    assert asked >= shown, (asked, shown)


def test_english_chosen_before_its_words_arrived_shows_once_they_do(served, browser, advanced):
    """A Korean page is drawn before the English table is in."""
    put_lang(served, "ko")
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*static/i18n-en.js*"}]})   # held
    heading = "document.querySelector('#sp-table thead th').textContent"
    try:
        arrive(browser, f"{served['url']}/agents")
        until(browser, ROWS, 30.0)
        korean = browser.evaluate(heading)
        assert browser.evaluate("!window.SALA_I18N_EN && SalaI18n.lang === 'ko' && SalaI18n.t('common.search') !== 'common.search'")
        browser.evaluate("(SalaI18n.setLang('en'), '')")
    finally:
        browser.send("Fetch.disable")
    until(browser, f"!window.SalaLate.waiting() && SalaI18n.t('common.search') === 'Search' && {heading} !== '{korean}' && !{heading}.includes('.')", 30.0)


def put_lang(served, lang: str) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=30).read()


def saved_lang(served) -> str:
    return json.load(urllib.request.urlopen(served["url"] + "/api/prefs", timeout=30))["lang"]


# the text keys the screen shows: in the visible text, the tab's title, and the tooltips and labels of what is drawn
RAW_KEYS = """(() => {
  const keys = new Set(Object.keys(window.SALA_I18N_KO).map((k) => k.replace(/\\.(one|other)$/, '')));
  const said = [document.body.innerText, document.title];
  for (const e of document.querySelectorAll('[title], [aria-label], [placeholder], [data-word]'))
    if (e.getClientRects().length) for (const a of ['title', 'aria-label', 'placeholder', 'data-word']) said.push(e.getAttribute(a) || '');
  return [...new Set(said.join(' ').split(/\\s+/).filter((w) => keys.has(w)))];
})()"""
EN_WORDS = "*static/i18n-en.js*"
IN_ENGLISH = "SalaI18n.lang === 'en' && SalaI18n.t('common.search') === 'Search'"
STILL_KOREAN = "SalaI18n.lang === 'ko' && document.documentElement.lang === 'ko'"


def press_lang(browser, lang: str) -> None:
    browser.evaluate(f"(document.querySelector('.side-lang [data-lang={lang}]').click(), '')")


def korean_overview(served, browser) -> None:
    put_lang(served, "ko")
    arrive(browser, f"{served['url']}/agents")
    until(browser, ROWS, 30.0)


def test_no_text_key_shows_while_the_english_words_are_on_their_way(served, browser, advanced):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": EN_WORDS}]})   # held
    try:
        korean_overview(served, browser)
        press_lang(browser, "en")
        assert browser.evaluate(RAW_KEYS) == []
        assert browser.evaluate(STILL_KOREAN)
    finally:
        browser.send("Fetch.disable")
    until(browser, IN_ENGLISH, 30.0)
    assert browser.evaluate(RAW_KEYS) == []


def test_korean_pressed_again_while_english_is_on_its_way_stays_korean(served, browser, advanced):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": EN_WORDS}]})
    try:
        korean_overview(served, browser)
        press_lang(browser, "en")
        press_lang(browser, "ko")
    finally:
        browser.send("Fetch.disable")
    until(browser, "!!window.SALA_I18N_EN && !window.SalaLate.waiting()", 30.0)
    assert browser.evaluate(STILL_KOREAN)
    end = time.time() + 30.0
    while saved_lang(served) != "ko":
        assert time.time() < end, "the last choice was not the one saved"
        time.sleep(0.1)


def test_english_words_that_failed_leave_korean_and_a_later_press_asks_again(served, browser, advanced):
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": [EN_WORDS]})
    korean_overview(served, browser)
    press_lang(browser, "en")
    end = time.time() + 30.0
    while not refused(browser, "static/i18n-en.js"):
        assert time.time() < end, "the English words were never asked for"
        time.sleep(0.1)
    assert browser.evaluate(RAW_KEYS) == []
    assert browser.evaluate(STILL_KOREAN)
    time.sleep(4.0)   # past the page's own retries of a failed file (index.html)
    browser.send("Network.setBlockedURLs", {"urls": []})
    press_lang(browser, "en")
    until(browser, IN_ENGLISH, 30.0)
    assert browser.evaluate(RAW_KEYS) == []


def test_a_failed_settings_read_leaves_a_korean_page_korean(served, browser, advanced):
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": ["*api/prefs*"]})
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": EN_WORDS}]})
    try:
        put_lang(served, "ko")
        arrive(browser, f"{served['url']}/agents")   # no rows to wait for: the setting that shows them is in the settings that cannot be read
        until(browser, "performance.getEntriesByName('fetch:error').filter((m) => m.detail && m.detail.url === 'api/prefs').length >= 5", 30.0)   # every try made
        until(browser, "performance.getEntriesByName('sessions:painted').length > 0", 30.0)
        time.sleep(0.5)
        assert browser.evaluate(RAW_KEYS) == []
        assert browser.evaluate(STILL_KOREAN)
    finally:
        browser.send("Fetch.disable")


KO_WORDS = "*static/i18n-ko.js*"
# the page has run its scripts, so a file answered from here on comes after everything that was drawn without it
SCRIPTS_RUN = "document.readyState !== 'loading' && typeof SalaI18n === 'object'"


def fail_the_first(browser, url: str, fails: int) -> None:
    """Goes to `url` failing the first `fails` requests for the Korean words; the next one is answered once the page's scripts have run."""
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": KO_WORDS}]})
    arrive(browser, url)
    end, answered = time.time() + 30.0, 0
    while answered <= fails:
        assert time.time() < end, f"the Korean words were asked for {answered} times"
        browser.evaluate("1")   # reads what the browser has sent
        paused = [e["params"]["requestId"] for e in browser.events if e.get("method") == "Fetch.requestPaused"]
        if len(paused) <= answered:
            time.sleep(0.05)
        elif answered < fails:
            browser.send("Fetch.failRequest", {"requestId": paused[answered], "errorReason": "ConnectionFailed"})
            answered += 1
        else:
            until(browser, SCRIPTS_RUN, 30.0)
            browser.send("Fetch.continueRequest", {"requestId": paused[answered]})
            answered += 1
    browser.send("Fetch.disable")


@pytest.fixture
def words_from_the_network(monkeypatch):
    """/overview and /jobs carry the shown language's words written into them (first_rows.py); every other page asks for the file, as these two do here."""
    monkeypatch.setattr(first_rows, "response", lambda static, page, *args: page)


@pytest.mark.parametrize("fails", [1, 2])
@pytest.mark.parametrize("page", ["overview", "jobs"])
def test_korean_words_that_come_on_a_retry_leave_no_text_key(served, browser, advanced, words_from_the_network, page, fails):
    put_lang(served, "ko")
    end = time.time() + 60.0
    while json.load(urllib.request.urlopen(served["url"] + "/api/jobs", timeout=60)).get("pending"):   # a first reading draws no rows
        assert time.time() < end
        time.sleep(0.2)
    fail_the_first(browser, f"{served['url']}/{page}", fails)
    until(browser, f"!!window.SALA_I18N_KO && !window.SalaLate.waiting() && performance.getEntriesByName('{page}:painted').length + "
                   f"performance.getEntriesByName('sessions:painted').length > 0", 30.0)
    time.sleep(0.5)
    assert browser.evaluate(RAW_KEYS) == []
    assert browser.evaluate(STILL_KOREAN)


def test_korean_pressed_on_a_page_whose_korean_words_never_came_asks_again(served, browser, advanced, words_from_the_network):
    put_lang(served, "ko")
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": [KO_WORDS]})
    arrive(browser, f"{served['url']}/agents")
    until(browser, f"{ROWS} && !!window.SALA_I18N_EN", 30.0)
    time.sleep(4.0)   # past the page's own retries of a failed file (index.html)
    browser.send("Network.setBlockedURLs", {"urls": []})
    assert browser.evaluate("!window.SALA_I18N_KO")
    press_lang(browser, "ko")
    until(browser, "!!window.SALA_I18N_KO", 30.0)
    time.sleep(0.5)
    assert browser.evaluate(RAW_KEYS) == []
    assert browser.evaluate("/[^\\x00-\\x7f]/.test(document.querySelector('#sp-table thead th').textContent)"), "drawn again in Korean"
    assert browser.evaluate(STILL_KOREAN)


def test_a_page_whose_composer_bundle_never_came_loads_the_next_one_whole(served, browser, advanced):
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": [LIBRARY]})   # never arrives on this page
    arrive(browser, f"{served['url']}/agents")
    until(browser, ROWS, 30.0)
    end = time.time() + 30.0
    while not refused(browser, LIBRARY.strip("*")):   # unblocked before it was asked for, it would arrive on this page
        assert time.time() < end, "the composer bundle was never asked for"
        time.sleep(0.1)
    browser.send("Network.setBlockedURLs", {"urls": []})
    browser.evaluate("(window.__overviewDocument = true, document.querySelector('#sp-table tbody tr td:first-child a').click())")
    until(browser, f"!window.__overviewDocument && {EDITOR}", 30.0)


def test_a_late_script_that_failed_once_and_was_asked_again_still_counts(served, browser, advanced, monkeypatch):
    answer, failed = minify.MINIFIED.response, []

    def fail_once(path: Path, asked_headers):
        if path.name == "i18n-ko.js" and not failed:
            failed.append(path)
            return Response("not now", status_code=500)
        return answer(path, asked_headers)

    monkeypatch.setattr(minify.MINIFIED, "response", fail_once)
    browser.open(f"{served['url']}/agents")   # index.html's recovery asks for the file again, with a copy of its element
    until(browser, f"{EDITOR} && !window.SalaLate.waiting()", 30.0)
    assert failed


@pytest.mark.parametrize("served", [{"lane": LANE}], indirect=True)
@pytest.mark.parametrize("path, rows, count, note", [AGENTS, LANE_PAGE], ids=["agents", "lane"])
def test_kept_rows_say_their_time_until_the_fresh_read_is_in(served, browser, advanced, monkeypatch, path, rows, count, note):
    urllib.request.urlopen(served["url"] + "/api/overview", timeout=60).read()   # the server has an answer to keep
    monkeypatch.setattr(routes_reads, "OVERVIEW_STALE_S", 0.0)
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": ["*api/stream*"]})   # the stream brings fresh answers of its own
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*api/overview"}]})   # the fresh read alone: the kept one ends in ?cached=1
    shown = f"document.querySelectorAll('{rows} td:first-child a').length > 0"
    try:
        browser.open(served["url"] + path)
        until(browser, f"{shown} && {says(count, 'as of ')}", 30.0)
    finally:
        browser.send("Fetch.disable")
    until(browser, f"{shown} && !{says(count, 'as of ')}", 30.0)


@pytest.mark.parametrize("served", [{"lane": LANE}], indirect=True)
@pytest.mark.parametrize("stale_after", [0.0, 3600.0], ids=["stale", "young"])
@pytest.mark.parametrize("path, rows, count, note", [AGENTS, LANE_PAGE], ids=["agents", "lane"])
def test_kept_rows_whose_fresh_read_failed_say_their_time_and_the_failure(served, browser, advanced, monkeypatch, stale_after, path, rows, count, note):
    urllib.request.urlopen(served["url"] + "/api/overview", timeout=60).read()
    monkeypatch.setattr(routes_reads, "OVERVIEW_STALE_S", stale_after)
    browser.send("Page.enable")
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": ["*api/stream*"]})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NO_FRESH_READ})
    browser.open(served["url"] + path)
    shown = f"document.querySelectorAll('{rows} td:first-child a').length > 0"
    until(browser, f"{shown} && {says(count, 'as of ')} && {says(note, 'Could not load the sessions')}", 30.0)
