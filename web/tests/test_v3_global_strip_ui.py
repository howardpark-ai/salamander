"""The strip ("your move" and "in progress") is the app shell's: the bar draws it on every page, from the one api/chat read (a headless Chromium; skipped when none
is installed, GitHub CI runs it). All names are invented.

What is held:
  - the overview, search and the harness page each draw the strip in the bar, with the tabs' words and the rows the chat page draws for the same answer;
  - a row of the second list that has no press of its own, pressed from another page, opens the chat view; a title of the first list opens the item's sheet over
    the page; the answer-ready line's press sends the press and opens the chat view, where the reply is drawn;
  - one api/chat read serves the page: the minute's poll is the only one, whatever page is open;
  - a phone's bar stays one row (320, 360, 390 and 412 px) on the overview and search, with Advanced off and on, and the page does not scroll sideways; the Shell
    button, the menu and light and dark still work there."""

from __future__ import annotations

import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, api_chat
from helpers_v3_bar_ui import MEASURE, STRIP_UP, open_at
from helpers_v3_menu_ui import open_menu

PAGES = [pytest.param("/overview", "overview-open", id="overview"), pytest.param("/search", "search-open", id="search"), pytest.param("/harness", "harness-open", id="harness")]

TABS = "[...document.querySelectorAll('#v3-bar #chat-strip-wait .wait-tab')].map((t) => t.textContent.trim().replace(/\\s+/g, ' '))"
ROWS = ("(() => { const q = (s) => [...document.querySelectorAll(s)].map((n) => n.textContent.trim().replace(/\\s+/g, ' ')); "
        "return { move: q('#chat-strip-wait-panel .wait-row .wait-subj'), onit: q('#chat-strip-onit-panel .back-row .wait-subj') }; })()")

# what the page sends to api/chat/open, kept on window and answered as a live session takes it (api/chat itself is answered by helpers_chat_session_view_ui.stub)
RECORD = """(() => { window.__press = []; const f = window.fetch;
  window.fetch = (u, o) => {
    if (String(u) === 'api/chat/open') { window.__press.push(JSON.parse(o.body)); return Promise.resolve(new Response(JSON.stringify({ ok: true, again: false, opened: 'reply-uuid-1', message: { state: 'queued', id: 'm1' } }), { status: 200, headers: { 'Content-Type': 'application/json' } })); }
    return f(u, o); }; })()"""

# api/chat reads the page makes after its first
READS = """(() => { window.__reads = 0; const f = window.fetch; window.fetch = (u, o) => { if (String(u) === 'api/chat') window.__reads++; return f(u, o); }; })()"""


def world() -> dict:
    now = int(time.time())
    return api_chat(motion=[{"text": "drawing slide 4", "at": now - 300}, {"text": "writing the budget note", "at": now - 60}])


def show(browser, served, monkeypatch, path, mark, size, doc=None, advanced=False, scheme="dark", scripts=()) -> None:
    open_at(browser, served, monkeypatch, path, size, scheme, doc=doc or world(), ready="", advanced=advanced, scripts=scripts)
    assert wait_for(browser, f"document.body.classList.contains('{mark}') && ({STRIP_UP})", 20.0), browser.evaluate(
        "[document.body.className, document.getElementById('v3-bar').className, location.href]")


def chat_view(browser, served, monkeypatch, size, doc=None) -> None:
    open_at(browser, served, monkeypatch, "/chat", size, doc=doc or world(), ready="")
    assert wait_for(browser, f"document.body.classList.contains('chat-session') && ({STRIP_UP})", 20.0)


@pytest.mark.parametrize("size", [pytest.param((1280, 800), id="desktop"), pytest.param((412, 915), id="phone-412"), pytest.param((360, 740), id="phone-360")])
@pytest.mark.parametrize("path, mark", PAGES)
def test_every_page_draws_the_strip_with_the_chat_pages_counts_and_rows(served, browser, monkeypatch, size, path, mark):
    chat_view(browser, served, monkeypatch, size)
    want = browser.evaluate(TABS)
    browser.evaluate("document.getElementById('chat-strip-tab-move').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-wait-panel').hidden", 5.0)
    browser.evaluate("document.getElementById('chat-strip-tab-onit').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden", 5.0)
    rows = browser.evaluate(ROWS)
    assert len(want) == 2 and rows["move"] and rows["onit"], (want, rows)

    show(browser, served, monkeypatch, path, mark, size)
    assert browser.evaluate("!!document.getElementById('chat-strip-wait').closest('#v3-bar') && !document.getElementById('v3-bar').classList.contains('v3-nostrip')")
    assert browser.evaluate(TABS) == want
    browser.evaluate("document.getElementById('chat-strip-tab-onit').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden", 5.0)
    browser.evaluate("document.getElementById('chat-strip-tab-move').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-wait-panel').hidden", 5.0)
    assert browser.evaluate(ROWS) == rows


def test_the_strip_follows_the_one_api_chat_read_on_another_page(served, browser, monkeypatch):
    show(browser, served, monkeypatch, "/overview", "overview-open", DESKTOP, scripts=(READS,))
    assert browser.evaluate(TABS)[0].endswith("2")
    browser.evaluate("window.__reads = 0; ''")
    browser.evaluate("window.__chat = Object.assign({}, window.__chat, { waiting: window.__chat.waiting.concat([{ id: 'item#3', subject: 'A third move', url: '' }]) }); loadChatMarks(); ''")
    assert wait_for(browser, f"{TABS}[0].endsWith('3')", 8.0)
    assert browser.evaluate("window.__reads") == 1, "one read for the change: the strip has no poll of its own"


@pytest.mark.parametrize("size", [pytest.param(DESKTOP, id="desktop"), pytest.param((412, 915), id="phone")])
def test_a_line_of_the_second_list_pressed_on_another_page_opens_the_chat_view(served, browser, monkeypatch, size):
    show(browser, served, monkeypatch, "/overview", "overview-open", size)
    browser.evaluate("document.getElementById('chat-strip-tab-onit').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-onit-panel').hidden", 5.0)
    browser.evaluate("document.querySelector('#chat-strip-onit-panel .back-row .wait-line').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('chat-session') && !document.body.classList.contains('overview-open')", 10.0)
    assert wait_for(browser, "document.getElementById('chat-strip-onit-panel').hidden", 5.0), "the list closes with the move"


def test_a_title_of_the_first_list_opens_its_item_over_the_page(served, browser, monkeypatch):
    show(browser, served, monkeypatch, "/search", "search-open", DESKTOP)
    browser.evaluate("document.getElementById('chat-strip-tab-move').click(); ''")
    assert wait_for(browser, "!document.getElementById('chat-strip-wait-panel').hidden", 5.0)
    browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row button.v3-title').click(); ''")
    browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row a.v3-page').click(); ''")   # a wide screen: the title opens the row, its link the item
    assert wait_for(browser, "!document.getElementById('v3-item').hidden", 10.0)
    assert browser.evaluate("document.body.classList.contains('search-open') && !document.body.classList.contains('chat-session')"), "the page stays under the sheet"


def test_the_answer_ready_press_from_another_page_opens_the_reply_and_the_chat_view(served, browser, monkeypatch):
    now = int(time.time())
    doc = api_chat(waiting=[], motion=[{"text": "Draft the reply", "at": now - 100, "state": "answer-ready", "answer": "reply-uuid-1", "pressable": True, "reply_head": "Here is the draft"}])
    show(browser, served, monkeypatch, "/overview", "overview-open", DESKTOP, doc=doc, scripts=(RECORD,))
    browser.evaluate("document.getElementById('chat-strip-tab-onit').click(); ''")
    assert wait_for(browser, "!!document.querySelector('#chat-strip-onit-panel .back-row.pressable')", 5.0)
    browser.evaluate("document.querySelector('#chat-strip-onit-panel .back-row.pressable').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('chat-session')", 10.0)
    assert browser.evaluate("window.__press") == [{"uuid": "reply-uuid-1"}]


# ── one row on a phone ───────────────────────────────────────────────────────
ONE_ROW = """(() => { const q = (s) => document.querySelector(s), bar = q('#v3-bar').getBoundingClientRect();
  const shown = (e) => !!e && e.getClientRects().length > 0, mid = (e) => { const b = e.getBoundingClientRect(); return (b.top + b.bottom) / 2 - bar.top; };
  const tabs = [...document.querySelectorAll('#v3-bar .wait-tab')];
  const parts = ['#top-menu-btn', '#v3-rail-open', '#v3-home'].map(q).filter(shown);
  return { barH: bar.height, mids: parts.map(mid), n: tabs.length, tabsDrawn: tabs.filter(shown).length, drawn: ['#menu-reload', '#shell-btn'].map(q).filter(shown).map((e) => e.id),
           drawerRight: shown(q('#v3-rail-open')) ? q('#v3-rail-open').getBoundingClientRect().right : 0, scrollW: document.documentElement.scrollWidth, innerW: innerWidth,
           home: shown(q('#v3-home')) }; })()"""


@pytest.mark.parametrize("advanced", [False, True], ids=["advanced-off", "advanced-on"])
@pytest.mark.parametrize("path, mark", PAGES[:2])
@pytest.mark.parametrize("size", [pytest.param((320, 640), id="320"), pytest.param((360, 740), id="360"), pytest.param((390, 844), id="390"), pytest.param((412, 915), id="412")])
def test_a_phones_bar_stays_one_row_with_the_strip_on_the_overview_and_search(served, browser, monkeypatch, size, path, mark, advanced):
    """A phone's bar holds the drawer's button, the logo and the menu's button on one row: the strip's tabs, Reload and Shell are not drawn there (the drawer's On it row and
    the account popup's Shell and Reload rows hold them, held in test_v3_strip_cleared_ui)."""
    show(browser, served, monkeypatch, path, mark, size, advanced=advanced)
    time.sleep(0.5)
    g = browser.evaluate(ONE_ROW)
    assert g["barH"] <= 46 and g["drawn"] == [], g
    assert g["n"] == 2 and g["tabsDrawn"] == 0, g          # the tabs stay in the page for the drawer's rows, drawn none
    assert all(0 <= m <= 46 for m in g["mids"]) and max(g["mids"]) - min(g["mids"]) <= 6, g          # every control on the one row
    assert g["drawerRight"] > 0 and g["home"], g   # the logo is the icon alone beside the drawer's button
    assert g["scrollW"] <= g["innerW"], g
    m = browser.evaluate(MEASURE)
    assert not m["reloadShown"] and not m["shellShown"], "a phone's bar draws neither Reload nor Shell"
    assert browser.evaluate("!document.getElementById('v3-bar-search') && !!document.getElementById('v3-nav-onit')"), "the drawer holds the On it row"


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_menu_and_the_shell_button_work_beside_the_strip_on_the_overview(served, browser, monkeypatch, scheme):
    show(browser, served, monkeypatch, "/overview", "overview-open", (412, 915), advanced=True, scheme=scheme)
    browser.evaluate("document.getElementById('top-menu-btn').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('top-menu-open') && document.getElementById('top-tools').getClientRects().length > 0", 5.0)
    t = browser.evaluate("(() => { const r = document.getElementById('top-tools').getBoundingClientRect(); return [r.left, r.right, r.bottom, innerWidth, innerHeight]; })()")
    assert t[0] >= 0 and t[1] <= t[3] and t[2] <= t[4], t
    assert browser.evaluate("document.getElementById('shell-btn').getClientRects().length === 0 && document.getElementById('v3-bar').contains(document.getElementById('chat-strip-wait'))"), "a phone's bar draws no Shell button"
    open_menu(browser)   # the Shell row of the account popup is the phone's way to the shell
    assert browser.evaluate("document.getElementById('v3-acc-shell').getClientRects().length > 0")
    browser.evaluate("document.getElementById('v3-acc-shell').click(); ''")
    assert wait_for(browser, "shell.open === true && document.body.classList.contains('shell-open')", 10.0)
