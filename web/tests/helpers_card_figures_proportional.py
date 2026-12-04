"""Helpers that other web test files import, moved here from the test file that first defined them."""

from datetime import datetime, timezone

from test_card_updated_line import LIMITS, ago, stub

NOW = datetime.now(timezone.utc)
SINCE = NOW.replace(day=1, hour=0, minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def answers() -> str:
    """Every kind of card with figures made of the narrow digit: a Max card, the API card, both AWS cards."""
    t = ago(minutes=1)
    quota = [{"lane": "subscription-1", "plan": "Max (20x)", "limits": LIMITS, "fetchedAt": t},
             {"lane": "subscription-2", "plan": "Team", "limits": LIMITS, "fetchedAt": t}]
    credit = {"lane": "api", "todayUsd": 1.11, "monthUsd": 111.11, "unpriced": [], "estimatedFrom": None, "monthEstimatedUsd": 0, "fetchedAt": t}
    lane = lambda name, usd: {"lane": name, "configured": True, "monthUsd": usd, "calls": 3, "unpriced": [], "unmatched": [],  # noqa: E731
                              "models": [{"model": "claude-haiku-4-5", "usd": usd, "calls": 3}],
                              "sessions": [{"name": "one", "sessionId": "1", "usd": usd - 1, "share": (usd - 1) / usd, "live": False},
                                           {"name": "two", "sessionId": "2", "usd": 1.0, "share": 1 / usd, "live": False}]}
    spend = {"month": "2026-11", "since": SINCE, "fetchedAt": t, "lanes": [lane("aws-platform", 11.11), lane("bedrock", 3.11)]}
    return stub(quota, credit, spend)
