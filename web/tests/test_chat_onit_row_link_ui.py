"""The rows of the "In progress" list carry clean titles (a headless Chromium; skipped where none is installed, GitHub CI runs it).

At 320, 360, 390 px and on a desktop, in English and Korean:
  - no title shows an attachment or paste mark ("[Image #7]", "[Pasted text #1 +5 lines]", ...), and the spaces they leave are gone;
  - a row whose words are only marks says "Request" (Korean: its word);
  - the title stays on one line (cut with an ellipsis) and the page has no sideways scroll.
All names are invented."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_strip_ui import open_v3

UNTITLED = {"en": "Request", "ko": "".join(chr(c) for c in (0xC694, 0xCCAD))}


def motion(now: int) -> list[dict]:
    return [
        {"text": "[Image #7] [Image #8] demo-a#12 text of the request that goes on for a good while longer than any row can hold", "state": "working", "sent": now - 300},
        {"text": "[Image #9] [Pasted text #1 +5 lines] [Pasted image]", "state": "working", "sent": now - 200},
        {"text": "a [Pasted text] b [Image]c", "state": "working", "sent": now - 100},
    ]


READ = r"""(() => {
  const out = [...document.querySelectorAll('#chat-strip-onit-panel .back-row')].map((row) => {
    const title = row.querySelector('.wait-title, .wait-link');
    return { title: title.textContent, titleH: title.getBoundingClientRect().height, lh: parseFloat(getComputedStyle(title).lineHeight) || 20 };
  });
  return { rows: out, scrollW: document.documentElement.scrollWidth, innerW: innerWidth };
})()"""


def put_lang(served, lang: str) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()


def show(browser, served, monkeypatch, lang: str, size: tuple[int, int]) -> dict:
    put_lang(served, lang)
    open_v3(browser, served, monkeypatch, size, doc=api_chat(waiting=[], motion=motion(int(time.time()))))
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 3", 10.0)
    time.sleep(0.5)
    return browser.evaluate(READ)


SIZES = [(320, 700), (360, 740), (390, 844), (1280, 900)]


@pytest.mark.parametrize("size", SIZES, ids=[str(s[0]) for s in SIZES])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_titles_are_clean(served, browser, monkeypatch, lang, size):
    got = show(browser, served, monkeypatch, lang, size)
    rows = got["rows"]
    assert got["scrollW"] <= got["innerW"], ("the page is wider than the window", got)
    titles = [r["title"] for r in rows]
    for t in titles:
        assert "[" not in t and "Pasted" not in t and "  " not in t and t == t.strip(), titles
    assert titles[0].startswith("demo-a#12 text of the request"), titles
    assert titles[1] == UNTITLED[lang], titles
    assert titles[2] == "a b c", titles
    for r in rows:
        assert r["titleH"] <= max(r["lh"], 44) + 1, ("the title is on more than one line", r)
