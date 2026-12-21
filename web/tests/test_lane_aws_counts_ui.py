"""The bedrock lane card on the Overview shows the counts AWS itself gives (sessions.js awsCounts, bedrockcard.py LaneCounts), in a headless Chromium
(skipped when none is installed), at a phone's 390 px.

The server's side is real and CloudWatch is a fake (`bedrockcard._run`). This week has a row for each model (In, Out, Cost) and last week, this month
and last month one total each; the dollars are list prices, with the explanation only behind the click-open (?). When the read fails the card says so in
plain words and keeps the transcripts' figures, labelled; the aws-platform card is the one it always was. These are red on main: main's card has no AWS
rows, no "from AWS" line and no fallback sentence.
"""

from __future__ import annotations

import pytest

from helpers_lane_dormant import adv, page, world  # noqa: F401  (fixtures: the app, its page)
from test_bedrockcard_ui import ACCOUNT, KEY_ID, fake, show  # noqa: F401  (fixture: a fake CloudWatch and the credential settings)
from test_credit import wait_for

PERIODS = ["This week", "Last week", "This month to date", "Last month"]
LANE = "#q-cards .s-card.lane-bedrock"
PLAT = "#q-cards .s-card.lane-aws-platform"
READY = f"!!document.querySelector('{LANE}') && !document.querySelector('{LANE}.q-pending') && !!document.querySelector('{LANE} .lane-chip:not(.lane-chip-pending)') && !!document.querySelector('{LANE} .aw-counts, {LANE} .q-err, {LANE} .aw-note:not(.aw-from)')"   # settled: the read landed or failed
CARD = """(() => { const c = document.querySelector('%s'); const q = (s) => [...c.querySelectorAll(s)].map((x) => x.textContent.trim());
  const cr = c.getBoundingClientRect(), bad = [];
  for (const el of c.querySelectorAll('.aw-cost, .aw-title, .aw-range, .aw-sub, .aw-tok, .aw-subrow .s-in, .aw-name, .sp-pill')) {
    const r = el.getBoundingClientRect(), rects = [...el.getClientRects()];
    if (r.right > cr.right + 0.5 || r.left < cr.left - 0.5) bad.push('leaves the card: ' + el.textContent.trim());
    if (new Set(rects.map((x) => Math.round(x.top))).size > 1 && !el.classList.contains('aw-cost')) bad.push('wraps: ' + el.textContent.trim());
  }
  return { bad, docScroll: document.documentElement.scrollWidth, vw: document.documentElement.clientWidth, text: c.innerText,
    title: q('.aw-title'), range: q('.aw-range'),
    models: [...c.querySelectorAll('.aw-counts > .aw-row')].map((r) => [r.querySelector('.aw-name').textContent.trim(), r.nextElementSibling.textContent.trim(), r.querySelector('.aw-cost').textContent.trim()]),
    totals: [...c.querySelectorAll('.aw-total')].map((r) => [r.querySelector('.aw-name').textContent.trim(), r.nextElementSibling.querySelector('.aw-tok').textContent.trim(), r.querySelector('.aw-cost').textContent.trim()]),
    figs: [...c.querySelectorAll('.c-fig')].map((f) => f.textContent.trim()), err: q('.q-err'), notes: q('.aw-note'), foot: q('.c-updated'), estLine: q('.s-est'),
    chips: q('.q-head .lane-chip'), pills: q('.q-head .sp-pill:not(.lane-chip)'), pop: q('.exp-pop') }; })()"""


@pytest.fixture
def lane_only(fake, monkeypatch):   # noqa: F811
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "off")   # the lane card needs no key card
    return fake


def drawn(browser, url):
    show(browser, adv(url), False)
    assert wait_for(browser, READY), browser.evaluate(f"(document.querySelector('{LANE}') || {{}}).outerHTML || 'no card'")
    got = browser.evaluate(CARD % LANE)
    assert not got["bad"], got["bad"]
    assert got["docScroll"] <= got["vw"]
    for secret in (ACCOUNT, KEY_ID, "arn:"):
        assert secret not in got["text"]
    return got


def test_the_lane_card_is_this_week_per_model_and_one_total_for_each_other_period(world, page, browser, lane_only):   # noqa: F811
    # the fake answers each of the lane's three ids with the series 0, 1, 2 of the key card's fixture: opus 3M/500K, sonnet 1.2M/100K, haiku 2M/300K
    got = drawn(browser, page())
    assert got["pills"] == ["bedrock"] and got["chips"] == ["active"]
    assert got["title"] == ["This week"] and got["range"][0].endswith(" to now")
    assert [r[:2] for r in got["models"]] == [["Opus 5.5", "in 3M · out 500K"], ["Sonnet 5.5", "in 1.2M · out 100K"], ["Haiku 5.5", "in 2M · out 300K"]]
    assert [r[2] for r in got["models"]] == ["$22.00", "$3.40", "$0.35"]
    assert got["totals"] == [["Last week", "0 tokens", "$0.00"], ["This month", "7.1M tokens", "$25.75"], ["Last month", "0 tokens", "$0.00"]]
    assert got["figs"] == [] and got["estLine"] == []   # the transcripts' rows and estimate line give way to AWS's
    assert got["foot"][-1].startswith("from AWS, read ")
    assert got["err"] == [] and got["notes"] == []


def test_the_cost_tooltip_is_click_open_only_and_says_list_price_and_the_five_minute_rate(world, page, browser, lane_only):   # noqa: F811
    got = drawn(browser, page())
    assert "5-minute" not in got["text"] and "list price" not in got["text"].lower()   # never inline
    btn, pop = f"{LANE} .aw-h .exp-help", f"{LANE} .aw-h .exp-pop"
    state = lambda: browser.evaluate(f"[document.querySelector('{btn}').getAttribute('aria-expanded'), !document.querySelector('{pop}').hidden]")
    tap = lambda: browser.evaluate(f"document.querySelector('{btn}').click(); ''")
    assert state() == ["false", False]
    tap()
    assert state() == ["true", True]
    shown = browser.evaluate(f"document.querySelector('{pop}').textContent")
    assert "list price" in shown and "5-minute" in shown
    tap()
    assert state() == ["false", False]
    tap()
    browser.evaluate("document.body.click(); ''")
    assert state() == ["false", False]
    tap()
    browser.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); ''")
    assert state() == ["false", False]


def test_a_failed_read_says_so_and_keeps_the_transcripts_figures_never_a_zero(world, page, browser, lane_only):   # noqa: F811
    lane_only.fail = (254, f"An error occurred (AccessDenied): not authorized {ACCOUNT} {KEY_ID}")
    got = drawn(browser, page())
    assert got["err"] == ["Can't read CloudWatch: access denied. The key is set, but it may not read the AWS/Bedrock metrics."]
    assert got["notes"] == ["These figures are counted from this machine's transcripts."]
    assert got["models"] == [] and got["totals"] == []
    assert [f.startswith(k) for f, k in zip(got["figs"], PERIODS)] == [True] * 4 and len(got["figs"]) == 4   # the card it always was
    assert got["estLine"]


def test_no_credential_is_said_in_plain_words_and_asks_nobody(world, page, browser, lane_only, monkeypatch):   # noqa: F811
    monkeypatch.setenv("SALA_BEDROCK_SM_CREDENTIALS_FILE", "")
    got = drawn(browser, page())
    assert got["notes"] == ["AWS counts are not set up: the CloudWatch credential file or its profile is not set.",
                            "These figures are counted from this machine's transcripts."]
    assert lane_only.calls == [] and got["models"] == []


def test_the_aws_platform_card_is_untouched(world, page, browser, lane_only):   # noqa: F811
    drawn(browser, page())
    plat = browser.evaluate(CARD % PLAT)
    assert plat["models"] == [] and plat["totals"] == [] and plat["notes"] == [] and plat["err"] == []
    assert [f.startswith(k) for f, k in zip(plat["figs"], PERIODS)] == [True] * 4 and len(plat["figs"]) == 4
