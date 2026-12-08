"""The Agents table shows an agent's whole name, and its tooltip is that name.

The name column was 18 % of a fixed-layout table, so a name such as `example-project-engineer-2` was cut with an ellipsis while the role, window, state,
model, effort, lane and board columns had empty room. Now the table sizes its columns by content: each column but the first is as narrow as its widest cell
and the Agent column takes the rest. The tooltip of the name was the project alone; it is the name, then the project on a second line (the project has no
column of its own).

The Agent cell is the one cell that wraps, and only at a hyphen, so a name that does not fit on one line takes a second line before the table folds into cards.

Held here: a 26-character name and a 39-character one of short words are whole (its text is there and its cell does not clip it) in the Agents table at 960 px (a 1440 px window at 150 % zoom), at
1280 px and at 960 px with the sidebar docked, with a realistic model, effort, lane and board; the table stays a table there, the other columns have no slack, the
name's title starts with the name and carries the project on the second line, and at 390 px the row is a card and no cell ends outside its box. Two source checks
hold the parts a unit test reaches (the stylesheet lays the table out by content and wraps only the name; the title).

The pages run in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else are skipped; CI runs them. All names are invented.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from test_table_width import AGENTS_READY, MEASURE, open_at, resize, row

STATIC = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "static"
CSS = (STATIC / "sessions.css").read_text(encoding="utf-8")
JS = (STATIC / "sessions.js").read_text(encoding="utf-8")

NAME = "example-project-engineer-2"
LONG_NAME = "infra-example-long-agent-name-for-width"   # 39 characters of hyphen-separated words, none over 11
ROWS = [dict(row(NAME, project="plain-project", effort="xhigh"), board="example-board"),
        dict(row("example-project-main", project="plain-project", effort="xhigh"), board="example-board"),
        dict(row(LONG_NAME, project="plain-project", effort="xhigh"), board="example-board")]

CELLS = """[...document.querySelectorAll('#sp-table tbody tr')].map((tr) => { const a = tr.children[0].querySelector('a'), t = document.getElementById('sp-table').getBoundingClientRect();
  return { text: a.textContent, title: a.title, nameWidth: tr.children[0].getBoundingClientRect().width, tableWidth: t.width,
           roleWidth: tr.children[1].getBoundingClientRect().width,
           others: [...tr.children].slice(1).reduce((n, c) => n + c.getBoundingClientRect().width, 0),
           pad: (() => { const k = getComputedStyle(tr.children[0]); return parseFloat(k.paddingLeft) + parseFloat(k.paddingRight); })(),
           longestPiece: (() => { const f = getComputedStyle(a), g = document.createElement('canvas').getContext('2d'); g.font = f.font;
             return Math.max(...a.textContent.split(/(?<=-)/).map((p) => g.measureText(p).width)); })(),
           slack: [...tr.children].slice(1).map((c, i) => { const k = getComputedStyle(c), w = (e) => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect().width; };
             const th = document.querySelectorAll('#sp-table thead th')[i + 1];   // the header's text sets the column's width as much as a cell's
             return c.getBoundingClientRect().width - Math.max(w(c), w(th)) - parseFloat(k.paddingLeft) - parseFloat(k.paddingRight); }),
           clipped: tr.children[0].scrollWidth > tr.children[0].clientWidth + 1 || a.scrollWidth > a.clientWidth + 1 }; })"""


def test_the_stylesheet_sizes_the_agents_table_by_its_content():
    rule = re.search(r"#overview-pane :is\(#sp-table, #ld-table\) \{([^}]*)\}", CSS).group(1)
    assert "table-layout: auto" in rule and "fixed" not in rule
    assert re.search(r"\.c-role, \.c-surface, \.c-status, \.c-model, \.c-effort, \.c-lane, \.c-board\) \{ width: 1%; \}", CSS)
    assert ".c-name {" not in CSS   # the name column has no width of its own: it takes the rest
    wrap = re.search(r"tbody tr:not\(\.ag-g\) > td:first-child \{([^}]*)\}", CSS).group(1)
    assert "white-space: normal" in wrap and "overflow-wrap" not in wrap and "word-break" not in wrap   # a break after a hyphen only


def test_the_names_tooltip_is_the_name_then_the_project():
    assert 'link.title = r.name + "\\n" + (r.projectTitle ? projectLabel(r) : tl("ov.row.unregistered"))' in JS


def dock_sidebar(browser) -> None:
    """The saved choice 'open' for the next page load: the sidebar sits beside the page at any width above a phone's."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": "localStorage.setItem('sala-v3-side', 'open')"})


WIDTHS = pytest.mark.parametrize("width, docked", [(960, False), (1280, False), (960, True)], ids=["960", "1280", "960-sidebar-docked"])


def open_agents(browser, served, width, docked):
    """The Agents table at `width` (sidebar docked or not); the folded flag and the per-row measures of its cells."""
    if docked:
        dock_sidebar(browser)
    open_at(browser, served, ROWS, "#sessions", width, AGENTS_READY % len(ROWS))
    resize(browser, width)
    if docked:
        assert browser.evaluate("document.documentElement.getAttribute('data-v3-side')") == "open"
        assert browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().width") >= 200
    m = browser.evaluate(f"({MEASURE})('#sp-table')")
    assert not m["folded"] and m["header"], f"a table at {width} px: {m}"
    return {c["text"]: c for c in browser.evaluate(CELLS)}


@WIDTHS
def test_a_long_name_is_whole_and_the_other_columns_are_tight(served, advanced, browser, width, docked):
    c = open_agents(browser, served, width, docked)[NAME]
    assert c["text"] == NAME and not c["clipped"], f"the name is clipped at {width} px: {c}"
    assert c["title"] == NAME + "\nexample/plain-project", c
    assert c["roleWidth"] < 110, f"the role column has slack at {width} px: {c}"
    # The name column has room for its longest unbreakable piece (the table is as wide as its content needs, so no share of the box is a bound).
    assert c["nameWidth"] >= c["longestPiece"] + c["pad"] - 1, f"the name column is narrower than its longest piece at {width} px: {c}"
    # Each other column is as wide as its widest cell or header and its padding, within a few pixels: the table gives them no room beyond that.
    assert all(s <= 6 for s in c["slack"]), f"another column has slack at {width} px: {c['slack']}"


@WIDTHS
def test_a_forty_character_name_of_short_words_is_whole(served, advanced, browser, width, docked):
    c = open_agents(browser, served, width, docked)[LONG_NAME]
    assert c["text"] == LONG_NAME and not c["clipped"], f"the name is clipped at {width} px: {c}"
    assert c["title"].startswith(LONG_NAME + "\n"), c


def test_at_a_phone_width_the_row_is_a_card_and_nothing_overlaps(served, advanced, browser):
    open_at(browser, served, ROWS, "#sessions", 390, AGENTS_READY % len(ROWS))
    resize(browser, 390)
    m = browser.evaluate(f"({MEASURE})('#sp-table')")
    assert m["folded"] and not m["header"], m
    assert m["outside"] == [], m["outside"]
    for part in ("table", "wrap", "body", "html", "pane"):
        assert m[part]["sw"] <= m[part]["cw"], (part, m)
    assert json.loads(json.dumps(browser.evaluate(CELLS)))[0]["title"].split("\n")[0] == NAME
