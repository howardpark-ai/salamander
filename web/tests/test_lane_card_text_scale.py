"""The text of the Overview's lane cards follows one scale of three steps.

15px / 600 is the amount (`.c-v`) alone, so the number is the one prominent thing on a card. 13px is a row's title (`.q-name`, 600 so it
reads as a title, in a 20px line), the amount's label (`.c-k`), the percent (`.q-pct`), "Details" and the dormant line. 12px is the reset time,
the estimate, updated and warning lines, the spend-limit strip, an error note and the pills and chips. A row title or an amount that grows back to 15px,
or a quiet line that grows to 13px, makes the cards read as several sizes at once.

The checks are the computed style of each piece on the ultra card (a Max login, with a "Fable this week" row), the metered card (today and month, an
estimate line, a warning and an error), the bedrock and aws-platform cards (the limit strip, the estimate line) and the team card, drawn from stubbed
answers at a phone's width (the cards unfolded from the chip strip) and a desktop's, in a headless Chromium when one is installed (conftest.py:
`browser`), else skipped. And that no label wraps or is cut at either width (the same measurement as `test_lane_cards_nowrap.py`).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from test_card_updated_line import MIN, ago, open_with, stub
from test_credit import wait_for  # noqa: F401
from helpers_lane_cards_nowrap import report, measure, unfold, viewport
from helpers_lane_dormant import FRI, page, world  # noqa: F401  (fixtures)


def iso(days: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def answers() -> str:
    """The ultra card with a scoped row, a team card whose check failed, the metered card with everything it can say, the aws-platform card with
    its limit strip (stale, so the second line shows) and a warning, and a bedrock card that is not set up (the dormant line)."""
    t = ago(minutes=1)
    limits = [{"label": "Current session", "percent": 40, "severity": "normal", "resetsAt": iso(0.1)},
              {"label": "This week", "percent": 64, "severity": "warning", "resetsAt": iso(3)},
              {"label": "Fable this week", "percent": 20, "severity": "normal", "resetsAt": iso(5)}]
    quota = [{"lane": "subscription-1", "plan": "Max (20x)", "limits": limits, "fetchedAt": t},
             {"lane": "subscription-2", "plan": "Team", "limits": limits[:2], "fetchedAt": t, "error": "x", "errorKind": "rate_limited", "nextTry": t + 30 * MIN}]
    credit = {"lane": "api", "todayUsd": 1.5, "monthUsd": 20.25, "estimatedFrom": iso(-0.2), "monthEstimatedUsd": 3.5, "usageThrough": iso(-0.05),
              "unpriced": [{"type": "output_tokens", "count": 5000, "model": "claude-fable-5"}], "fetchedAt": t, "error": "Admin API answered HTTP 500"}
    limit = {"limit": 1000, "tier": 3, "pausedUntil": iso(9), "emailDate": iso(-20), "stale": True, "staleDays": 20, "pauseEnded": False, "org": None}
    spend = {"month": "2026-10", "since": "2026-10-01T00:00:00Z", "fetchedAt": t, "lanes": [
        {"lane": "aws-platform", "configured": True, "monthUsd": 12.5, "calls": 3, "models": [], "sessions": [], "unmatched": [], "api_limit": limit,
         "unpriced": [{"model": "x", "calls": 2}]},
        {"lane": "bedrock", "configured": False, "monthUsd": 0, "calls": 0, "models": [], "sessions": [], "unpriced": [], "unmatched": []}]}
    return stub(quota, credit, spend)


# selector inside the Overview's cards: (size in px, weight). The weight of a pill or a chip is 500, the one place it is used.
SCALE = {
    ".c-v": (15, 600),
    ".q-name": (13, 600),
    ".c-k": (13, 400),
    ".q-pct": (13, 400),
    ".q-details": (13, 400),
    ".q-dormant-line": (13, 400),
    ".q-reset": (12, 400),
    ".c-estline": (12, 400),
    ".s-est": (12, 400),
    ".c-updated": (12, 400),
    ".c-warn": (12, 400),
    ".l-strip": (12, 400),
    ".l-strip b": (12, 600),
    ".q-err": (12, 400),
    ".sp-pill": (12, 500),
    ".lane-chip": (12, 500),
}

READ = """(sels) => Object.fromEntries(sels.map((s) => { const els = [...document.querySelectorAll("#q-cards > .q-card " + s)];
  return [s, { n: els.length, styles: [...new Set(els.map((e) => { const c = getComputedStyle(e); return c.fontSize + "/" + c.fontWeight; }))],
               lines: [...new Set(els.map((e) => getComputedStyle(e).lineHeight))] }]; }))"""


@pytest.mark.parametrize("width", [1280, 390])
def test_every_piece_of_the_lane_cards_is_on_the_three_step_scale_and_no_label_wraps(world, page, browser, width):
    open_with(browser, page, answers(), width=width)
    viewport(browser, width)
    unfold(browser, width)
    assert wait_for(browser, "document.querySelectorAll('#q-cards .lane-chip:not(.lane-chip-pending)').length === 5 && !document.querySelector('#q-cards .q-pending')")
    got = browser.evaluate(f"({READ})({json.dumps(list(SCALE))})")
    for sel, (px, weight) in SCALE.items():
        assert got[sel]["n"] > 0, (width, sel, "the page drew none of it")
        assert got[sel]["styles"] == [f"{px}px/{weight}"], (width, sel, got[sel])
    assert got[".q-name"]["lines"] == ["20px"], got[".q-name"]
    # the reset time and the title of its row, and the amounts: the three steps are three sizes, not one more
    assert {s.split("/")[0] for sel in SCALE for s in got[sel]["styles"]} == {"12px", "13px", "15px"}
    # the ultra card's own words (the row titles the owner named), under the title class
    titles = browser.evaluate("[...document.querySelectorAll('#q-cards .lane-subscription-1 .q-name')].map((e) => e.textContent)")
    assert titles == ["Current session", "This week", "Fable this week"], titles
    report(measure(browser, "#q-cards > .q-card"), width)


# These tests check what only the old page (/old/) has (the chat strip, the sidebar's own list and entries, ...): v3 draws other
# markup for them, so their browser opens "/" and the view paths on the old page until stage 3 decides.
import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.old_page
