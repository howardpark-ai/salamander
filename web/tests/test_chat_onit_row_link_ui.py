"""The rows of the "On it" list: a clean title and a link on the item's number (a headless Chromium; skipped where none is installed, GitHub CI runs it).

At 320, 360, 390 px and on a desktop, in English and Korean:
  - no title shows an attachment or paste mark ("[Image #7]", "[Pasted text #1 +5 lines]", ...), and the spaces they leave are gone;
  - a row that has a board item shows the item's own subject (the words the row carries), with the marks taken out;
  - a row whose words are only marks says "Request" (Korean: its word);
  - the item's number on the second line is a link to the item's page: new tab, noopener, a 44 px target;
  - a tap on it opens the item's page in a new tab, leaves the page where it is and raises no open-the-sheet event;
  - the title stays on one line (cut with an ellipsis) and the page has no sideways scroll.
All names are invented."""

from __future__ import annotations

import json
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_strip_ui import open_v3, tap_node

ITEM_URL = "https://example.com/demo-a/items/"
UNTITLED = {"en": "Request", "ko": "".join(chr(c) for c in (0xC694, 0xCCAD))}


def motion(now: int) -> list[dict]:
    def item(text: str, n: int) -> dict:
        return {"text": text, "state": "working", "at": now - 600, "sent": now - 900, "item": {"id": f"demo-a#{n}", "url": f"{ITEM_URL}{n}"}}

    return [
        {"text": "[Image #7] [Image #8] demo-a#12 text of the request that goes on for a good while longer than any row can hold", "state": "working", "sent": now - 300},
        item("[Image #7] The subject of the thirteenth item", 13),
        item("The plain item title", 14),
        {"text": "[Image #9] [Pasted text #1 +5 lines] [Pasted image]", "state": "working", "sent": now - 200},
        {"text": "a [Pasted text] b [Image]c", "state": "working", "sent": now - 100},
    ]


READ = r"""(async () => {
  const box = (n) => { const b = n.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, h: b.height, w: b.width }; };
  const out = [];
  for (const row of document.querySelectorAll('#chat-strip-onit-panel .back-row')) {
    const title = row.querySelector('.wait-title, .wait-link'), id = row.querySelector('.wait-id');
    const lh = parseFloat(getComputedStyle(title).lineHeight) || 20;
    const rec = { title: title.textContent, titleH: title.getBoundingClientRect().height, lh, row: box(row) };
    if (id) {
      id.scrollIntoView({ block: 'center' });   // a person scrolls the capped list to a row first: what is probed is what covers the link, not the list's own edge
      const b = id.getBoundingClientRect(), cx = b.left + Math.min(b.width, 40) / 2;
      const at = (y) => { const e = document.elementFromPoint(cx, y); return !!e && (e === id || id.contains(e)); };
      const after = getComputedStyle(id, '::after');
      rec.id = { tag: id.tagName, text: id.textContent, href: id.getAttribute('href'), target: id.getAttribute('target'), rel: id.getAttribute('rel'), box: box(id),
                 target44: { h: parseFloat(after.height), w: parseFloat(after.width) },
                 hitTop: at(b.top - 4), hitMid: at((b.top + b.bottom) / 2), hitBottom: at(b.bottom + 10) };
    }
    out.push(rec);
  }
  return { rows: out, scrollW: document.documentElement.scrollWidth, innerW: innerWidth };
})()"""


def put_lang(served, lang: str) -> None:
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=60).read()


def show(browser, served, monkeypatch, lang: str, size: tuple[int, int]) -> dict:
    put_lang(served, lang)
    open_v3(browser, served, monkeypatch, size, doc=api_chat(waiting=[], motion=motion(int(time.time()))))
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 5", 10.0)
    time.sleep(0.5)
    return browser.evaluate(READ)


SIZES = [(320, 700), (360, 740), (390, 844), (1280, 900)]


@pytest.mark.parametrize("size", SIZES, ids=[str(s[0]) for s in SIZES])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_titles_are_clean_and_the_items_number_is_a_link(served, browser, monkeypatch, lang, size):
    got = show(browser, served, monkeypatch, lang, size)
    rows = got["rows"]
    assert got["scrollW"] <= got["innerW"], ("the page is wider than the window", got)
    titles = [r["title"] for r in rows]
    for t in titles:
        assert "[" not in t and "Pasted" not in t and "  " not in t and t == t.strip(), titles
    assert titles[0].startswith("demo-a#12 text of the request"), titles
    assert titles[1] == "The subject of the thirteenth item", titles       # an item row's words are the item's own subject
    assert titles[2] == "The plain item title", titles
    assert titles[3] == UNTITLED[lang], titles
    assert titles[4] == "a b c", titles
    for r in rows:
        assert r["titleH"] <= max(r["lh"], 44) + 1, ("the title is on more than one line", r)
    linked = [r for r in rows if "id" in r]
    assert [r["id"]["text"] for r in linked] == ["demo-a#13", "demo-a#14"], rows
    for r in linked:
        i = r["id"]
        assert i["tag"] == "A" and i["href"] == ITEM_URL + i["text"].split("#")[1] and i["target"] == "_blank" and "noopener" in i["rel"], i
        assert i["target44"]["h"] >= 43.5 and i["target44"]["w"] >= 43.5, ("the link's touch target is smaller than 44 px", i["target44"])
        assert i["hitTop"] and i["hitMid"] and i["hitBottom"], ("a part of the link's touch target is covered by something else", i)
        assert i["box"]["l"] >= r["row"]["l"] - 1 and i["box"]["r"] <= r["row"]["r"] + 1, ("the link is outside its row", r)


@pytest.mark.parametrize("size", [(320, 700), (1280, 900)], ids=["320", "1280"])
def test_a_tap_on_the_number_opens_the_item_and_leaves_the_page(served, browser, monkeypatch, size):
    show(browser, served, monkeypatch, "en", size)
    browser.evaluate("(() => { window.__raised = 0; window.__rowClicks = 0; document.addEventListener('v3:open-item', () => { window.__raised++; });"
                     " for (const r of document.querySelectorAll('#chat-strip-onit-panel .back-row')) r.addEventListener('click', () => { window.__rowClicks++; }); window.__at = location.href; return ''; })()")
    before = len([t for t in browser.call("Target.getTargets")["targetInfos"] if t["type"] == "page"])
    tap_node(browser, "document.querySelector('#chat-strip-onit-panel .back-row .wait-id')")
    assert wait_for(browser, "true", 5.0)
    time.sleep(1.0)
    after = len([t for t in browser.call("Target.getTargets")["targetInfos"] if t["type"] == "page"])
    st = browser.evaluate("({ raised: window.__raised, rowClicks: window.__rowClicks, same: window.__at === location.href, panel: !document.getElementById('chat-strip-onit-panel').hidden })")
    assert st["same"] and st["panel"], ("the page moved", st)
    assert st["raised"] == 0, ("the tap opened the item's sheet as well", st)
    assert st["rowClicks"] == 0, ("the tap reached the row", st)
    assert after == before + 1, ("no new tab opened", before, after)
