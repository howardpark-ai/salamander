"""The strip's rows at /v3 (the fifth stage of the second page): every row has one shape, and the title is a button.

What is held:
  - the page at /v3 loads the stage's script and sheet, after v3.js and before app.js; the page at `/` loads neither; every rule of the sheet is under
    html[data-ui="v3"]; the title's label is in both tables and named by the script (no browser);
  - in a headless Chromium (skipped where none is installed; GitHub CI runs it), against the real server with api/chat answered by a stand-in: two rows of
    the first list (one that can be answered, one that cannot), three of the second and, in the first list, one done line, all with the same
    child structure (the number, a title button, how long ago; no owner's name); a title has no `href` and no `target`; a press on it raises `v3:open-item` once with
    the item's number, opens no window and leaves the page where it is; Enter and Space on a focused title press it; the answer frame of a row is the same
    node after the strip is drawn again, and the row's own arrow still opens it; the done line's confirm still posts; the tabs show both counts; at 390 and
    1280 px, light and dark, a title is in the text colour at 4.5:1 or more over its row, at least 44 px high at 390, the longest title (80 characters) is
    cut with an ellipsis, and no row or page is wider than the window; the page at `/` keeps its links and has no button, no facts;
  - a done line with no board item whose result link is an item address on the board's host (the server marks it, boardItem) (`/<board>/items/N`, `/items/N`) has a title button that raises `v3:open-item`
    with key N and opens no window, and keeps its arrow as a link to the address in a new tab; a done line with a canvas link, another host, or a board item keeps
    its plain title or its link as before.

Not held here: that Your move rows carry a time (the server sends them none; their time is empty), the phone's own long press (the page's), and the request
count and the strip's paint time against `/` (counted over 60 s by tests/v3_probe.py, which the stage's PR comment records). Names and texts are invented."""

from __future__ import annotations

import json
import re
import time

import pytest

from conftest import NAME
from test_board_items_ui import wait_for
from test_chat_onit_ui import MOVE_TAB, ONIT_TAB, click, key, press_at
from test_chat_session_view_ui import api_chat, open_page
from test_i18n import EN, KO
from test_v3_shell import INDEX, app_client, visits  # noqa: F401  (visits is an autouse fixture)
from test_v3_work_ui import _blocks

CSS = INDEX.parent / "v3-strip.css"
PHONE, DESKTOP = (390, 844), (1280, 800)
SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]
SCHEMES = [pytest.param(False, id="light"), pytest.param(True, id="dark")]
LONGEST = "Decide which venue the whole group books for the autumn offsite, then tell them."   # 80 characters
assert len(LONGEST) == 80
FRAME_ORIGIN = "http://127.0.0.1:1"          # nothing listens: the row's frame is made, and loads nothing
RESULT = "https://example.com/results/4"
# api/chat (the strip) answers window.__chat, which a test changes; the rest of the page talks to the real server
STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__chat = %s;
  window.fetch = (u, o) => String(u) === 'api/chat' ? Promise.resolve(new Response(JSON.stringify(window.__chat), { headers: { 'Content-Type': 'application/json' } })) : real(u, o); })()"""


# ---- no browser ----

def test_v3_loads_the_script_and_the_sheet_and_the_old_page_does_not(tmp_path):
    client = app_client(tmp_path)
    new, old = client.get("/v3").text, client.get("/old/").text
    assert 'href="static/v3-strip.css' in new and 'src="static/v3-strip.js' in new
    assert new.index("static/v3.js") < new.index("static/v3-strip.js") < new.index("static/app.js")
    assert "v3-strip" not in old and 'data-ui="v3"' not in old


def test_every_rule_of_the_sheet_is_under_the_v3_scope():
    rules = _blocks(CSS.read_text())
    assert len(rules) >= 8
    for head, _ in rules:
        for sel in head.split(","):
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

def world(now: int) -> dict:
    """Two moves (the first can be answered: its address is a board item's page), three lines of the second list (one of them with the longest title and
    one with no board item) and one done line."""
    return api_chat(
        waiting=[{"id": "demo#5", "subject": "Approve the demo budget", "url": FRAME_ORIGIN + "/items/5"},
                 {"id": "demo#6", "subject": "Pick a venue", "url": "https://example.com/moves/6"}],
        motion=[{"text": LONGEST, "at": now - 7200, "item": {"id": "demo#7", "url": "https://example.com/moves/7"}},
                {"text": "Book the room", "at": now - 300, "item": {"id": "demo#8", "url": "https://example.com/moves/8"}},
                {"text": "Draw slide 4", "at": now - 20}],
        mine=[{"text": "Compare the two venues", "at": now - 900, "done": now - 600, "link": RESULT}])


def open_v3(browser, served, monkeypatch, size, dark=False, path="v3/chat", doc=None) -> None:
    """The page at `path` at `size`, the strip drawn from `doc` (default: the world below) and the scheme light or dark."""
    # the page with the chat session's own layer (and so the board's answer frame), api/chat answered by window.__chat and the thread by the server
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % json.dumps(doc or world(int(time.time())))})
    open_page(browser, served, monkeypatch, size, hash_=path, layer=True, ready=False)   # no thread is needed: the strip is what is waited for
    scheme(browser, dark)
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden && !document.querySelector('#chat-strip-wait').hidden", 15.0)


def scheme(browser, dark: bool) -> None:
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})


def open_list(browser, tab: str) -> None:
    """Press a tab and wait for its list to be shown."""
    click(browser, tab)
    panel = "chat-strip-wait-panel" if tab == MOVE_TAB else "chat-strip-onit-panel"
    assert wait_for(browser, f"!document.getElementById('{panel}').hidden", 10.0)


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
SHAPE = """(() => [...document.querySelectorAll('#chat-strip-wait .wait-row')].map((r) => {
  const line = r.querySelector(':scope > .wait-line'), subj = line.querySelector(':scope > .wait-subj'), facts = line.querySelector(':scope > .v3-facts');
  return { shape: [...subj.children].map((c) => c.tagName.toLowerCase() + (c.classList.contains('wait-id') ? '.id' : c.classList.contains('v3-title') ? '.title' : '.' + c.className)).join(','),
    facts: facts ? [...facts.children].map((c) => c.className).join(',') : null, last: line.lastElementChild === facts, text: r.querySelector('.v3-title') && r.querySelector('.v3-title').textContent };
}))()"""


def test_every_row_has_the_same_shape_and_the_tabs_show_both_counts(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    rows = browser.evaluate(SHAPE)
    assert len(rows) == 6, rows                       # 2 moves, 1 done line, 3 lines of the second list (the one with no item has no number)
    assert {r["facts"] for r in rows} == {"v3-ago"}, rows   # no owner's name on a row: it would say the same on each
    assert all(r["last"] for r in rows), rows
    # a line with a board item has its number and a title button; the done line and the line with no item have no number and a plain title
    assert sorted(r["shape"] for r in rows) == ["span.id,button.title"] * 4 + ["span.wait-title"] * 2, rows
    tabs = browser.evaluate("[...document.querySelectorAll('#chat-strip-wait [role=tab]')].map((t) => t.textContent.trim())")
    assert tabs == ["Your move · 3", "On it · 3"], tabs
    got = browser.evaluate("""(() => [...document.querySelectorAll('#chat-strip-wait .v3-title')].map((b) => ({ type: b.type, href: b.getAttribute('href'),
      target: b.getAttribute('target'), label: b.getAttribute('aria-label'), tag: b.tagName })))()""")
    assert got and all(b["tag"] == "BUTTON" and b["type"] == "button" and b["href"] is None and b["target"] is None for b in got), got
    assert got[0]["label"] == "Open Approve the demo budget", got


def test_the_facts_say_how_long_ago_and_the_first_lists_rows_have_no_time(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    got = browser.evaluate("""(() => [...document.querySelectorAll('#chat-strip-wait .wait-row')].map((r) => ({ cls: r.className,
      who: r.querySelectorAll('.v3-who').length, ago: r.querySelector('.v3-ago').textContent,
      own: r.classList.contains('back-row') ? [...r.querySelectorAll('.wait-meta > span:not(.wait-exact)')].map((s) => getComputedStyle(s).display) : [] })))()""")
    assert {r["who"] for r in got} == {0}, got   # the owner's name ("Ada" in this world) is on no row
    moves = [r for r in got if "back-row" not in r["cls"] and "mine-row" not in r["cls"]]
    assert [r["ago"] for r in moves] == ["", ""], got
    assert [r["ago"] for r in got if "back-row" in r["cls"]] == ["2 hours ago", "5 min ago", "just now"], got
    assert [r["ago"] for r in got if "mine-row" in r["cls"]] == ["10 min ago"], got   # a done line shows when it was done
    assert all(r["own"] and set(r["own"]) == {"none"} for r in got if "back-row" in r["cls"]), got   # the page's own since text is not drawn beside it


OPENED = """(() => { window.__opened = []; window.__windows = 0; const o = window.open; window.open = function () { window.__windows++; return null; };
  document.addEventListener('v3:open-item', (e) => window.__opened.push({ key: e.detail.key, id: e.detail.id, url: e.detail.url, title: e.detail.title, on: e.target.tagName })); return ''; })()"""


def test_a_press_on_a_title_raises_one_event_and_opens_no_window(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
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
def test_enter_and_space_on_a_focused_title_press_it(served, browser, monkeypatch, name, code, vk, text):
    open_v3(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(OPENED)
    open_list(browser, MOVE_TAB)
    browser.evaluate("document.querySelector('#chat-strip-wait-panel .wait-row:nth-child(2) .v3-title').focus(); ''")
    key(browser, name, code, vk, text)
    assert wait_for(browser, "window.__opened.length === 1", 5.0)
    assert browser.evaluate("window.__opened[0].key") == "6" and browser.evaluate("window.__windows") == 0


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


def test_the_done_lines_confirm_still_posts(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("""(() => { const real = window.fetch.bind(window); window.__posts = [];
      window.fetch = (url, opts) => { if (String(url).startsWith('api/chat/motion/confirm')) { window.__posts.push(JSON.parse(opts.body)); return Promise.resolve(new Response('{}', { status: 200 })); } return real(url, opts); }; return ''; })()""")
    open_list(browser, MOVE_TAB)
    click(browser, "document.querySelector('#chat-strip-wait-panel .mine-row .mine-confirm')")
    assert wait_for(browser, "window.__posts.length === 1", 10.0)
    assert browser.evaluate("window.__posts[0].text") == "Compare the two venues"


# the title's colour against the row behind it (both read from the computed style), the box of each title, and what is wider than the window
LOOK = """(() => { const num = (c) => { const v = (c.match(/[\\d.e-]+/g) || []).slice(0, 4).map(Number); return c.startsWith('color(') ? v.slice(0, 3).map((x) => x * 255) : v; };   // a mixed colour is `color(srgb 0.9 0.9 0.9)`
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  const vw = document.documentElement.clientWidth;
  return { vw, scroll: document.documentElement.scrollWidth,
    titles: [...document.querySelectorAll('#chat-strip-wait .wait-row')].filter((r) => r.getClientRects().length).map((r) => { const t = r.querySelector('.v3-title'), s = t && getComputedStyle(t), box = r.getBoundingClientRect();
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


def test_the_old_page_keeps_its_links_and_has_no_button_or_facts(served, browser, monkeypatch):
    open_v3(browser, served, monkeypatch, DESKTOP, path="old/#s=" + NAME)
    got = browser.evaluate("""({ buttons: document.querySelectorAll('#chat-strip-wait .v3-title').length, facts: document.querySelectorAll('#chat-strip-wait .v3-facts').length,
      links: [...document.querySelectorAll('#chat-strip-wait .wait-subj a.wait-link')].map((a) => [a.getAttribute('target'), a.getAttribute('href')]) })""")
    assert got["buttons"] == 0 and got["facts"] == 0 and len(got["links"]) == 4 and all(t == "_blank" and h for t, h in got["links"]), got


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



SK = "https://board.example.invalid"   # a made-up board host, joined to a path below
DONE_LINES = [("Item one", "https://board.example.invalid/board/items/42"), ("Item two", SK + "/items/43/"),
              ("Canvas", "https://board.example.invalid/board/canvas/17"), ("Elsewhere", "https://example.com" + "/items/9"),
              ("Has an item", "https://board.example.invalid/board/items/55")]
DONE_ROWS = """(() => [...document.querySelectorAll('#chat-strip-wait-panel .mine-row')].map((r) => { const b = r.querySelector('.wait-subj .v3-title'), a = r.querySelector('.wait-meta a.mine-result');
  return { button: b ? { key: b.dataset.key, text: b.textContent } : null, plain: !!r.querySelector('.wait-subj > span.wait-title'),
    arrow: a ? { href: a.getAttribute('href'), target: a.getAttribute('target') } : null }; }))()"""


def test_a_done_line_with_a_board_item_link_opens_the_item_sheet_and_keeps_its_arrow(served, browser, monkeypatch):
    now = int(time.time())
    mine = [{"text": t, "at": now - 900, "done": now - 600 - i, "link": u} for i, (t, u) in enumerate(DONE_LINES)]
    for i, n in ((0, "42"), (1, "43"), (4, "55")):
        mine[i]["boardItem"] = n   # the server's mark (chatpage.py): the page reads the number, not the address
    mine[4]["item"] = {"id": "demo#55", "url": "https://board.example.invalid/board/items/55"}
    open_v3(browser, served, monkeypatch, DESKTOP, doc=api_chat(waiting=[{"id": "demo#5", "subject": "Approve", "url": FRAME_ORIGIN + "/items/5"}], motion=[], mine=mine))
    browser.evaluate(OPENED)
    open_list(browser, MOVE_TAB)
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-wait-panel .mine-row').length === 5 && !!document.querySelector('#chat-strip-wait-panel .mine-row .v3-title')", 10.0)
    rows = {r["arrow"]["href"]: r for r in browser.evaluate(DONE_ROWS)}   # by the result link, whatever order the rows are in
    assert sorted(rows) == sorted(u for _, u in DONE_LINES), rows
    keys = [rows[u]["button"] and rows[u]["button"]["key"] for _, u in DONE_LINES]
    assert keys == ["42", "43", None, None, "55"], rows
    assert [rows[u]["plain"] for _, u in DONE_LINES] == [False, False, True, True, False], rows
    assert all(r["arrow"]["target"] == "_blank" for r in rows.values()), rows
    click(browser, "[...document.querySelectorAll('#chat-strip-wait-panel .mine-row')].find((r) => r.textContent.includes('Item one')).querySelector('.v3-title')")
    got = browser.evaluate("({ opened: window.__opened, windows: window.__windows })")
    assert got["windows"] == 0 and [(o["key"], o["title"], o["on"]) for o in got["opened"]] == [("42", "Item one", "BUTTON")], got
