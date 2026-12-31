"""The Overview's cards drawn from another machine's figures (cardfeed.py): a fed card with the reading's age, and a
card never fed saying so. All values are invented; the other machine is a stand-in on loopback."""

from __future__ import annotations

import re
import time

import pytest

from helpers_lane_dormant import open_overview
from sala_web import sessions as S
from test_cards_feed import feed_doc
from test_credit import wait_for
from test_peers import certificate, fake, peers_file  # noqa: F401  (fixtures)


def card(lane: str) -> str:
    return f"(document.querySelector('#quota .q-card.lane-{lane}') || {{}}).textContent || ''"


@pytest.fixture
def no_real_lanes(tmp_path, monkeypatch):
    """The second logins' folders are on the real home: the app of this test is built on empty ones."""
    monkeypatch.setattr(S, "LANE_DIRS", {lane: tmp_path / lane for lane in S.LANE_DIRS})


def test_a_fed_card_shows_its_age_and_a_never_fed_one_says_so(
        no_real_lanes, advanced, served, browser, tmp_path, monkeypatch, certificate, fake):
    peers_file(tmp_path, monkeypatch, fake.url, certificate[0])
    fake.doc("/api/cards", feed_doc(int(time.time() * 1000) - 7 * 60 * 1000, plan="Max (20x)"))
    monkeypatch.setenv("SALA_CARD_PEERS", "quota.subscription-1=vm-a quota.subscription-2=vm-b")
    open_overview(browser, served["url"], width=1200)
    assert wait_for(browser, f"({card('subscription-1')}).includes('40% used')", 40), \
        browser.evaluate(card("subscription-1"))
    assert re.search(r"updated [78] min ago", browser.evaluate(card("subscription-1")))
    never = browser.evaluate(card("subscription-2"))
    assert "No reading yet from vm-b." in never and "updated unknown" in never
