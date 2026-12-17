"""The first line of a row of the "In progress" list: the item's number, the state word and how long ago are each drawn whole, and none over another (a headless
Chromium; skipped where none is installed, GitHub CI runs it).

A row of a board item that was asked long before its last progress says both times ("asked {asked} \u00b7 last progress {time}"), which in Korean is the longest
line a row has. At 320, 360 and 390 px, in English and Korean, for a Working, an Answered-still-working, a Reply-ready, an Arrived and a Stuck row, each with a
long title and a progress note:
  - the drawn text of the number, the how-long-ago and the state word are pairwise apart (1 px of tolerance) and each is inside its row;
  - none of those words is cut off (its drawn text is as wide as its box says it needs);
  - the title's line is below the first line (the number and how long ago) and the note below the title; the state word is at the end of the title's line, the title
    (cut with an ellipsis) ending before it.
All names are invented."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import ONIT_TAB, click
from helpers_chat_session_view_ui import api_chat
from helpers_v3_strip_ui import open_v3

TOL = 1.0
HOUR = 3600

# a long title and a note, in Korean (as escapes: the file holds no Hangul)
KO_TITLE = "".join(chr(c) for c in (0xD14C, 0xC2A4, 0xD2B8, 0xB97C, 0x20, 0xC0E4, 0xB529, 0xD574, 0x20, 0xB7EC, 0xB108, 0xB97C, 0x20, 0xB354, 0x20, 0xB9CE, 0xC774, 0x20, 0xC368, 0xC11C)) + " " + "CI " * 6
KO_NOTE = "".join(chr(c) for c in (0xC0E4, 0xB4DC, 0x20, 0xC2E4, 0xD328, 0xB294, 0x20, 0xC624, 0xB798, 0xB41C, 0x20, 0xD14C, 0xC2A4, 0xD2B8, 0x20, 0xB54C, 0xBB38, 0xC774, 0xC5C8, 0xC74C))
EN_TITLE = "Shard the tests so the runner is used more and the whole CI time shrinks"
EN_NOTE = "The shard failure was an old test from an earlier change"

# the first line's words: the drawn text of each (a range over the node's text, so a box that is narrower than its text is caught)
MEASURE = r"""(() => {
  const ink = (n) => { const g = document.createRange(); g.selectNodeContents(n); const b = g.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom }; };
  const shown = (n) => n.getClientRects().length > 0;
  return [...document.querySelectorAll('#chat-strip-onit-panel .back-row')].map((row) => {
    const rb = row.getBoundingClientRect(), words = [];
    for (const [name, sel] of [['id', '.wait-id'], ['new', '.new'], ['since', '.wait-meta > span'], ['ago', '.v3-ago'], ['state', '.back-state']]) {
      for (const n of row.querySelectorAll(sel)) {
        if (!shown(n) || !n.textContent.trim()) continue;
        words.push({ name, ...ink(n), cut: n.scrollWidth - n.clientWidth });
      }
    }
    const title = row.querySelector('.v3-title, .wait-title, .wait-link'), head = row.querySelector('.back-head');
    const tb = title.getBoundingClientRect();
    words.push({ name: 'title', l: tb.left, r: tb.right, t: tb.top, b: tb.bottom, cut: 0 });   // the title's own box: it is cut with an ellipsis, so only its box is held apart
    return { state: row.querySelector('.back-state').className, row: { l: rb.left, r: rb.right, t: rb.top, b: rb.bottom },
             words, title: title && ink(title).t, head: head && ink(head).t, scrollW: document.documentElement.scrollWidth, innerW: innerWidth };
  });
})()"""


def motion(now: int, title: str, note: str) -> list[dict]:
    asked, last = now - 19 * HOUR, now - 1800

    def row(n: int, **over) -> dict:
        return {"text": title, "sent": asked, "at": last, "progress": note, "item": {"id": f"demo-board-dev#{1300 + n}", "url": f"https://example.com/moves/{n}"}, **over}

    return [row(1, state="working"), row(2, state="working", replied=True), row(3, state="answer-ready", reply_head=note),
            row(4, state="arrived"), row(5, state="stuck")]


def overlaps(a: dict, b: dict) -> bool:
    return a["l"] < b["r"] - TOL and b["l"] < a["r"] - TOL and a["t"] < b["b"] - TOL and b["t"] < a["b"] - TOL


@pytest.mark.parametrize("width", [320, 360, 390])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_first_line_of_a_row_is_drawn_whole_and_apart(served, browser, monkeypatch, lang, width):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()
    title, note = (KO_TITLE, KO_NOTE) if lang == "ko" else (EN_TITLE, EN_NOTE)
    open_v3(browser, served, monkeypatch, (width, 844), dark=True, doc=api_chat(waiting=[], motion=motion(int(time.time()), title, note)))
    click(browser, ONIT_TAB)
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 5", 10.0)
    time.sleep(0.5)
    rows = browser.evaluate(MEASURE)
    assert len(rows) == 5, rows
    for r in rows:
        assert r["scrollW"] <= r["innerW"], ("the page is wider than the window", r)
        names = [w["name"] for w in r["words"]]
        assert "id" in names and "state" in names, ("a word of the first line is not drawn", r)
        for i, a in enumerate(r["words"]):
            assert a["cut"] <= TOL, ("a word is cut off", a, r)
            assert a["l"] >= r["row"]["l"] - TOL and a["r"] <= r["row"]["r"] + TOL, ("a word is outside its row", a, r)
            for b in r["words"][i + 1:]:
                assert not overlaps(a, b), ("two words are drawn over each other", a, b, r)
        first = max(w["b"] for w in r["words"] if w["name"] in ("id", "new", "ago", "since"))
        assert r["title"] is not None and r["title"] >= first - TOL, ("the title is not under the first line", r)
        if r["head"] is not None:
            assert r["head"] >= r["title"] - TOL, ("the note is not under the title", r)
