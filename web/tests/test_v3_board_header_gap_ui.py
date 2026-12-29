"""The board page inside the shell (static/board.css): no blank band above the board's own header, no sideways scroll, nothing over its top right button, in a headless Chromium (skipped when none is installed; GitHub CI runs it).

The bar's controls float over the page and every pane keeps 52 px at its top for them; on a wide screen's board page that room showed as an empty strip over the board's header.
The board here is a local stand-in whose home has the header's shape (`header.top > .hbar > .site`, its paddings).

Held, at 1152 and 1440 px (Advanced off and on):
  - the header's title starts within 20 px of the window's top, and no control of the bar lies over it;
  - a page the shell shows in its frame starts at the window's top;
  - with the Android app's call button in the bar, the board starts under it.
Held at 390, 800, 900, 1152 and 1440 px: the board does not scroll sideways, and on a wide screen its header stays at the top as it scrolls.
Held at 390, 1152 and 1440 px: nothing lies over the button at its header's right end (Advanced off and on).
Held at 800, 900, 1152 and 1440 px: the home's card row is as wide as the board's own container rules make it against the window.
At 390 px the row holds the drawer's button and the logo, so it stays: no control of the bar lies over the title."""

from __future__ import annotations

import pytest

import helpers_board_stub as stub
from helpers_board_items_ui import wait_for
from helpers_v3_rail_ui import rail_at, reap  # noqa: F401  (reap: the autouse fixture that ends the peers' processes)
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

WIDE = [(1152, 800), (1440, 900)]
PHONE = (390, 844)

# the shape of a board's home: the page's side padding is on `body`, the sticky header reaches out into it, a button sits at the header's right end
CSS = ("body{margin:0;padding:0 16px 64px}main{max-width:1600px;margin:0 auto}"
       "header.top{position:sticky;top:0;background:#fff;margin:0 -16px 32px;padding:14px 16px 8px}header.top .hbar{display:flex;align-items:center;margin:0 0 6px;padding-right:48px}"
       "header.top .site{margin:0;font-size:18px;line-height:32px}header.top .pbtn{position:absolute;top:12px;right:16px;width:32px;height:32px}"
       "@media(max-width:760px){header.top{position:relative;padding:16px 16px 0}}"
       "@media(min-width:900px){header.top .pbtn{position:fixed;z-index:10}}")
HOME = (f'<div data-ss-fragment="1" data-title="board" data-lang="en" style="display:contents"><style data-ss-style>{CSS}</style><main><header class="top"><div class="hbar">'
        '<h1 class="site">stand-in board</h1></div><button type="button" class="pbtn">p</button></header><div style="height:2000px"></div></main><script data-ss-boot>window.SSI_init=function(){}</script></div>')

# the home's card row under the board's own container rules: the page is the container `page`, and the row stops short of it by the width of the board's docked panel
CARD_CSS = ("html{container:page/inline-size}nav.hcards{display:grid;grid-template-columns:repeat(5,minmax(0,148px));gap:8px;container:hcards/inline-size}"
            "nav.hcards{max-width:calc(100cqw - 304px)}")
CARDS = HOME.replace("</style>", CARD_CSS + "</style>").replace("</header>", '</header><nav class="hcards">' + '<a class="hcard">c</a>' * 5 + "</nav>")

# the title's box, and the drawn controls of the bar that meet it
MEASURE = r"""(() => {
  const t = document.querySelector('#board-fragment header.top .site').getBoundingClientRect();
  const drawn = (e) => e.getClientRects().length > 0 && e.getBoundingClientRect().height > 0 && getComputedStyle(e).visibility !== 'hidden';
  const over = [...document.querySelectorAll('#v3-bar button, #v3-bar a[href]')].filter((e) => drawn(e)).filter((e) => { const r = e.getBoundingClientRect();
    return r.left < t.right && t.left < r.right && r.top < t.bottom && t.top < r.bottom; }).map((e) => e.id);
  return { top: t.top, left: t.left, over }; })()"""


def board_at(browser, served, monkeypatch, size, advanced, path="/board", home=HOME) -> None:
    monkeypatch.setattr(stub, "fragment", lambda _path: home)
    monkeypatch.setenv("SALA_BOARD_URL", served["url"] + stub.BASE)
    monkeypatch.setenv("SALA_BOARD_ORIGINS", served["url"])
    rail_at(browser, served, monkeypatch, size, path=path, on=advanced, ready="true")
    assert wait_for(browser, "document.body.classList.contains('board-open') && !!document.getElementById('v3-board-open')", 20.0)


@pytest.mark.parametrize("advanced", [False, True], ids=["plain", "advanced"])
@pytest.mark.parametrize("size", [*WIDE, PHONE], ids=["1152", "1440", "390"])
def test_the_board_header_has_no_blank_band_and_no_control_lies_over_it(served, browser, monkeypatch, size, advanced):
    board_at(browser, served, monkeypatch, size, advanced)
    assert wait_for(browser, "!!document.querySelector('#board-fragment header.top .site')", 20.0)
    m = browser.evaluate(MEASURE)
    if size != PHONE:
        assert m["top"] <= 20, ("a blank band above the board's header", m)
    assert not m["over"], ("a control of the bar lies over the title", m)


@pytest.mark.parametrize("size", [*WIDE, (800, 800), (900, 800), PHONE], ids=["1152", "1440", "800", "900", "390"])
def test_the_board_does_not_scroll_sideways_and_its_header_sticks(served, browser, monkeypatch, size):
    board_at(browser, served, monkeypatch, size, False, home=CARDS)
    assert wait_for(browser, "!!document.querySelector('#board-fragment header.top .site')", 20.0)
    wide, room = browser.evaluate("[document.getElementById('board-fragment').scrollWidth, document.getElementById('board-fragment').clientWidth]")
    assert wide <= room, (wide, room)
    if size != PHONE:   # a phone's header scrolls away with the page
        top = "document.querySelector('#board-fragment header.top').getBoundingClientRect().top"
        was = browser.evaluate(top)
        browser.evaluate("document.getElementById('board-fragment').scrollTop = 600")
        assert browser.evaluate(top) == was


@pytest.mark.parametrize("advanced", [False, True], ids=["plain", "advanced"])
@pytest.mark.parametrize("size", [*WIDE, PHONE], ids=["1152", "1440", "390"])
def test_nothing_lies_over_the_button_at_the_boards_top_right(served, browser, monkeypatch, size, advanced):
    board_at(browser, served, monkeypatch, size, advanced)
    assert wait_for(browser, "!!document.querySelector('#board-fragment header.top .pbtn')", 20.0)
    hit = browser.evaluate("(() => { const b = document.querySelector('#board-fragment .pbtn'), r = b.getBoundingClientRect(), out = [];"
                           " for (const x of [r.left + 2, r.left + r.width / 2, r.right - 2]) for (const y of [r.top + 2, r.top + r.height / 2, r.bottom - 2]) {"
                           " const e = document.elementFromPoint(x, y); if (e !== b) out.push(e && (e.id || e.className)); } return out; })()")
    assert not hit, hit


@pytest.mark.parametrize("size", WIDE, ids=["1152", "1440"])
def test_a_page_in_the_frame_starts_at_the_top_on_a_wide_screen(served, browser, monkeypatch, size):
    board_at(browser, served, monkeypatch, size, False, path="/board?/canvas/7")
    assert wait_for(browser, "document.getElementById('board-frame').getBoundingClientRect().height > 0", 20.0)
    assert browser.evaluate("document.getElementById('board-frame').getBoundingClientRect().top") == 0


@pytest.mark.parametrize("size, row", [((800, 800), 496), ((900, 800), 596), ((1152, 800), 848), ((1440, 900), 1136)], ids=["800", "900", "1152", "1440"])
def test_the_boards_card_row_is_sized_by_the_window_not_by_the_pane(served, browser, monkeypatch, size, row):
    board_at(browser, served, monkeypatch, size, False, home=CARDS)
    assert wait_for(browser, "!!document.querySelector('#board-fragment nav.hcards')", 20.0)
    wide, card = browser.evaluate("['nav.hcards', 'a.hcard'].map((s) => document.querySelector('#board-fragment ' + s).getBoundingClientRect().width)")
    assert (wide, card) == (row, pytest.approx(min(148, (row - 32) / 5), abs=0.1)), (wide, card)


def test_with_the_call_button_the_board_starts_under_it_on_a_wide_screen(served, browser, monkeypatch):
    board_at(browser, served, monkeypatch, WIDE[0], True)
    browser.evaluate("document.getElementById('v3-bar').classList.add('v3-has-call')")
    assert browser.evaluate("document.getElementById('board-fragment').getBoundingClientRect().top") == 52


# an account page (CI runners, Audits) as a fragment: its header holds only an updated time,
# so the shell draws no header, and the heading follows
TITLED = ('<header class="top"><div class="hbar"><h1 class="site">stand-in board</h1></div>'
          '<button type="button" class="pbtn">p</button></header>')
UNTITLED = ('<header class="top bare"><div class="hbar">'
            '<p class="rline"><span id="rendered">now</span></p></div></header>'
            '<div class="xp-head xp-h1"><h1>CI runners</h1></div>')
XP_CSS = ".xp-head.xp-h1{margin:0 0 16px}.xp-head.xp-h1>h1{margin:0}"   # the board's own rules for that heading
ACCOUNT = HOME.replace("</style>", XP_CSS + "</style>").replace(TITLED, UNTITLED)
SHORT = ACCOUNT.replace('<div style="height:2000px"></div>', "")
# the heading's distance under the top of the board's part of the window, and the room over the Overview's first line
GAP = ("[document.querySelector('#board-fragment h1').getBoundingClientRect().top"
       " - document.getElementById('board-fragment').getBoundingClientRect().top,"
       " parseFloat(getComputedStyle(document.querySelector('#overview-pane .sp')).paddingTop)]")


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
@pytest.mark.parametrize("size", [(1280, 800), PHONE], ids=["1280", "390"])
def test_an_account_page_starts_with_the_overviews_room_over_it(served, browser, monkeypatch, size, dark):
    scheme = [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]
    browser.send("Emulation.setEmulatedMedia", {"features": scheme})
    board_at(browser, served, monkeypatch, size, False, home=ACCOUNT)
    assert wait_for(browser, "!!document.querySelector('#board-fragment h1')", 20.0)
    gap, overview = browser.evaluate(GAP)
    assert overview == 16 and gap == pytest.approx(overview, abs=0.5), (gap, overview)


@pytest.mark.parametrize("size", [(1280, 800), PHONE], ids=["1280", "390"])
def test_a_short_account_page_does_not_scroll(served, browser, monkeypatch, size):
    board_at(browser, served, monkeypatch, size, False, home=SHORT)
    assert wait_for(browser, "!!document.querySelector('#board-fragment h1')", 20.0)
    box = "document.getElementById('board-fragment')"
    scroll, seen = browser.evaluate(f"[{box}.scrollHeight, {box}.clientHeight]")
    assert scroll == seen, (scroll, seen)
