"""A row of the "In progress" list is a status card: a mark of the row's state before the row, the title with how long ago at the end of its line, and under
the title the state word (a headless Chromium; skipped where none is installed, GitHub CI runs it).

At 320, 360 and 390 px, in English and Korean, in the light and the dark scheme, for a Working, a Reply-ready and an Arrived
row, each with a long title (the Reply-ready one with the reply's first words):
  - the row has a state mark (an svg of 16 px) that comes before the title in the row and stands left of it, inside the row, one mark per state;
  - the time sits at the end of the title's line: right of the title, level with it, ending at the row's right edge;
  - the state word is under the title's line, at the title's start, and the reply's first words are on a line of their own under it;
  - the drawn text of the mark, title, time, state word and reply words are pairwise apart (1 px of tolerance), each inside its row, none cut off (the title and the reply words end in an ellipsis where too long);
  - the row is at least 56 px high and the page has no sideways scroll.
The boxes it reads are printed (pytest -s). All names are invented."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_strip_ui import open_v3

TOL = 1.0
HOUR = 3600

# a long title and a reply's first words, in Korean (as escapes: the file holds no Hangul)
KO_TITLE = "".join(chr(c) for c in (0xD14C, 0xC2A4, 0xD2B8, 0xB97C, 0x20, 0xC0E4, 0xB529, 0xD574, 0x20, 0xB7EC, 0xB108, 0xB97C, 0x20, 0xB354, 0x20, 0xB9CE, 0xC774, 0x20, 0xC368, 0xC11C)) + " " + "CI " * 6
KO_NOTE = "".join(chr(c) for c in (0xC0E4, 0xB4DC, 0x20, 0xC2E4, 0xD328, 0xB294, 0x20, 0xC624, 0xB798, 0xB41C, 0x20, 0xD14C, 0xC2A4, 0xD2B8, 0x20, 0xB54C, 0xBB38, 0xC774, 0xC5C8, 0xC74C))
EN_TITLE = "Shard the tests so the runner is used more and the whole CI time shrinks"
EN_NOTE = "The shard failure was an old test from an earlier change"

# the drawn text of each part of a row (a range over the node's text, so a box that is narrower than its text is caught)
MEASURE = r"""(() => {
  const ink = (n) => { const g = document.createRange(); g.selectNodeContents(n); const b = g.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom }; };
  const box = (n) => { const b = n.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom }; };
  const shown = (n) => n.getClientRects().length > 0;
  return [...document.querySelectorAll('#chat-strip-onit-panel .back-row')].map((row) => {
    const parts = [], mark = row.querySelector('.back-mark'), title = row.querySelector('.v3-title, .wait-title, .wait-link');
    const add = (name, n, whole) => { if (n && shown(n) && n.textContent.trim()) parts.push({ name, ...(whole ? box(n) : ink(n)), cut: n.scrollWidth - n.clientWidth }); };
    if (mark && shown(mark)) parts.push({ name: 'mark', ...box(mark), cut: 0 });
    add('title', title, true);   // the box: its text is cut with an ellipsis, so the range over it runs on past it
    add('ago', row.querySelector('.v3-ago'));
    add('state', row.querySelector('.back-state'));
    add('note', row.querySelector('.back-head'), true);
    const rb = box(row), cs = getComputedStyle(row);
    return {
      cls: row.className, row: rb, parts, titleBox: box(title),
      mark: mark && { svg: !!mark.querySelector('svg'), w: mark.getBoundingClientRect().width, h: mark.getBoundingClientRect().height, kind: mark.className, markup: mark.innerHTML,
                      before: !!(mark.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING) },
      barLeft: cs.borderLeftWidth, scrollW: document.documentElement.scrollWidth, innerW: innerWidth,
    };
  });
})()"""


def motion(now: int, title: str, note: str) -> list[dict]:
    def row(n: int, **over) -> dict:
        return {"text": title, "sent": now - 19 * HOUR - n, **over}

    return [row(1, state="working"), row(2, state="answer-ready", answer="u-ready", reply_head=note), row(3, state="arrived")]


def overlaps(a: dict, b: dict) -> bool:
    return a["l"] < b["r"] - TOL and b["l"] < a["r"] - TOL and a["t"] < b["b"] - TOL and b["t"] < a["b"] - TOL


def part(r: dict, name: str) -> dict | None:
    return next((w for w in r["parts"] if w["name"] == name), None)


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("width", [320, 360, 390])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_a_row_is_a_status_card(served, browser, monkeypatch, lang, width, dark):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()
    title, note = (KO_TITLE, KO_NOTE) if lang == "ko" else (EN_TITLE, EN_NOTE)
    open_v3(browser, served, monkeypatch, (width, 844), dark=dark, doc=api_chat(waiting=[], motion=motion(int(time.time()), title, note)))
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 3", 10.0)
    time.sleep(0.5)
    rows = browser.evaluate(MEASURE)
    assert len(rows) == 3, rows
    marks = set()
    for r in rows:
        tag = f"{lang} {width}px {'dark' if dark else 'light'} {r['cls']}"
        assert r["scrollW"] <= r["innerW"], ("the page is wider than the window", r)
        # the mark: an svg of 16 px, before the title in the row, left of it, one kind per state
        m = r["mark"]
        assert m and m["svg"] and abs(m["w"] - 16) <= TOL and abs(m["h"] - 16) <= TOL, ("the row has no 16 px state mark", r)
        assert m["before"], ("the mark does not come before the title", r)
        marks.add(m["markup"])
        mk, ti, ago, state, nt = (part(r, n) for n in ("mark", "title", "ago", "state", "note"))
        assert mk and ti and ago and state, ("a part of the card is not drawn", r)
        assert mk["r"] <= ti["l"] + TOL, ("the mark is not left of the title", r)
        # the time is at the end of the title's line: right of the title, level with it, at the row's right end
        assert ago["l"] >= ti["r"] - TOL, ("the time is not after the title", r)
        assert ago["t"] < ti["b"] - TOL and ago["b"] > ti["t"] + TOL, ("the time is not on the title's line", r)
        assert r["row"]["r"] - 24 <= ago["r"] <= r["row"]["r"], ("the time is not at the row's right end", r)
        # the state word, then the reply's first words, under the title's line; the state word under the title's start
        assert state["t"] >= ti["b"] - TOL, ("the state word is not under the title", r)
        assert abs(state["l"] - ti["l"]) <= TOL, ("the state word is not under the title's start", r)
        if nt:
            assert nt["t"] >= state["b"] - TOL and abs(nt["l"] - ti["l"]) <= TOL, ("the reply words are not under the state word, at the title's start", r)
        for i, a in enumerate(r["parts"]):
            assert a["cut"] <= TOL or a["name"] in ("title", "note"), ("a word is cut off", a, r)
            assert a["l"] >= r["row"]["l"] - TOL and a["r"] <= r["row"]["r"] + TOL, ("a part is outside its row", a, r)
            for b in r["parts"][i + 1:]:
                assert not overlaps(a, b), ("two parts are drawn over each other", a, b, r)
        assert r["row"]["b"] - r["row"]["t"] >= 56 - TOL, ("the row is lower than 56 px", r)
        print("CARD", tag, "row", round(r["row"]["r"] - r["row"]["l"]), "x", round(r["row"]["b"] - r["row"]["t"]), "title", round(ti["r"] - ti["l"]), "ago", round(ago["r"] - ago["l"]),
              "state", round(state["r"] - state["l"]), "mark", round(m["w"]), "x", round(m["h"]))
    assert len(marks) == 3, ("each state has its own mark", marks)
