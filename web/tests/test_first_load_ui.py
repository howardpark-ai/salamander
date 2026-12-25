"""The Overview draws before the composer and the markdown libraries have arrived (app.js SalaLate); a view gone on to before they are in is drawn in place
when they are, or as its own page if they never come; and the rows the server kept from its last read say their time until the fresh read replaces them."""

from __future__ import annotations

import urllib.request
from pathlib import Path

from helpers_back_button import tap
from helpers_chat_boot_ui import until
from starlette.responses import Response

from sala_web import minify, routes_reads

LIBRARY = "*static/vendor/cm6-composer.min.js*"
LATE = (LIBRARY, "*static/vendor/marked.min.js*", "*static/vendor/purify.min.js*", "*static/i18n-ko.js*")
ROW = "#sp-table tbody tr td:first-child a"
ROWS = "document.querySelectorAll('#sp-table tbody tr td:first-child a').length > 0"
EDITOR = "!!document.querySelector('#composer-editor .cm-editor')"
AS_OF = "(document.getElementById('sp-count') || {textContent: ''}).textContent.includes('as of ')"


def arrive(browser, url):
    """Goes to `url` without browser.open's wait for the whole page: these tests hold back a part of it."""
    browser.send("Page.navigate", {"url": url})


def test_the_overview_draws_while_the_composer_bundle_has_not_arrived(served, browser, advanced):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": LIBRARY}]})   # held: nothing answers it
    try:
        arrive(browser, f"{served['url']}/overview")
        until(browser, ROWS, 30.0)
        assert not browser.evaluate(EDITOR)
    finally:
        browser.send("Fetch.disable")   # lets the held request go on
    until(browser, EDITOR, 30.0)


def test_a_session_pressed_while_the_late_scripts_are_held_is_drawn_in_place_once_they_arrive(served, browser, advanced):
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": pattern} for pattern in LATE]})   # all four held
    try:
        arrive(browser, f"{served['url']}/overview")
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


def test_a_page_whose_composer_bundle_never_came_loads_the_next_one_whole(served, browser, advanced):
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": [LIBRARY]})   # never arrives on this page
    arrive(browser, f"{served['url']}/overview")
    until(browser, ROWS, 30.0)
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
    browser.open(f"{served['url']}/overview")   # index.html's recovery asks for the file again, with a copy of its element
    until(browser, f"{EDITOR} && !window.SalaLate.waiting()", 30.0)
    assert failed


def test_kept_rows_say_their_time_until_the_fresh_read_is_in(served, browser, advanced, monkeypatch):
    urllib.request.urlopen(served["url"] + "/api/overview", timeout=60).read()   # the server has an answer to keep
    monkeypatch.setattr(routes_reads, "OVERVIEW_STALE_S", 0.0)
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": ["*api/stream*"]})   # the stream brings fresh answers of its own
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*api/overview"}]})   # the fresh read alone: the kept one ends in ?cached=1
    try:
        browser.open(f"{served['url']}/overview")
        until(browser, f"{ROWS} && {AS_OF}", 30.0)
    finally:
        browser.send("Fetch.disable")
    until(browser, f"{ROWS} && !{AS_OF}", 30.0)
