"""The /v3 page's sidebar in a headless Chromium (skipped when none is installed; GitHub CI runs it). Its search box and unread count are test_v3_rail_ui.py, the
entries of its foot are test_v3_menu_ui.py, the bar beside it is test_v3_bar_ui.py. All names are invented.

The sidebar is the page's own sidebar element, the one sidebar of /v3, drawn always (Advanced gates entries inside it, not the sidebar). Held, in a window of
390 x 844 (a phone), 800 x 800 and 1280 x 800, in the light and the dark scheme where a colour matters:
  - it is on the chat and on pages that are not the chat (the Overview, the Search page), Advanced off and on; there is no second sidebar;
  - the wordmark is a link to the chat (the chat session's own view), on every page, and a phone's drawer closes behind it;
  - what the ⋯ menu held (Theme, Language, the Advanced switch, the version line) is inside the sidebar's foot and works there; the ⋯ button is not drawn with
    Advanced off, and with it on its menu holds only what belongs to the open session (its facts, the Chat / Terminal switch);
  - a wide window docks it: 260 px open, 60 px folded to icons; with no saved choice it is open from 1100 px and folded below; the fold button saves the
    choice in this browser and it is there after a reload; the icon rail's search button opens it for the page without saving; Ctrl+K does the same;
  - a phone has the drawer: opened by the bar's button, closed by its own toggle (the same spot), Escape, a tap outside it, a row or Back; the fold choice does not touch it;
  - the thread keeps at least 540 px at 800 px with the sidebar open, and nothing scrolls sideways at any of the three widths, open or folded;
  - the fold button has aria-expanded, every target is 44 px, a keyboard focus is drawn, the colours are set for both schemes;
  - the strip (its one tab, Your move) stays in the top bar.
Not held here: the installed app's drawer gesture, a screen reader's reading of the rail."""

from __future__ import annotations

import json
import time

import pytest

from conftest import CHAT_READY, NAME
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE, api_chat
from helpers_v3_bar_ui import SCHEMES, STRIP_UP, key, open_at, steady
from helpers_v3_menu_ui import CONFIG, VERSION, click, click_at, ctrl_k
from helpers_v3_rail_ui import CONTRAST, SESSIONS_STUB, SHOWN, add_peers, open_account_pop, open_drawer, press, reap, save_advanced  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

MID = (800, 800)
SIDE = "sala-v3-side"
WIDTH = "document.getElementById('sidebar').getBoundingClientRect().width"
OVERFLOW = "document.documentElement.scrollWidth - innerWidth"
STATE = "document.documentElement.getAttribute('data-v3-side')"
PAGES = [pytest.param("/chat", id="chat"), pytest.param("/v3/overview", id="overview"), pytest.param("/v3/search?q=needle", id="search")]


# the Sessions group's rows, by the Advanced switch (the test server's account is the owner's, so Usage is there with it off too)
ROWS = {False: ["v3-go-chat", "v3-go-overview", "v3-go-jobs", "v3-go-usage"], True: ["v3-go-chat", "v3-go-overview", "v3-go-jobs", "v3-go-schedules", "v3-go-machines", "v3-go-usage"]}


def side_at(browser, served, monkeypatch, path="/chat", size=DESKTOP, scheme="light", on=False, scripts=(), peers=False) -> None:
    """`path` in `size` and `scheme`, Advanced saved `on`; waits until the sidebar has been drawn."""
    if peers:
        add_peers(served)
    save_advanced(served, on)
    open_at(browser, served, monkeypatch, path, size, scheme, doc=api_chat(), scripts=[SESSIONS_STUB, *scripts], ready=CHAT_READY if path == "/chat" else "")
    assert wait_for(browser, "!!document.getElementById('v3-wordmark') && !!document.getElementById('v3-go-chat') && !!document.getElementById(%s)" % json.dumps("v3-advanced"), 20.0)
    assert wait_for(browser, "document.documentElement.hasAttribute('data-v3-side')", 10.0)
    # data-v3-side is set when the script loads, before the saved prefs are read: the page is in step with the switch only when the gate has taken the Schedules and Machines rows
    # out (off) or kept it (on) and the rail has set data-v3-advanced, which un-hides it
    gate = f"!!document.getElementById('v3-go-schedules') === {json.dumps(on)} && document.documentElement.hasAttribute('data-v3-advanced') === {json.dumps(on)}"
    assert wait_for(browser, gate, 20.0), browser.evaluate("[...document.querySelectorAll('#v3-screens-top .v3-nav, #v3-screens .v3-nav')].map((a) => a.id)")


def reload(browser) -> None:
    browser.evaluate("window.__stale = true; location.reload(); ''")
    browser.wait_ready(f"{CHAT_READY} && !window.__stale")
    assert wait_for(browser, "!!document.getElementById('v3-wordmark') && document.documentElement.hasAttribute('data-v3-side')", 20.0)


def settle(browser) -> None:
    """A headless page has no frame to draw a width change: the transitions are finished by hand before anything is measured."""
    browser.evaluate("document.getAnimations().forEach((a) => a.finish()); ''")


def fold(browser) -> None:
    before = browser.evaluate(STATE)
    press(browser, "#v3-side-fold")
    assert wait_for(browser, f"{STATE} !== {json.dumps(before)}", 5.0)
    settle(browser)


# ── it is there ──────────────────────────────────────────────────────────────
# the saved prefs answer late: the page has its sidebar (data-v3-side) well before its Advanced gate has run
SLOW_PREFS = """(() => { const real = window.fetch.bind(window);
  window.fetch = (input, init) => (typeof input === 'string' && /api\\/prefs/.test(input) && !(init && init.method && init.method !== 'GET')
    ? new Promise((r) => setTimeout(r, 1500)).then(() => real(input, init)) : real(input, init)); })();"""


@pytest.mark.parametrize("on", [False, True], ids=["advanced-off", "advanced-on"])
def test_side_at_returns_only_after_the_advanced_gate_has_run(served, browser, monkeypatch, on):
    side_at(browser, served, monkeypatch, "/v3/search?q=needle", DESKTOP, on=on, scripts=[SLOW_PREFS])
    nav = browser.evaluate(f"[...document.querySelectorAll('#v3-screens-top .v3-nav:not(.v3-nav-folded), #v3-screens .v3-nav:not(.v3-nav-folded)')].filter({SHOWN}).map((a) => a.id)")
    assert nav == ROWS[on], nav


@pytest.mark.parametrize("on", [False, True], ids=["advanced-off", "advanced-on"])
@pytest.mark.parametrize("path", PAGES)
def test_the_sidebar_is_on_the_chat_and_on_pages_that_are_not_the_chat_docked_on_a_wide_window(served, browser, monkeypatch, path, on):
    side_at(browser, served, monkeypatch, path, DESKTOP, on=on)
    got = browser.evaluate(f"""({{ side: {SHOWN}(document.getElementById('sidebar')), mark: {SHOWN}(document.getElementById('v3-wordmark')),
      nav: [...document.querySelectorAll('#v3-screens-top .v3-nav:not(.v3-nav-folded), #v3-screens .v3-nav:not(.v3-nav-folded)')].filter({SHOWN}).map((a) => a.id), width: {WIDTH}, pos: getComputedStyle(document.getElementById('sidebar')).position,
      sidebars: document.querySelectorAll('#sidebar, #v3-sidebar, .v3-sidebar').length, asides: document.querySelectorAll('aside').length,
      open:{SHOWN}(document.getElementById('v3-rail-open')), search: {SHOWN}(document.getElementById('side-q')) }})""")
    assert got["side"] and got["mark"] and got["pos"] == "static" and got["width"] == 260, got
    assert got["nav"] == ROWS[on], got
    assert got["sidebars"] == 1 and got["asides"] == 1 and not got["open"] and got["search"], "one sidebar, and no drawer button on a wide window"


@pytest.mark.parametrize("on", [False, True], ids=["advanced-off", "advanced-on"])
@pytest.mark.parametrize("path", PAGES)
def test_on_a_phone_the_sidebar_is_the_drawer_the_bars_button_opens_on_the_chat_and_on_other_pages(served, browser, monkeypatch, path, on):
    side_at(browser, served, monkeypatch, path, PHONE, on=on)
    shut = browser.evaluate(f"({{ side: {SHOWN}(document.getElementById('sidebar')), button: {SHOWN}(document.getElementById('v3-rail-open')), overflow: {OVERFLOW} }})")
    assert shut == {"side": False, "button": True, "overflow": 0}, shut
    open_drawer(browser)
    got = browser.evaluate(f"""({{ mark: {SHOWN}(document.getElementById('v3-wordmark')), label: {SHOWN}(document.querySelector('#v3-go-chat .v3-lbl')),
      nav: [...document.querySelectorAll('#v3-screens-top .v3-nav:not(.v3-nav-folded), #v3-screens .v3-nav:not(.v3-nav-folded)')].filter({SHOWN}).map((a) => a.id), fold: {SHOWN}(document.getElementById('v3-side-fold')),
      tabs: [...document.querySelectorAll('#v3-tabs .v3-tab')].filter({SHOWN}).map((a) => a.id), search: {SHOWN}(document.getElementById('side-q')),
      close: {SHOWN}(document.getElementById('side-close')), overflow: {OVERFLOW} }})""")
    assert got["mark"] and got["fold"] and got["search"] and not got["close"] and got["overflow"] == 0, got
    # the drawer holds the whole menu (the bar's tabs are Chat and Overview too), the search box and the foot
    assert got["label"] is True and got["nav"] == ROWS[on], got
    assert got["tabs"] == ["v3-tab-chat", "v3-tab-overview", "v3-tab-jobs"], got


# ── the wordmark ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
@pytest.mark.parametrize("path", [pytest.param("/v3/overview", id="overview"), pytest.param("/v3/search?q=needle", id="search")])
def test_the_wordmark_goes_to_the_chat_from_a_page_that_is_not_the_chat(served, browser, monkeypatch, path, size):
    side_at(browser, served, monkeypatch, path, size)
    assert browser.evaluate("document.getElementById('v3-wordmark').getAttribute('href')") == browser.evaluate("document.getElementById('v3-go-chat').getAttribute('href')")
    assert browser.evaluate("new URL(document.getElementById('v3-wordmark').href).pathname").endswith("/chat")
    assert browser.evaluate("document.getElementById('v3-wordmark').textContent.trim()"), "the name is drawn"
    browser.evaluate("window.__same = true; ''")
    if size == PHONE:
        open_drawer(browser)
    click(browser, "#v3-wordmark")
    assert wait_for(browser, "location.pathname.endsWith('/chat') && !document.body.classList.contains('overview-open') && document.getElementById('chat-pane').getClientRects().length > 0", 10.0), browser.evaluate("location.href")
    assert browser.evaluate("window.__same") is True, "in place, no reload"
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0), "a phone's drawer closes behind it"
    assert browser.evaluate("document.getElementById('v3-go-chat').getAttribute('aria-current')") == "page"
    if size == PHONE:
        assert browser.evaluate("document.getElementById('v3-tab-chat').getAttribute('aria-current')") == "page", "the bar's Chat tab is the open one"


def test_the_wordmark_goes_to_the_chat_session_not_to_the_session_that_is_open(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/v3/s/peer-3", DESKTOP, on=True, peers=True)
    assert wait_for(browser, "state.selected === 'peer-3'", 10.0)
    assert browser.evaluate("new URL(document.getElementById('v3-wordmark').href).pathname").endswith("/chat")
    click(browser, "#v3-wordmark")
    assert wait_for(browser, f"location.pathname.endsWith('/chat') && state.selected === {json.dumps(NAME)}", 10.0), browser.evaluate("location.href")


# ── what the ⋯ menu held ─────────────────────────────────────────────────────
@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_the_entries_the_menu_held_are_reachable_inside_the_sidebar_and_work_there(served, browser, monkeypatch, size):
    side_at(browser, served, monkeypatch, "/chat", size, scripts=[CONFIG])
    if size == PHONE:
        open_drawer(browser)
    click(browser, "#v3-acc-row")   # the controls are in the popup the account row opens; the version line stays in the foot
    assert wait_for(browser, "!document.getElementById('v3-acc-pop').hidden", 5.0)
    got = browser.evaluate(f"""(() => {{ const f = document.getElementById('v3-side-foot'), pop = document.getElementById('v3-acc-pop'), q = (s) => document.querySelector(s);
      const ids = ['v3-theme', 'v3-advanced', 'v3-version'], inFoot = (s) => !!q(s) && (s === '#v3-version' ? f : pop).contains(q(s));
      return {{ side: {{ foot: !!f && document.getElementById('sidebar').contains(f), theme: inFoot('#v3-theme'), lang: [...document.querySelectorAll('.side-lang button')].every((b) => pop.contains(b)),
        adv: inFoot('#v3-advanced'), version: inFoot('#v3-version'), account: inFoot('#v3-sec-account') && f.contains(q('#v3-acc-row')) }},
        shown: ids.map((i) => [i, {SHOWN}(document.getElementById(i))]), inMenu: !!q('#top-tools #v3-theme, #top-tools #v3-advanced, #top-tools .side-lang, #top-tools #v3-version, #top-tools #side-search'),
        search: !!q('#sidebar #side-search'), dots: q('#v3-version') && q('#v3-version').textContent }} }})()""")
    assert got["side"] == {"foot": True, "theme": True, "lang": True, "adv": True, "version": True, "account": True}, got
    assert all(s for _, s in got["shown"]) and got["inMenu"] is False and got["search"] is True and got["dots"] == VERSION, got
    click(browser, "#v3-theme")                                                       # Theme steps Auto -> Light
    assert wait_for(browser, "document.documentElement.getAttribute('data-theme') === 'light'", 5.0)
    click(browser, ".side-lang [data-lang='ko']")                                   # Language words the page at once
    assert wait_for(browser, "document.documentElement.lang === 'ko'", 5.0)
    click(browser, ".side-lang [data-lang='en']")
    assert wait_for(browser, "document.documentElement.lang === 'en'", 5.0)
    click(browser, "#v3-advanced")                                                    # Advanced: saved on the server, the gated pieces come in place
    assert wait_for(browser, "state.prefs.v3Advanced === true && !!document.getElementById('v3-go-schedules')", 10.0)
    assert browser.evaluate("location.pathname").endswith("/chat"), "no navigation"


def test_the_more_button_is_not_drawn_with_advanced_off_and_with_it_on_its_menu_holds_only_what_belongs_to_the_open_session(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, on=False)
    assert browser.evaluate(f"{SHOWN}(document.getElementById('top-menu-btn'))") is False, "an empty menu has no button"
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, on=True)
    assert wait_for(browser, f"{SHOWN}(document.getElementById('top-menu-btn'))", 10.0)
    press(browser, "#top-menu-btn")
    assert wait_for(browser, "document.body.classList.contains('top-menu-open')", 5.0)
    got = browser.evaluate("""({ sections: [...document.querySelectorAll('#top-tools section')].map((s) => s.id), tabs: !!document.querySelector('#top-tools .tabs'), facts: !!document.getElementById('menu-session'),
      searchIn: !!document.querySelector('#top-tools #side-search'), advanced: !!document.querySelector('#top-tools #v3-advanced'), fleet: !!document.querySelector('#top-tools #v3-screens') })""")
    assert got["sections"] == ["menu-session", "menu-view"] and got["tabs"] and got["facts"] and not got["searchIn"] and not got["advanced"] and not got["fleet"], got
    assert browser.evaluate("!!document.querySelector('#sidebar #v3-go-schedules') && !!document.querySelector('#sidebar #v3-go-machines')"), "Schedules and Machines are rows of the sidebar's Sessions group"


# ── fold ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size, want", [((1280, 800), "open"), ((1100, 800), "open"), ((1099, 800), "folded"), (MID, "folded")], ids=["1280", "1100", "1099", "800"])
def test_with_no_saved_choice_the_sidebar_is_open_from_1100_px_and_folded_below(served, browser, monkeypatch, size, want):
    side_at(browser, served, monkeypatch, "/chat", size)
    assert browser.evaluate(f"localStorage.getItem({json.dumps(SIDE)})") is None
    assert browser.evaluate(STATE) == want
    assert browser.evaluate(WIDTH) == (260 if want == "open" else 60)
    assert browser.evaluate("document.getElementById('v3-side-fold').getAttribute('aria-expanded')") == str(want == "open").lower()


def test_the_fold_button_folds_to_an_icon_rail_and_the_choice_is_there_after_a_reload(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, on=True)
    assert browser.evaluate(STATE) == "open"
    fold(browser)
    got = browser.evaluate(f"""({{ state: {STATE}, saved: localStorage.getItem({json.dumps(SIDE)}), width: {WIDTH}, expanded: document.getElementById('v3-side-fold').getAttribute('aria-expanded'),
      labels: [...document.querySelectorAll('#sidebar .v3-lbl')].filter({SHOWN}).length, search: {SHOWN}(document.getElementById('v3-sec-search')), foot: {SHOWN}(document.getElementById('v3-side-foot')), footKids: [...document.getElementById('v3-side-foot').children].filter({SHOWN}).map((e) => e.id),
      icons:[...document.querySelectorAll('#v3-screens-top .v3-nav, #v3-screens .v3-nav')].filter({SHOWN}).map((a) => a.id),
      names: [...document.querySelectorAll('#v3-screens-top .v3-nav, #v3-screens .v3-nav')].filter({SHOWN}).every((a) => !!a.getAttribute('aria-label')), mark: {SHOWN}(document.getElementById('v3-wordmark')),
      mainLeft: document.getElementById('main').getBoundingClientRect().left, overflow: {OVERFLOW} }})""")
    assert got["state"] == "folded" and got["saved"] == "folded" and got["width"] == 60 and got["expanded"] == "false", got
    assert got["labels"] == 0 and not got["search"] and got["foot"] and got["footKids"] == ["v3-acc-row"] and got["names"] and not got["mark"], got   # the rail's foot is the account avatar alone
    assert got["icons"] == ["v3-nav-search"] + ROWS[True] and got["mainLeft"] == 60 and got["overflow"] == 0, got
    reload(browser)
    assert browser.evaluate(STATE) == "folded" and browser.evaluate(WIDTH) == 60 and browser.evaluate(f"localStorage.getItem({json.dumps(SIDE)})") == "folded"
    fold(browser)
    assert browser.evaluate(STATE) == "open" and browser.evaluate(WIDTH) == 260 and browser.evaluate(f"localStorage.getItem({json.dumps(SIDE)})") == "open"
    reload(browser)
    assert browser.evaluate(STATE) == "open" and browser.evaluate(WIDTH) == 260


def test_a_choice_made_below_1100_px_wins_over_the_default_after_a_reload(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", MID)
    assert browser.evaluate(STATE) == "folded"
    fold(browser)                                                  # open at 800 px: the thread keeps 540
    assert browser.evaluate(WIDTH) == 260 and browser.evaluate("document.getElementById('chat-pane').getBoundingClientRect().width") >= 540
    reload(browser)
    assert browser.evaluate(STATE) == "open" and browser.evaluate(f"localStorage.getItem({json.dumps(SIDE)})") == "open"
    assert browser.evaluate(OVERFLOW) == 0


def test_the_icon_rails_search_button_and_ctrl_k_open_it_for_the_page_without_saving_the_choice(served, browser, monkeypatch):
    side_at(browser, served, monkeypatch, "/chat", MID, on=True)
    assert browser.evaluate(STATE) == "folded"
    click(browser, "#v3-nav-search")
    assert wait_for(browser, f"{STATE} === 'open' && document.activeElement && document.activeElement.id === 'side-q'", 5.0), browser.evaluate("document.activeElement && document.activeElement.id")
    assert browser.evaluate(f"localStorage.getItem({json.dumps(SIDE)})") is None, "opened for this page only"
    reload(browser)
    assert browser.evaluate(STATE) == "folded"
    browser.evaluate("document.activeElement && document.activeElement.blur(); ''")
    ctrl_k(browser)
    assert wait_for(browser, f"{STATE} === 'open' && document.activeElement && document.activeElement.id === 'side-q'", 5.0), browser.evaluate("document.activeElement && document.activeElement.id")


# ── the phone's drawer ───────────────────────────────────────────────────────
@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_phone_drawer_opens_from_the_bar_and_closes_on_escape_and_on_a_tap_outside_whatever_the_saved_fold(served, browser, monkeypatch, scheme):
    side_at(browser, served, monkeypatch, "/chat", PHONE, scheme)
    browser.evaluate(f"localStorage.setItem({json.dumps(SIDE)}, 'folded'); ''")
    reload(browser)
    assert browser.evaluate("document.getElementById('v3-rail-open').getAttribute('aria-expanded')") == "false"
    open_drawer(browser)
    got = browser.evaluate(f"""({{ expanded: document.getElementById('v3-rail-open').getAttribute('aria-expanded'), width: {WIDTH}, label: {SHOWN}(document.querySelector('#v3-go-overview .v3-lbl')),
      search: {SHOWN}(document.getElementById('side-q')), foot: {SHOWN}(document.getElementById('v3-side-foot')), scrim: {SHOWN}(document.getElementById('scrim')), overflow: {OVERFLOW} }})""")
    assert got["expanded"] == "true" and got["label"] and got["search"] and got["foot"] and got["scrim"] and 200 <= got["width"] <= 300 and got["overflow"] == 0, got
    key(browser, "Escape", "Escape", 27)                                            # Escape
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    assert wait_for(browser, "document.activeElement && document.activeElement.id === 'v3-rail-open'", 5.0), "the focus is back on the bar's button"
    assert browser.evaluate("document.getElementById('v3-rail-open').getAttribute('aria-expanded')") == "false"
    open_drawer(browser)
    right = browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().right")
    click_at(browser, (right + 390) / 2, 500)                                       # a tap outside the drawer
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    open_drawer(browser)
    press(browser, "#v3-side-fold")                                               # the toggle in its top row, where the bar's button is
    assert wait_for(browser, "!document.body.classList.contains('side-open')", 5.0)
    assert browser.evaluate(f"localStorage.getItem({json.dumps(SIDE)})") == "folded", "the drawer does not touch the saved fold"


# ── the sizes ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("folded", [False, True], ids=["open", "folded"])
@pytest.mark.parametrize("size", [PHONE, MID, DESKTOP], ids=["390", "800", "1280"])
@pytest.mark.parametrize("path", PAGES[:2])
def test_nothing_scrolls_sideways_at_390_800_and_1280_open_or_folded_and_the_thread_keeps_540_with_the_sidebar_open(served, browser, monkeypatch, path, size, folded):
    side_at(browser, served, monkeypatch, path, size, on=True, peers=True)
    if size != PHONE and (browser.evaluate(STATE) == "folded") != folded:
        fold(browser)
    elif size == PHONE:
        assert browser.evaluate(OVERFLOW) == 0
        open_drawer(browser)
    time.sleep(0.2)
    m = browser.evaluate(f"""(() => {{ const b = (s) => {{ const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return {{ l: r.left, r: r.right, w: r.width }}; }};
      return {{ overflow: {OVERFLOW}, side: b('#sidebar'), main: b('#main'), pane: b('#chat-pane'), bar: b('#v3-bar'), search: document.getElementById('v3-sec-search').scrollWidth - document.getElementById('v3-sec-search').clientWidth,
        foot: document.getElementById('v3-side-foot').scrollWidth - document.getElementById('v3-side-foot').clientWidth, w: innerWidth }}; }})()""")
    assert m["overflow"] == 0 and m["bar"]["r"] <= m["w"] + 0.5 and m["search"] <= 0 and m["foot"] <= 0, m
    if size != PHONE:
        assert m["side"]["r"] <= m["main"]["l"] + 1 and m["main"]["r"] <= m["w"] + 0.5, m
        if path == "/chat":
            assert m["pane"]["w"] >= (540 if not folded else 700), m


# ── a11y ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("folded", [False, True], ids=["open", "folded"])
def test_every_target_in_the_sidebar_is_44_px_and_the_toggle_says_whether_it_is_expanded(served, browser, monkeypatch, folded):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, on=True, peers=True)
    if folded:
        fold(browser)
    assert browser.evaluate("document.getElementById('v3-side-fold').getAttribute('aria-expanded')") == ("false" if folded else "true")
    assert browser.evaluate("document.getElementById('v3-side-fold').getAttribute('aria-controls')") == "sidebar" and browser.evaluate("!!document.getElementById('v3-side-fold').getAttribute('aria-label')")
    if not folded:
        open_account_pop(browser)   # the theme, language and Advanced rows are in the popup the account row opens
    small = browser.evaluate(f"""[...document.querySelectorAll('#v3-wordmark, #v3-side-fold, #v3-screens-top .v3-nav, #v3-screens .v3-nav, #v3-sec-search .v3-search, #v3-side-foot a, #v3-acc-row, #v3-sec-advanced .v3-row, #v3-theme')]
      .filter({SHOWN}).map((e) => ({{ id: e.id || e.className, h: e.getBoundingClientRect().height, w: e.getBoundingClientRect().width }})).filter((r) => r.h < 43.9 || (r.id.includes('fold') && r.w < 43.9))""")
    assert small == [], small
    if not folded:
        taps = browser.evaluate("""[...document.querySelectorAll('#v3-acc-pop .side-lang button')].map((b) => { const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
          return [-20, 0, 20].map((d) => { const n = document.elementFromPoint(x, y + d); return !!n && b.contains(n); }); })""")
        assert len(taps) == 2 and all(all(t) for t in taps), taps
        assert browser.evaluate("[...document.querySelectorAll('#v3-acc-pop .v3-row')].filter(%s).every((r) => r.getBoundingClientRect().height >= 43.9)" % SHOWN)
    names = browser.evaluate("[...document.querySelectorAll('#sidebar a, #sidebar button')].filter(%s).filter((e) => !(e.textContent.trim() || e.getAttribute('aria-label') || e.labels)).map((e) => e.id || e.className)" % SHOWN)
    assert names == [], names


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_keyboard_focus_is_drawn_on_every_kind_of_entry_and_the_colours_are_set_for_the_scheme(served, browser, monkeypatch, scheme):
    side_at(browser, served, monkeypatch, "/chat", DESKTOP, scheme, on=True, peers=True)
    key(browser, "Shift", "ShiftLeft", 16)                                          # the last input is a key: a script's focus() then draws a keyboard ring
    for sel in ("#v3-wordmark", "#v3-side-fold", "#v3-go-overview", "#v3-acc-row", "#v3-theme", "#v3-advanced"):
        if sel == "#v3-theme":
            open_account_pop(browser)   # the theme button and the switch are in the popup (focus moving out of the popup shuts it: they come last)
        ring = browser.evaluate(f"(() => {{ const e = document.querySelector({json.dumps(sel)}); e.focus(); const s = getComputedStyle(e); return [e.matches(':focus-visible'), s.outlineStyle, s.outlineWidth, s.outlineColor]; }})()")
        assert ring[0] and ring[1] != "none" and float(ring[2].rstrip("px")) >= 2 and ring[3] not in ("rgba(0, 0, 0, 0)", "transparent"), (sel, ring)
    pairs = [["#v3-go-overview", "#sidebar"], ["#v3-go-chat", "#v3-go-chat"], ["#v3-wordmark", "#sidebar"], ["#v3-side-fold", "#sidebar"], ["#v3-side-foot .v3-grow", "#sidebar"]]
    for r in browser.evaluate(f"{CONTRAST}({json.dumps(pairs)})"):
        assert r["ratio"] >= 4.5, r
    palette = browser.evaluate("['--v3r-ring', '--v3r-rule', '--v3r-sel-bg'].map((k) => getComputedStyle(document.documentElement).getPropertyValue(k).trim())")
    assert all(palette), palette
    assert (palette[0] == "#8ab4f8") == (scheme == "dark") and (palette[1] == "#3a3a3c") == (scheme == "dark"), (scheme, palette)


# ── the bar ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_strip_your_move_stays_in_the_top_bar(served, browser, monkeypatch, size):
    side_at(browser, served, monkeypatch, "/chat", size, on=True)
    assert wait_for(browser, STRIP_UP, 15.0)
    steady(browser, "#chat-pane")
    got = browser.evaluate(f"""({{ inBar: document.getElementById('v3-bar').contains(document.getElementById('chat-strip-wait')), inSide: document.getElementById('sidebar').contains(document.getElementById('chat-strip-wait')),
      tabs: [...document.querySelectorAll('#v3-bar-strip .wait-tab')].map((t) => t.textContent.trim().slice(0, 12)), shown: {SHOWN}(document.getElementById('chat-strip-wait')),
      bar: document.getElementById('v3-bar').getBoundingClientRect().toJSON() }})""")
    assert got["inBar"] and not got["inSide"] and got["shown"] and len(got["tabs"]) == 1 and got["bar"]["top"] <= 1 and got["bar"]["right"] <= (390 if size == PHONE else 1280) + 0.5, got
    if size == DESKTOP:
        assert got["bar"]["left"] >= 259, "the bar starts beside the docked sidebar"
