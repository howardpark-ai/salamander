"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
from datetime import datetime, timedelta, timezone

from helpers_no_stream import NO_STREAM
from helpers_lane_dormant import FRI
from test_credit import wait_for

WIDTHS = [390, 760, 1024, 1280, 1400, 1600, 1920]


def reset(days: float, hour_utc: int = 8, minute: int = 58) -> str:
    """An ISO time `days` from now at hour_utc:minute UTC (12:58 PM +04 at 08:58: the widest "Resets …" text)."""
    d = (datetime.now(timezone.utc) + timedelta(days=days)).replace(hour=hour_utc, minute=minute, second=0, microsecond=0)
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")

# The widest reset text the page can say, pinned: a reset more than a week out reads "Resets <weekday> <month> <day> <time>", and
# the widest of each part, measured in the headless browser's face (DejaVu Sans, the widest fallback seen here), is Wed, May, 30
# and 10:44 AM: 161.3 px at 12 px, which the label column (sessions.css, .q-row: 164px) is sized to fit. The date is a fixed one
# (Wed May 30th 2035, 10:44 AM +04), far enough out to take the date form on any day this test runs before May 23rd 2035, so the
# text does not move with today's date (it was "now + 8 days", which read a different date every week).
WIDEST_RESET = "2035-05-30T06:44:00Z"

# the three limits of a Max login, the widest reset texts ("Resets Wed 12:58 PM", and past a week the pinned WIDEST_TEXT)
FULL = {"limits": [
    {"kind": "session", "percent": 100, "severity": "bad", "resets_at": reset(0.2)},
    {"kind": "weekly_all", "percent": 64.5, "severity": "warning", "resets_at": reset(3)},
    {"kind": "weekly_scoped", "percent": 30, "severity": "normal", "resets_at": WIDEST_RESET,
     "scope": {"model": {"display_name": "Fable"}}},
    {"kind": "weekly_scoped", "percent": 5, "severity": "normal", "resets_at": reset(5),
     "scope": {"model": {"display_name": "Sonnet"}}},
]}

# one measurement of a card: every text the card shows, on one line and not cut; the head on one row
MEASURE = r"""(sel) => {
  // a text is on one line when every client rect of its text nodes (not of boxes around them) has the same top
  const oneLine = (el) => { const rects = []; const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) { if (!n.textContent.trim()) continue; const r = document.createRange(); r.selectNodeContents(n);
      rects.push(...[...r.getClientRects()].filter((x) => x.width > 0)); }
    return rects.length === 0 || rects.every((x) => Math.abs(x.top - rects[0].top) < 3); };
  const out = [];
  for (const card of document.querySelectorAll(sel)) {
    const cr = card.getBoundingClientRect(), bad = [], name = (card.querySelector(".sp-pill") || card).textContent.trim();
    const check = (el, what) => {
      if (!oneLine(el)) bad.push(what + " wraps: " + el.textContent.trim());
      // an element that clips (ellipsis) must not be clipping anything
      if (getComputedStyle(el).overflow !== "visible" && el.scrollWidth > el.clientWidth + 1) bad.push(what + " is cut: " + el.textContent.trim());
      const r = el.getBoundingClientRect();
      if (r.right > cr.right - 0.5 || r.left < cr.left - 0.5) bad.push(what + " leaves the card: " + el.textContent.trim());
    };
    for (const el of card.querySelectorAll(".q-head > :not(.q-head-end), .lane-chip, .q-details, .c-bill, .c-updated, .q-name, .q-reset, .q-pct, .c-k, .c-v")) {
      if (el.matches(".q-plan")) { if (!oneLine(el)) bad.push(el.className + " wraps"); continue; }   // the plan name may give way with an ellipsis
      check(el, el.className.split(" ")[0]);
    }
    // every card ends with its "updated 7 min ago" line: one line, uncut, the card's last child
    if (!card.lastElementChild || !card.lastElementChild.matches(".c-updated")) bad.push("the card does not end with its updated line");
    const head = card.querySelector(".q-head");
    if (head) {
      const hr = head.getBoundingClientRect(), kids = [...head.children].map((k) => k.getBoundingClientRect());
      if (!kids.every((k) => Math.abs((k.top + k.bottom) / 2 - (kids[0].top + kids[0].bottom) / 2) < 3)) bad.push("the head is on more than one row");
      if (kids.some((k) => k.right > hr.right + 1 || k.left < hr.left - 1)) bad.push("a head child leaves the head");
      if (hr.height > 24) bad.push("the head is " + hr.height + "px high");
    }
    for (const row of card.querySelectorAll(".q-row")) {
      const rr = row.getBoundingClientRect();
      for (const k of row.querySelectorAll(".q-name, .q-reset, .q-pct, .q-bar")) if (k.getBoundingClientRect().right > rr.right + 1) bad.push("a row overflows");
      if (row.querySelector(".q-bar").getBoundingClientRect().width < 40) bad.push("the bar is narrower than 40px");
    }
    const plan = card.querySelector(".q-plan");
    out.push({ name, w: Math.round(cr.width), right: Math.round(cr.right), top: Math.round(cr.top), bad,
               planCut: !!plan && plan.scrollWidth > plan.clientWidth + 1 });
  }
  return { cards: out, docScroll: document.documentElement.scrollWidth, vw: document.documentElement.clientWidth };
}"""


def viewport(browser, width: int) -> None:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False})
    assert wait_for(browser, f"document.documentElement.clientWidth === {width}")


def unfold(browser, width: int) -> None:
    """A phone folds the Overview's lane cards into one chip strip; a tap on it opens the grid these checks measure."""
    if width <= 760:
        assert wait_for(browser, "document.readyState !== 'loading' && !!document.getElementById('q-strip') && getComputedStyle(document.getElementById('q-strip')).display !== 'none'")
        browser.evaluate("if (!document.getElementById('quota').classList.contains('q-open')) document.getElementById('q-strip').click(); ''")
        assert wait_for(browser, "document.getElementById('quota').classList.contains('q-open')")


def measure(browser, sel: str) -> dict:
    return browser.evaluate(f"({MEASURE})({json.dumps(sel)})")


def report(got: dict, width: int) -> None:
    assert got["cards"], "no card was measured"
    assert got["docScroll"] <= got["vw"], (width, "the page scrolls sideways", got)
    for c in got["cards"]:
        assert not c["bad"], (width, c)
        assert c["right"] <= width, (width, c)


# answers that stretch every part of a card, served in place of api/quota and api/credit by a stub of fetch installed before
# the page loads: a stale answer ("as of 5 hours ago" as the last line), a saved answer with a failed check, a lane with no sign-in (the Not
# configured chip), a dormant lane with a hand-set reason, and a spend card with an estimate, "as of" and the widest figures
def extreme_stub(credit: dict) -> str:
    def iso(days):
        return int((datetime.now(timezone.utc) + timedelta(days=days)).timestamp() * 1000)

    old = int((datetime.now(timezone.utc) - timedelta(hours=5)).timestamp() * 1000)
    lim = lambda label, pct, d, sev="normal": {"label": label, "percent": pct, "severity": sev,  # noqa: E731
                                              "resetsAt": d if isinstance(d, str) else
                                              datetime.fromtimestamp(iso(d) / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    limits = [lim("Current session", 100, 0.2, "bad"), lim("This week", 64.5, 3, "warning"), lim("Fable this week", 30, WIDEST_RESET), lim("Sonnet this week", 7, 5)]
    quota = {"lanes": [
        {"lane": "subscription-1", "plan": "Max (20x)", "limits": limits, "fetchedAt": old},
        {"lane": "subscription-2", "plan": "Team", "limits": limits[:2], "error": "x", "errorKind": "rate_limited", "fetchedAt": old},
        {"lane": "bedrock", "plan": "Enterprise (20x)", "error": "no sign-in on this lane"},
        {"lane": "aws-platform", "plan": "Enterprise (20x)", "dormant": {"reason": "Usage check refused (Alex, Tue Jan 6th)", "since": FRI}},
    ]}
    return NO_STREAM + """(() => { const real = window.fetch.bind(window);
      const answer = (o) => Promise.resolve(new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } }));
      window.fetch = (url, opts) => String(url).startsWith("api/quota") ? answer(%s) : String(url).startsWith("api/credit") ? answer(%s) : real(url, opts);
    })();""" % (json.dumps(quota), json.dumps(credit))

CREDITS = {
    "figures": {"lane": "api", "todayUsd": 1234.56, "monthUsd": 98765.43, "estimatedFrom": "2026-10-23T01:00:00Z", "monthEstimatedUsd": 12,
                "usageThrough": "2026-10-23T05:00:00Z", "unpriced": [], "fetchedAt": int(datetime.now().timestamp() * 1000) - 2 * 3600 * 1000},
    "dormant": {"lane": "api", "dormant": {"reason": "No credit on the API key (Alex, Tue Jan 6th)", "since": FRI}},
}
