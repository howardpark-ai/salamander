"""The lane cards' amounts sit in one right-aligned column: the label on the left of each row, its amount flush to the card's right edge.

On the Overview the API, aws-platform and bedrock cards list "This week", "Last week", "This month to date" and "Last month" (and the API
card "Spent today"), and the Ultra card lists its limits with the percent used on the right. Each amount used to sit right after its label,
so the amounts started at a different x on every row. Now the right edge of every amount is the card's inner right edge, so it is the same x on
every row of a card, the digits are tabular so they line up, and the Ultra card's percent is in the same column.

What a wrong answer costs: a ragged Overview the owner reads every day, or an amount that overlaps its label or leaves the card on a phone.
The cards are the page's own, drawn from stubbed answers of api/quota, api/credit and api/spend, at a phone's width and a desktop's, in a
headless Chromium when one is installed (conftest.py: `browser`), else skipped. The colors are theme tokens used as before, so the light and
dark themes differ in nothing this test reads.
"""

from __future__ import annotations

import pytest

from helpers_card_figures_proportional import answers
from test_card_updated_line import open_with
from test_credit import wait_for  # noqa: F401
from helpers_lane_dormant import page, world  # noqa: F401  (fixtures)

# every amount of every card: its lane, text, right edge, the card's inner right edge, the label's right edge, the digit style and the alignment
READ = """(() => [...document.querySelectorAll('#q-cards > .q-card')].flatMap((card) => {
  const lane = (card.className.match(/lane-([\\w-]+)/) || [])[1], cr = card.getBoundingClientRect(), cs = getComputedStyle(card);
  const inner = cr.left + card.clientLeft + card.clientWidth - parseFloat(cs.paddingRight);
  return [...card.querySelectorAll('.c-fig .c-v, .q-row .q-pct')].map((e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return { lane, text: e.textContent, left: r.left, right: r.right, inner, labelRight: e.parentElement.firstElementChild.getBoundingClientRect().right,
             digits: s.fontVariantNumeric, align: s.textAlign }; }); }))()"""


def read(browser, page, width: int) -> list[dict]:
    open_with(browser, page, answers(), width=width)
    if width <= 760:
        assert wait_for(browser, "document.getElementById('quota').classList.contains('q-open')")
    assert wait_for(browser, "document.querySelectorAll('#q-cards .c-fig .c-v').length > 0 && !!document.querySelector('#q-cards .q-row .q-pct')")
    return browser.evaluate(READ)


@pytest.mark.parametrize("width", [1280, 390])
def test_every_amount_of_every_lane_card_ends_at_its_cards_right_edge(world, page, browser, width):
    got = read(browser, page, width)
    assert {"api", "aws-platform", "bedrock", "subscription-1"} <= {g["lane"] for g in got}, got
    assert len([g for g in got if g["lane"] in ("api", "aws-platform", "bedrock")]) >= 9, got
    for g in got:
        assert abs(g["right"] - g["inner"]) <= 1, (width, g)
        assert g["left"] >= g["labelRight"] - 0.5, (width, "the amount overlaps its label", g)
    for lane in {g["lane"] for g in got}:
        xs = [g["right"] for g in got if g["lane"] == lane]
        assert max(xs) - min(xs) <= 1, (width, lane, xs)


@pytest.mark.parametrize("width", [1280, 390])
def test_the_amounts_are_tabular_and_the_page_does_not_scroll_sideways(world, page, browser, width):
    got = read(browser, page, width)
    assert {g["digits"] for g in got if g["lane"] in ("api", "aws-platform", "bedrock")} == {"tabular-nums"}, got
    assert {g["align"] for g in got if g["lane"] in ("api", "aws-platform", "bedrock")} <= {"right", "end"}, got
    assert browser.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"), width
