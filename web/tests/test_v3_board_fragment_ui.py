"""The board's home and item page open INSIDE the shell as the board's content-only fragment (static/board-fragment.js, app.js showBoardPage, board.css), in a headless
Chromium (skipped when none is installed; GitHub CI runs it). The board is a tiny local stand-in (helpers_board_stub.py) that answers a request with `X-Sala-Shell: 1` with
a fragment, never the real one.

Held, at 1280 and at 390 px:
  - the home and an item page show in the shell with its rail (wide) or its drawer button and tab bar (phone) in place, and the board's own page frame is not used;
  - a link tapped inside the fragment is the shell's own move: the address changes, the page is not reloaded, the chrome stays, and the board's init ran again after the swap;
  - a board script that asks to go somewhere (SSI_nav) goes through the shell the same way;
  - Chat to Board and back and to Board again keeps ONE shell page (a marker on window survives) and draws the board again;
  - the board's page CSS (html, body, :root, bare tags) stays inside the fragment: the shell's tab bar, body padding and variables are unchanged, the board's own
    variable and its dark rule still reach the fragment's content;
  - a bare 401 shows the shell's own sign-in notice, never the board's page."""

from __future__ import annotations

import pytest

from helpers_board_items_ui import wait_for
from helpers_board_stub import BASE, LEAKY, LOCKED
from helpers_v3_rail_ui import SHOWN, press, rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

WIDE = (1280, 800)
PHONE = (390, 844)
SIZES = [pytest.param(WIDE, id="wide"), pytest.param(PHONE, id="phone")]
WHERE = "(document.querySelector('#board-fragment #where') || {}).textContent"


def at(browser, served, monkeypatch, size, path="/chat") -> None:
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + BASE)
    rail_at(browser, served, monkeypatch, size, path=path, on=False, **({} if path == "/chat" else {"ready": "true"}))
    assert wait_for(browser, "!!document.getElementById('v3-board-open')", 20.0)


def chrome_in_place(browser, size) -> None:
    """The shell's menu: the rail at the left on a wide window, the drawer's button and the tab bar on a phone."""
    ids = ("v3-rail-open", "v3-tabs") if size == PHONE else ("sidebar", "v3-go-chat")
    for i in ids:
        assert browser.evaluate(SHOWN + f"(document.getElementById('{i}'))"), (i, browser.evaluate("document.body.className"))


def shows(browser, path: str) -> None:
    assert wait_for(browser, f"document.body.classList.contains('board-open') && document.body.classList.contains('board-fragment') && {WHERE} === {path!r}", 20.0), browser.evaluate(
        f"[document.body.className, location.href, document.getElementById('board-fragment').innerHTML.slice(0, 200)]")


def to_home(browser, size) -> None:
    # the rail has no link to the board's home (its one board link is the Open items page, a frame page): the shell is moved to the board's bare address the way Back does
    browser.evaluate("history.pushState(null, '', location.pathname.replace(/\\/[^/]*$/, '') + '/board'); dispatchEvent(new PopStateEvent('popstate')); ''")


def to_chat(browser, size) -> None:
    press(browser, "#v3-tab-chat" if size == PHONE else "#v3-go-chat")
    assert wait_for(browser, "!document.body.classList.contains('board-open')", 15.0)


@pytest.mark.parametrize("size", SIZES)
def test_the_home_and_an_item_page_show_inside_the_shell_with_its_menu_in_place(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    browser.evaluate("window.__marker = 'same page'; ''")
    to_home(browser, size)
    shows(browser, "/")
    chrome_in_place(browser, size)
    assert browser.evaluate("document.getElementById('board-frame').getAttribute('src') || 'about:blank'") == "about:blank", "the home is the fragment's, not the frame's"
    assert browser.evaluate("window.__ssi") == 1, "the board's init ran once after the swap"
    at(browser, served, monkeypatch, size, path="/board?/items/a1")
    shows(browser, "/items/a1")
    chrome_in_place(browser, size)
    r = browser.evaluate("(() => { const b = document.getElementById('board-fragment').getBoundingClientRect(); return [b.width, b.height]; })()")
    assert r[0] > 200 and r[1] > 200, r


@pytest.mark.parametrize("size", SIZES)
def test_a_link_inside_the_fragment_is_the_shells_own_move(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    browser.evaluate("window.__marker = 'same page'; document.querySelector('#board-fragment #to-item').click(); ''")
    shows(browser, "/items/a1")
    assert browser.evaluate("location.pathname.endsWith('/board') && location.search") == "?/items/a1"
    assert browser.evaluate("window.__marker") == "same page", "the page was reloaded"
    assert browser.evaluate("window.__ssi") == 2, "the board's init ran again after the second swap"
    chrome_in_place(browser, size)
    browser.evaluate("document.querySelector('#board-fragment #nav-btn').click(); ''")   # the board's own script asks the shell for another item (SSI_nav)
    shows(browser, "/items/b2")
    assert browser.evaluate("location.search") == "?/items/b2"
    assert browser.evaluate("window.__marker") == "same page"
    if size == WIDE:   # a phone keeps one entry for the views (replaceMode): its Back leaves the page
        browser.evaluate("history.back(); ''")
        shows(browser, "/items/a1")
        assert browser.evaluate("window.__marker") == "same page"
        chrome_in_place(browser, size)


@pytest.mark.parametrize("size", SIZES)
def test_a_link_to_another_board_page_moves_to_the_frame_and_back(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    browser.evaluate("window.__marker = 'same page'; document.querySelector('#board-fragment #to-closed').click(); ''")
    assert wait_for(browser, "document.body.classList.contains('board-open') && !document.body.classList.contains('board-fragment') && "
                    f"(document.getElementById('board-frame').getAttribute('src') || '').endsWith({BASE + '/closed'!r})", 20.0), browser.evaluate("document.body.className")
    assert browser.evaluate("location.search") == "?/closed"
    assert browser.evaluate("window.__marker") == "same page"
    chrome_in_place(browser, size)


@pytest.mark.parametrize("size", SIZES)
def test_a_link_the_boards_own_script_claims_is_left_to_it(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    # as the board's home does: its script arrives with the fragment (so it listens after the shell's), says which links are its own and opens those in place
    browser.evaluate(f"""(() => {{
      document.querySelector('#board-fragment main').insertAdjacentHTML('afterbegin', ['a1', 'b2'].map((i) =>
        `<a id="row-${{i}}" class="${{i === 'a1' ? 'ir-link' : ''}}" target="_blank" href="{BASE}/items/${{i}}">${{i}}</a>`).join(''));
      window.ssBrief = {{ takes: (a) => a.classList.contains('ir-link') }};
      document.addEventListener('click', (e) => {{
        const a = e.target.closest('a.ir-link');
        if (!a || e.defaultPrevented) return;
        e.preventDefault();
        window.__claimed = a.id;
      }});
    }})(); ''""")
    browser.evaluate("document.getElementById('row-a1').click(); ''")
    assert browser.evaluate("window.__claimed") == "row-a1", "the shell took the tap from the board's script"
    assert browser.evaluate(WHERE) == "/"
    browser.evaluate("document.getElementById('row-b2').click(); ''")   # a link the script does not claim is still the shell's move, not a new tab
    shows(browser, "/items/b2")
    chrome_in_place(browser, size)


@pytest.mark.parametrize("size", SIZES)
def test_chat_to_board_and_back_to_board_keeps_one_shell_page(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    browser.evaluate("window.__marker = 'same page'; ''")
    to_home(browser, size)
    shows(browser, "/")
    to_chat(browser, size)
    assert browser.evaluate("window.__marker") == "same page"
    assert browser.evaluate("document.getElementById('board-fragment').childElementCount") == 0, "the board's page leaves with the view"
    to_home(browser, size)
    shows(browser, "/")
    to_chat(browser, size)
    assert browser.evaluate("window.__marker") == "same page", "a visit to the board reloaded the shell"


@pytest.mark.parametrize("size", SIZES)
def test_a_bare_401_shows_the_shells_sign_in_and_never_the_boards(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, path="/board?" + LOCKED)
    assert wait_for(browser, "document.body.classList.contains('board-open') && !document.getElementById('board-signin').hidden", 20.0), browser.evaluate(
        "[document.body.className, location.href]")
    assert browser.evaluate("document.getElementById('board-signin').getBoundingClientRect().height") > 20
    assert browser.evaluate("document.getElementById('board-signin').textContent.includes('Sign in')")
    assert browser.evaluate("document.getElementById('board-fragment').childElementCount") == 0
    assert browser.evaluate("document.getElementById('board-frame').getAttribute('src') || 'about:blank'") == "about:blank", "no frame shows the board's own sign-in"
    chrome_in_place(browser, size)


@pytest.mark.parametrize("size", SIZES)
def test_a_malformed_anchor_leaves_the_fragment_alone(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, path="/board?/%23%25E0%25A4%25A")   # the board's home with the anchor "#%E0%A4%A" (not valid percent-encoding)
    shows(browser, "/")
    assert browser.evaluate("document.body.classList.contains('board-fragment')"), "a bad anchor on load threw the fragment away"
    assert browser.evaluate("document.getElementById('board-frame').getAttribute('src') || 'about:blank'") == "about:blank", "no frame fallback"
    browser.evaluate("window.__errs = []; addEventListener('error', (e) => window.__errs.push(String(e.message))); ''")
    browser.evaluate("document.querySelector('#board-fragment #bad-hash').click(); ''")
    assert browser.evaluate("window.__errs") == [], "a tap on a bad anchor raised an error"
    assert browser.evaluate("document.body.classList.contains('board-fragment') && " + WHERE + " === '/'")
    chrome_in_place(browser, size)


SHELL_LOOK = """(() => { const cs = getComputedStyle(document.documentElement), t = document.getElementById('v3-tabs').getBoundingClientRect();
  return { padL: getComputedStyle(document.body).paddingLeft, padR: getComputedStyle(document.body).paddingRight, bg: cs.getPropertyValue('--bg'), text: cs.getPropertyValue('--text'),
           ssTest: cs.getPropertyValue('--ss-test'), tabLeft: t.left, tabWidth: t.width, view: document.documentElement.clientWidth }; })()"""
PROBE = "getComputedStyle(document.querySelector('#board-fragment #ss-probe')).getPropertyValue('--ss-test').trim()"


def test_the_boards_page_css_does_not_restyle_the_shell(served, browser, monkeypatch):
    at(browser, served, monkeypatch, PHONE)
    before = browser.evaluate(SHELL_LOOK)
    assert before["tabLeft"] == 0 and before["tabWidth"] == before["view"], before
    at(browser, served, monkeypatch, PHONE, path="/board?" + LEAKY)
    shows(browser, LEAKY)
    assert browser.evaluate("document.querySelectorAll('#board-fragment style').length") == 1, "the board's style is in the fragment"
    after = browser.evaluate(SHELL_LOOK)
    assert after["tabLeft"] == 0 and after["tabWidth"] == after["view"], ("the tab bar is inset by the board's body padding", after)
    for k in ("padL", "padR", "bg", "text", "ssTest"):
        assert after[k] == before[k], (k, before, after)
    browser.evaluate("document.documentElement.setAttribute('data-theme', 'light'); ''")   # the box may prefer dark: the shell's own choice decides
    assert browser.evaluate(PROBE) == "7px", "the board's own variable (its :root rule) reaches its content"
    assert browser.evaluate("getComputedStyle(document.querySelector('#board-fragment main')).maxWidth") == "920px", "a bare-tag rule still styles the content"
    browser.evaluate("document.documentElement.setAttribute('data-theme', 'dark'); ''")
    try:
        assert wait_for(browser, PROBE + " === '9px'", 5.0), "the board's dark rule applies in the fragment when the shell is dark"
        assert browser.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--ss-test')") == "", "and the page itself never gets it"
    finally:
        browser.evaluate("document.documentElement.removeAttribute('data-theme'); ''")


SIZED = """(() => { const h = document.getElementById('board-fragment'), out = [];
  for (const e of h.querySelectorAll('[data-ss-fragment] main, [data-ss-fragment] main *')) { if (e.closest('style, script')) continue; out.push([e.tagName, e.getBoundingClientRect().width]); }
  return { main: getComputedStyle(h.querySelector('[data-ss-fragment] main')).display, wrapper: getComputedStyle(h.firstElementChild).display, host: h.getBoundingClientRect().width, boxes: out }; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_the_boards_content_is_sized_though_its_main_shares_an_id_with_the_shells_header(served, browser, monkeypatch, size):
    """The board's <main> is id="top", the shell's header is #top and the page hides that header: its rule must not reach the board's main (then nothing in the fragment has a width)."""
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    r = browser.evaluate(SIZED)
    assert r["wrapper"] == "block" and r["host"] > 200, r
    assert r["main"] != "none", ("the shell's header rule hides the board's main", r)
    assert all(w > 0 for tag, w in r["boxes"] if tag != "STYLE"), r
    assert dict(r["boxes"])["MAIN"] > 200 and dict(r["boxes"])["DIV"] > 100, r
    assert browser.evaluate("document.querySelectorAll('header#top').length") == 1, "the shell still has its one header"
    assert browser.evaluate("getComputedStyle(document.querySelector('header#top')).display") == "none", "and the page still hides it"
