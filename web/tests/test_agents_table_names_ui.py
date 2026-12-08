"""The Agents table shows an agent's whole name, and its tooltip is that name.

The name column was 18 % of a fixed-layout table, so a name such as `example-project-engineer-2` was cut with an ellipsis while the role, window, state,
model, effort, lane and board columns had empty room. Now the table sizes its columns by content: each column but the first is as narrow as its widest cell
and the Agent column takes the rest. The tooltip of the name was the project alone; it is the name, then the project on a second line (the project has no
column of its own).

Held here: a 26-character name is whole (not ellipsized) in the Agents table at 960 px (a 1440 px window at 150 % zoom) and at 1280 px, the table stays a
table there, the other columns have no slack, the name's title starts with the name and carries the project on the second line, and at 390 px the row is a
card and no cell ends outside its box. Two source checks hold the parts a unit test reaches (the stylesheet lays the table out by content; the title).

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
ROWS = [row(NAME, project="plain-project"), row("example-project-main", project="plain-project")]

CELLS = """[...document.querySelectorAll('#sp-table tbody tr')].map((tr) => { const a = tr.children[0].querySelector('a'), t = document.getElementById('sp-table').getBoundingClientRect();
  return { text: a.textContent, cut: a.scrollWidth > a.clientWidth + 1, title: a.title, nameWidth: tr.children[0].getBoundingClientRect().width, tableWidth: t.width,
           roleWidth: tr.children[1].getBoundingClientRect().width }; })"""


def test_the_stylesheet_sizes_the_agents_table_by_its_content():
    rule = re.search(r"#overview-pane :is\(#sp-table, #ld-table\) \{([^}]*)\}", CSS).group(1)
    assert "table-layout: auto" in rule and "fixed" not in rule
    assert re.search(r"\.c-role, \.c-surface, \.c-status, \.c-model, \.c-effort, \.c-lane, \.c-board\) \{ width: 1%; \}", CSS)
    assert ".c-name {" not in CSS   # the name column has no width of its own: it takes the rest


def test_the_names_tooltip_is_the_name_then_the_project():
    assert 'link.title = r.name + "\\n" + (r.projectTitle ? projectLabel(r) : tl("ov.row.unregistered"))' in JS


@pytest.mark.parametrize("width", [960, 1280])
def test_a_long_name_is_whole_and_the_other_columns_are_tight(served, advanced, browser, width):
    open_at(browser, served, ROWS, "#sessions", width, AGENTS_READY % len(ROWS))
    resize(browser, width)
    m = browser.evaluate(f"({MEASURE})('#sp-table')")
    assert not m["folded"] and m["header"], f"a table at {width} px: {m}"
    cells = {c["text"]: c for c in browser.evaluate(CELLS)}
    c = cells[NAME]
    assert not c["cut"], f"the name is cut with an ellipsis at {width} px: {c}"
    assert c["title"] == NAME + "\nexample/plain-project", c
    assert c["roleWidth"] < 110, f"the role column has slack at {width} px: {c}"
    assert c["nameWidth"] > c["tableWidth"] * 0.3, f"the name column does not take the rest at {width} px: {c}"


def test_at_a_phone_width_the_row_is_a_card_and_nothing_overlaps(served, advanced, browser):
    open_at(browser, served, ROWS, "#sessions", 390, AGENTS_READY % len(ROWS))
    resize(browser, 390)
    m = browser.evaluate(f"({MEASURE})('#sp-table')")
    assert m["folded"] and not m["header"], m
    assert m["outside"] == [], m["outside"]
    for part in ("table", "wrap", "body", "html", "pane"):
        assert m[part]["sw"] <= m[part]["cw"], (part, m)
    assert json.loads(json.dumps(browser.evaluate(CELLS)))[0]["title"].split("\n")[0] == NAME
