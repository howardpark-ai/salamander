"""The top of the chat page is the same on a wide screen as on a phone, and every card of the lists opens with its words (a headless Chromium; skipped when none
is installed, GitHub CI runs it). All names are invented.

Held, at 1280 x 800 and 390 x 844, in the light and the dark scheme:
  - the page top has no strip: the Your move tab, Reload and Shell are not drawn in the bar, the bar has no height, the Your move row is in the sidebar (the drawer on a
    phone), Reload and Shell are rows of the account popup, and the count is in the waiting band above the input ("Waiting for an answer . N");
  - every card of the two lists opens and shows its ask, its options and the link to its page: a row of the Your move list that asks something, a row that is a step,
    and a card of the waiting band. On a wide screen the title opens the row in place; on a phone it opens the item's sheet, which holds the same words and a link to the
    page. (The words come from the item's own read, api/v3/item/<key>, which the test answers.)"""

from __future__ import annotations

import json
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_v3_bar_ui import SCHEMES
from helpers_v3_item_ui import wait_open
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_strip_ui import DESKTOP, FRAME_ORIGIN, PHONE, open_v3, tap_node

SIZES = [pytest.param(DESKTOP, id="1280"), pytest.param(PHONE, id="390")]

ASK5 = "Decide: Ship the demo on Friday? \u00b7 Recommend: Ship it \u00b7 Stakes: The demo day slot \u00b7 By: no date"
ASK7 = "Decide: Which venue do we book? \u00b7 Recommend: Harbor hall \u00b7 Stakes: The offsite \u00b7 By: no date"


def item(key: str, title: str, **over) -> dict:
    d = {"key": key, "title": title, "state": "open", "mover": "", "needs": "", "ask": "", "step": "", "brief": "", "description": "", "canvases": [], "updated": ""}
    d.update(over)
    return d


ITEMS = {
    "5": item("5", "Approve the demo budget", ask=ASK5, ask_ref="ref-5", options=["Ship it", "Wait a week"]),
    "6": item("6", "Pick a venue", step="Book the room by Friday."),
    "7": item("7", "Book the offsite", ask=ASK7, ask_ref="ref-7", options=["Harbor hall", "Pier room"]),
}

# the item route (api/v3/item/<key>) answered from ITEMS; the rest of the page talks to the real server
ITEM_STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); const items = %s;
  window.fetch = (u, o) => { const m = /^api\\/v3\\/item\\/(\\d+)/.exec(String(u)); if (!m) return real(u, o);
    return Promise.resolve(items[m[1]] ? new Response(JSON.stringify(items[m[1]]), { headers: { 'Content-Type': 'application/json' } }) : new Response('{}', { status: 404 })); }; })()"""


def world() -> dict:
    now = int(time.time())
    return api_chat(
        waiting=[{"id": "demo#5", "subject": "Approve the demo budget", "url": FRAME_ORIGIN + "/?item=demo/5"},
                 {"id": "demo#6", "subject": "Pick a venue", "url": FRAME_ORIGIN + "/?item=demo/6", "kind": "step"}],
        motion=[{"text": "Book the offsite", "state": "working", "why": "", "at": now - 300, "sent": now - 400, "item": {"id": "demo#7", "url": FRAME_ORIGIN + "/?item=demo/7", "named": True}},
                {"text": "Draw slide 4", "state": "working", "why": "", "at": now - 20, "sent": now - 60}])


def show(browser, served, monkeypatch, size, dark) -> None:
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": ITEM_STUB % json.dumps(ITEMS)})
    open_v3(browser, served, monkeypatch, size, dark=dark, doc=world())
    assert wait_for(browser, "!!document.querySelector('#chat-wait-band') && document.querySelector('#chat-wait-band').getClientRects().length > 0", 15.0)


TOP = r"""(() => {
  const q = (s) => document.querySelector(s), shown = (e) => !!e && e.getClientRects().length > 0;
  const bar = q('#v3-bar'), band = q('#chat-wait-band-line'), side = q('#v3-waits'), row = q('#v3-nav-move');
  const tools = q('#v3-sec-tools');
  return {
    barH: bar ? Math.round(bar.getBoundingClientRect().height) : null,
    tabs: [...document.querySelectorAll('#chat-strip-wait .wait-tab')].filter(shown).length,
    reload: shown(q('#v3-bar #menu-reload')), shell: shown(q('#v3-bar #shell-btn')),
    moveRow: shown(side) && shown(row), moveText: row ? row.textContent.replace(/\s+/g, ' ').trim() : null,
    toolsDrawn: !!tools && getComputedStyle(tools).display !== 'none',
    band: band ? band.textContent.trim() : null,
    scrollW: document.documentElement.scrollWidth, innerW: innerWidth,
  };
})()"""


@pytest.mark.parametrize("dark", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
def test_the_top_is_the_phones_on_every_width(served, browser, monkeypatch, size, dark):
    show(browser, served, monkeypatch, size, dark)
    m = browser.evaluate(TOP)
    assert m["tabs"] == 0, "no old strip: the Your move tab is not drawn"
    assert m["barH"] == 0, f"the bar has no height: {m['barH']}"
    assert not m["reload"] and not m["shell"], "Reload and Shell are not in the bar"
    assert m["moveRow"] and m["moveText"].endswith("2"), "the Your move row, with its count, is in the sidebar"
    assert m["toolsDrawn"], "Reload and Shell are rows of the account popup"
    assert m["band"] == "Waiting for an answer \u00b7 2", "the count is in the waiting band"
    assert m["scrollW"] <= m["innerW"], "no sideways scroll"


def title_of(key: str) -> str:
    return f"[...document.querySelectorAll('#chat-strip-wait .v3-title, #chat-wait-band .v3-title')].find((b) => b.dataset.key === '{key}')"


CARDS = [pytest.param("5", "Ship the demo on Friday?", ["Ship it", "Wait a week"], id="your-move-decision"),
         pytest.param("6", "Book the room by Friday.", [], id="your-move-step"),
         pytest.param("7", "Which venue do we book?", ["Harbor hall", "Pier room"], id="band-decision")]


@pytest.mark.parametrize("dark", SCHEMES)
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("key, words, options", CARDS)
def test_every_card_opens_with_its_words_and_its_page(served, browser, monkeypatch, size, dark, key, words, options):
    show(browser, served, monkeypatch, size, dark)
    if key != "7":
        browser.evaluate("chatOpenList('move'); ''")
        assert wait_for(browser, "!document.getElementById('chat-strip-wait-panel').hidden", 10.0)
    assert wait_for(browser, f"!!({title_of(key)})", 10.0)
    tap_node(browser, title_of(key))
    if size == PHONE:
        wait_open(browser)
        assert wait_for(browser, f"document.getElementById('v3-item').innerText.includes({json.dumps(words)})", 10.0), browser.evaluate("document.getElementById('v3-item').innerText")
        seen = browser.evaluate("document.getElementById('v3-item').innerText")
        assert all(o in seen for o in options), seen
        assert browser.evaluate("[...document.querySelectorAll('#v3-item a[target=_blank]')].some((a) => a.href.startsWith(%s))" % json.dumps(FRAME_ORIGIN))
        return
    row = f"({title_of(key)}).closest('.wait-row')"
    assert wait_for(browser, f"{row}.classList.contains('v3-open')", 10.0)
    assert wait_for(browser, f"{row}.innerText.includes({json.dumps(words)})", 10.0), browser.evaluate(f"{row}.innerText")
    seen = browser.evaluate(f"{row}.innerText")
    assert all(o in seen for o in options), seen
    assert browser.evaluate(f"({row}.querySelector('a.v3-page') || {{ href: '' }}).href").startswith(FRAME_ORIGIN), "the row ends with the link to the item's page"
