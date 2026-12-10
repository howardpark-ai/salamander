"""The v3 Overview's Agents table (Advanced on) shows every board name whole, at a desktop's and a phone's width, in the light and the dark scheme.

The Board column was a tenth of the table (89 px at 1280 px) and cut `stackshot-dev` and `example + stackshot-dev` with an ellipsis; the cell now has room
for the longest single name on a line and lets a joined name wrap, so no cell's text is wider than its cell. At 390 px the row is a card and the cell is
inside the card. The page runs in a headless Chromium when one is installed (conftest.py), else is skipped; GitHub CI runs it. The page's fetch of
api/overview is replaced by invented rows (test_agents_groups_ui.py `row`).
"""

from __future__ import annotations

import json

import pytest

from helpers_agents_groups_ui import row
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_advanced_ui import overview_up
from helpers_v3_bar_ui import open_at
from helpers_v3_rail_ui import save_advanced
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

BOARDS = ["example", "stackshot-dev", "example + stackshot-dev", "none"]
ROWS = [row(f"example-agent-{i}", "front", board=b) for i, b in enumerate(BOARDS)]
STUB = """(() => {
  const real = window.fetch.bind(window), rows = %s;
  window.fetch = (u, o) => String(u).startsWith('api/overview') ? Promise.resolve(new Response(JSON.stringify({ sessions: rows, rolesError: null }),
    { headers: { 'Content-Type': 'application/json' } })) : real(u, o);
})()""" % json.dumps(ROWS)

# each board cell: its text, how wide its text runs against its box, and whether the cell is inside its row (the table row, or the card at 390 px)
CELLS = """[...document.querySelectorAll('#sp-table tbody tr')].map((tr) => { const c = tr.children[7], r = c.getBoundingClientRect(), t = tr.getBoundingClientRect(),
  s = c.querySelector('.sp-board, .sp-muted'), sr = s.getBoundingClientRect();
  return { text: c.textContent, scroll: c.scrollWidth, client: c.clientWidth, width: Math.round(r.width), cut: s.scrollWidth > s.clientWidth + 1,
           others: [...tr.children].slice(0, 7).filter((x) => x.scrollWidth > x.clientWidth).map((x) => x.textContent), inside: r.left >= t.left - 0.5 && r.right <= t.right + 0.5 && sr.right <= t.right + 0.5, shown: r.width > 0 && r.height > 0 }; })"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="desktop-1280"), pytest.param(PHONE, id="phone-390")])
def test_every_board_name_is_whole_in_the_advanced_overview_table(served, browser, monkeypatch, size, scheme):
    save_advanced(served, True)
    open_at(browser, served, monkeypatch, "/v3/overview", size, scheme, doc=api_chat(), scripts=[STUB], ready="")
    overview_up(browser)
    assert wait_for(browser, "document.querySelectorAll('#sp-table tbody tr td:first-child a').length === %d" % len(ROWS), 20.0)
    assert wait_for(browser, "document.fonts.status === 'loaded'", 20.0)
    cells = browser.evaluate(CELLS)
    assert [c["text"] for c in cells] == BOARDS, cells
    for c in cells:
        assert c["shown"] and c["inside"], (size, scheme, c)
        assert c["scroll"] <= c["client"], f"the cell's text is cut at {size[0]} px ({scheme}): {c}"
        assert not c["cut"], (size, scheme, c)
        assert c["others"] == [], f"the wider Board column cut another column's text at {size[0]} px ({scheme}): {c}"
    folded = browser.evaluate("document.getElementById('sp-table').parentElement.classList.contains('fold')")
    assert folded == (size == PHONE), "a card at 390 px, a table at 1280 px"
