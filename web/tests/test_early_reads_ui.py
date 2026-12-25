"""A view's data is asked for before the app's scripts run, and the app takes that answer rather than reading the address again (index.html, the early reads).

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import time

import pytest
from conftest import NAME
from helpers_chat_boot_ui import until

ALL = ["api/config", "api/prefs"]


@pytest.mark.parametrize("path, reads, drawn", [
    ("overview", [*ALL, "api/sessions", "api/overview?cached=1"], "document.body.classList.contains('overview-open')"),
    ("jobs", [*ALL, "api/jobs"], "document.body.classList.contains('jobs-open')"),
    ("s/" + NAME, [*ALL, "api/sessions"], "!!document.querySelector('#chat > .msg')"),
])
def test_the_views_reads_leave_before_the_app_runs_and_are_not_made_twice(served, browser, path, reads, drawn):
    browser.open(served["url"] + "/" + path)
    until(browser, "performance.getEntriesByName('app.js start').length > 0 && " + drawn)
    time.sleep(2.0)   # the app's own reads of these addresses, had it made any
    got = browser.evaluate("""(() => ({
      app: performance.getEntriesByName('app.js start')[0].startTime,
      reads: performance.getEntriesByType('resource').map((r) => [new URL(r.name).pathname.slice(1) + new URL(r.name).search, r.startTime]) }))()""")
    for read in reads:
        starts = [at for name, at in got["reads"] if name == read]
        # a read the app made itself would start as it starts; the Jobs page's follow-up of a reading still being taken comes 1.5 s after its first answer
        assert starts and starts[0] < got["app"] and all(at > got["app"] + 1000 for at in starts[1:]), (read, starts, got["app"])
