"""The item sheet at /v3 in a headless Chromium (skipped when none is installed; GitHub CI runs it). The pure parts, the files and the sheet's scope are
test_v3_item.py; the route is test_v3_item_read.py. All names are invented.

The world: test_v3_strip_ui's (api/chat answered by a stand-in: two moves, the first with a board address a frame can load, three lines of the second list) and
api/v3/item/<key> answered by a stand-in from the PR 7 recorded sample (the board's endpoint is not live: this is the sample, not a real answer). Held:
  - the strip's event opens exactly one sheet and pushes one history entry (the page's layer stack: `{ item: <key> }`); a second event while it is open
    does nothing; history.back(), the Back button and Escape each close it and pop the entry (none leaves one more), and history.forward() opens it again;
  - the chat's scroll (600 px down a long thread) and the composer's draft are as they were after each way of closing; the chat is made inert (not the rail or the tab bar) while the
    sheet is open (not removed), and the focus goes to the Back button and back to the title;
  - the answer frame is made once, is the board's own answer-frame page, and is the same node after the strip underneath is drawn again;
  - the board's brief is never shown: no block, no heading, no word of it, at both sizes in both themes;
  - every field present is shown and every empty one is not, heading and all; a failed read shows the failed line and Try again, which reads again; a failed
    read over a copy shows the copy; a canvas link on this site is the page's link card and another link a plain link with rel noopener; a link in a board
    text is a link with rel noopener; the open-on-board link opens a new tab with rel noopener;
  - one read opens the sheet, a second open within 15 s asks for nothing and shows the copy at once, and an open sheet makes no further request;
  - at 390 x 844 and 1280 x 800, light and dark: the sheet is the window (fixed, its box the viewport), the Back button is at least 44 x 44 at the top
    left, the sheet scrolls inside itself (400 px) while the chat does not move, nothing is wider than the window, the title's contrast is at least 4.5:1;
  - first content shows within 1.5 s of the tap with nothing cached and within 100 ms with a copy;
  - `/` has no sheet and no layer called item.
Not held here: the installed app's swipe-back and the home-indicator inset (history is emulated), the board's real endpoint, and an answer sent from the
sheet (the frame's page is not served here: nothing listens at its address); v3_probe.py prints the request counts and first-content marks."""

from __future__ import annotations

import json
import time
from urllib.parse import urlsplit

import pytest

from conftest import CHAT_READY
from sala_web import itempanel as IP
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import api_chat
from helpers_chat_onit_ui import MOVE_TAB, click, key
from helpers_v3_strip_ui import DESKTOP, FRAME_ORIGIN, PHONE, SCHEMES, SIZES, open_item_of, open_list, open_v3, page_link, scheme  # noqa: F401
from test_v3_item_read import SAMPLE
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from helpers_v3_item_ui import wait_open

# the sample's item as the route answers it, as the world's first move (the page's id "demo#5": the number is 5), the canvas links on this site and off it
ITEM = {**IP.parse(SAMPLE, "5"), "key": "5", "title": "Approve the demo budget"}
ITEM["canvases"] = [{"number": 12, "title": "Pier lighting sketch", "url": "@ORIGIN@/mockup/12"},
                    {"number": 13, "title": "Lantern designs side by side", "url": "https://other.example.test/mockup/13"}]
WITH_A_BRIEF = {"key": "6", "title": "Pick a venue", "state": "open", "mover": "", "needs": "", "ask": "", "step": "Book it by Friday.", "brief": "Two venues are left.",
                "description": "", "canvases": [], "updated": ""}

# api/v3/item/<key> is answered from window.__items (an item, or { __status: 404 }); each read is counted in window.__reads; window.__delay holds an answer back
STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__items = {}; window.__reads = []; window.__delay = 0;
  window.fetch = (u, o) => { const m = /^api\\/v3\\/item\\/(\\d+)(?:\\?ref=([^&]*))?$/.exec(String(u)); if (!m) return real(u, o);
    window.__reads.push({ key: m[1], ref: m[2] === undefined ? null : decodeURIComponent(m[2]), raw: String(u), at: performance.now() });
    const it = window.__items[m[1]];
    return new Promise((res) => setTimeout(() => res(!it || it.__status ? new Response(JSON.stringify({ ok: false }), { status: (it && it.__status) || 404 })
      : new Response(JSON.stringify(it), { headers: { 'Content-Type': 'application/json' } })), window.__delay)); }; })()"""


def put(browser, key_: str, item) -> None:
    """The stand-in answers `item` for `key_` ('@ORIGIN@' in it is this page's origin)."""
    browser.evaluate("(() => { window.__items[%s] = JSON.parse(%s.replace(/@ORIGIN@/g, location.origin)); return ''; })()" % (json.dumps(key_), json.dumps(json.dumps(item))))


def open_item_page(browser, served, monkeypatch, size, dark=False) -> None:
    """The /v3 page with the stand-in for the item route in place, both items put and the first list shown."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    open_v3(browser, served, monkeypatch, size, dark=dark)
    put(browser, "5", ITEM)
    put(browser, "6", WITH_A_BRIEF)
    open_list(browser, MOVE_TAB)


def redraw_list(browser) -> None:
    """The first list is drawn again, as the page's own refresh does at any moment (v3-strip.js watches its nodes, and an open row whose copy is old reads it again)."""
    browser.evaluate("document.getElementById('chat-strip-wait').append(document.createTextNode('')); ''")


def shut_row(browser, k: str) -> None:
    """Shuts the item's row, if it is open. An open row reads an old copy again whenever its list is drawn, at a moment no test chooses: a shut one reads nothing,
    and press() opens it again and takes that read out of the count."""
    assert browser.evaluate(f"(() => {{ const t = {title_of(k)}; if ({page_link('t')}) t.click(); return !{page_link('t')}; }})()")


def title_of(k: str) -> str:
    return f"[...document.querySelectorAll('#chat-strip-wait .v3-title')].find((b) => b.dataset.key === '{k}')"


def press(browser, k: str) -> None:
    """Opens the item with real taps (on a wide screen: the title, then the open row's link): the browser pushes a history entry only for a gesture of the person, as the page notes."""
    if not browser.evaluate("matchMedia('(max-width: 640px), (pointer: coarse)').matches"):
        n0 = browser.evaluate("window.__reads.length")
        # a wide screen: the title opens the row, and the row reads the item's words for itself (one read of its own, not the sheet's); wait for it, then count from the sheet's own
        browser.evaluate(f"(() => {{ const t = {title_of(k)}; if (t && !{page_link(title_of(k))}) t.click(); return ''; }})()")
        wait_for(browser, f"window.__reads.length > {n0}", 3.0)
        browser.evaluate(f"window.__reads.length = {n0}; ''")
    open_item_of(browser, title_of(k))


def wait_content(browser, text: str = "Which of the two lantern designs") -> None:
    assert wait_for(browser, f"document.getElementById('v3-item').innerText.includes({json.dumps(text)})", 10.0), browser.evaluate("document.getElementById('v3-item').innerText")


HIST = "({ layers: (history.state && history.state.sala ? history.state.sala.layers : null), idx: history.state && history.state.sala ? history.state.sala.idx : null })"


def hist(browser) -> dict:
    """The page's own record of the entry (its layers and number) and the browser's list of entries (its length and where it stands)."""
    h = browser.send("Page.getNavigationHistory")
    return {**browser.evaluate(HIST), "len": len(h["entries"]), "at": h["currentIndex"]}

# the chat pane: a thread long enough to scroll (a spacer after the messages), scrolled 600 px down; the draft in the composer
# the thread is drawn: messages, or (this world has no transcript) the empty line that is not the loading line
DRAWN = f"{CHAT_READY} || !!document.querySelector('#chat > .empty:not([data-i18n=\"app.loadingTranscript\"])')"
# the chat view draws its thread from a read sent at the top of the page (window.SalaFirstRead) and draws it again once the stream has taken it over: both reads are back
READ_TWICE = "!window.SalaFirstRead || performance.getEntriesByType('resource').filter((e) => e.name.includes('api/chat/thread')).length >= 2"
PANE = "document.getElementById('chat-pane').scrollTop"


def tall(browser) -> None:
    """A late draw of the thread (the transcript answered after the page opens) replaces #chat, which drops the spacer, and scrolls to the bottom while the page is
    pinned. This page gets no animation frames here, so its scroll handler (which unpins) never runs: the test unpins by hand, as the page does when a reader
    scrolls up. So: wait for the thread to be drawn, add the spacer, scroll to 600 and unpin, and see the scroll and the spacer hold."""
    assert wait_for(browser, DRAWN, 20.0), browser.evaluate("document.getElementById('chat').innerHTML.slice(0, 300)")
    assert wait_for(browser, READ_TWICE, 20.0)
    time.sleep(0.3)   # the second answer is drawn
    assert browser.evaluate("""(() => { const s = document.createElement('div'); s.id = 'spacer'; s.style.height = '3000px'; document.getElementById('chat').append(s);
      const p = document.getElementById('chat-pane'); p.scrollTop = 600; chatScroll.pinned = false; setText('half a thought'); return p.scrollTop; })()""") == 600
    time.sleep(0.5)
    assert browser.evaluate(PANE) == 600 and browser.evaluate("!!document.getElementById('spacer')")


def test_the_event_opens_one_sheet_and_pushes_one_history_entry_and_a_second_event_does_nothing(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    before = hist(browser)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    after = hist(browser)
    assert after["len"] == before["len"] + 1 and after["at"] == before["at"] + 1 and after["layers"] == [{"item": "5"}] and after["idx"] == before["idx"] + 1, (before, after)
    assert browser.evaluate("document.querySelectorAll('#v3-item').length") == 1
    browser.evaluate("document.dispatchEvent(new CustomEvent('v3:open-item', { detail: { key: '6', id: 'demo#6', url: '', title: 'x' } })); ''")
    time.sleep(0.3)
    assert hist(browser) == after and browser.evaluate("document.getElementById('v3-item-title').textContent") == "Approve the demo budget"


def test_a_card_of_another_board_opens_that_boards_item_and_a_card_of_the_home_board_its_own(served, browser, monkeypatch):
    """The first list's rows: the server marks a row of another board with its id as `ref` (yourmove.py), the home board's row has none. `demo-dev#926` is
    read as `?ref=demo-dev%23926` (the home board's item 926 is not asked), the home board's own `demo#5` the plain way, `api/v3/item/5`."""
    doc = api_chat(waiting=[{"id": "demo-dev#926", "subject": "Dev board card", "url": "https://example.com/moves/926", "ref": "demo-dev#926"},
                            {"id": "demo#5", "subject": "Approve the demo budget", "url": FRAME_ORIGIN + "/items/5"}])
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    open_v3(browser, served, monkeypatch, PHONE, doc=doc)
    put(browser, "926", {**WITH_A_BRIEF, "key": "926", "title": "Dev board card"})
    put(browser, "5", ITEM)
    open_list(browser, MOVE_TAB)
    want = {"926": ("demo-dev#926", "api/v3/item/926?ref=demo-dev%23926"), "5": (None, "api/v3/item/5")}
    for k, (ref, raw) in want.items():
        browser.evaluate("window.__reads = []; ''")
        press(browser, k)
        wait_open(browser)
        assert wait_for(browser, "window.__reads.length >= 1", 10.0)
        got = browser.evaluate("window.__reads[0]")
        assert (got["key"], got["ref"], got["raw"]) == (k, ref, raw), got
        click(browser, "document.querySelector('#v3-item .v3-item-back')")
        wait_open(browser, False)


@pytest.mark.parametrize("how", ["history", "button", "escape"])
def test_each_way_of_closing_returns_to_the_chat_with_its_scroll_and_draft_and_pops_the_entry(served, browser, monkeypatch, how):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    tall(browser)
    before = hist(browser)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    assert browser.evaluate("!!document.getElementById('chat').closest('[inert]')") is True and browser.evaluate("!!document.getElementById('chat')"), "the chat stays mounted, made inert"
    if how == "history":
        browser.evaluate("history.back(); ''")
    elif how == "button":
        click(browser, "document.querySelector('#v3-item .v3-item-back')")
    else:
        key(browser, "Escape", "Escape", 27)
    wait_open(browser, False)
    assert wait_for(browser, "history.state && history.state.sala && history.state.sala.layers.length === 0", 10.0), hist(browser)
    after = hist(browser)
    assert after["idx"] == before["idx"] and after["layers"] == [], (before, after)   # the entry is popped (it stays ahead as a Forward entry, as after any Back)
    assert browser.evaluate(PANE) == 600 and browser.evaluate("getText()") == "half a thought"
    assert browser.evaluate("!!document.getElementById('chat').closest('[inert]')") is False
    assert browser.evaluate("document.activeElement === (" + page_link(title_of("5")) + ")"), "the focus goes back to the link that opened the sheet"


def test_forward_opens_the_sheet_again(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    browser.evaluate("history.back(); ''")
    wait_open(browser, False)
    browser.evaluate("history.forward(); ''")
    wait_open(browser)
    wait_content(browser)
    assert browser.evaluate("document.getElementById('v3-item-title').textContent") == "Approve the demo budget"


def test_pressing_back_on_the_sheet_leaves_the_list_it_was_opened_from_open(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    click(browser, "document.querySelector('#v3-item .v3-item-back')")
    wait_open(browser, False)
    assert browser.evaluate("!document.getElementById('chat-strip-wait-panel').hidden"), "a press on the sheet is not a press in the chat area"


def test_the_answer_frame_is_made_once_is_the_boards_own_and_is_the_same_node_after_the_strip_is_drawn_again(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    assert wait_for(browser, "document.querySelectorAll('#v3-item iframe').length === 1", 10.0)
    src = browser.evaluate("document.querySelector('#v3-item iframe').getAttribute('src')")
    assert src.startswith(FRAME_ORIGIN + "/items/5/answer-frame?") and src.endswith("&surface=sala-item"), src
    browser.evaluate("window.__frame = document.querySelector('#v3-item iframe'); ''")
    now = int(time.time())
    browser.evaluate("(() => { window.__chat = Object.assign({}, window.__chat, { motion: window.__chat.motion.concat([{ text: 'One more', at: %d }]) }); loadChatMarks(); return ''; })()" % now)
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-onit-panel .wait-row').length === 4", 10.0)
    assert browser.evaluate("document.querySelectorAll('#v3-item iframe').length === 1 && document.querySelector('#v3-item iframe') === window.__frame")
    assert browser.evaluate("document.querySelector('#chat-strip-wait-panel .ans-slot iframe') !== window.__frame"), "the open row has its own frame: the sheet's is another"
    # closing takes the sheet's frame away (the open row keeps its own); opening again makes one
    click(browser, "document.querySelector('#v3-item .v3-item-back')")
    wait_open(browser, False)
    assert browser.evaluate("[...document.querySelectorAll('iframe.ans-frame')].map((f) => !!f.closest('#chat-strip-wait-panel'))") == [True]
    press(browser, "5")
    assert wait_for(browser, "document.querySelectorAll('#v3-item iframe').length === 1 && document.querySelector('#v3-item iframe') !== window.__frame", 10.0)


VISIBLE = """(() => { const s = document.getElementById('v3-item'), shown = (n) => n.getClientRects().length > 0;
  return { sections: [...s.querySelectorAll('.v3-item-sec')].filter(shown).map((e) => e.dataset.sec),
    heads: [...s.querySelectorAll('.v3-item-h')].filter(shown).map((h) => [h.textContent, h.parentElement.innerText.replace(h.textContent, '').trim().length > 0 || !!h.parentElement.querySelector('iframe')]),
    id: s.querySelector('.v3-item-id').textContent, title: s.querySelector('.v3-item-title').textContent, facts: shown(s.querySelector('.v3-item-facts')) ? s.querySelector('.v3-item-facts').innerText : null,
    board: shown(s.querySelector('.v3-item-board')) ? s.querySelector('.v3-item-board').getAttribute('href') : null, note: shown(s.querySelector('.v3-item-note')) }; })()"""


def test_the_sheet_shows_every_field_present_and_hides_the_empty_ones_headings_and_all(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    got = browser.evaluate(VISIBLE)
    assert got["sections"] == ["description", "canvas", "ask", "step"], got
    assert [h[0] for h in got["heads"]] == ["Description", "Canvas", "Ask", "Step"] and all(h[1] for h in got["heads"]), got
    assert got["id"] == "demo#5" and got["title"] == "Approve the demo budget" and got["note"] is False, got
    assert got["facts"].startswith("Rowan") and "ago" in got["facts"], got
    assert got["board"] == FRAME_ORIGIN + "/items/5", got   # the title's own link: the item's page on the board
    text = browser.evaluate("document.getElementById('v3-item').innerText")
    assert "Which of the two lantern designs" in text and "Waiting for the lantern pick" in text and "The harbor festival needs lighting" in text
    assert "Pick one design" not in text and "paper lanterns" not in text and "brief" not in text.lower(), "the item's brief is not shown"
    # an item with a brief and a step: the step only, no empty part, and no brief
    click(browser, "document.querySelector('#v3-item .v3-item-back')")
    wait_open(browser, False)
    press(browser, "6")
    wait_open(browser)
    wait_content(browser, "Book it by Friday.")
    got = browser.evaluate(VISIBLE)
    assert got["sections"] == ["step"] and [h[0] for h in got["heads"]] == ["Step"] and got["facts"] is not None and got["id"] == "demo#6", got
    assert "Two venues are left." not in browser.evaluate("document.getElementById('v3-item').innerText")


def test_a_failed_read_shows_the_failed_line_and_try_again_reads_again(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("window.__items['5'] = { __status: 502 }; ''")
    press(browser, "5")
    wait_open(browser)
    assert wait_for(browser, "document.querySelector('#v3-item .v3-item-note').getClientRects().length > 0 && document.querySelector('#v3-item .v3-item-retry').getClientRects().length > 0", 10.0)
    got = browser.evaluate(VISIBLE)
    assert got["sections"] == ["ask"] and got["title"] == "Approve the demo budget", got      # the row's id and title, and the board's own frame (it needs no read); no invented text
    assert browser.evaluate("document.querySelector('#v3-item .v3-item-ask').textContent") == ""
    assert browser.evaluate("document.querySelector('#v3-item .v3-item-note-text').textContent") == "This item could not be loaded."
    put(browser, "5", ITEM)
    click(browser, "document.querySelector('#v3-item .v3-item-retry')")
    wait_content(browser)
    assert browser.evaluate(VISIBLE)["note"] is False and browser.evaluate("window.__reads.length") == 2


def test_a_failed_read_over_a_copy_shows_the_copy_and_the_line(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    click(browser, "document.querySelector('#v3-item .v3-item-back')")
    wait_open(browser, False)
    shut_row(browser, "5")
    # the copy is older than 15 s: the clock the page reads moves on, and the board answers an error
    browser.evaluate("(() => { const d = Date.now; window.__skew = 20000; Date.now = () => d() + window.__skew; window.__items['5'] = { __status: 500 }; return ''; })()")
    redraw_list(browser)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)                                                                      # the copy, at once
    assert wait_for(browser, "document.querySelector('#v3-item .v3-item-note').getClientRects().length > 0", 10.0)
    assert browser.evaluate("document.getElementById('v3-item').innerText.includes('Which of the two lantern designs')")
    redraw_list(browser)
    assert browser.evaluate("window.__reads.length") == 2


def test_links_a_canvas_on_this_site_is_the_link_card_another_is_a_plain_link_and_all_have_rel(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    put(browser, "5", {**ITEM, "description": ITEM["description"] + "\n- See [the supplier sheet](https://items.example.test/4390)."})
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    got = browser.evaluate("""(() => { const s = document.getElementById('v3-item'), origin = location.origin, a = (n) => ({ href: n.getAttribute('href'), target: n.getAttribute('target'), rel: n.getAttribute('rel'), cls: n.className, text: n.textContent });
      return { cards: [...s.querySelectorAll('.v3-item-cards a')].map(a), text: [...s.querySelectorAll('.v3-item-text a')].map(a), board: a(s.querySelector('.v3-item-board')), origin }; })()""")
    site, foreign = got["cards"]
    assert site["cls"] == "link-card" and site["href"] == "mockup/12" and "Pier lighting sketch" in site["text"] and "noopener" in (site["rel"] or ""), got
    assert foreign["cls"] == "v3-item-link" and foreign["href"] == "https://other.example.test/mockup/13" and foreign["target"] == "_blank" and "noopener" in foreign["rel"], got
    assert got["text"] == [{"href": "https://items.example.test/4390", "target": "_blank", "rel": "noopener noreferrer", "cls": "v3-item-link", "text": "the supplier sheet"}], got
    assert got["board"]["target"] == "_blank" and "noopener" in got["board"]["rel"] and got["board"]["href"].endswith("/items/5"), got


@pytest.mark.parametrize("board,href", [("demo-dev", "mockup/demo-dev/12"), (None, "mockup/12")])
def test_the_canvas_card_of_another_boards_item_keeps_the_board_and_the_home_boards_does_not(served, browser, monkeypatch, board, href):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    # the sheet reads an item of another board by its reference (api/v3/item/5?ref=...); the route names that board in `board`, a home item has no such key
    answer = {**ITEM, **({"board": board} if board else {})}
    browser.evaluate("""(() => { const real = window.fetch; const body = JSON.parse(%s.replace(/@ORIGIN@/g, location.origin));
      window.fetch = (u, o) => /^api\\/v3\\/item\\/5\\?ref=/.test(String(u)) ? Promise.resolve(new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })) : real(u, o);
      document.dispatchEvent(new CustomEvent('v3:open-item', { detail: { key: '5', id: 'demo-dev#5', ref: 'demo-dev#5', url: '', title: 'Approve the demo budget' } })); return ''; })()""" % json.dumps(json.dumps(answer)))
    wait_open(browser)
    wait_content(browser)
    got = browser.evaluate("[...document.querySelectorAll('#v3-item .v3-item-cards a')].map((n) => ({ cls: n.className, href: n.getAttribute('href') }))")
    assert got[0] == {"cls": "link-card", "href": href}, got
    assert got[1] == {"cls": "v3-item-link", "href": "https://other.example.test/mockup/13"}, got      # a link off this site is left as the board wrote it


def test_one_read_opens_the_sheet_a_second_open_within_15_s_asks_for_nothing_and_an_open_sheet_makes_no_request(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    time.sleep(3.0)
    assert browser.evaluate("window.__reads.length") == 1, "an open sheet polls nothing"
    click(browser, "document.querySelector('#v3-item .v3-item-back')")
    wait_open(browser, False)
    browser.evaluate("window.__delay = 5000; ''")                  # a read now would be held back 5 s: the copy must not wait for it
    t = browser.evaluate("""(async () => { const t0 = performance.now(); (%s).click();
      while (!document.getElementById('v3-item').innerText.includes('Which of the two lantern designs')) await new Promise((r) => requestAnimationFrame(r)); return performance.now() - t0; })()""" % page_link(title_of("5")))
    assert t < 100, t
    assert browser.evaluate("window.__reads.length") == 1


def test_first_content_is_within_1500_ms_of_the_tap_with_nothing_cached(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    times = []
    for _ in range(3):
        press(browser, "5")
        wait_open(browser)
        wait_content(browser)
        times.append(browser.evaluate("""(() => { const at = (n) => performance.getEntriesByName(n).at(-1).startTime; return at('v3-item:content') - at('v3-item:open'); })()"""))
        click(browser, "document.querySelector('#v3-item .v3-item-back')")
        wait_open(browser, False)
        assert wait_for(browser, "history.state.sala.layers.length === 0", 10.0)
        shut_row(browser, "5")
        browser.evaluate("(() => { const d = Date.now; Date.now = () => d() + 20000; return ''; })()")   # the copy is old: the next open reads again
        redraw_list(browser)
    assert browser.evaluate("window.__reads.length") == 3
    assert sorted(times)[1] < 1500, times


LOOK = """(() => { const s = document.getElementById('v3-item'), r = s.getBoundingClientRect(), b = s.querySelector('.v3-item-back').getBoundingClientRect(), vw = document.documentElement.clientWidth;
  const num = (c) => (c.match(/[\\d.]+/g) || []).slice(0, 4).map(Number);
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, c) => { const [x, y] = [lum(a), lum(c)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const t = s.querySelector('.v3-item-title'), sc = s.querySelector('.v3-item-scroll');
  return { pos: getComputedStyle(s).position, box: [r.left, r.top, r.width, r.height], vp: [0, 0, vw, innerHeight], back: [b.left, b.top, b.width, b.height],
    wide: Math.max(document.documentElement.scrollWidth, sc.scrollWidth) > vw, title: ratio(num(getComputedStyle(t).color), num(getComputedStyle(s).backgroundColor)),
    frame: (() => { const f = s.querySelector('iframe'); return f ? f.getBoundingClientRect().right <= vw : true; })() }; })()"""


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("dark", SCHEMES)
def test_the_sheet_is_the_window_has_a_44_px_back_button_scrolls_inside_itself_and_reads_well(served, browser, monkeypatch, size, dark):
    open_item_page(browser, served, monkeypatch, size, dark=dark)
    long_item = {**ITEM, "description": "\n".join(f"- line {i} of a long description that goes on" for i in range(120))}
    put(browser, "5", long_item)
    tall(browser)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    browser.evaluate("document.getAnimations().forEach((a) => a.finish()); ''")   # a headless page may hold the slide-up at its start
    got = browser.evaluate(LOOK)
    rail = browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().right")
    left, bottom = (round(rail), 0) if size == DESKTOP else (0, 57)   # the docked rail is at its left, the tab bar under it
    assert got["pos"] == "fixed" and [round(x) for x in got["box"]] == [left, 0, got["vp"][2] - left, got["vp"][3] - bottom], got
    assert got["back"][2] >= 44 and got["back"][3] >= 44 and got["back"][0] - left <= 16 and got["back"][1] <= 16, got
    assert not got["wide"] and got["frame"] and got["title"] >= 4.5, got
    moved = browser.evaluate("(() => { const sc = document.querySelector('#v3-item .v3-item-scroll'); sc.scrollTop = 400; return sc.scrollTop; })()")
    assert moved == 400 and browser.evaluate(PANE) == 600, (moved, browser.evaluate(PANE))
    # a wheel over the sheet does not move the chat either
    browser.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": size[0] // 2, "y": size[1] // 2, "deltaX": 0, "deltaY": 300})
    time.sleep(0.3)
    assert browser.evaluate(PANE) == 600


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("dark", SCHEMES)
def test_an_item_with_a_brief_shows_no_brief_block_and_no_brief_word_at_both_sizes_in_both_themes(served, browser, monkeypatch, size, dark):
    open_item_page(browser, served, monkeypatch, size, dark=dark)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    got = browser.evaluate("""(() => { const s = document.getElementById('v3-item'); return { block: s.querySelector('[data-sec="brief"]') !== null, text: s.innerText, html: s.innerHTML }; })()""")
    assert got["block"] is False, got["html"]
    assert "brief" not in got["text"].lower() and "brief" not in got["html"].lower(), "no brief block, heading or word in the sheet"
    assert "paper lanterns" not in got["text"] and "Pick one design" not in got["text"], "the item's brief text is not shown"
    assert "Which of the two lantern designs" in got["text"] and "The harbor festival needs lighting" in got["text"], "the rest of the item is shown"


def test_the_focus_starts_on_the_back_button_and_tab_never_leaves_the_sheet(served, browser, monkeypatch):
    open_item_page(browser, served, monkeypatch, DESKTOP)
    press(browser, "5")
    wait_open(browser)
    wait_content(browser)
    assert browser.evaluate("document.activeElement === document.querySelector('#v3-item .v3-item-back')")
    for _ in range(12):
        key(browser, "Tab", "Tab", 9)
        assert browser.evaluate("document.getElementById('v3-item').contains(document.activeElement) || document.activeElement.tagName === 'IFRAME' && document.getElementById('v3-item').contains(document.activeElement)"), browser.evaluate("document.activeElement.outerHTML.slice(0, 80)")


LINKED = {**ITEM, "brief": "The draft is on [canvas 7](https://board.example.test/team/canvas/7).",
          "description": "Read [the supplier sheet](https://items.example.test/12) first.",
          "ask": "Decide: whether to send the supplier the revised draft on [canvas 7](https://board.example.test/team/canvas/7) · Recommend: Send",
          "canvases": [{"number": 7, "title": "Draft", "url": "https://board.example.test/team/canvas/7"}]}
LINKS = """(() => { const s = document.getElementById('v3-item');
  return { links: [...s.querySelectorAll('a[href]')].map((a) => ({ raw: a.getAttribute('href'), href: a.href, target: a.getAttribute('target'), rel: a.getAttribute('rel'), text: a.textContent })),
           ask: s.querySelector('.v3-item-ask').innerText, askLinks: [...s.querySelectorAll('.v3-item-ask a')].map((a) => a.getAttribute('href')) }; })()"""


@pytest.mark.parametrize("canvas_url", ["https://board.example.test/team/canvas/7",
                                        pytest.param("https://board.example.test/team/team/canvas/7", marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason="the guard must fail on a doubled prefix"))])
def test_every_link_of_the_sheet_is_http_in_a_new_tab_with_noopener_has_no_doubled_path_segment_and_the_ask_link_is_an_anchor(served, browser, monkeypatch, canvas_url):
    """A guard on what the board sends. The ask reads its [text](url) as a link like the description does, and no link of the sheet (a canvas's
    address included) is anything but http(s), a new tab with rel noopener, with no two equal path segments in a row: a doubled prefix such as
    /myboard/myboard/canvas/7 is the board's defect, shown by the sheet as it is (never repaired here), and this test names it when the board sends one."""
    open_item_page(browser, served, monkeypatch, DESKTOP)
    put(browser, "5", {**LINKED, "canvases": [{"number": 7, "title": "Draft", "url": canvas_url}]})
    press(browser, "5")
    wait_open(browser)
    wait_content(browser, "Decide: whether to send the supplier the revised draft")
    got = browser.evaluate(LINKS)
    assert got["links"], got
    for a in got["links"]:
        u = urlsplit(a["href"])
        assert u.scheme in ("http", "https"), ("not an http(s) link", a)
        assert a["target"] == "_blank" and "noopener" in (a["rel"] or ""), ("not a new tab with rel noopener", a)
        segs = [x for x in u.path.split("/") if x]
        doubled = [x for x, y in zip(segs, segs[1:]) if x == y]
        assert not doubled, ("a doubled path segment %r in a link of the sheet (the board's own address, shown as sent)" % doubled[0], a)
    assert got["askLinks"] == ["https://board.example.test/team/canvas/7"], got
    assert "](" not in got["ask"] and "[canvas" not in got["ask"] and got["ask"].startswith("Decide: whether to send the supplier the revised draft on canvas 7 ·"), got
