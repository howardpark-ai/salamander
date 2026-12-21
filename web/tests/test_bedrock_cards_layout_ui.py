"""The two Bedrock cards on the Overview (the bedrock lane card and the temporary key card) keep their layout at a PC's width and a phone's, in English and
in Korean, with figures as large as a busy week gives (headless Chromium, skipped when none is installed).

The server's side is real and CloudWatch is a fake. Per card and per width: nothing a card draws leaves the card, no two text cells overlap (a cell's text counts
as far as it is visible: a name cut with an ellipsis is the box it is cut to), each date range is one line, and no setting's name (an UPPER_SNAKE_CASE word) is
on the card, in its tooltips either. With SALA_SHOTS_DIR set, a picture of each card at each width is written there.
"""

from __future__ import annotations

import base64
import os

import pytest

from helpers_lane_dormant import adv, page, world  # noqa: F401  (fixtures: the app, its page)
from test_bedrockcard_ui import fake  # noqa: F401  (fixture: a fake CloudWatch and the credential settings)
from test_credit import wait_for

LANE = "#q-cards .s-card.lane-bedrock"
KEY = "#q-cards .bk-card"
CARDS = {"lane": LANE, "key": KEY}
SETTLED = ("!!document.querySelector('%(c)s') && !document.querySelector('%(c)s.q-pending') && !!document.querySelector('%(c)s .lane-chip:not(.lane-chip-pending)')"
           " && !!document.querySelector('%(c)s .aw-counts')")
ENV_WORD = r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b"

MEASURE = """((sel) => { const c = document.querySelector(sel); c.scrollIntoView({ block: 'start' }); const cr = c.getBoundingClientRect(), bad = [];
  const inPop = (n) => !!(n.parentElement && n.parentElement.closest('.exp-pop'));
  const hit = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
  for (const el of c.querySelectorAll('*')) {   // nothing a card draws leaves the card
    if (el.closest('.exp-pop') || el.hidden) continue;
    const r = el.getBoundingClientRect(); if (!r.width && !r.height) continue;
    if (r.left < cr.left - 0.5 || r.right > cr.right + 0.5) bad.push('leaves the card: ' + el.className + ' ' + el.textContent.trim().slice(0, 30));
  }
  const cells = [];   // the text as it is seen: a text node's boxes, cut to the box of any ancestor that clips
  const w = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    if (!n.textContent.trim() || inPop(n)) continue;
    const rg = document.createRange(); rg.selectNodeContents(n);
    for (const raw of rg.getClientRects()) {
      if (raw.width < 1) continue;
      let r = { left: raw.left, right: raw.right, top: raw.top, bottom: raw.bottom };
      for (let a = n.parentElement; a && a !== c.parentElement; a = a.parentElement) {
        if (getComputedStyle(a).overflowX === 'visible') continue;
        const b = a.getBoundingClientRect();
        r = { left: Math.max(r.left, b.left), right: Math.min(r.right, b.right), top: r.top, bottom: r.bottom };
      }
      if (r.right - r.left > 1) cells.push({ r, t: n.textContent.trim(), el: n.parentElement });
    }
  }
  for (let i = 0; i < cells.length; i++) for (let j = i + 1; j < cells.length; j++)
    if (cells[i].el !== cells[j].el && hit(cells[i].r, cells[j].r)) bad.push('overlap: "' + cells[i].t + '" and "' + cells[j].t + '"');
  const ranges = [...c.querySelectorAll('.aw-range, .aw-sub')].map((el) => { const lh = parseFloat(getComputedStyle(el).lineHeight) || parseFloat(getComputedStyle(el).fontSize) * 1.3;
    return { text: el.textContent.trim(), h: el.getBoundingClientRect().height, lh }; });
  const r0 = c.getBoundingClientRect();
  return { bad, ranges, text: c.textContent, vw: document.documentElement.clientWidth, doc: document.documentElement.scrollWidth,
    box: { x: r0.left + scrollX, y: r0.top + scrollY, width: r0.width, height: r0.height } }; })(%s)"""


def shoot(browser, got, name):
    out = os.environ.get("SALA_SHOTS_DIR")
    if not out:
        return
    os.makedirs(out, exist_ok=True)
    b = got["box"]
    png = browser.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False,
                                                  "clip": {"x": max(b["x"] - 8, 0), "y": max(b["y"] - 8, 0), "width": b["width"] + 16, "height": b["height"] + 16, "scale": 1}})["data"]
    with open(os.path.join(out, name), "wb") as f:
        f.write(base64.b64decode(png))


def put_prefs(url, **prefs):
    import json
    import urllib.request
    req = urllib.request.Request(url + "/api/prefs", data=json.dumps(prefs).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def open_overview(browser, url, width, dark):
    browser.width, browser.height = width, 1100
    browser.open(f"{url}/#sessions", dark=dark)
    assert wait_for(browser, "document.readyState !== 'loading' && !!document.getElementById('quota')")
    browser.evaluate("(() => { const s = document.getElementById('q-strip'); if (s && getComputedStyle(s).display !== 'none' && !document.getElementById('quota').classList.contains('q-open')) s.click(); })(); ''")
    for c in CARDS.values():
        assert wait_for(browser, SETTLED % {"c": c}), browser.evaluate(f"(document.querySelector('{c}') || {{}}).outerHTML || 'no card'")


@pytest.fixture
def busy_week(fake, monkeypatch):   # noqa: F811
    """A busy week: tens of millions of tokens in, so a figure is as wide as it gets (24.2M in English, in the Korean unit of ten thousand in Korean)."""
    from test_bedrockcard_ui import this_hour
    h = this_hour()
    # the key card also has a profile named for no model (shown by its own long name, with "no price")
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", "opus=abc111,sonnet=def222,haiku=ghi333,examplegatewayprofilelongname=jkl444")
    fake.series = {"i3": [(h, 5_000_000)], "o3": [(h, 400_000)], "i0": [(h, 24_210_000)], "o0": [(h, 2_107_000)], "i1": [(h, 12_345_000)], "o1": [(h, 1_100_000)], "i2": [(h, 9_876_000)], "o2": [(h, 3_000_000)]}
    return fake


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("which", ["lane", "key"])
def test_bedrock_card_layout_holds(world, page, browser, busy_week, which, width, lang):   # noqa: F811
    url = adv(page())
    put_prefs(url, lang=lang)
    open_overview(browser, url, width, dark=False)
    got = browser.evaluate(MEASURE % repr(CARDS[which]).replace("'", '"'))
    shoot(browser, got, f"{which}-{width}-{lang}.png")
    assert not got["bad"], got["bad"]
    assert got["doc"] <= got["vw"]
    assert len(got["ranges"]) >= 4, got["ranges"]   # this week's range and the three totals' (last week, this month, last month)
    for r in got["ranges"]:
        assert r["h"] < r["lh"] * 1.5, f"a date range is on more than one line: {r}"
    import re
    assert not re.findall(ENV_WORD, got["text"]), re.findall(ENV_WORD, got["text"])
