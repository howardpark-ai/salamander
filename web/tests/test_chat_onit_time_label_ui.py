"""The time a row of the "In progress" list shows on hover says what it is the time of (a headless Chromium; skipped where none is installed, GitHub CI runs it).

For a board item's row with a last progress, one with only the time it was asked, one with both (asked older), a request's row with the time it was sent and a
request's row with only the time its line was set, in English and Korean, at 320, 360 and 390 px:
  - the row's hover text and the hover text of the short time at the end of the title line carry the words, then the exact time:
    "last progress T", "asked T", "asked T . last progress T", "asked T", "since T" (the Korean pages the same in Korean);
  - a touch long-press on the row shows the same words and time as its exact line;
  - the short time ("5m") and the row words are not changed;
  - inside the wait (the long-press line open), the row, the title and the short time do not overlap and the page has no sideways scroll.
All names are invented."""

from __future__ import annotations

import json
import re
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import ONIT_TAB, click
from helpers_chat_session_view_ui import api_chat
from helpers_v3_strip_ui import open_v3

TOL = 1.0
HOUR = 3600
# the exact time in the page's zone: the clock, the date first on another day, then the zone's label
T = r"(?:\S+ \S+ \S+ )?\d\d:\d\d [A-Za-z0-9+:-]+"


def cp(*codes: int) -> str:
    return "".join(chr(c) for c in codes)


ASKED_KO = cp(0xC694, 0xCCAD)
LAST_KO = cp(0xB9C8, 0xC9C0, 0xB9C9, 0x20, 0xC9C4, 0xD589)
SINCE_KO = cp(0xBD80, 0xD130)

# title -> the pattern its hover text must match, in each language
EXPECT = {
    "lp": {"en": rf"last progress {T}", "ko": rf"{LAST_KO} {T}"},
    "asked": {"en": rf"asked {T}", "ko": rf"{ASKED_KO} {T}"},
    "both": {"en": rf"asked {T} \u00b7 last progress {T}", "ko": rf"{ASKED_KO} {T} \u00b7 {LAST_KO} {T}"},
    "request": {"en": rf"asked {T}", "ko": rf"{ASKED_KO} {T}"},
    "since": {"en": rf"since {T}", "ko": rf"{T}{SINCE_KO}"},
}


def motion(now: int) -> list[dict]:
    asked, last = now - 19 * HOUR, now - 1800

    def item(name: str, n: int, **times) -> dict:
        return {"text": f"Row {name}", "state": "working", "item": {"id": f"demo-board-dev#{1400 + n}", "url": f"https://example.com/moves/{n}"}, **times}

    return [item("lp", 1, at=last), item("asked", 2, sent=asked), item("both", 3, sent=asked, at=last),
            {"text": "Row request", "state": "working", "sent": asked}, {"text": "Row since", "state": "working", "at": last}]


# per row: the row's hover text, the short time's hover text and text, the exact line after a touch long-press, and the boxes
READ = r"""(async () => {
  const box = (n) => { const b = n.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom }; };
  const rows = [...document.querySelectorAll('#chat-strip-onit-panel .back-row')];
  const out = {};
  for (const row of rows) {
    const title = row.querySelector('.v3-title, .wait-title, .wait-link'), key = title.textContent.replace('Row ', '').trim();
    const ago = row.querySelector('.v3-ago');
    const before = { tip: row.title, agoTip: ago.title, agoText: ago.textContent, aria: ago.getAttribute('aria-label') };
    row.dispatchEvent(new PointerEvent('pointerdown', { pointerType: 'touch', bubbles: true }));
    await new Promise((r) => setTimeout(r, 700));
    row.dispatchEvent(new PointerEvent('pointerup', { pointerType: 'touch', bubbles: true }));
    const exact = row.querySelector('.wait-exact');
    out[key] = { ...before, exact: exact ? exact.textContent : null, open: row.classList.contains('show-exact'),
                 row: box(row), title: box(title), ago: box(ago), titleCut: title.scrollWidth - title.clientWidth };
  }
  return { rows: out, scrollW: document.documentElement.scrollWidth, innerW: innerWidth };
})()"""


def overlaps(a: dict, b: dict) -> bool:
    return a["l"] < b["r"] - TOL and b["l"] < a["r"] - TOL and a["t"] < b["b"] - TOL and b["t"] < a["b"] - TOL


@pytest.mark.parametrize("width", [320, 360, 390])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_hover_time_of_a_row_says_what_it_is_the_time_of(served, browser, monkeypatch, lang, width):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()
    open_v3(browser, served, monkeypatch, (width, 844), doc=api_chat(waiting=[], motion=motion(int(time.time()))))
    click(browser, ONIT_TAB)
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 5", 10.0)
    time.sleep(0.5)
    got = browser.evaluate(READ)
    rows = got["rows"]
    assert sorted(rows) == sorted(EXPECT), rows
    assert got["scrollW"] <= got["innerW"], ("the page is wider than the window", got)
    for key, pattern in ((k, v[lang]) for k, v in EXPECT.items()):
        r = rows[key]
        for what in ("tip", "agoTip", "exact"):
            assert r[what] is not None and re.fullmatch(pattern, r[what]), (key, what, lang, r[what], pattern)
        assert r["aria"] is None or re.fullmatch(pattern, r["aria"]), (key, "aria", r["aria"])
        # the short time is as it was: a count and a unit, no label words
        assert re.fullmatch(r"\S+( \S+)*", r["agoText"]) and not re.search(r"\d\d:\d\d", r["agoText"]), (key, r["agoText"])
        assert r["open"], ("the long-press did not open the exact line", key, r)
        # inside the wait, long-press line open: the row holds the title and the short time, which are apart
        assert not overlaps(r["title"], r["ago"]), ("the title and the short time overlap", key, r)
        for part in ("title", "ago"):
            assert r[part]["l"] >= r["row"]["l"] - TOL and r[part]["r"] <= r["row"]["r"] + TOL, ("a part is outside its row", key, part, r)
    again = browser.evaluate("({ scrollW: document.documentElement.scrollWidth, innerW: innerWidth })")
    assert again["scrollW"] <= again["innerW"], ("the page scrolls sideways with the long-press line open", again)
