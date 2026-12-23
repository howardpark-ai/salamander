"""The one rule of Back on a phone (app.js, "selection, address, history"; web/README.md, *Back*): Back closes the open panel, menu or dialog first; else it shows the page
that was shown before; it leaves sala only from the first screen. Driven in a headless Chromium at 390 px with the browser's own history and real taps (DevTools `Input`),
a sentinel page before sala so that leaving it can be asserted.

The board is the stand-in of helpers_board_stub.py, its home given here the two kinds of row a board page has: a row the board's own script opens in place (the panel over
the home, nothing fetched), and a row that is a link to the home with `?item=` (the shell fetches the page again and the board's script opens the panel on it). As the
board's own script does in the fragment, the stand-in answers any popstate from the address the fragment was drawn for (its data-url): no item there closes the panel, an
item there opens that one again."""

from __future__ import annotations

import json
import time

import pytest

import helpers_board_stub as stubmod
from helpers_back_button import SENTINEL, settle, tap
from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

PHONE = (390, 844)

BOOT = r"""(function(){var off=null,pop=null;window.SSI_init=function(root){if(off){document.removeEventListener('click',off);off=null}
if(pop){window.removeEventListener('popstate',pop);pop=null}
var w=root.querySelector('[data-ss-fragment]'),p=w&&w.querySelector('#brief');if(!p)return;
p.querySelector('[data-bact=close]').onclick=function(){p.hidden=true};
p.querySelector('#brief-next').onclick=function(){p.dataset.k='b9'};
p.querySelector('#brief-act').onclick=function(){window.__acted=(window.__acted||0)+1};
off=function(e){if(e.defaultPrevented||e.button!==0)return;var a=e.target.closest&&e.target.closest('a.ir-link');
if(!a||!w.contains(a)||!/^\/\?item=/.test(a.getAttribute('href')))return;e.preventDefault();p.dataset.k=a.getAttribute('href').split('=')[1];p.hidden=false};
document.addEventListener('click',off);
var named=function(){var m=/[?&]item=([^&]*)/.exec(w.getAttribute('data-url')||'');return m?m[1]:''};
pop=function(){var k=named();if(!k)p.hidden=true;else if(p.hidden||p.dataset.k!==k){p.dataset.k=k;p.hidden=false}};window.addEventListener('popstate',pop);
if(named()){p.dataset.k=named();p.hidden=false}}})()"""

HOME = ('<div data-ss-fragment="1" data-title="stub board" data-lang="en" style="display:contents"><main><h1 id="where">/</h1>'
        '<p><a class="ir-link" id="row-own" href="/?item=a1" target="_blank" rel="noopener" style="display:block;line-height:44px">an item of this board</a>'
        f'<a class="ir-link" id="row-other" href="{BASE}?item=a2" style="display:block;line-height:44px">an item of another board</a>'
        f'<a id="to-closed" href="{BASE}/closed" style="display:block;line-height:44px">a page of the board that is no part of the home</a></p></main>'
        '<section id="brief" hidden style="position:fixed;left:0;right:0;top:120px;height:240px;background:#fff;color:#000;z-index:30">'
        '<button type="button" data-bact="close" style="padding:12px">close</button> <button type="button" id="brief-act" style="padding:12px">act</button> '
        '<button type="button" id="brief-next" style="padding:12px">next item</button></section>'
        f"<script data-ss-boot>{BOOT}</script></div>")

BOARD_SHOWN = "document.body.classList.contains('board-open') && !!document.querySelector('#board-fragment #where')"
PANEL = "(() => { const p = document.querySelector('#board-fragment #brief'); return !!p && !p.hidden; })()"
CHAT_SHOWN = ("!document.body.classList.contains('board-open') && !document.body.classList.contains('overview-open') && location.pathname.endsWith('/chat')")


def position(browser) -> int:
    end = time.time() + 5
    while True:
        try:
            return browser.send("Page.getNavigationHistory")["currentIndex"]
        except RuntimeError as e:   # asked while the tab is changing documents (Back onto the page before sala)
            if "Not attached" not in str(e) or time.time() > end:
                raise
            time.sleep(0.02)


def open_phone(browser, served, monkeypatch, advanced: bool = False):
    plain = stubmod.fragment
    monkeypatch.setattr(stubmod, "fragment", lambda path: HOME if path == "/" else plain(path))
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, PHONE, path="/chat", on=advanced)
    # a document before sala in the tab's history, so that leaving it can be asserted; then sala again, as the app opens it
    browser.send("Page.navigate", {"url": served["url"] + SENTINEL})
    assert wait_for(browser, f"location.pathname === '{SENTINEL}'")
    browser.send("Page.navigate", {"url": served["url"] + "/chat"})
    assert wait_for(browser, "!!document.getElementById('v3-board-open') && document.readyState === 'complete' && typeof state !== 'undefined' && state.listRead === true", 20.0)
    settle(browser)
    browser.first = position(browser)   # the entry sala was opened at: the first screen
    return browser


@pytest.fixture
def phone(served, browser, monkeypatch):
    return open_phone(browser, served, monkeypatch)


@pytest.fixture
def advanced_phone(served, browser, monkeypatch):
    """With Advanced on: the header's menu is there."""
    return open_phone(browser, served, monkeypatch, advanced=True)


def until(browser, js: str) -> None:
    assert wait_for(browser, js, 10.0), (js, browser.evaluate("[location.pathname + location.search, document.body.className, JSON.stringify(history.state), history.length]"))
    settle(browser)


def to_board(browser) -> None:
    tap(browser, "#v3-tab-board")
    until(browser, BOARD_SHOWN)


def back(browser) -> int:
    """One press of Back, waited for: the position it lands on."""
    before = position(browser)
    browser.evaluate_navigating("history.back(); ''")
    end = time.time() + 5
    while position(browser) == before:
        assert time.time() < end, "Back did nothing"
        time.sleep(0.02)
    return position(browser)


def back_to(browser, js: str) -> None:
    assert back(browser) >= browser.first, "Back left sala"
    until(browser, js)


def back_leaves(browser) -> None:
    assert back(browser) < browser.first, "Back did not leave sala from the first screen"


def test_back_walks_the_tabs_and_leaves_from_the_first_screen(phone):
    to_board(phone)
    tap(phone, "#v3-tab-overview")
    until(phone, "document.body.classList.contains('overview-open')")
    back_to(phone, BOARD_SHOWN)
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_back_closes_the_item_opened_on_the_board_and_stays_on_the_board(phone):
    to_board(phone)
    tap(phone, "#row-own")
    until(phone, PANEL)
    tap(phone, "#brief-act")
    assert phone.evaluate("window.__acted") == 1, "the panel took no tap"
    back_to(phone, f"{BOARD_SHOWN} && !({PANEL})")
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_an_item_closed_by_its_button_leaves_no_entry_behind(phone):
    to_board(phone)
    tap(phone, "#row-own")
    until(phone, PANEL)
    tap(phone, "#brief [data-bact=close]")
    until(phone, f"!({PANEL})")
    tap(phone, "#row-own")
    until(phone, PANEL)
    tap(phone, "#brief [data-bact=close]")
    until(phone, f"!({PANEL})")
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_back_from_an_item_the_shell_fetched_returns_to_the_board_home(phone):
    to_board(phone)
    tap(phone, "#row-other")
    until(phone, f"location.search === '??item=a2' && {PANEL}")
    back_to(phone, f"{BOARD_SHOWN} && !({PANEL}) && location.search === ''")
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_an_item_the_shell_fetched_closes_by_its_button_and_opens_again(phone):
    to_board(phone)
    tap(phone, "#row-other")
    until(phone, f"location.search === '??item=a2' && {PANEL}")
    tap(phone, "#brief [data-bact=close]")
    until(phone, f"{BOARD_SHOWN} && !({PANEL}) && location.search === ''")
    tap(phone, "#row-other")
    until(phone, f"location.search === '??item=a2' && {PANEL}")
    tap(phone, "#brief [data-bact=close]")
    until(phone, f"{BOARD_SHOWN} && !({PANEL}) && location.search === ''")
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_back_closes_the_account_popup_and_then_the_drawer(phone):
    popup = "!document.getElementById('v3-acc-pop').hidden"
    drawer = "document.body.classList.contains('side-open')"
    tap(phone, "#v3-rail-open")
    until(phone, drawer)
    tap(phone, "#v3-acc-row")
    until(phone, popup)
    back_to(phone, f"!({popup}) && {drawer}")
    back_to(phone, f"!({drawer}) && {CHAT_SHOWN}")
    back_leaves(phone)


def test_a_popup_opened_again_at_once_stays_open_and_back_closes_it(phone):
    popup = "!document.getElementById('v3-acc-pop').hidden"
    drawer = "document.body.classList.contains('side-open')"
    tap(phone, "#v3-rail-open")
    until(phone, drawer)
    tap(phone, "#v3-acc-row")
    until(phone, popup)
    # closed and opened again before the browser has answered the step back that drops the closed popup's entry
    phone.evaluate("(async () => { const b = document.getElementById('v3-acc-row'); b.click(); await null; await null; b.click(); })()")
    time.sleep(0.5)
    until(phone, popup)
    back_to(phone, f"!({popup}) && {drawer}")
    back_to(phone, f"!({drawer}) && {CHAT_SHOWN}")
    back_leaves(phone)


def test_back_closes_the_top_menu_and_stays_on_the_page(advanced_phone):
    menu = "document.body.classList.contains('top-menu-open')"
    tap(advanced_phone, "#top-menu-btn")
    until(advanced_phone, menu)
    back_to(advanced_phone, f"!({menu}) && {CHAT_SHOWN}")
    back_leaves(advanced_phone)


def test_the_top_menu_closed_by_its_button_leaves_no_entry_behind(advanced_phone):
    menu = "document.body.classList.contains('top-menu-open')"
    to_board(advanced_phone)
    tap(advanced_phone, "#v3-tab-chat")
    until(advanced_phone, CHAT_SHOWN)
    tap(advanced_phone, "#top-menu-btn")
    until(advanced_phone, menu)
    tap(advanced_phone, "#top-menu-btn")
    until(advanced_phone, f"!({menu})")
    back_to(advanced_phone, BOARD_SHOWN)
    back_to(advanced_phone, CHAT_SHOWN)
    back_leaves(advanced_phone)


def test_back_walks_the_board_pages_drawn_both_ways(phone):
    # the home is drawn in the shell, another page of the board in its frame: going between them adds no step of the frame's own
    framed = "(() => { const f = document.getElementById('board-frame'); try { return document.body.classList.contains('board-open') && f.contentWindow.location.pathname.endsWith('/closed') && !!f.contentDocument.getElementById('where'); } catch { return false; } })()"
    home = f"{BOARD_SHOWN} && location.search === ''"
    to_board(phone)
    tap(phone, "#to-closed")
    until(phone, framed)
    tap(phone, "#v3-tab-board")
    until(phone, home)
    back_to(phone, framed)
    back_to(phone, home)
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_back_after_a_reload_with_a_popup_open_leaves_no_dead_step(phone):
    to_board(phone)
    tap(phone, "#row-own")
    until(phone, PANEL)
    phone.send("Page.reload")
    until(phone, f"document.readyState === 'complete' && {BOARD_SHOWN} && !({PANEL}) && history.state.sala.layers.length === 0")
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)


def test_a_link_in_an_open_popup_still_goes_where_it_says(phone):
    tap(phone, "#v3-rail-open")
    until(phone, "document.body.classList.contains('side-open')")
    tap(phone, "#v3-acc-row")
    until(phone, "!document.getElementById('v3-acc-pop').hidden")
    # a link out of the page from inside the popup (the account's own rows are such links)
    phone.evaluate("const a = document.createElement('a'); a.id = 't-out'; a.href = '/manifest.webmanifest?out'; a.textContent = 'out'; a.style.cssText = 'display:block;line-height:44px';"
                   "a.addEventListener('click', () => document.getElementById('v3-acc-row').click()); document.getElementById('v3-acc-pop').prepend(a); ''")
    box = phone.evaluate("(() => { const r = document.getElementById('t-out').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()")
    for t in ("mousePressed", "mouseReleased"):
        phone.send("Input.dispatchMouseEvent", {"type": t, "x": box[0], "y": box[1], "button": "left", "clickCount": 1})
    assert wait_for(phone, "location.pathname === '/manifest.webmanifest' && location.search === '?out'", 10.0), phone.evaluate("location.href")


# a link that does not take this document away: the popups' entries go on being kept
HANDED_OFF = ("mail", "phone", "another-app", "new-tab", "modified-click")   # the browser would give these to another program or tab (below)
STAYS = {"mail": ({"href": "mailto:someone@example.invalid"}, 0), "phone": ({"href": "tel:+10000000000"}, 0),
         "another-app": ({"href": "demo-app:open"}, 0), "download": ({"href": "/manifest.webmanifest", "download": "m.json"}, 0),
         "new-tab": ({"href": "about:blank", "target": "_blank"}, 0), "modified-click": ({"href": "/manifest.webmanifest?ctrl"}, 2),
         "fragment": ({"href": "/chat#t-here"}, 0)}


@pytest.mark.parametrize("kind", STAYS)
def test_after_a_link_that_stays_on_the_page_back_still_closes_a_menu(phone, kind):
    attrs, modifiers = STAYS[kind]
    phone.evaluate("const a = document.createElement('a'); a.id = 't-link'; a.textContent = 'link';"
                   f"for (const [k, v] of Object.entries({json.dumps(attrs)})) a.setAttribute(k, v);"
                   "a.style.cssText = 'position:fixed;left:100px;top:300px;line-height:44px;width:120px;z-index:9999;background:#fff'; document.body.append(a); ''")
    if kind in HANDED_OFF:
        # the hand-off itself is the browser's, and it takes the focus or the front tab from the page under test, which then gets no click and draws no frame.
        # It is cancelled after the page's own handlers, and the page goes on reading a click nobody cancelled.
        phone.evaluate("window.addEventListener('click', (e) => { e.preventDefault(); Object.defineProperty(e, 'defaultPrevented', { get: () => false }); }, { once: true }); ''")
    for t in ("mousePressed", "mouseReleased"):
        phone.send("Input.dispatchMouseEvent", {"type": t, "x": 160, "y": 322, "button": "left", "clickCount": 1, "modifiers": modifiers})
    time.sleep(0.3)
    phone.evaluate("document.getElementById('t-link').remove(); ''")
    settle(phone)
    popup = "!document.getElementById('v3-acc-pop').hidden"
    drawer = "document.body.classList.contains('side-open')"
    tap(phone, "#v3-rail-open")
    until(phone, drawer)
    tap(phone, "#v3-acc-row")
    until(phone, popup)
    back_to(phone, f"!({popup}) && {drawer}")
    back_to(phone, f"!({drawer}) && {CHAT_SHOWN}")


@pytest.mark.parametrize("how", ["row", "outside", "escape", "back"])
@pytest.mark.parametrize("width", [844, 1024])
def test_closing_the_account_popup_leaves_the_open_item(advanced_phone, width, how):
    """A wide touch screen: the account popup over an open item gets its own entry, and leaving that entry reaches the board's own popstate too."""
    b = advanced_phone
    to_board(b)
    b.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    b.touch(True)
    until(b, BOARD_SHOWN)
    tap(b, "#row-own")
    until(b, PANEL)
    tap(b, "#v3-acc-row")
    until(b, "!document.getElementById('v3-acc-pop').hidden && history.state.sala.layers.includes('account')")
    if how == "row":
        tap(b, "#v3-acc-row")
    elif how == "outside":
        tap(b, "#where")
    elif how == "escape":
        for t in ("keyDown", "keyUp"):
            b.send("Input.dispatchKeyEvent", {"type": t, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})
    else:
        back(b)
    until(b, "document.getElementById('v3-acc-pop').hidden && !history.state.sala.layers.includes('account')")
    time.sleep(0.5)   # a second step of history, if one followed, has landed
    assert b.evaluate(PANEL), "the item closed with the popup"
    back_to(b, f"{BOARD_SHOWN} && !({PANEL})")
    back_to(b, CHAT_SHOWN)


def test_a_popup_left_over_a_deep_linked_item_does_not_reopen_the_first_one(advanced_phone):
    """The address names an item, the reader steps to another one inside the panel, and a popup opens and closes: the board must not go back to the first."""
    b = advanced_phone
    to_board(b)
    b.send("Emulation.setDeviceMetricsOverride", {"width": 1024, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    b.touch(True)
    until(b, BOARD_SHOWN)
    tap(b, "#row-other")
    until(b, PANEL)
    tap(b, "#brief-next")
    tap(b, "#v3-acc-row")
    until(b, "!document.getElementById('v3-acc-pop').hidden && history.state.sala.layers.includes('account')")
    back(b)
    until(b, "document.getElementById('v3-acc-pop').hidden")
    time.sleep(0.5)
    assert b.evaluate(PANEL) and b.evaluate("document.querySelector('#brief').dataset.k") == "b9"


def test_a_refresh_in_flight_does_not_redraw_an_item_that_was_just_closed(phone):
    """A pull to refresh asked for the page with the item in it; the item is closed before the answer is back."""
    to_board(phone)
    tap(phone, "#row-other")
    until(phone, PANEL)
    phone.evaluate("""const real = window.fetch;
      window.fetch = async (...a) => { const r = await real(...a); window.fetch = real; await new Promise((go) => { window.__answer = go; }); return r; };
      window.__reload = SalaBoardFragment.reload(() => false); ''""")
    assert wait_for(phone, "!!window.__answer")
    tap(phone, "#brief [data-bact=close]")
    until(phone, f"!({PANEL}) && !location.href.includes('a2')")
    assert phone.evaluate("window.__answer(); window.__reload") == "done"
    settle(phone)
    assert not phone.evaluate(PANEL), "the refresh drew the closed item again"


def test_back_still_closes_an_item_after_a_refresh_took_over_a_redraw(phone):
    """The board's page asks to be drawn again, and a pull to refresh comes before that answer: the refresh's page is the one shown."""
    to_board(phone)
    phone.evaluate("""const real = window.fetch;
      window.fetch = (url, o) => { window.fetch = real;   // the redraw's own answer never comes: it ends when it is cut short
        return new Promise((_, no) => o.signal.addEventListener('abort', () => no(new DOMException('cut short', 'AbortError')))); };
      document.dispatchEvent(new CustomEvent('ssi:navigate', { cancelable: true, detail: { href: '' } })); ''""")
    assert phone.evaluate("SalaBoardFragment.reload(() => false)") == "done"
    tap(phone, "#row-own")
    until(phone, PANEL)
    back_to(phone, f"{BOARD_SHOWN} && !({PANEL})")
    back_to(phone, CHAT_SHOWN)
    back_leaves(phone)
