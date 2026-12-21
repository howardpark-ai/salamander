"""The strip's rows at /v3 (the fifth stage of the second page): every row has one shape, and the title is a button.

What is held:
  - on a wide screen a title opens its row in place with a link to the item, one row at a time; on a phone it raises the event at once; a step's row has
    no arrow and no answer frame;
  - the page at /v3 loads the stage's script and sheet, after v3.js and before app.js; the page at `/` loads neither; every rule of the sheet is under
    html[data-ui="v3"]; the title's label is in both tables and named by the script (no browser);
  - in a headless Chromium (skipped where none is installed; GitHub CI runs it), against the real server with api/chat answered by a stand-in: two rows of
    the first list (one that can be answered, one that cannot) and three of the second, all with the same
    child structure (the number, a title button, how long ago; no owner's name); a title has no `href` and no `target`; a press on it raises `v3:open-item` once with
    the item's number, opens no window and leaves the page where it is; Enter and Space on a focused title press it; the answer frame of a row is the same
    node after the strip is drawn again, and the row's own arrow still opens it; the tabs show both counts; at 390 and
    1280 px, light and dark, a title is in the text colour at 4.5:1 or more over its row, at least 44 px high at 390, the longest title (80 characters) is
    cut with an ellipsis, and no row or page is wider than the window; the page at `/` keeps its links and has no button, no facts;

Not held here: that Your move rows carry a time (the server sends them none; their time is empty), the phone's own long press (the page's), and the request
count and the strip's paint time against `/` (counted over 60 s by tests/v3_probe.py, which the stage's PR comment records). Names and texts are invented."""

from __future__ import annotations

import re
import time

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_onit_ui import MOVE_TAB, ONIT_TAB, click, key, press_at
from helpers_chat_session_view_ui import api_chat, open_page
from test_i18n import EN, KO
from helpers_v3_shell import INDEX, app_client, visits  # noqa: F401  (visits is an autouse fixture)
from helpers_v3_work_ui import _blocks
from helpers_v3_strip_ui import (
    DESKTOP,
    FRAME_ORIGIN,
    LONGEST,
    open_list,
    open_v3,
    PHONE,
    scheme,
    SCHEMES,
    SIZES,
    world,
)

CSS = INDEX.parent / "v3-strip.css"
assert len(LONGEST) == 80


# ---- no browser ----

def test_v3_loads_the_script_and_the_sheet(tmp_path):
    client = app_client(tmp_path)
    new = client.get("/v3").text
    assert 'href="static/v3-strip.css' in new and 'src="static/v3-strip.js' in new
    assert new.index("static/v3.js") < new.index("static/v3-strip.js") < new.index("static/app.js")


def test_every_rule_of_the_sheet_is_under_the_v3_scope():
    rules = _blocks(CSS.read_text())
    assert len(rules) >= 8
    for head, _ in rules:
        for sel in re.split(r",(?![^()]*\))", head):   # the commas of a selector list, not those inside `:is( ... )`
            assert sel.strip().startswith('html[data-ui="v3"]'), sel


def test_the_sheet_sets_its_colours_for_light_and_dark():
    css = CSS.read_text()
    assert len(re.findall(r"--v3s-facts:", css)) >= 3   # light, the system's dark, a chosen dark
    assert "--v3s-title" not in css and "var(--link)" not in css, "the title is the text colour, not the link's"   # was an orange of its own: updated, see the title test below
    assert 'data-theme="dark"' in css and "prefers-color-scheme: dark" in css


def test_the_titles_label_is_in_both_tables_and_the_script_names_it():
    assert "{title}" in EN["v3.strip.open"] and "{title}" in KO["v3.strip.open"]
    assert '"v3.strip.open"' in (INDEX.parent / "v3-strip.js").read_text()


# ---- the browser ----


def measured(browser) -> dict:
    """LOOK, read again until two reads 100 ms apart agree (what it reads, a title's height, colour and cut, does not wait for the page's web fonts)."""
    last = None
    for _ in range(50):
        now = browser.evaluate(LOOK)
        if now == last:
            return now
        last = now
        time.sleep(0.1)
    raise AssertionError(f"the strip's boxes kept changing: {last}")


# the structure of a row, as the names of what is in it: the number and title of the subject, the facts, and the classes of the line's other children left out
SHAPE = """(() => [...document.querySelectorAll(':is(#chat-strip-wait, #chat-wait-band) .wait-row')].map((r) => {
  const line = r.querySelector(':scope > .wait-line'), subj = line.querySelector(':scope > .wait-subj'), facts = line.querySelector(':scope > .v3-facts');
  return { shape: [...subj.children].map((c) => c.tagName.toLowerCase() + (c.classList.contains('wait-id') ? '.id' : c.classList.contains('v3-title') ? '.title' : '.' + c.className)).join(','),
    facts: facts ? [...facts.children].map((c) => c.className).join(',') : null, last: line.lastElementChild === facts, text: r.querySelector('.v3-title') && r.querySelector('.v3-title').textContent };
}))()"""


def test_every_row_has_the_same_shape_and_the_tabs_show_both_counts(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    rows = browser.evaluate(SHAPE)
    assert len(rows) == 5, rows                       # 2 moves, 3 lines of the second list (the one with no item has no number)
    assert {r["facts"] for r in rows} == {"v3-ago"}, rows   # no owner's name on a row: it would say the same on each
    assert all(r["last"] for r in rows), rows
    # a line with a board item has its number and a title button (the number of a line of the second list is a link, a row of the first list's is text); the line with no item has no number and a plain title
    assert sorted(r["shape"] for r in rows) == ["a.id,button.title"] * 2 + ["span.id,button.title"] * 2 + ["span.wait-title"], rows
    tabs = browser.evaluate("[...document.querySelectorAll('#chat-strip-wait [role=tab]')].map((t) => t.textContent.trim())")
    assert tabs == ["Your move · 2"], tabs      # the second list is the band above the input
    got = browser.evaluate("""(() => [...document.querySelectorAll(':is(#chat-strip-wait, #chat-wait-band) .v3-title')].map((b) => ({ type: b.type, href: b.getAttribute('href'),
      target: b.getAttribute('target'), label: b.getAttribute('aria-label'), tag: b.tagName })))()""")
    assert got and all(b["tag"] == "BUTTON" and b["type"] == "button" and b["href"] is None and b["target"] is None for b in got), got
    assert got[0]["label"] == "Open Approve the demo budget", got


def test_the_facts_say_how_long_ago_and_the_first_lists_rows_have_no_time(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    got = browser.evaluate("""(() => [...document.querySelectorAll(':is(#chat-strip-wait, #chat-wait-band) .wait-row')].map((r) => ({ cls: r.className,
      who: r.querySelectorAll('.v3-who').length, ago: r.querySelector('.v3-ago').textContent,
      own: r.classList.contains('back-row') ? [...r.querySelectorAll('.wait-meta > span:not(.wait-exact)')].map((s) => getComputedStyle(s).display) : [] })))()""")
    assert {r["who"] for r in got} == {0}, got   # the owner's name ("Ada" in this world) is on no row
    moves = [r for r in got if "back-row" not in r["cls"]]
    assert [r["ago"] for r in moves] == ["", ""], got
    # the time at the end of a row's title line is the short one (relative words alone); the longer "asked ... last progress ..." wording is shown by a long press
    assert [r["ago"] for r in got if "back-row" in r["cls"]] == ["2 hours ago", "5 min ago", "just now"], got
    assert all(r["own"] and set(r["own"]) == {"none"} for r in got if "back-row" in r["cls"]), got   # the page's own since text is not drawn beside it


OPENED = """(() => { window.__opened = []; window.__windows = 0; const o = window.open; window.open = function () { window.__windows++; return null; };
  document.addEventListener('v3:open-item', (e) => window.__opened.push({ key: e.detail.key, id: e.detail.id, url: e.detail.url, title: e.detail.title, on: e.target.tagName })); return ''; })()"""


def test_on_a_phone_a_press_on_a_title_raises_one_event_and_opens_no_window(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, PHONE)
    browser.evaluate(OPENED)
    here = browser.evaluate("location.href")
    open_list(browser, MOVE_TAB)
    click(browser, "document.querySelector('#chat-strip-wait-panel .wait-row:nth-child(2) .v3-title')")
    got = browser.evaluate("({ opened: window.__opened, windows: window.__windows, href: location.href })")
    assert got["opened"] == [{"key": "6", "id": "demo#6", "url": "https://example.com/moves/6", "title": "Pick a venue", "on": "BUTTON"}], got
    assert got["windows"] == 0 and got["href"] == here, got
    open_list(browser, ONIT_TAB)
    click(browser, "document.querySelector('#chat-strip-onit-panel .wait-row .v3-title')")
    assert [o["key"] for o in browser.evaluate("window.__opened")] == ["6", "7"]


@pytest.mark.parametrize("name,code,vk,text", [("Enter", "Enter", 13, "\r"), (" ", "Space", 32, " ")], ids=["enter", "space"])
def test_on_a_phone_enter_and_space_on_a_focused_title_press_it(served, browser, monkeypatch, name, code, vk, text):
    open_v3(browser, served, monkeypatch, PHONE)
    browser.evaluate(OPENED)
    open_list(browser, MOVE_TAB)
    browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row:nth-child(2) .v3-title').focus(); ''")
    key(browser, name, code, vk, text)
    assert wait_for(browser, "window.__opened.length === 1", 5.0)
    assert browser.evaluate("window.__opened[0].key") == "6" and browser.evaluate("window.__windows") == 0


# which rows are open, and the link each open row ends with
OPEN_ROWS = """(() => [...document.querySelectorAll('#chat-strip-wait .wait-row.v3-open')].map((r) => { const a = r.querySelector(':scope > .v3-more > a.v3-page');
  return { title: r.querySelector('.v3-title').textContent, expanded: r.querySelector('.v3-title').getAttribute('aria-expanded'), href: a.getAttribute('href'), target: a.target, shown: a.getClientRects().length > 0 }; }))()"""
SECOND = "document.querySelector('#chat-strip-wait-panel .wait-row:nth-child(2) .v3-title')"
FIRST = "document.querySelector('#chat-strip-wait-panel .wait-row:nth-child(1) .v3-title')"


def test_on_a_wide_screen_a_title_opens_its_row_in_place_and_the_rows_link_opens_the_item(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(OPENED)
    here = browser.evaluate("location.href")
    open_list(browser, MOVE_TAB)
    assert browser.evaluate("document.querySelectorAll('#chat-strip-wait a.v3-page').length") == 0
    click(browser, SECOND)
    assert browser.evaluate(OPEN_ROWS) == [{"title": "Pick a venue", "expanded": "true", "href": "https://example.com/moves/6", "target": "_blank", "shown": True}]
    assert browser.evaluate("[window.__opened.length, window.__windows, location.href]") == [0, 0, here]
    # the open row stays open when the lists are drawn again
    browser.evaluate("chatView.drawn = ''; paintChatStrip(); ''")
    assert wait_for(browser, "!!document.querySelector('#chat-strip-wait-panel .wait-row.v3-open a.v3-page')", 5.0)
    # a modified click on the link is left to the browser; a plain one opens the item, once
    browser.evaluate("window.__left = []; document.addEventListener('click', (e) => { if (e.target.closest('a.v3-page')) { window.__left.push(!e.defaultPrevented); e.preventDefault(); } }); ''")
    for mod in ("ctrlKey", "metaKey", "shiftKey"):
        browser.evaluate("document.querySelector('#chat-strip-wait a.v3-page').dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, %s: true })); ''" % mod)
    assert browser.evaluate("[window.__left, window.__opened.length]") == [[True, True, True], 0]
    click(browser, "document.querySelector('#chat-strip-wait a.v3-page')")
    assert browser.evaluate("window.__opened.map((o) => [o.key, o.url, o.title])") == [["6", "https://example.com/moves/6", "Pick a venue"]]
    assert browser.evaluate("window.__left") == [True, True, True, False]


def test_on_a_wide_screen_one_row_is_open_at_a_time_and_a_second_press_shuts_it(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    open_list(browser, MOVE_TAB)
    click(browser, FIRST)                                    # the row that can be answered: its frame opens with it
    assert [r["title"] for r in browser.evaluate(OPEN_ROWS)] == ["Approve the demo budget"]
    assert [r["href"] for r in browser.evaluate(OPEN_ROWS)] == [FRAME_ORIGIN + "/items/5/brief"]   # the link opens the item's brief page
    assert browser.evaluate("document.querySelector('#chat-strip-wait-panel .ans-toggle').getAttribute('aria-expanded')") == "true"
    click(browser, SECOND)
    assert [r["title"] for r in browser.evaluate(OPEN_ROWS)] == ["Pick a venue"]
    assert browser.evaluate("document.querySelector('#chat-strip-wait-panel .ans-toggle').getAttribute('aria-expanded')") == "false"
    click(browser, SECOND)
    assert browser.evaluate(OPEN_ROWS) == []
    assert browser.evaluate("document.querySelectorAll('#chat-strip-wait a.v3-page').length") == 0


@pytest.mark.parametrize("size", SIZES)
def test_a_steps_row_has_no_arrow_and_no_frame_from_the_first_draw_and_a_decisions_row_has_both(served, browser, monkeypatch, size):
    doc = api_chat(waiting=[{"id": "demo#5", "subject": "Book the hall", "url": FRAME_ORIGIN + "/items/5", "kind": "step"},
                            {"id": "demo#9", "subject": "Pick a venue", "url": FRAME_ORIGIN + "/items/9", "kind": "decision"}], motion=[])
    open_v3(browser, served, monkeypatch, size, doc=doc)
    open_list(browser, MOVE_TAB)
    arrows = "[...document.querySelectorAll('#chat-strip-wait-panel .wait-row')].map((r) => [r.querySelector('.v3-title').textContent, r.querySelectorAll('.ans-toggle').length])"
    assert browser.evaluate(arrows) == [["Book the hall", 0], ["Pick a venue", 1]]
    if size == DESKTOP:
        click(browser, FIRST)
        assert [r["title"] for r in browser.evaluate(OPEN_ROWS)] == ["Book the hall"]
    assert browser.evaluate(arrows) == [["Book the hall", 0], ["Pick a venue", 1]]
    assert browser.evaluate("document.querySelectorAll('#chat-strip-wait-panel iframe').length") == 0


def test_the_answer_frame_is_the_same_node_after_the_strip_is_drawn_again_and_the_arrow_opens_it(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    open_list(browser, MOVE_TAB)
    click(browser, "document.querySelector('#chat-strip-wait-panel .ans-toggle')")
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-wait-panel .ans-slot iframe').length === 1", 10.0)
    assert browser.evaluate("document.querySelector('#chat-strip-wait-panel .ans-toggle').getAttribute('aria-expanded')") == "true"
    browser.evaluate("window.__frame = document.querySelector('#chat-strip-wait-panel .ans-slot iframe'); window.__row = document.querySelector('#chat-strip-wait-panel .ans'); ''")
    now = int(time.time())
    browser.evaluate("(() => { window.__chat = Object.assign({}, window.__chat, { motion: window.__chat.motion.concat([{ text: 'One more', at: %d }]) }); loadChatMarks(); return ''; })()" % now)
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-onit-panel .wait-row').length === 4", 10.0)
    same = browser.evaluate("""({ frame: document.querySelector('#chat-strip-wait-panel .ans-slot iframe') === window.__frame, row: document.querySelector('#chat-strip-wait-panel .ans') === window.__row,
      title: document.querySelector('#chat-strip-wait-panel .ans .v3-title').tagName, facts: document.querySelectorAll('#chat-strip-wait-panel .ans .v3-facts').length })""")
    assert same == {"frame": True, "row": True, "title": "BUTTON", "facts": 1}, same


# the title's colour against the row behind it (both read from the computed style), the box of each title, and what is wider than the window
LOOK = """(() => { const num = (c) => { const v = (c.match(/[\\d.e-]+/g) || []).slice(0, 4).map(Number); return c.startsWith('color(') ? v.slice(0, 3).map((x) => x * 255) : v; };   // a mixed colour is `color(srgb 0.9 0.9 0.9)`
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const vw = document.documentElement.clientWidth;
  return { vw, scroll: document.documentElement.scrollWidth,
    titles: [...document.querySelectorAll(':is(#chat-strip-wait, #chat-wait-band) .wait-row')].filter((r) => r.getClientRects().length).map((r) => { const t = r.querySelector('.v3-title'), s = t && getComputedStyle(t), box = r.getBoundingClientRect();
      return t ? { text: t.textContent, h: t.getBoundingClientRect().height, ratio: ratio(num(s.color), num(getComputedStyle(r).backgroundColor)), cut: t.scrollWidth > t.clientWidth, ellipsis: s.textOverflow,
        wide: box.right > vw + 0.5 || box.left < -0.5 } : null; }) }; })()"""


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("dark", SCHEMES)
def test_titles_are_in_the_text_colour_tall_enough_and_cut_with_an_ellipsis(served, browser, monkeypatch, size, dark):
    open_v3(browser, served, monkeypatch, size, dark=dark)
    for tab, panel in ((MOVE_TAB, "chat-strip-wait-panel"), (ONIT_TAB, "chat-strip-onit-panel")):
        open_list(browser, tab)
        got = measured(browser)
        titles = [t for t in got["titles"] if t]
        assert titles, got
        for t in titles:
            assert t["ratio"] >= 4.5, (panel, t)
            assert t["ellipsis"] == "ellipsis" and not t["wide"], (panel, t)
            if size == PHONE:
                assert t["h"] >= 44 - 0.5, (panel, t)
        assert got["scroll"] <= got["vw"], got
    longest = [t for t in measured(browser)["titles"] if t and t["text"] == LONGEST]
    # 80 characters do not fit at 390 px and are cut with an ellipsis there; the column of 920 px holds them
    assert len(longest) == 1 and longest[0]["cut"] is (size == PHONE) and longest[0]["ellipsis"] == "ellipsis", longest


# the colours of the open list: each title against the text colour, and a row against the panel's colour; the first title is hovered
PAINT = """(() => { const t = document.querySelector('#chat-strip-wait .wait-row .v3-title'), r = t.closest('.wait-row'), p = document.createElement('i');
  p.style.color = 'var(--text)'; document.body.append(p); const text = getComputedStyle(p).color; p.style.color = 'var(--link)'; const link = getComputedStyle(p).color; p.remove();
  // the colour the row sits on: the first ancestor with a fill of its own (the bar's or the strip's), and the contrast of the row's fill against it
  const num = (c) => { const v = (c.match(/[\\d.e-]+/g) || []).map(Number); return c.startsWith('color(') ? v.slice(0, 3).map((x) => x * 255) : v.slice(0, 3); };
  const lum = ([a, b, c]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(a) + 0.7152 * f(b) + 0.0722 * f(c); };
  let up = r.parentElement; while (up && /rgba\\(.*, 0\\)$|^transparent$/.test(getComputedStyle(up).backgroundColor)) up = up.parentElement;
  const panel = getComputedStyle(up).backgroundColor, [hi, lo] = [lum(num(getComputedStyle(r).backgroundColor)), lum(num(panel))].sort((m, n) => n - m), contrast = (hi + 0.05) / (lo + 0.05);
  const b = t.getBoundingClientRect();
  return { titles: [...document.querySelectorAll('#chat-strip-wait .wait-row')].filter((x) => x.getClientRects().length && x.querySelector('.v3-title'))
      .map((x) => getComputedStyle(x.querySelector('.v3-title')).color), text, link, row: getComputedStyle(r).backgroundColor, panel, contrast,
    x: b.left + 10, y: b.top + b.height / 2 }; })()"""


@pytest.mark.parametrize("dark", SCHEMES)
def test_titles_are_the_text_colour_with_no_line_on_hover_and_a_row_is_a_card_off_the_panel(served, browser, monkeypatch, dark):
    open_v3(browser, served, monkeypatch, PHONE, dark=dark)
    open_list(browser, MOVE_TAB)
    got = browser.evaluate(PAINT)
    assert got["titles"] and set(got["titles"]) == {got["text"]}, got   # not the link's orange
    assert got["text"] != got["link"], got
    assert got["contrast"] >= 1.2, got                                   # a row is a card the eye tells from the panel (about 1.22:1 in light, 1.3:1 in dark), not a shade off
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": got["x"], "y": got["y"]})
    line = browser.evaluate("getComputedStyle(document.querySelector('#chat-strip-wait .wait-row .v3-title')).textDecorationLine")
    assert line == "none", line
    assert browser.evaluate("document.querySelectorAll('#chat-strip-wait .v3-who').length") == 0   # the owner's name, the same on each row, is not drawn


BOXES = """(() => { const r = (s) => { const b = document.querySelector(s).getBoundingClientRect(); return { left: b.left, right: b.right, top: b.top, bottom: b.bottom }; };
  return { pin: r('#chat-strip-wait'), bar: r('#v3-bar'), end: r('#v3-bar-end') }; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_a_press_anywhere_in_the_open_panels_box_keeps_it_and_a_press_in_the_chat_area_closes_it(served, browser, monkeypatch, size):
    open_v3(browser, served, monkeypatch, size)
    open_list(browser, MOVE_TAB)
    b = browser.evaluate(BOXES)
    pin, bar, mid = b["pin"], b["bar"], (b["pin"]["top"] + b["pin"]["bottom"]) / 2
    # beside a row at the strip's right end, in the open list level with the bar's buttons (Reload and the menu: their own press is theirs), and the bar's width
    # past the strip, level with the bottom of the list
    for x, y in ((pin["right"] - 4, mid), ((bar["right"] + pin["right"]) / 2, pin["bottom"] - 6), (bar["right"] - 3, mid), (pin["left"] + 2, mid)):
        press_at(browser, x, y)
        assert browser.evaluate("!document.getElementById('chat-strip-wait-panel').hidden"), (x, y, b)
    # a press in the chat area, below the open list, closes it
    press_at(browser, (bar["left"] + bar["right"]) / 2, pin["bottom"] + 12)
    assert browser.evaluate("document.getElementById('chat-strip-wait-panel').hidden"), b
