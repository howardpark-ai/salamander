"""The Overview's tab row: no tab, label or count under another or under the row's Reload, on a phone and on a desktop, in English and Korean.

What a wrong answer costs: the last tab's name sits under the button, so it cannot be read, and a tap on it presses Reload.

A headless Chromium runs it when one is installed (conftest.py: `browser`), else it is skipped. Set SALA_TAB_ROW_SHOTS to a folder to leave a
screenshot of the Schedules tab at 390 px there, light and dark.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.request

import pytest

from helpers_schedules import FAKE, STUB, WAIT_ROWS
from test_credit import wait_for

pytestmark = pytest.mark.usefixtures("advanced")

SHOTS = os.environ.get("SALA_TAB_ROW_SHOTS")

# every drawn box of the row: each tab's words (and count) as the text is laid out, which can spill out of the tab's own box, and the buttons
MEASURE = r"""(() => {
  const box = (name, tab, r) => ({ name, tab, l: r.left, r: r.right, t: r.top, b: r.bottom });
  const bar = document.querySelector("#overview-pane .ov-bar"), boxes = [];
  for (const [id, n] of [["ov-n-agents", "24"], ["ov-n-schedules", "38"], ["ov-n-machines", "6"]]) document.getElementById(id).textContent = n;   // a real fleet's counts are wider than the fixture's
  for (const a of bar.querySelectorAll(".ov-tab")) {
    boxes.push(box(a.id, a.id, a.getBoundingClientRect()));
    const walk = document.createTreeWalker(a, NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode());) {
      if (!n.textContent.trim()) continue;
      const range = document.createRange(); range.selectNodeContents(n);
      for (const r of range.getClientRects()) boxes.push(box(a.id + " '" + n.textContent.trim() + "'", a.id, r));
    }
  }
  const buttons = [...bar.querySelectorAll("button")].filter((b) => b.getClientRects().length).map((b) => box(b.id, b.id, b.getBoundingClientRect()));
  const all = boxes.concat(buttons), hits = [];
  for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
    const p = all[i], q = all[j];
    if (p.tab !== q.tab && Math.min(p.r, q.r) - Math.max(p.l, q.l) > 0.5 && Math.min(p.b, q.b) - Math.max(p.t, q.t) > 0.5)
      hits.push(p.name + " x " + q.name + " by " + Math.round(Math.min(p.r, q.r) - Math.max(p.l, q.l)) + " px");
  }
  const vw = document.documentElement.clientWidth;
  return { hits, past: all.filter((p) => p.r > vw + 0.5).map((p) => p.name), buttons: buttons.map((b) => b.name),
           tabs: bar.querySelectorAll(".ov-tab").length, lang: document.documentElement.lang };
})()"""

TABS = {"sessions": None, "schedules": "sc-reload", "machines": "mc-reload", "usage": "us-reload"}


def open_schedules_tab(served, browser, lang: str, width: int, dark: bool = True) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.open(f"{served['url']}/#schedules", dark=dark)
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": width < 800})
    if not dark:
        browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "light"}]})
    browser.wait_ready()
    assert browser.evaluate(WAIT_ROWS) == len(FAKE["timers"])
    browser.evaluate("document.fonts.ready.then(() => 1)")


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [360, 390, 1280])
def test_no_tab_runs_under_another_or_under_reload(served, browser, lang, width):
    open_schedules_tab(served, browser, lang, width)
    wrong = {}
    for tab, button in TABS.items():
        browser.evaluate(f"document.querySelector('#ov-tab-{tab}').click(); ''")
        assert wait_for(browser, f"document.querySelector('#overview-pane').dataset.tab === '{tab}'")
        m = browser.evaluate(MEASURE)
        assert m["lang"] == lang and m["tabs"] == 4 and m["buttons"] == ([button] if button else []), m
        if m["hits"] or m["past"]:
            wrong[tab] = m["hits"] + m["past"]
    assert not wrong, f"{lang} at {width} px: {wrong}"


@pytest.mark.skipif(not SHOTS, reason="screenshots only when SALA_TAB_ROW_SHOTS names a folder")
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("dark", [False, True])
def test_screenshot(served, browser, lang, dark):
    open_schedules_tab(served, browser, lang, 390, dark=dark)
    os.makedirs(SHOTS, exist_ok=True)
    with open(os.path.join(SHOTS, f"tabs-390-{'dark' if dark else 'light'}-{lang}.png"), "wb") as f:
        f.write(base64.b64decode(browser.send("Page.captureScreenshot", {"format": "png"})["data"]))
