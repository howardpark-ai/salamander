"""The board's pages that the board lists as fragments open INSIDE the shell as the board's content-only fragment (static/board-fragment.js, app.js showBoardPage, board.css), in a headless
Chromium (skipped when none is installed; GitHub CI runs it). The board is a tiny local stand-in (helpers_board_stub.py) that answers a request with `X-Sala-Shell: 1` with
a fragment, never the real one.

Held, at 1280 and at 390 px:
  - every listed page (the home, an item and its brief, a project's page, Open items, Closed, Projects, Search, Runners) is drawn without the frame, the list is
    read once, a canvas is framed, and a list that cannot be read or an answer that is no fragment leaves the frame; a redirected page carries its final address;
  - the home and an item page show in the shell with its rail (wide) or its drawer button and tab bar (phone) in place, and the board's own page frame is not used;
  - a link tapped inside the fragment is the shell's own move: the address changes, the page is not reloaded, the chrome stays, and the board's init ran again after the swap;
  - a board script that asks to go somewhere (SSI_nav) goes through the shell the same way;
  - Chat to Board and back and to Board again keeps ONE shell page (a marker on window survives) and draws the board again;
  - the board's page CSS (html, body, :root, bare tags) stays inside the fragment: the shell's tab bar, body padding and variables are unchanged, the board's own
    variable and its dark rule still reach the fragment's content;
  - the shell's own rules for its folds, code blocks and notices do not restyle the board's elements of the same names (its sections are `details.fold` too);
  - Back and Forward return to the place the reader had on a list page, and a new navigation starts at the top;
  - above a page that had the board's side panel, Projects, Audits and Audit now are there to press; the Audits page has its own Audit now, so only Projects is above it,
    and an item's brief page has no such bar;
  - with the board at the origin's root, that Projects opens the projects of the board the address names, and an account page's header with nothing to show is not drawn;
  - a bare 401 shows the shell's own sign-in notice, never the board's page.

Set SALA_BOARD_SHOTS to a folder to leave a screenshot of the board's folds at each width there."""

from __future__ import annotations

import base64
import os
import pathlib
import time

import pytest

import helpers_board_stub
from helpers_board_items_ui import wait_for
from helpers_board_stub import AWAY, BARE, BASE, LEAKY, LOCKED, MOVED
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


def framed(browser, path: str) -> None:
    assert wait_for(browser, "document.body.classList.contains('board-open') && !document.body.classList.contains('board-fragment') && "
                    f"(document.getElementById('board-frame').getAttribute('src') || '').endsWith({BASE + path!r})", 20.0), browser.evaluate("[document.body.className, location.href]")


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
    browser.evaluate("history.back(); ''")
    shows(browser, "/items/a1")
    assert browser.evaluate("window.__marker") == "same page"
    chrome_in_place(browser, size)


@pytest.mark.parametrize("size", SIZES)
def test_a_link_to_a_canvas_moves_to_the_frame_and_back(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    browser.evaluate("window.__marker = 'same page'; document.querySelector('#board-fragment #to-canvas').click(); ''")
    framed(browser, "/canvas/7")
    assert browser.evaluate("location.search") == "?/canvas/7"
    assert browser.evaluate("window.__marker") == "same page"
    chrome_in_place(browser, size)
    browser.evaluate("history.back(); ''")
    shows(browser, "/")
    assert browser.evaluate("window.__marker") == "same page"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", ["/projects/alpha", "/items/a1/brief", "/runners", "/closed", "/projects", "/search", "/open"])
def test_a_listed_page_opened_cold_is_drawn_without_the_frame(served, browser, monkeypatch, size, path):
    at(browser, served, monkeypatch, size, path="/board?" + path)
    shows(browser, path)
    assert browser.evaluate("document.querySelector('#board-fragment #where').getBoundingClientRect().height") > 0
    assert browser.evaluate("document.getElementById('board-frame').getAttribute('src')") is None, "the frame was used for a listed page"
    chrome_in_place(browser, size)


ROUTE_READS = "performance.getEntriesByType('resource').filter((e) => e.name.endsWith('/fragment-routes.json')).length"


def test_the_route_list_is_read_once_and_a_canvas_opened_cold_is_framed(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE, path="/board?/canvas/7")
    framed(browser, "/canvas/7")
    to_home(browser, WIDE)
    shows(browser, "/")
    browser.evaluate("document.querySelector('#board-fragment #to-closed').click(); ''")
    shows(browser, "/closed")
    assert browser.evaluate(ROUTE_READS) == 1


def test_a_route_list_that_cannot_be_read_leaves_the_home_and_an_item_as_fragments(served, browser, monkeypatch):
    monkeypatch.setattr(helpers_board_stub, "ROUTES_STATUS", 500)
    at(browser, served, monkeypatch, WIDE)
    to_home(browser, WIDE)
    shows(browser, "/")
    browser.evaluate("document.querySelector('#board-fragment #to-item').click(); ''")
    shows(browser, "/items/a1")
    browser.evaluate("history.back(); ''")
    shows(browser, "/")
    browser.evaluate("document.querySelector('#board-fragment #to-closed').click(); ''")
    framed(browser, "/closed")


def test_a_listed_page_answered_without_a_fragment_is_framed(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE, path="/board?" + BARE)
    framed(browser, BARE)


def test_a_redirected_page_carries_its_final_address_and_is_still_refreshed(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE, path="/board?/open?" + MOVED)
    shows(browser, "/open")
    assert browser.evaluate("document.querySelector('#board-fragment [data-ss-fragment]').getAttribute('data-url')") == BASE + "/open?state=mine"
    assert browser.evaluate("SalaBoardFragment.reload(() => false)") == "done"
    assert browser.evaluate("window.__ssi") >= 2, "the refresh of a redirected page did nothing"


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


# forms the shell must leave to the browser or to the board; the listener added here runs after the shell's, sees what it did and stops the browser's own send
LEFT_ALONE = """(() => { const main = document.querySelector('#board-fragment main'), out = [];
  const see = (e) => { out.push(e.defaultPrevented); e.preventDefault(); };
  addEventListener('submit', see);
  for (const [form, button] of [['method="post"', ''], ['target="_blank"', ''], ['', 'formmethod="post"'], ['', 'formtarget="_blank"']]) {
    main.insertAdjacentHTML('beforeend', '<form ' + form + '><button type="submit" ' + button + '>go</button></form>');
    main.lastElementChild.requestSubmit(main.lastElementChild.firstElementChild);
  }
  removeEventListener('submit', see);
  return out; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_a_get_form_inside_the_fragment_is_the_shells_own_move(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    browser.evaluate("window.__marker = 'same page'; document.querySelector('#board-fragment #find input').value = 'two words'; document.querySelector('#board-fragment #chip').click(); ''")
    query = "/search?q=two+words&w=week"
    shows(browser, "/search")
    assert browser.evaluate("window.__marker") == "same page"
    assert browser.evaluate("document.querySelector('#board-fragment [data-ss-fragment]').getAttribute('data-url')") == BASE + query
    assert browser.evaluate("location.search") == "?" + query
    chrome_in_place(browser, size)


@pytest.mark.parametrize("size", SIZES)
def test_a_form_sent_again_is_fetched_again_and_other_forms_are_left_alone(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    assert browser.evaluate(LEFT_ALONE) == [False, False, False, False]
    browser.evaluate("window.__marker = 'same page'; document.querySelector('#board-fragment #find').setAttribute('action', ''); document.querySelector('#board-fragment #chip').click(); ''")
    assert wait_for(browser, "window.__ssi === 2 && location.search === '??q=&w=week'", 20.0), browser.evaluate("[window.__ssi, location.href]")
    browser.evaluate("document.querySelector('#board-fragment #find').setAttribute('action', ''); document.querySelector('#board-fragment #chip').click(); ''")   # the same address once more
    assert wait_for(browser, "window.__ssi === 3", 20.0), browser.evaluate("[window.__ssi, location.href]")
    assert browser.evaluate("window.__marker") == "same page"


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
def test_the_boards_content_is_sized_though_the_shells_header_is_hidden(served, browser, monkeypatch, size):
    """The board's <main> is id="top" and the page hides the shell's header (#shell-top): that rule must not reach the board's main (then nothing in the fragment has a width)."""
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    r = browser.evaluate(SIZED)
    assert r["wrapper"] == "block" and r["host"] > 200, r
    assert r["main"] != "none", ("the shell's header rule hides the board's main", r)
    assert all(w > 0 for tag, w in r["boxes"] if tag != "STYLE"), r
    assert dict(r["boxes"])["MAIN"] > 200 and dict(r["boxes"])["DIV"] > 100, r
    assert browser.evaluate("document.querySelectorAll('header#shell-top').length") == 1, "the shell still has its one header"
    assert browser.evaluate("getComputedStyle(document.querySelector('header#shell-top')).display") == "none", "and the page still hides it"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path, carried", [("/", ["top", "conn"]), ("/search", ["top", "conn", "se-form", "se-query", "se-more"])], ids=["home", "search"])
def test_an_inline_board_page_shares_no_id_with_the_shell(served, browser, monkeypatch, size, path, carried):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    if path != "/":
        at(browser, served, monkeypatch, size, path="/board?" + path)
        shows(browser, path)
    assert browser.evaluate(f"{carried}.filter((i) => !document.querySelector('#board-fragment [id=\"' + i + '\"]'))") == [], "the fragment lost its ids"
    assert browser.evaluate("[...document.querySelectorAll('[id]')].map((e) => e.id).filter((x, i, a) => a.indexOf(x) !== i)") == []


# what the board's note boxes do on a page drawn inline: its script finds the shell's SalaAttach and builds a composer on each row
NOTE_BOXES = """(() => { const at = document.querySelector('#board-fragment [data-ss-fragment]');
  Object.defineProperty(navigator, 'userAgent', { configurable: true, get: () => 'Android' });   // the two-entry menu, where an item is told by which it is
  window.__boxes = [1, 2].map(() => { const row = document.createElement('div'); row.className = 'note-row'; at.append(row); SalaAttach.create(row, {}); return row; });
  return window.__boxes.length; })()"""
NOTE_PICK = """(() => { const row = window.__boxes[1], picks = [];
  for (const i of row.querySelectorAll('input[type="file"]')) i.click = () => picks.push(i.accept);
  row.querySelector('.attach-btn').click();
  const open = row.querySelector('.attach-menu').classList.contains('on'), items = [...row.querySelectorAll('[role="menuitem"]')];
  items[0].click(); items[1].click();
  return { open, words: items.map((b) => !!b.textContent), picks }; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_a_note_box_of_an_inline_board_page_shares_no_id_with_the_composer(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    assert browser.evaluate(NOTE_BOXES) == 2
    assert browser.evaluate("[...document.querySelectorAll('[id]')].map((e) => e.id).filter((x, i, a) => a.indexOf(x) !== i)") == []
    assert browser.evaluate("!!document.querySelector('.compose-row > #attach')"), "the composer keeps its own"
    assert browser.evaluate(NOTE_PICK) == {"open": True, "words": [True, True, True], "picks": ["image/*,video/*", ""]}, "a box without ids still works"


# a note box as the board makes one: files dropped on its form, pasted into its text box or picked with its button are that box's own
NOTE_BOX = """(() => { const form = document.createElement('form'), row = document.createElement('div'), text = document.createElement('textarea'), chips = document.createElement('div');
  form.append(text, chips, row); document.querySelector('#board-fragment [data-ss-fragment]').append(form);
  window.__box = SalaAttach.create(row, { dropTarget: form, chipsEl: chips, endpoint: 'note-upload' });
  window.__box.bindPaste(text); window.__form = form;
  window.__sent = []; const open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u, ...rest) { window.__sent.push(String(u).split('?')[0]); return open.call(this, m, u, ...rest); };
  return true; })()"""
# one file by each way in; answers what the event's handlers left behind
GIVE = """((way, target, name) => { const dt = new DataTransfer(); dt.items.add(new File(['invented'], name, { type: 'text/plain' }));
  if (way === 'drop') for (const type of ['dragenter', 'dragover', 'drop']) target.dispatchEvent(new DragEvent(type, { dataTransfer: dt, bubbles: true, cancelable: true }));
  else if (way === 'paste') target.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
  else { target.files = dt.files; target.dispatchEvent(new Event('change', { bubbles: true })); }
  return document.body.classList.contains('dragging'); })"""
NAMES = "{}.getUploads().map((u) => u.fileName)"
# one drag event of a file: whether the page kept the browser from acting on it, and whether the drop mark is up
DRAG = """((type, target) => { const dt = new DataTransfer(); dt.items.add(new File(['invented'], 'stray.txt', { type: 'text/plain' }));
  const kept = !target.dispatchEvent(new DragEvent(type, { dataTransfer: dt, bubbles: true, cancelable: true }));
  return { kept, marked: document.body.classList.contains('dragging') }; })"""


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("way, target", [("drop", "window.__form.querySelector('textarea')"), ("drop", "window.__form"), ("paste", "window.__form.querySelector('textarea')"),
                                         ("pick", "window.__form.querySelector('input[type=file]')")], ids=["drop-on-text", "drop-on-box", "paste", "attach-button"])
def test_a_file_given_to_a_note_box_stays_out_of_the_chat_composer(served, browser, monkeypatch, size, way, target):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    assert browser.evaluate(NOTE_BOX)
    assert browser.evaluate(f"{GIVE}('{way}', {target}, 'note.txt')") is False, "the drop mark was left on the page"
    assert wait_for(browser, "window.__sent.length > 0", 10.0)
    time.sleep(0.3)
    assert browser.evaluate(NAMES.format("window.__box")) == ["note.txt"]
    assert browser.evaluate(NAMES.format("attach")) == [], "the hidden chat composer took the file too"
    assert browser.evaluate("window.__sent") == ["note-upload"]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("target", ["document.querySelector('#composer-editor .cm-content')", "document.querySelector('.compose-row')"], ids=["editor", "row"])
def test_a_file_dropped_on_the_chat_composer_is_still_attached(served, browser, monkeypatch, size, target):
    at(browser, served, monkeypatch, size)
    assert browser.evaluate(f"{DRAG}('dragenter', {target}).marked"), "the composer on screen shows where a drop goes"
    assert browser.evaluate(f"{GIVE}('drop', {target}, 'chat.txt')") is False
    assert wait_for(browser, NAMES.format("attach") + ".join() === 'chat.txt'", 10.0), browser.evaluate(NAMES.format("attach"))


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("target", ["document.querySelector('#board-fragment [data-ss-fragment]')", "document.body"], ids=["board-page", "shell"])
def test_a_file_dropped_outside_a_note_box_on_a_board_page_goes_nowhere(served, browser, monkeypatch, size, target):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    assert browser.evaluate(NOTE_BOX)
    seen = {type: browser.evaluate(f"{DRAG}('{type}', {target})") for type in ("dragenter", "dragover", "drop")}
    time.sleep(0.3)
    assert browser.evaluate(NAMES.format("attach")) == [], "the hidden chat composer took the file"
    assert browser.evaluate(NAMES.format("window.__box")) == [] and browser.evaluate("window.__sent") == []
    assert seen["dragover"]["kept"] and seen["drop"]["kept"], ("the browser would open the file in place of the page", seen)
    assert not any(s["marked"] for s in seen.values()), ("the drop mark offers what nothing takes", seen)


# the board's folding sections and groups, and the other elements whose class names the shell also uses
FOLDS = """<style data-ss-style>details.fold>summary{list-style:none}details.fold>summary::-webkit-details-marker{display:none}
details.fold>summary h2::before{content:'\\25B8  '}details.fold[open]>summary h2::before{content:'\\25BE  '}details.fold>summary h3::before{content:'\\25B8  '}details.fold[open]>summary h3::before{content:'\\25BE  '}
code{font:13px monospace}pre{white-space:pre-wrap;font-size:14px}.empty{color:gray}</style>
<div class="conn"><span>cannot reach the board</span></div>
<details class="fold" open><summary><h2>Your move <span class="count">2</span></h2></summary>
<details class="fold sfold" open><summary><h3>home <span class="count">2</span></h3></summary><p class="empty">nothing here</p></details>
<div class="body md"><p>a <code>word</code></p><pre><code>a block</code></pre></div><pre class="log">a log</pre></details>"""
OWN = """(() => { const at = (s) => document.querySelector('#board-fragment ' + s), of = (e, props, pseudo) => { const c = getComputedStyle(e, pseudo || null); return props.map((p) => c.getPropertyValue(p)); };
  const BOX = ['border-top-width', 'border-left-width', 'margin-top', 'background-color'];
  return { section: of(at('details.fold'), BOX), group: of(at('details.sfold'), BOX),
    arrows: ['details.fold > summary', 'details.sfold > summary'].map((s) => of(at(s), ['content'], '::before')[0]),
    heading: ['details.fold > summary h2', 'details.sfold > summary h3'].map((s) => of(at(s), ['content'], '::before')[0] !== 'none'),
    summary: of(at('details.fold > summary'), ['display', 'padding-top', 'padding-left']),
    row: [at('details.fold > summary').getBoundingClientRect().width, at('details.fold').getBoundingClientRect().width],
    body: of(at('.body'), ['padding-top', 'border-top-width']), pre: of(at('pre.log'), ['max-height']),
    code: [of(at('.md p code'), ['font-size'])[0], of(at('.md pre'), ['font-size', 'padding-right'])],
    empty: of(at('.empty'), ['padding-top', 'text-align']), conn: of(at('.conn'), ['white-space']) }; })()"""
SHELL_FOLD = """(() => { const d = document.body.appendChild(document.createElement('details')); d.className = 'fold'; d.appendChild(document.createElement('summary'));
  const r = [getComputedStyle(d).borderTopWidth, getComputedStyle(d.firstChild).display, getComputedStyle(d.firstChild, '::before').content]; d.remove(); return r; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_the_shells_rules_leave_the_boards_folds_alone(served, browser, monkeypatch, size):
    plain = helpers_board_stub.fragment
    monkeypatch.setattr(helpers_board_stub, "fragment", lambda path: plain(path).replace("</main>", FOLDS + "</main>"))
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    assert wait_for(browser, "!!document.querySelector('#board-fragment details.sfold')", 10.0)
    if shots := os.environ.get("SALA_BOARD_SHOTS"):
        png = browser.send("Page.captureScreenshot", {"format": "png"})["data"]
        (pathlib.Path(shots) / f"board-folds-{size[0]}.png").write_bytes(base64.b64decode(png))
    r = browser.evaluate(OWN)
    bare = ["0px", "0px", "0px", "rgba(0, 0, 0, 0)"]
    assert r["section"] == bare and r["group"] == bare, ("the shell's box is round a board fold", r)
    assert r["arrows"] == ["none", "none"] and r["heading"] == [True, True], ("one arrow per heading, the board's", r)
    assert r["summary"] == ["list-item", "0px", "0px"] and r["row"][0] == r["row"][1], ("the whole heading row is the summary", r)
    assert r["body"] == ["0px", "0px"] and r["pre"] == ["none"], r
    assert r["code"] == ["13px", ["14px", "0px"]], r
    assert r["empty"] == ["0px", "start"] and r["conn"] == ["normal"], r
    border, display, arrow = browser.evaluate(SHELL_FOLD)
    assert (border, display) == ("1px", "flex") and arrow != "none", "the shell's own folds keep their look"


# the home's headings as the board draws them: a section (h2), a subsection (h3), and the section that has a "?" laid over its top right corner (28px, 44px on a touch screen: the width stands in for the pointer here)
HEADS = """<style data-ss-style>details.fold>summary{list-style:none;cursor:pointer}details.fold>summary::-webkit-details-marker{display:none}
details.fold>summary h2::before{content:'\\25B8  '}details.fold[open]>summary h2::before{content:'\\25BE  '}details.fold>summary h3::before{content:'\\25B8  '}details.fold[open]>summary h3::before{content:'\\25BE  '}
h2{font-size:18px;margin:32px 0 12px;border-bottom:1px solid #888;padding-bottom:6px}h3.iscope{font-size:12px;margin:14px 0 0;padding:0 4px 3px;border-bottom:1px solid #888;line-height:1.4}
#queued-release{position:relative}#queued-release>.xp{position:absolute;top:0;right:0}.xp-b{width:28px;height:28px;margin:0;padding:0;border:0}@media(max-width:600px){.xp-b{width:44px;height:44px}}</style>
<section id="your-move"><details class="fold" open><summary><h2>Your move <span class="count">2</span></h2></summary>
<details class="fold sfold hscope" open><summary><h3 class="iscope">home <span class="count">2</span></h3></summary><p>a row</p></details></details></section>
<section id="queued-release"><details class="fold" open><summary><h2>Queued for release <span class="count">1</span></h2></summary><p>a row</p></details>
<span class="xp"><button type="button" class="xp-b">?</button></span></section>"""
HEAD_SIZES = """[...document.querySelectorAll('#board-fragment details.fold > summary')].map((s) => { const a = getComputedStyle(s.firstElementChild, '::before');
  return { row: s.getBoundingClientRect().height, font: parseFloat(a.fontSize), box: [parseFloat(a.width) || 0, parseFloat(a.height) || 0] }; })"""
EDGE = """(() => { const at = (e, x) => { const r = e.getBoundingClientRect(); return document.elementFromPoint(x(r), r.top + r.height / 2); };
  const s = document.querySelector('#board-fragment #queued-release summary'), q = document.querySelector('#board-fragment .xp-b'); s.scrollIntoView({ block: 'center' });
  const edge = at(s, (r) => r.right - 2), help = at(q, (r) => r.left + r.width / 2); if (edge && s.contains(edge)) edge.click();
  return { toggled: !s.parentElement.open, help: help === q, sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth }; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_a_heading_row_and_its_fold_arrow_are_big_enough_to_tap(served, browser, monkeypatch, size):
    plain = helpers_board_stub.fragment
    monkeypatch.setattr(helpers_board_stub, "fragment", lambda path: plain(path).replace("</main>", HEADS + "</main>"))
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    assert wait_for(browser, "!!document.querySelector('#board-fragment .xp-b')", 10.0)
    heads = browser.evaluate(HEAD_SIZES)
    ends = browser.evaluate("[...document.querySelectorAll('#board-fragment summary h2')].map((h) => h.getBoundingClientRect().right)")
    assert len(ends) == 2 and ends[0] == ends[1], ("the underline of the heading with a \"?\" runs as far as the others", ends)
    section, sub, queued = heads
    if size == PHONE:
        assert all(h["row"] >= 44 and h["font"] >= 22 and min(h["box"]) >= 28 for h in heads), heads
    else:   # compact: the subsection row stays about as tall as the board draws it
        assert all(h["font"] >= 22 and min(h["box"]) >= 24 for h in (section, queued)) and sub["font"] >= 15 and min(sub["box"]) >= 16 and sub["row"] <= 22, heads
    r = browser.evaluate(EDGE)
    assert r == {"toggled": True, "help": True, "sideways": 0}, ("a tap at the row's right edge folds it, and the \"?\" keeps its own", r)


TOP = "Math.round(document.getElementById('board-fragment').scrollTop)"


def follow(browser, path: str) -> None:
    """A tap on a link of the drawn page, as a row title or a project's name is one."""
    browser.evaluate("(() => { const a = document.createElement('a'); a.href = " + repr(BASE + path) + "; a.textContent = 'row'; "
                     "document.querySelector('#board-fragment [data-ss-fragment] main').append(a); a.click(); })(); ''")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("page, then", [("/open", "/projects/alpha"), ("/closed", "/items/a1"), ("/projects/alpha", "/items/a1")])
def test_back_returns_to_the_place_on_a_list_page_and_a_new_move_starts_at_the_top(served, browser, monkeypatch, size, page, then):
    at(browser, served, monkeypatch, size, path="/board?" + page)
    shows(browser, page)
    browser.evaluate("document.getElementById('board-fragment').scrollTop = 500; ''")
    assert wait_for(browser, f"{TOP} === 500", 10.0)
    time.sleep(0.2)   # the scroll event has been handled
    follow(browser, then)
    shows(browser, then)
    assert browser.evaluate(TOP) == 0
    browser.evaluate("history.back(); ''")
    shows(browser, page)
    assert wait_for(browser, f"{TOP} === 500", 10.0), browser.evaluate(TOP)
    browser.evaluate("history.forward(); ''")
    shows(browser, then)
    assert browser.evaluate(TOP) == 0
    follow(browser, page)   # the same page by a new move
    shows(browser, page)
    assert browser.evaluate(TOP) == 0


@pytest.mark.parametrize("size", SIZES)
def test_the_side_panels_ways_on_are_above_a_list_page(served, browser, monkeypatch, size):
    helpers_board_stub.AUDITS_ASKED.clear()
    at(browser, served, monkeypatch, size, path="/board?/open")
    shows(browser, "/open")
    bar = "#board-fragment > .board-ways"
    assert wait_for(browser, f"!!document.querySelector('{bar} button')", 10.0), "no Audit now"
    boxes = browser.evaluate(f"[...document.querySelectorAll('{bar} > a, {bar} > button')].map((e) => {{ const r = e.getBoundingClientRect(); "
                             "return [e.textContent, r.left >= 0 && r.right <= innerWidth && r.height >= 44 && r.width > 0]; })")
    assert boxes == [["Projects", True], ["Audits", True], ["Audit now", True]], boxes
    browser.evaluate(f"document.querySelector('{bar} button').click(); ''")
    assert wait_for(browser, f"(document.querySelector('{bar} [role=status]') || {{}}).textContent === 'audit cued'", 10.0)
    assert len(helpers_board_stub.AUDITS_ASKED) == 1
    browser.evaluate(f"""document.querySelector('{bar} a[href$="/audits"]').click(); ''""")
    shows(browser, "/audits")
    assert browser.evaluate("location.search") == "?/audits"
    browser.evaluate("history.back(); ''")
    shows(browser, "/open")
    browser.evaluate(f"""document.querySelector('{bar} a[href$="/projects"]').click(); ''""")
    shows(browser, "/projects")


def test_audits_stays_reachable_with_auditing_off_and_the_home_has_no_bar(served, browser, monkeypatch):
    monkeypatch.setattr(helpers_board_stub, "AUDIT_ENABLED", False)
    at(browser, served, monkeypatch, WIDE, path="/board?/closed")
    shows(browser, "/closed")
    time.sleep(1.0)
    assert browser.evaluate("[...document.querySelectorAll('.board-ways > *')].map((e) => e.textContent)") == ["Projects", "Audits"]
    to_home(browser, WIDE)
    shows(browser, "/")
    assert browser.evaluate("!document.querySelector('.board-ways')")


@pytest.mark.parametrize("size", SIZES)
def test_an_items_brief_page_has_no_bar_and_a_list_page_still_does(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, path="/board?/items/a1/brief")
    shows(browser, "/items/a1/brief")
    assert browser.evaluate("!document.querySelector('.board-ways')"), "the bar is above the brief page"
    assert browser.evaluate("SalaBoardFragment.reload(() => false)") == "done"
    assert browser.evaluate("!document.querySelector('.board-ways')"), "a refresh put the bar above the brief page"
    at(browser, served, monkeypatch, size, path="/board?/open")
    shows(browser, "/open")
    assert browser.evaluate("!!document.querySelector('#board-fragment > .board-ways')")


@pytest.mark.parametrize("size", SIZES)
def test_a_brief_page_under_a_boards_name_at_the_origins_root_has_no_bar(served, browser, monkeypatch, size):
    at_the_origins_root(browser, served, monkeypatch, size, "/team/items/a1/brief")
    shows(browser, "/items/a1/brief")
    assert browser.evaluate("!document.querySelector('.board-ways')")


@pytest.mark.parametrize("size", SIZES)
def test_the_audits_page_is_drawn_inline_with_only_its_own_audit_now(served, browser, monkeypatch, size):
    helpers_board_stub.AUDITS_ASKED.clear()
    at(browser, served, monkeypatch, size, path="/board?/audits")
    shows(browser, "/audits")
    assert browser.evaluate("document.getElementById('board-frame').getAttribute('src')") is None, "the Audits page was framed"
    chrome_in_place(browser, size)
    time.sleep(1.0)   # the shell's bar asks the audit status before it would add to itself
    assert browser.evaluate("[...document.querySelectorAll('.board-ways > *')].map((e) => e.textContent)") == ["Projects"]
    assert browser.evaluate("[...document.querySelectorAll('#board-fragment button')].filter((b) => b.textContent === 'Audit now').map((b) => b.id)") == ["audit-now", "audit-now-page"]
    browser.evaluate("document.getElementById('audit-now-page').click(); ''")
    for _ in range(100):
        if helpers_board_stub.AUDITS_ASKED:
            break
        time.sleep(0.1)
    assert len(helpers_board_stub.AUDITS_ASKED) == 1, "the board's script did not wire its button"


@pytest.mark.parametrize("size", SIZES)
def test_a_row_title_opens_in_the_shell_after_the_boards_home_was_drawn(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size)
    to_home(browser, size)
    shows(browser, "/")
    browser.evaluate("window.ssBrief = { takes: (a) => a.classList.contains('ir-link') }; ''")   # the home's own script defines it
    browser.evaluate("document.querySelector('#board-fragment #to-closed').click(); ''")
    shows(browser, "/closed")
    browser.evaluate("(() => { const a = document.createElement('a'); a.className = 'ir-link'; a.target = '_blank'; a.href = " + repr(BASE + "/items/a1") + "; "
                     "document.querySelector('#board-fragment [data-ss-fragment] main').append(a); a.click(); })(); ''")
    shows(browser, "/items/a1")


OWN_PAGES = ["/", "/items/a1", "/items/a1/brief"]   # the home, an item and its brief: no bar of the shell's above them
BAR = "!!document.querySelector('#board-fragment > .board-ways')"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", OWN_PAGES)
def test_no_bar_above_the_home_or_an_item_that_a_board_under_a_prefix_moves_to_its_name(served, browser, monkeypatch, size, path):
    monkeypatch.setattr(helpers_board_stub, "NAMED", "alpha")
    at(browser, served, monkeypatch, size, path="/board?" + path)
    shows(browser, path)
    drawn = browser.evaluate("document.querySelector('#board-fragment [data-ss-fragment]').dataset.url")
    assert drawn == BASE + "/alpha" + path.rstrip("/"), drawn
    assert not browser.evaluate(BAR)


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("path", OWN_PAGES)
def test_no_bar_above_the_home_or_an_item_asked_for_by_the_boards_name_under_a_prefix(served, browser, monkeypatch, size, path):
    monkeypatch.setattr(helpers_board_stub, "NAMED", "alpha")
    named = "/alpha" + path.rstrip("/")
    at(browser, served, monkeypatch, size, path="/board?" + named)
    framed(browser, named)   # the list names no such page under a prefix: the frame's, which has no bar of the shell's
    assert not browser.evaluate(BAR)


@pytest.mark.parametrize("size", SIZES)
def test_the_bar_stays_above_a_list_page_that_a_board_under_a_prefix_moves_to_its_name(served, browser, monkeypatch, size):
    monkeypatch.setattr(helpers_board_stub, "NAMED", "alpha")
    at(browser, served, monkeypatch, size, path="/board?/open")
    shows(browser, "/open")
    assert browser.evaluate(BAR)


def test_a_folder_the_board_lists_is_not_taken_for_a_boards_name_at_the_origins_root(served, browser, monkeypatch):
    monkeypatch.setattr(helpers_board_stub, "ROOT_LIST", True)
    monkeypatch.setattr(helpers_board_stub, "PAGES", [*helpers_board_stub.PAGES, "/infra/{page}"])
    monkeypatch.setenv("SALA_BOARD_URL", served["url"])
    rail_at(browser, served, monkeypatch, WIDE, path="/board?/infra/demo", on=False, ready="true")
    shows(browser, "/infra/demo")
    bar = "#board-fragment > .board-ways"
    assert wait_for(browser, f"!!document.querySelector('{bar} button')", 10.0), browser.evaluate(f"document.querySelector('{bar}').textContent")
    assert browser.evaluate(f"[...document.querySelectorAll('{bar} a')].map((a) => a.getAttribute('href').replace(location.origin, ''))") == ["/projects", "/audits"]


def at_the_origins_root(browser, served, monkeypatch, size, view) -> None:
    monkeypatch.setattr(helpers_board_stub, "ROOT_LIST", True)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"])
    rail_at(browser, served, monkeypatch, size, path="/board?" + view, on=False, ready="true")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("view, drawn", [("/team/closed", "/closed"), ("/team/audits", "/audits"), ("/team/runners", "/runners"), ("/closed?board=team", "/closed")])
def test_projects_above_a_page_at_the_origins_root_opens_that_boards_projects(served, browser, monkeypatch, size, view, drawn):
    at_the_origins_root(browser, served, monkeypatch, size, view)
    shows(browser, drawn)
    assert wait_for(browser, f"{PROJECTS}.endsWith('/projects?board=team')", 10.0), browser.evaluate(PROJECTS)
    browser.evaluate("document.querySelector('#board-fragment > .board-ways > a').click(); ''")
    shows(browser, "/projects")
    assert browser.evaluate("document.querySelector('#board-fragment [data-ss-fragment]').getAttribute('data-url')") == "/projects?board=team"


@pytest.mark.parametrize("size", SIZES)
def test_projects_above_another_boards_page_never_leads_to_not_found(served, browser, monkeypatch, size):
    at_the_origins_root(browser, served, monkeypatch, size, "/closed?board=other")
    shows(browser, "/closed")
    time.sleep(1.0)   # the shell's bar asks the named address before it would use it
    assert browser.evaluate(PROJECTS + ".replace(location.origin, '')") == "/projects"
    browser.evaluate("document.querySelector('#board-fragment > .board-ways > a').click(); ''")
    shows(browser, "/team")   # where the board sends a bare /projects: its home


def test_the_old_landed_address_is_not_taken_for_a_boards_name(served, browser, monkeypatch):
    at_the_origins_root(browser, served, monkeypatch, WIDE, "/landed")
    assert wait_for(browser, "document.body.classList.contains('board-open') && !document.body.classList.contains('board-fragment') && "
                    "(document.getElementById('board-frame').getAttribute('src') || '').endsWith('/landed')", 20.0), browser.evaluate("document.getElementById('board-fragment').innerHTML.slice(0, 400)")


PROJECTS = "document.querySelector('#board-fragment > .board-ways > a').href"
HEADER = "document.querySelector('#board-fragment header.top')"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("view", ["/audits", "/runners"])
def test_an_account_pages_empty_header_draws_no_line(served, browser, monkeypatch, size, view):
    at_the_origins_root(browser, served, monkeypatch, size, view)
    shows(browser, view)
    assert browser.evaluate(f"{HEADER}.getBoundingClientRect().height") == 0
    monkeypatch.setattr(helpers_board_stub, "STALE", True)   # an old updated time is something to say: the header stays
    assert browser.evaluate("SalaBoardFragment.reload(() => false)") == "done"
    assert browser.evaluate(f"{HEADER}.getBoundingClientRect().height") > 0


def test_a_page_redirected_off_the_boards_address_is_framed(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE, path="/board?/open?" + AWAY)
    framed(browser, "/open?" + AWAY)
    assert browser.evaluate("!document.querySelector('.board-ways')")


def test_a_refresh_redirected_off_the_boards_address_frames_the_page(served, browser, monkeypatch):
    at(browser, served, monkeypatch, WIDE, path="/board?/open")
    shows(browser, "/open")
    monkeypatch.setattr(helpers_board_stub, "AWAY_NOW", True)
    browser.evaluate("SalaBoardFragment.reload(() => false); ''")
    framed(browser, "/open")


def test_a_reader_the_board_refuses_the_audit_status_gets_neither_audit_link(served, browser, monkeypatch):
    monkeypatch.setattr(helpers_board_stub, "AUDIT_STATUS", 403)
    at(browser, served, monkeypatch, WIDE, path="/board?/open")
    shows(browser, "/open")
    time.sleep(1.0)
    assert browser.evaluate("[...document.querySelectorAll('.board-ways > *')].map((e) => e.textContent)") == ["Projects"]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("answer, said", [
    ((409, "an audit run is already in progress since this morning; wait for it to finish before starting another one", "text/plain"), None),
    ((502, "<html><head><title>502 Bad Gateway</title></head><body><h1>502</h1></body></html>", "text/html"), "Could not start the audit (502)"),
], ids=["long", "gateway"])
def test_what_audit_now_answers_is_read_in_full_and_never_as_html(served, browser, monkeypatch, size, answer, said):
    monkeypatch.setattr(helpers_board_stub, "AUDIT_ANSWER", answer)
    at(browser, served, monkeypatch, size, path="/board?/open")
    shows(browser, "/open")
    bar = "#board-fragment > .board-ways"
    assert wait_for(browser, f"!!document.querySelector('{bar} button')", 10.0)
    browser.evaluate(f"document.querySelector('{bar} button').click(); ''")
    status = f"document.querySelector('{bar} [role=status]')"
    assert wait_for(browser, f"{status}.textContent === {(said or answer[1])!r}", 10.0), browser.evaluate(f"{status}.textContent")
    assert browser.evaluate(f"(() => {{ const s = {status}, r = s.getBoundingClientRect(), b = s.parentElement.getBoundingClientRect(); "
                            "return [s.scrollWidth <= s.clientWidth, r.right <= innerWidth, r.bottom <= b.bottom + 1, r.width >= 200]; })()") == [True] * 4


@pytest.mark.parametrize("size", SIZES)
def test_the_boards_own_reload_in_place_keeps_the_scroll_place(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, path="/board?/open")
    shows(browser, "/open")
    browser.evaluate("document.getElementById('board-fragment').scrollTop = 500; ''")
    drawn = browser.evaluate("window.__ssi")
    browser.evaluate("SSI_nav(''); ''")
    assert wait_for(browser, f"window.__ssi > {drawn}", 10.0), "the page was not drawn again"
    time.sleep(0.3)
    assert browser.evaluate(TOP) == 500


@pytest.mark.parametrize("size", SIZES)
def test_a_reload_asked_while_the_next_page_loads_does_not_carry_the_scroll_over(served, browser, monkeypatch, size):
    at(browser, served, monkeypatch, size, path="/board?/open")
    shows(browser, "/open")
    browser.evaluate("document.getElementById('board-fragment').scrollTop = 500; ''")
    assert wait_for(browser, f"{TOP} === 500", 10.0)
    follow(browser, "/closed?slow=1")
    browser.evaluate("SSI_nav(''); ''")   # the old page's script, still there while the next page is fetched
    shows(browser, "/closed")
    time.sleep(0.3)
    assert browser.evaluate(TOP) == 0
