"""The API lane cards' four periods: "This week", "Last week", "This month to date" and "Last month" on the metered/sdk card, the aws-platform card
and the bedrock card (sessions.js periodFigs, weeksLine), and the line that says which week it is ("Weeks start Wed 9:00 AM").

What a wrong answer costs: a card that shows a period that was not measured as $0.00 (it shows a dash), a label or amount that wraps or is cut on a
phone, a card grid that is no longer three to a row on a desktop, or a week the card does not name. The cards are the page's own, drawn from stubbed
answers of api/credit and api/spend (the server's side is test_credit.py and test_lanedays.py); the geometry is test_lane_cards_nowrap.py's. A headless
Chromium when one is installed (conftest.py: `browser`), else skipped.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from test_credit import wait_for
from test_lane_cards_nowrap import MEASURE, WIDTHS, report, viewport
from test_lane_dormant import open_overview, page, world  # noqa: F401  (fixtures: the app, its page)

WED = int(datetime(2026, 10, 21, 5, 0, tzinfo=timezone.utc).timestamp())   # 09:00 in the zone conftest pins (Asia/Dubai)
NOW_MS = int(datetime.now(timezone.utc).timestamp() * 1000)
MEASURE_P = MEASURE.replace('.q-name, .q-reset, .q-pct, .c-k, .c-v")', '.q-name, .q-reset, .q-pct, .c-k, .c-v, .c-weeks")')
assert MEASURE_P != MEASURE

CREDIT = {"today": "2026-10-22", "month": "2026-10", "todayUsd": 1.5, "monthUsd": 20.25, "weekUsd": 5.5, "lastWeekUsd": 7.25, "lastMonthUsd": 12345.67,
          "weekStart": WED, "weekStartKnown": True, "todayEstimatedUsd": 0, "monthEstimatedUsd": 0, "estimatedFrom": None, "unpriced": [],
          "consoleUrl": "https://platform.claude.com/settings/billing", "fetchedAt": NOW_MS - 60_000}


def lane(name, **kw):
    return {"lane": name, "configured": True, "monthUsd": 12.5, "calls": 3, "models": [], "sessions": [], "unpriced": [], "unmatched": [],
            "weekStart": WED, "weekStartKnown": True, **kw}


SPEND = {"month": "2026-10", "since": "2026-10-01T00:00:00Z", "fetchedAt": NOW_MS - 60_000, "lanes": [
    lane("aws-platform", weekUsd=3.0, lastWeekUsd=4.0, lastMonthUsd=None),                          # the record does not reach back to last month
    lane("bedrock", monthUsd=1234.5, weekUsd=0.0, lastWeekUsd=None, lastMonthUsd=None, weekStart=WED + 5 * 86400, weekStartKnown=False)]}


def stub(credit: dict, spend: dict) -> str:
    return """(() => { const real = window.fetch.bind(window);
      const answer = (o) => Promise.resolve(new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } }));
      window.fetch = (url, opts) => String(url).startsWith("api/credit") ? answer(%s) : String(url).startsWith("api/spend") ? answer(%s) : real(url, opts);
    })();""" % (json.dumps(credit), json.dumps(spend))


READ = """(() => Object.fromEntries([...document.querySelectorAll('#q-cards > .c-card')].map((c) => [c.className.match(/lane-([\\w-]+)/)[1], {
  rows: [...c.querySelectorAll('.c-fig')].map((f) => [f.querySelector('.c-k').textContent, f.querySelector('.c-v').textContent]),
  weeks: (c.querySelector('.c-weeks') || {}).textContent, weeksTitle: (c.querySelector('.c-weeks') || {}).title,
  kids: [...c.children].map((k) => k.className.split(' ')[0]) }])))()"""
READY = "document.querySelectorAll('#q-cards > .c-card .lane-chip:not(.lane-chip-pending)').length >= 3"


def draw(browser, page, credit, spend, width):
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(credit, spend)})
    open_overview(browser, page(), width=width)
    viewport(browser, width)
    assert wait_for(browser, READY)
    assert wait_for(browser, "!document.querySelector('#q-cards > .c-card.q-pending')")


@pytest.mark.parametrize("width", [390, 1280])
def test_each_api_card_shows_the_four_periods_a_dash_where_none_was_measured_and_which_week(world, page, browser, width):
    draw(browser, page, CREDIT, SPEND, width)
    got = browser.evaluate(READ)
    assert got["api"]["rows"] == [["Spent today", "$1.50"], ["This week", "$5.50"], ["Last week", "$7.25"],
                                  ["This month to date", "$20.25"], ["Last month", "$12345.67"]], got["api"]
    assert got["aws-platform"]["rows"] == [["This week", "$3.00"], ["Last week", "$4.00"], ["This month to date", "$12.50"], ["Last month", "—"]]
    assert got["bedrock"]["rows"] == [["This week", "$0.00"], ["Last week", "—"], ["This month to date", "$1234.50"], ["Last month", "—"]]
    # a period that was not measured is a dash, a measured quiet one is $0.00: the two are never the same text
    # which week: from the weekly reset (the zone's own clock), else Monday midnight KST
    assert got["api"]["weeks"] == got["aws-platform"]["weeks"] == "Weeks start Wed 9:00 AM", got
    assert got["bedrock"]["weeks"].startswith("Weeks start "), got["bedrock"]
    assert got["api"]["weeksTitle"] == got["api"]["weeks"]
    # the rows come under the head and above the estimate and updated lines; the aws-platform limit strip, when there is one, stays under the rows
    assert got["api"]["kids"][:3] == ["q-head", "c-figs", "c-line"], got["api"]["kids"]
    assert got["aws-platform"]["kids"][:2] == ["q-head", "c-figs"], got["aws-platform"]["kids"]
    # nothing wraps or is cut, the page does not scroll sideways
    report(browser.evaluate(f"({MEASURE_P})('#q-cards > .c-card')"), width)
    if width >= 1024:   # three cards to a row on a desktop
        tops = browser.evaluate("[...document.querySelectorAll('#q-cards > .q-card')].map((c) => Math.round(c.getBoundingClientRect().top))")
        assert tops.count(tops[0]) >= 3, tops


@pytest.mark.parametrize("width", WIDTHS)
def test_the_period_rows_keep_every_label_on_one_line_at_any_width(world, page, browser, width):
    draw(browser, page, {**CREDIT, "lastMonthUsd": 123456.78, "monthUsd": 99999.99, "weekUsd": 99999.99}, SPEND, width)
    report(browser.evaluate(f"({MEASURE_P})('#q-cards > .c-card')"), width)


def test_an_answer_from_before_the_rows_existed_shows_dashes_and_a_blank_week_line(world, page, browser):
    old_credit = {k: v for k, v in CREDIT.items() if k not in ("weekUsd", "lastWeekUsd", "lastMonthUsd", "weekStart", "weekStartKnown")}
    old_spend = {**SPEND, "lanes": [{k: v for k, v in x.items() if k not in ("weekUsd", "lastWeekUsd", "lastMonthUsd", "weekStart", "weekStartKnown")}
                                    for x in SPEND["lanes"]]}
    draw(browser, page, old_credit, old_spend, 1280)
    got = browser.evaluate(READ)
    assert got["api"]["rows"] == [["Spent today", "$1.50"], ["This week", "—"], ["Last week", "—"], ["This month to date", "$20.25"], ["Last month", "—"]]
    assert [r[1] for r in got["aws-platform"]["rows"]] == ["—", "—", "$12.50", "—"]
    assert got["api"]["weeks"].strip() == "" and got["bedrock"]["weeks"].strip() == ""
