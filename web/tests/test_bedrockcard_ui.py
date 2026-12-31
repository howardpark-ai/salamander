"""The temporary Bedrock key card on the Overview (sessions.js bedrockCard, bedrockcard.py), in a headless Chromium (skipped when none is installed).

The server's side is real and its CloudWatch is a fake (`bedrockcard._run`), so what is drawn is what the page makes of a real answer: off (no card at
all, and no call), connected (this week's row per model, one total each for last week, this month and last month, the marker on today's bar, the click-open tooltip), not connected, and can't read (one fixed
sentence, never the raw error). Each state is measured at a phone's 390 px in the light and the dark theme: the page does not scroll sideways, the head is
one row, and nothing the card says is wrapped away, cut or outside it. The card is an extension of the spend card (its classes), not a lookalike.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from sala_web import bedrockcard as BK
from helpers_lane_dormant import adv, page, world  # noqa: F401  (fixtures: the app, its page)
from test_credit import wait_for

ACCOUNT = "111122223333"
KEY_ID = "AKIAEXAMPLEKEYID0000"
CARD = "#q-cards .bk-card"
READY = f"!!document.querySelector('{CARD}') && !document.querySelector('{CARD}.q-pending') && !!document.querySelector('{CARD} .lane-chip:not(.lane-chip-pending)')"

SHOT = """(() => { const c = document.querySelector('%s'); if (!c) return null;
  const cr = c.getBoundingClientRect(), bad = [];
  const oneLine = (el) => { const rects = []; const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) { if (!n.textContent.trim() || (n.parentElement && n.parentElement.closest('.exp-pop'))) continue; const r = document.createRange(); r.selectNodeContents(n);
      rects.push(...[...r.getClientRects()].filter((x) => x.width > 0)); }
    return rects.every((x) => Math.abs(x.top - rects[0].top) < 3); };
  for (const el of c.querySelectorAll('.sp-pill, .tmp-tag, .bk-read, .s-h, .s-usd, .s-share, .s-in, .s-est, .s-est-row, .q-name, .q-pct, .line-lbl > span, .c-updated, .aw-cost, .aw-title, .aw-range, .aw-sub, .aw-tok, .aw-subrow .s-in, .aw-name')) {
    if (!oneLine(el)) bad.push('wraps: ' + el.textContent.trim());
    const r = el.getBoundingClientRect();
    if (r.right > cr.right - 0.5 || r.left < cr.left - 0.5) bad.push('leaves the card: ' + el.textContent.trim());
    if (getComputedStyle(el).overflow !== 'visible' && el.scrollWidth > el.clientWidth + 1) bad.push('cut: ' + el.textContent.trim());
  }
  for (const el of c.querySelectorAll('.q-dormant-line, .set-row, .c-warn, .l-strip')) {   // free-flowing lines: all their text is inside the card
    const r = el.getBoundingClientRect();
    if (r.right > cr.right + 0.5 || r.left < cr.left - 0.5) bad.push('leaves the card: ' + el.textContent.trim());
    if (el.scrollWidth > el.clientWidth + 1) bad.push('cut: ' + el.textContent.trim());
  }
  const head = c.querySelector('.q-head'), hr = head.getBoundingClientRect(), kids = [...head.children].map((k) => k.getBoundingClientRect());
  if (!kids.every((k) => Math.abs((k.top + k.bottom) / 2 - (kids[0].top + kids[0].bottom) / 2) < 3)) bad.push('the head is on more than one row');
  const q = (s) => [...c.querySelectorAll(s)].map((x) => x.textContent.trim());
  const fill = c.querySelector('.q-fill'), mark = c.querySelector('.line-mark'), bar = c.querySelector('.line-bar');
  return { cls: c.className, bad, right: cr.right, docScroll: document.documentElement.scrollWidth, vw: document.documentElement.clientWidth,
    pills: q('.q-head .sp-pill:not(.lane-chip)'), reads: q('.q-head .bk-read'), chips: q('.q-head .lane-chip'), chipCls: (c.querySelector('.q-head .lane-chip') || {}).className || '',
    tag: q('.tmp-tag'), heads: q('.s-h'), names: q('.s-name'), usd: q('.s-usd'), inout: q('.s-in'), est: q('.s-est'), notice: q('.q-dormant-line'),
    sets: q('.set-row'), warn: q('.c-warn'), strip: q('.l-strip'), text: c.textContent, warning: !!c.querySelector('.line-row.warning'),
    markLeft: mark ? parseFloat(mark.style.left) : null, fillWidth: fill ? parseFloat(fill.style.width) : null,
    markInBar: mark && bar ? (mark.getBoundingClientRect().left >= bar.getBoundingClientRect().left - 1 && mark.getBoundingClientRect().right <= bar.getBoundingClientRect().right + 1) : null,
    spendCards: document.querySelectorAll('#q-cards .s-card').length,
    tips: [...c.querySelectorAll('.exp-pop')].map((x) => x.textContent),
    awTitle: q('.aw-title'), awRange: q('.aw-range'),
    awModels: [...c.querySelectorAll('.aw-counts > .aw-row')].map((r) => [r.querySelector('.aw-name').textContent.trim(), r.nextElementSibling.textContent.trim(), r.querySelector('.aw-cost').textContent.trim()]),
    awTotals: [...c.querySelectorAll('.aw-total')].map((r) => [r.querySelector('.aw-name').textContent.trim(), r.nextElementSibling.querySelector('.aw-tok').textContent.trim(), r.querySelector('.aw-cost').textContent.trim()]),
    foot: q('.c-updated') }; })()""" % CARD


class Fake:
    def __init__(self):
        self.calls, self.series, self.fail = [], {}, None

    def __call__(self, argv, env, timeout):
        self.calls.append(argv)
        if self.fail:
            return self.fail[0], "", self.fail[1]
        out = []
        for q in json.loads(argv[argv.index("--metric-data-queries") + 1]):
            pts = self.series.get(q["Id"], [])
            out.append({"Id": q["Id"], "Timestamps": [t for t, _ in pts], "Values": [v for _, v in pts]})
        return 0, json.dumps({"MetricDataResults": out}), ""


def this_hour() -> str:
    return datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = Fake()
    monkeypatch.setattr(BK, "_run", f)
    monkeypatch.setattr(BK, "aws_cmd", lambda cfg: "/fake/aws")
    creds = tmp_path / "bedrock-credentials"
    creds.write_text("[example]\n")
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "on")
    monkeypatch.setenv("SALA_BEDROCK_SM_CREDENTIALS_FILE", str(creds))
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILE", "example")
    monkeypatch.setenv("SALA_BEDROCK_SM_ACCOUNT", ACCOUNT)
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", "opus=abc111,sonnet=def222,haiku=ghi333")
    h = this_hour()   # this hour is always in today and in the month (KST), whatever the clock says
    f.series = {"i0": [(h, 3_000_000)], "o0": [(h, 500_000)], "i1": [(h, 1_200_000)], "o1": [(h, 100_000)], "i2": [(h, 2_000_000)], "o2": [(h, 300_000)]}
    return f


def show(browser, url, dark):
    browser.width, browser.height = 390, 844
    browser.open(f"{url}/#overview", dark=dark)
    # the document is complete, every stylesheet has its sheet (index.html asks again for one that failed and puts the copy in later) and the fonts
    # are in: the card's rows are measured for wrapping, so a measure taken before that reads a layout the user never sees
    assert wait_for(browser, "document.readyState === 'complete' && document.fonts.status === 'loaded' && [...document.querySelectorAll('link[rel=stylesheet]')].every((l) => l.sheet) && !!document.getElementById('q-strip') && getComputedStyle(document.getElementById('q-strip')).display !== 'none'", timeout=60.0)
    browser.evaluate("if (!document.getElementById('quota').classList.contains('q-open')) document.getElementById('q-strip').click(); ''")
    assert wait_for(browser, "document.getElementById('quota').classList.contains('q-open')")


def drawn(browser, url, dark=True):
    show(browser, adv(url), dark)
    assert wait_for(browser, READY), browser.evaluate(f"(document.querySelector('{CARD}') || {{}}).outerHTML || 'no card'")
    return browser.evaluate(SHOT)


def clean(got):
    assert not got["bad"], got["bad"]
    assert got["docScroll"] <= got["vw"] and got["right"] <= got["vw"]
    assert got["spendCards"] == 2   # the spend cards are the same two as ever: this card is not one of them
    for secret in (ACCOUNT, KEY_ID, "arn:", "abc111", "def222", "ghi333"):
        assert secret not in got["text"]


def key_calls(fake):
    """The reads of the key card: the bedrock lane card reads the same fake too, under the lane's own ids."""
    return [c for c in fake.calls if "abc111" in c[c.index("--metric-data-queries") + 1]]


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_connected_shows_this_week_per_model_and_one_total_each_for_the_other_periods(world, page, browser, fake, dark):   # noqa: F811
    got = drawn(browser, page(), dark)
    clean(got)
    assert "bk-card" in got["cls"] and "s-card" not in got["cls"] and "lane-bedrock-key" in got["cls"]
    assert got["pills"] == ["Bedrock key"] and got["tag"] == ["temporary"] and got["chips"] == ["active"]
    assert got["reads"] == []
    # this week: a row for each model (In, Out, Cost); the CloudWatch hour is in the week whatever day it is run
    assert got["awTitle"] == ["This week"] and got["awRange"][0].endswith(" to now")
    assert [r[:2] for r in got["awModels"]] == [["Opus 5.5", "in 3M · out 500K"], ["Sonnet 5.5", "in 1.2M · out 100K"], ["Haiku 5.5", "in 2M · out 300K"]]
    assert [r[2] for r in got["awModels"]] == ["$22.00", "$3.40", "$0.35"]
    # the other three periods: one total each (tokens in and out together, and the dollars), no model rows
    assert got["awTotals"] == [["Last week", "0 tokens", "$0.00"], ["This month", "7.1M tokens", "$25.75"], ["Last month", "0 tokens", "$0.00"]]
    assert got["names"] == ["Opus 5.5", "Sonnet 5.5", "Haiku 5.5", "Last week", "This month", "Last month"] and got["heads"] == []   # the rows of the one block, no list of today or of the month
    assert got["foot"] and got["foot"][-1].startswith("from AWS, read ")
    # today 7.1M tokens of the 10M line: the bar runs to 12M, the marker at 10/12 of it and the fill at 7.1/12, both inside the bar
    assert got["strip"] == [] and not got["warning"]   # no line names a setting
    assert "SALA_" not in got["text"]
    assert abs(got["markLeft"] - 83.3) < 0.1 and abs(got["fillWidth"] - 59.2) < 0.1 and got["markInBar"] is True
    assert len(key_calls(fake)) == 1


TIP = f"{CARD} .aw-h .exp-help"
POP = f"{CARD} .aw-h .exp-pop"


def test_the_phone_strip_chip_is_the_cards_name_alone(world, page, browser, fake):   # noqa: F811
    """The daily line is a marker, not a limit: the folded strip does not show the card's `today / line` figure; the opened card still does."""
    got = drawn(browser, page())
    chips = browser.evaluate("[...document.querySelectorAll('#q-chips .q-chip')].map((n) => n.textContent)")
    assert [c for c in chips if c.startswith("Bedrock key")] == ["Bedrock key"], chips
    assert " / 10M" in got["text"], got["text"]


def test_the_cost_tooltip_opens_on_a_tap_and_closes_on_a_second_tap_an_outside_tap_and_escape(world, page, browser, fake):   # noqa: F811
    drawn(browser, page())
    state = lambda: browser.evaluate(f"(() => {{ const b = document.querySelector('{TIP}'), p = document.querySelector('{POP}'); return [b.getAttribute('aria-expanded'), !p.hidden, p.textContent]; }})()")
    tap = lambda sel: browser.evaluate(f"document.querySelector('{sel}').click(); ''")
    assert state()[:2] == ["false", False]   # nothing opens by itself, and the words are not inline
    assert "list prices" in state()[2] and "5-minute" in state()[2]
    assert "5-minute" not in browser.evaluate(f"document.querySelector('{CARD}').innerText")
    tap(TIP)
    assert state()[:2] == ["true", True]
    tap(TIP)
    assert state()[:2] == ["false", False]
    tap(TIP)
    browser.evaluate("document.body.click(); ''")   # a tap outside
    assert state()[:2] == ["false", False]
    tap(TIP)
    browser.evaluate("document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); ''")
    assert state()[:2] == ["false", False]


def test_today_past_the_line_turns_the_bar_amber_and_the_scale_grows(world, page, browser, fake, monkeypatch):   # noqa: F811
    monkeypatch.setenv("SALA_BEDROCK_SM_DAILY_TOKENS", "5000000")
    got = drawn(browser, page())
    clean(got)
    assert got["warning"] and abs(got["fillWidth"] - 100) < 0.1 and abs(got["markLeft"] - 5 / 7.1 * 100) < 0.2


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_not_connected_says_which_setting_is_empty_and_asks_nobody(world, page, browser, fake, monkeypatch, dark):   # noqa: F811
    monkeypatch.setenv("SALA_BEDROCK_SM_CREDENTIALS_FILE", "")
    browser.fallback_face()   # the wider face a user gets with the font's server unreachable: the head still fits
    got = drawn(browser, page(), dark)
    clean(got)
    assert got["chips"] == ["active"] and got["reads"] == ["not connected"]   # the chip is the key's state
    assert got["notice"] and "not connected" in got["notice"][0].lower()
    assert any("Credential file" in s and "(empty)" in s for s in got["sets"]) and any("Profile name" in s and "(set)" in s for s in got["sets"])
    assert key_calls(fake) == [] and got["heads"] == []


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_cant_read_gives_one_plain_sentence_and_never_the_raw_error(world, page, browser, fake, dark):   # noqa: F811
    fake.fail = (254, f"An error occurred (AccessDenied): User arn:aws:iam::{ACCOUNT}:user/x is not authorized on arn:aws:bedrock:ap-northeast-2:{ACCOUNT}:application-inference-profile/abc111 {KEY_ID}")
    got = drawn(browser, page(), dark)
    clean(got)
    assert got["chips"] == ["active"] and got["reads"] == ["can't read"]
    assert got["notice"] == ["Can't read CloudWatch: access denied. The key is set, but it may not read the AWS/Bedrock metrics."]
    assert got["heads"] == []


def test_a_dormant_card_is_drawn_as_a_dormant_lane_and_asks_nobody(world, page, browser, fake, monkeypatch):
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "dormant")
    show(browser, adv(page()), True)
    drawn = f"!!document.querySelector('{CARD} .lane-chip') && !document.querySelector('#q-cards .q-pending')"
    assert wait_for(browser, drawn), \
        browser.evaluate(f"(document.querySelector('{CARD}') || {{}}).outerHTML || 'no card'")
    got = browser.evaluate(f"""(() => {{
      const card = document.querySelector('{CARD}'), all = [...document.querySelectorAll('#q-cards > .q-card')];
      return {{ chip: card.querySelector('.q-head-end .lane-chip').textContent, body: card.children.length,
        behindActive: all.slice(all.indexOf(card)).every((c) => !c.querySelector('.lane-chip-active')),
        strip: [...document.querySelectorAll('#q-chips .q-chip')].map((n) => n.textContent) }};
    }})()""")
    assert got["chip"] == "dormant" and got["body"] == 1 and got["behindActive"], got
    assert not [c for c in got["strip"] if c.startswith("Bedrock key")], got
    assert any(c.endswith(" dormant") for c in got["strip"]), got
    assert key_calls(fake) == []


def test_the_card_is_not_drawn_when_the_setting_is_off_and_nothing_is_asked(world, page, browser, fake, monkeypatch):   # noqa: F811
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "off")
    show(browser, adv(page()), True)
    assert wait_for(browser, "document.querySelectorAll('#q-cards .s-card').length === 2 && !document.querySelector('#q-cards .s-card.q-pending')")
    assert browser.evaluate(f"document.querySelectorAll('{CARD}').length") == 0
    assert key_calls(fake) == []
