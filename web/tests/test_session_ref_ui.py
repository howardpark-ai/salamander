"""/s/<value> in a headless Chromium: a session's address that outlives a rename or a retire (app.js askRef and refPage, GET /api/resolve/<value>:
test_resolve_route.py).

Held here, at 320, 360 and 390 px wide:
  - /s/<an old name of a live session> opens that session (it is selected, the address shows its current name), with one call to api/resolve;
  - /s/<the session's current name> asks nothing;
  - /s/<its permanent id> opens the same session;
  - /s/<a retired session> draws the short retired page: its name, its retirement date, its project and a link to the project's front session;
  - /s/<a value that names nothing> draws the one line that says there is no such session;
  - on those pages no box leaves the window or overlaps the one above it, and the page does not scroll sideways, with a name too long for one line.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. Every name and path is invented; ids are made at run time.
"""

from __future__ import annotations

import json
import urllib.request
import uuid

import pytest

from conftest import NAME, SID
from helpers_board_items_ui import wait_for

WIDTHS = [320, 360, 390]
OLD = "demo-old-name"
LONG = "demo-a-" + "x" * 60
LEAD = "demo-a-main"
LIVE_ID = str(uuid.uuid4())

MEASURE = r"""(() => {
  const vw = document.documentElement.clientWidth, page = document.querySelector('#chat .ref-page');
  const boxes = [...page.querySelectorAll('.ref-line')].map((n) => { const r = n.getBoundingClientRect(); return { t: n.textContent.trim().slice(0, 30), l: r.left, r: r.right, top: r.top, b: r.bottom }; });
  const wide = [...page.querySelectorAll('*')].filter((n) => n.getBoundingClientRect().right > vw + 0.5 || n.getBoundingClientRect().left < -0.5).map((n) => n.className || n.tagName);
  return { vw, boxes, wide, scroll: [document.documentElement.scrollWidth, document.documentElement.clientWidth, document.body.scrollWidth, document.body.clientWidth] };
})()"""


def registry(served) -> None:
    st = served["settings"].sala_state_dir
    st.mkdir(parents=True, exist_ok=True)
    rows = [
        {"id": LIVE_ID, "name": NAME, "aliases": [OLD], "project": "projects/demo-a", "role": "front", "state": "live", "created": "2026-01-01T00:00:00Z",
         "retired_at": None, "transcripts": [{"id": SID}]},
        {"id": str(uuid.uuid4()), "name": LONG, "aliases": [], "project": "projects/demo-a", "role": "back", "state": "retired", "created": "2026-01-02T00:00:00Z",
         "retired_at": "2026-03-01T12:00:00Z", "transcripts": []},
    ]
    (st / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {r["id"]: r for r in rows}}))
    rec = served["settings"].stackshot_state
    rec.mkdir(parents=True, exist_ok=True)
    (rec / "projects.json").write_text(json.dumps({"schema": 1, "projects": {"demo-proj-1": {"id": "demo-proj-1", "key": "projects/demo-a", "agents": {
        LEAD: {"front": True, "role": "main"}, LONG: {"front": False, "role": "x"}}}}}))


def open_at(browser, served, width: int, ref: str, ready: str) -> None:
    registry(served)
    urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=b'{"v3Advanced": true}', method="PUT",
                                                  headers={"Content-Type": "application/json"}), timeout=10).read()   # Advanced: only there is a name an address
    browser.send("Page.enable")
    browser.send("Page.navigate", {"url": "about:blank"})
    assert wait_for(browser, "location.href === 'about:blank'", 10.0)
    browser.width, browser.height = width, 844
    browser.open(f"{served['url']}/s/{ref}", dark=True)
    browser.wait_ready(ready)


def calls(browser) -> int:
    return browser.evaluate("performance.getEntriesByType('resource').filter((e) => e.name.includes('/api/resolve/')).length")


def no_overlap(browser, where: str) -> None:
    m = browser.evaluate(MEASURE)
    assert m["boxes"], where
    assert m["wide"] == [], f"{where}: a box leaves the window: {m}"
    assert m["scroll"][0] <= m["scroll"][1] and m["scroll"][2] <= m["scroll"][3], f"{where}: the page scrolls sideways: {m}"
    for a, b in zip(m["boxes"], m["boxes"][1:]):
        assert a["b"] <= b["top"] + 0.5, f"{where}: {a['t']!r} overlaps {b['t']!r}: {m}"


@pytest.mark.parametrize("width", WIDTHS)
def test_an_old_name_opens_the_one_under_its_current_name(served, browser, width):
    open_at(browser, served, width, OLD, f"state.selected === {json.dumps(NAME)} && document.querySelectorAll('#chat > .msg').length >= 1")
    assert browser.evaluate("location.pathname") == "/s/" + NAME
    assert calls(browser) == 1


@pytest.mark.parametrize("width", WIDTHS)
def test_the_permanent_id_opens_the_session(served, browser, width):
    open_at(browser, served, width, LIVE_ID, f"state.selected === {json.dumps(NAME)} && document.querySelectorAll('#chat > .msg').length >= 1")
    assert browser.evaluate("location.pathname") == "/s/" + NAME
    assert calls(browser) == 1


def test_the_current_name_asks_nothing(served, browser):
    open_at(browser, served, 390, NAME, f"state.selected === {json.dumps(NAME)} && document.querySelectorAll('#chat > .msg').length >= 1")
    assert browser.evaluate("location.pathname") == "/s/" + NAME
    assert calls(browser) == 0


@pytest.mark.parametrize("width", WIDTHS)
def test_a_retired_one_draws_its_page_with_the_link_to_the_front_session(served, browser, width):
    open_at(browser, served, width, LONG, "!!document.querySelector('#chat .ref-page .ref-retired')")
    text = browser.evaluate("document.querySelector('#chat .ref-page').textContent")
    assert LONG in text and "2026" in text and "projects/demo-a" in text, text
    assert browser.evaluate("document.querySelector('#chat .ref-lead').getAttribute('href')").endswith("s/" + LEAD)
    assert browser.evaluate("location.pathname") == "/s/" + LONG
    assert calls(browser) == 1
    no_overlap(browser, f"retired at {width}")


@pytest.mark.parametrize("width", WIDTHS)
def test_a_value_that_names_nothing_draws_the_no_such_one_line(served, browser, width):
    open_at(browser, served, width, "demo-nobody", "!!document.querySelector('#chat .ref-page')")
    assert browser.evaluate("document.querySelector('#chat .ref-page .ref-line').textContent") == "There is no such session."
    assert browser.evaluate("document.querySelectorAll('#chat .ref-lead').length") == 0
    assert calls(browser) == 1
    no_overlap(browser, f"unknown at {width}")
