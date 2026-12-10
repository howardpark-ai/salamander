"""The Agents table's Board column: the board whose project record lists the agent.

The server gives each overview row a `board` (the home board's name for an agent in the project record, "none" for one in no record, two names joined with
" + " when two records list it: a fault, shown as it is). The table draws it as the last column, headed Board (Korean: the i18n-ko.js key `ui.col.board`),
sorts by it with "none" last in either direction, and still fits: at 1280 px it is a table with the column in view, at 390 px the row is a card that carries
the board's name and nothing scrolls sideways.

The page runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. The page's fetch of
api/overview is replaced before it loads (test_agents_groups_ui.py). All names are invented.
"""

from __future__ import annotations

import json

import pytest

from helpers_agents_groups_ui import row, stub
from test_agents_no_sideways_scroll import MEASURE, check, resize
from helpers_board_items_ui import wait_for


def open_agents(browser, served, rows, width=1280) -> None:
    """The v3 page's Agents table (Advanced saved on by the `advanced` fixture) with `rows` as api/overview's answer, at `width`."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(rows, {})})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Page.navigate", {"url": served["url"] + "/#sessions"})
    assert wait_for(browser, f"document.readyState === 'complete' && document.querySelectorAll('#sp-table tbody tr td:first-child a').length === {len(rows)}", 30.0)
    browser.settle("document.getElementById('overview-pane')")


ROWS = [
    row("example-alpha-main", "front", board="home"),
    row("example-alpha-engineer", "back", board="home"),
    row("example-beta-main", "front", board="pier", project="beta"),
    row("example-gamma-fault", "front", board="home + pier", project="gamma"),
    row("scratch-20261203-amber", "", project=None, board="none"),
]

CELLS = """Object.fromEntries([...document.querySelectorAll('#sp-table tbody tr')].map((tr) => { const c = tr.children[7];
  return [tr.children[0].textContent, { text: c.textContent, muted: !!c.querySelector('.sp-muted'), title: (c.firstElementChild || {}).title || '' }]; }))"""
NAMES = "[...document.querySelectorAll('#sp-table tbody tr td:first-child a')].map((a) => a.textContent)"


def test_the_board_column_is_the_last_one_and_names_each_agents_board(served, advanced, browser):
    open_agents(browser, served, ROWS)
    assert browser.evaluate("[...document.querySelectorAll('#sp-table th')].map((th) => th.dataset.key + ':' + th.textContent)")[-1] == "board:Board"
    cells = browser.evaluate(CELLS)
    assert cells["example-alpha-main"]["text"] == "home" and cells["example-beta-main"]["text"] == "pier"
    assert cells["example-gamma-fault"]["text"] == "home + pier"                      # an agent two records list: both boards, as a fault
    assert cells["example-gamma-fault"]["title"] == "home + pier"
    assert cells["scratch-20261203-amber"] == {"text": "none", "muted": True, "title": ""}   # in no record: the word none, muted


def test_a_click_on_the_header_sorts_by_board_with_none_last_either_way(served, advanced, browser):
    open_agents(browser, served, ROWS)
    sel = "document.querySelector('#sp-table th[data-key=\"board\"] button').click()"
    browser.evaluate(sel)
    assert wait_for(browser, "document.querySelector('#sp-table th[data-key=\"board\"]').getAttribute('aria-sort') === 'ascending'")
    assert browser.evaluate(NAMES) == ["example-alpha-main", "example-alpha-engineer", "example-gamma-fault", "example-beta-main", "scratch-20261203-amber"]
    browser.evaluate(sel)
    assert wait_for(browser, "document.querySelector('#sp-table th[data-key=\"board\"]').getAttribute('aria-sort') === 'descending'")
    assert browser.evaluate(NAMES) == ["example-beta-main", "example-gamma-fault", "example-alpha-main", "example-alpha-engineer", "scratch-20261203-amber"]


@pytest.mark.parametrize("width", [1280, 390])
def test_the_board_column_fits_at_a_desktops_and_a_phones_width(served, advanced, browser, width):
    open_agents(browser, served, ROWS, width=1280)
    resize(browser, width)
    m = browser.evaluate(MEASURE)
    check(m, f"the Board column at {width} px", len(ROWS))
    assert m["folded"] == (width == 390) and m["header"] == (width != 390), m
    shown = browser.evaluate("[...document.querySelectorAll('#sp-table tbody tr')].map((tr) => { const c = tr.children[7], r = c.getBoundingClientRect(); "
                             "return [c.textContent, r.width > 0 && r.height > 0]; })")
    assert shown == [["home", True], ["home", True], ["pier", True], ["home + pier", True], ["none", True]], shown
    if width == 1280:   # the header of the column is in the box and not cut to nothing
        assert browser.evaluate("(() => { const b = document.querySelector('#sp-table th[data-key=\"board\"]').getBoundingClientRect(); return b.width; })()") >= 80


def test_the_board_header_is_worded_in_korean(served, advanced, browser):
    open_agents(browser, served, ROWS)
    browser.evaluate("document.querySelector('.side-lang [data-lang=\"ko\"]').click()")
    want = chr(0xC18C) + chr(0xC18D) + " " + chr(0xBCF4) + chr(0xB4DC)   # the key's Korean words, written as code points (no Hangul outside i18n-ko.js)
    assert wait_for(browser, "document.querySelector('#sp-table th[data-key=\"board\"] button').textContent === " + json.dumps(want))
