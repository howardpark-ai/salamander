"""The chat strip's second tab, "On it", in a headless Chromium (the lines as the app answers them and the row helpers are test_chat_onit.py; the first list's rows
and the bar's keyboard on their own are also in test_chat_wait_pin_ui.py).

The rule: the pinned part of the strip is a bar of two tabs, the owner's group and "On it", each tab with its own chevron, and one list is open at a time, inside one 40vh box. The
second list is what the chat session has promised to report back and has not yet: its own `sala motion` lines (`motion` of api/chat). Held here at 1280 x 800 and
390 x 844 (the width rule also at 360 and 320), with api/chat replaced in the page (but for one case the app answers itself from the session's own file):
  - closed: both counts in a bar one line high, no list, an amber dot while a line is late, said in the tab's name too;
  - a tab opens its list and closes it again, the other tab switches, the chevron of each tab is inside it (down, and up on the open tab alone) with no chevron button at the far end, a read keeps it open;
  - a tab list for the keyboard and a screen reader: role tablist, tab and tabpanel, aria-selected on the open one, one tab in the Tab order, the arrows, Home and
    End move between the tabs and Enter or Space open the one reached;
  - a row: the topic as plain text (no id, no link, no name) and, at the end of the same single line, its time since in the page's own relative words ("3 min ago",
    a small muted label; amber past 3 hours, red past 24), no "new" tag; the title shrinks with an ellipsis and the row never wraps (1280, 390, 360 px; 44 px on a
    touch screen); the exact time is on the row's tooltip; the late count over the list; with nothing in progress the tab is a quiet 0 and the list says so; with both lists empty nothing is drawn;
  - a line the session marks done leaves this list (it moves to the "my turn" list, with its confirm button; test_chat_motion_done.py), and the count and the dot
    follow; nothing of the lines is drawn anywhere else in the strip;
  - the list's help line is behind a (?) in the bar, there only while that list is open: a button with an accessible name and aria-expanded, a press shows the line in a
    small box under the bar and a second press, a press anywhere else, Escape, and the list closing or the other tab opening shut it; a read leaves it as it is; it is
    never drawn on its own, and the box stays inside the window, wraps and adds no sideways scroll (at 1280, 390, 360 and 320 px, in English and in Korean);
  - a Korean page names the tab and words the rows, the empty line, the (?) and its help line in Korean;
  - a session that is not the chat session has no tabs, looks the same whether there are lines or not, and the same again with every style rule of the strip's
    pinned box taken out of the page, with a mouse and on a touch screen;
  - markup in a line is text;
  - NO SIDEWAYS SCROLL, at 1280, 390, 360 and 320 px, closed and on each tab, with long unbroken text in the lines, long ids, subjects and group names; open, the
    box stays within 40vh and the list scrolls inside it; on a touch screen the tabs and every row give 44 px;
  - on a touch screen, 390 x 844 and 1280 x 800, a finger anywhere along a title link of the first list has 44 px of that link (read with elementFromPoint), no two
    links' areas overlap, the rest of the row is no link and a row with a one-line title is no taller; with a mouse the link has no padding of its own;
  - under the bar a list scrolled to its end is cut 4 px below the selected tab's underline, never on it;
  - a row says its state after its time: "Working" for an open line and "Reply ready" (the accent pill, the accent left border, a button for the keyboard and a
    screen reader) for one the session marked ready; a press or Enter on a ready row sends the session a new turn through the outbox (and lights no reply: there is no jump),
    a turn that fails says so and leaves the row plain, and the board item's link inside a ready row does not press the row;
  - what a tap does after it (no bubble, Waiting, the row's Cancel, the row leaving) is test_chat_ready_row_tap_ui.py.

What a wrong answer costs: a promise nobody sees, a bar that pushes the thread off a phone, a list the keyboard cannot reach, a page that scrolls sideways, a chat
change that leaks into every session's view. Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs
it. All names are invented; Korean is built from code points."""

from __future__ import annotations

import json
import re
import time

import pytest

from conftest import NAME, transcript_file
from helpers_board_items_ui import wait_for
from test_chat_motion_done import write_motion
from helpers_chat_session_view_ui import DESKTOP, MEASURE, MEASURE_PARITY, SIZES, URL, WORD, api_chat, check, code_transcript, drawer_open, open_page
from helpers_chat_onit_ui import (
    change,
    click,
    cp,
    CUT,
    DAY,
    HELP,
    HELP_BTN,
    helped,
    hostile,
    key,
    line,
    MOVE_NOTE,
    MOVE_PANEL,
    MOVE_TAB,
    NOTE,
    NOTE_TEXT,
    ONIT_PANEL,
    ONIT_TAB,
    open_strip,
    phone,
    PIN,
    press_at,
    promises,
    rested,
    state,
    waiting,
    WIDE,
)

WIDTHS = [1280, 390, 360, 320]
NOTHING = "Nothing in progress right now"
HELP_LABEL = "About this list"


NOTE_KO_TEXT = (cp(0xC774, 0x20, 0xCC44, 0xD305, 0xC5D0, 0xC11C, 0x20, 0xACB0, 0xACFC, 0xB97C, 0x20, 0xC54C, 0xB824, 0x20, 0xB4DC, 0xB9AC, 0xAE30, 0xB85C, 0x20, 0xD55C, 0x20,
                   0xC77C, 0xC785, 0xB2C8, 0xB2E4, 0x2E, 0x20, 0xB05D, 0xB098, 0xBA74, 0x20)
                + "{group}" + cp(0x20, 0xBAA9, 0xB85D, 0xC73C, 0xB85C, 0x20, 0xC62E, 0xACA8, 0xC9D1, 0xB2C8, 0xB2E4, 0x2E)
                + " \ub2f5\ubcc0 \uc900\ube44\ub428 \uc904\uc744 \ub204\ub974\uba74 \uc138\uc158\uc774 \uadf8 \uc77c\uc758 \uc9c0\uae08 \uc0c1\ud0dc\ub97c \ud655\uc778\ud574 \ucc44\ud305 \ub9e8 \uc544\ub798\uc5d0 \ub2f5\ud569\ub2c8\ub2e4. \ub204\ub978 \uc904\uc740 \ud654\uc0b4\ud45c\uac00 \ubd99\uc740 \uc9e7\uc740 \ub9d0\ud48d\uc120\uc73c\ub85c\ub9cc \ubcf4\uc774\uba70, \uc138\uc158\uc774 \ub2e4\ub978 \uc77c\uc744 \ud558\ub294 \uc911\uc774\uba74 \uc904\uc758 \ucde8\uc18c\ub85c \ub418\ub3cc\ub9b4 \uc218 \uc788\uc2b5\ub2c8\ub2e4.")
NOTE_KO = NOTE_KO_TEXT.replace("{group}", cp(0xB0B4, 0x20, 0xCC28, 0xB840))


def selected(s: dict) -> list[str]:
    return [t["selected"] for t in s["tabs"]]


# ── the bar ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_closed_the_bar_shows_both_counts_and_the_late_dot_one_line_high(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    s = state(browser)
    assert s["pin"] and s["bar"] and s["open"] == [] and 35.5 <= s["h"] <= 48, s
    assert [t["text"] for t in s["tabs"]] == ["Your move · 2", "On it · 4"] and s["tablist"] == "Chat lists", s
    assert [(t["id"], t["controls"], t["tag"], t["type"]) for t in s["tabs"]] == [("chat-strip-tab-move", MOVE_PANEL, "BUTTON", "button"),
                                                                                ("chat-strip-tab-onit", ONIT_PANEL, "BUTTON", "button")], s
    assert selected(s) == ["false", "false"] and [t["index"] for t in s["tabs"]] == ["0", "-1"] and not [t for t in s["tabs"] if t["zero"]], s
    # two lines are late (4 hours and 2 days)
    assert s["dot"] and [t["label"] for t in s["tabs"]] == [None, "On it · 4, 2 open over 3 hours"], s
    assert [(t["chevs"], t["expanded"], t["up"]) for t in s["tabs"]] == [(1, "false", False), (1, "false", False)] and not s["farChev"], s
    # nothing late: no dot, and the tab's name is its words alone
    change(browser, motion=[line("one"), line("two", 3 * 3600 - 60)])
    assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 2'", 10.0)
    s = state(browser)
    assert not s["dot"] and s["tabs"][1]["label"] == "On it · 2", s


@pytest.mark.parametrize("size", SIZES)
def test_a_tab_opens_its_list_one_at_a_time_and_a_second_press_closes_it(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    click(browser, ONIT_TAB)
    s = state(browser)
    assert s["open"] == [ONIT_PANEL] and selected(s) == ["false", "true"] and [t["index"] for t in s["tabs"]] == ["-1", "0"], s
    assert [(t["expanded"], t["up"]) for t in s["tabs"]] == [("false", False), ("true", True)], "the chevron points up on the open tab alone"
    assert [(w["id"], w["role"], w["by"], w["rows"]) for w in s["panels"]] == [(MOVE_PANEL, "tabpanel", "chat-strip-tab-move", 2),
                                                                             (ONIT_PANEL, "tabpanel", "chat-strip-tab-onit", 4)], s
    click(browser, MOVE_TAB)
    s = state(browser)
    assert s["open"] == [MOVE_PANEL] and selected(s) == ["true", "false"], s
    assert [(t["expanded"], t["up"]) for t in s["tabs"]] == [("true", True), ("false", False)], s
    click(browser, MOVE_TAB)                       # a press on the open one's tab closes it
    s = state(browser)
    assert s["open"] == [] and selected(s) == ["false", "false"] and [(t["expanded"], t["up"]) for t in s["tabs"]] == [("false", False)] * 2, s
    assert not s["farChev"] and s["bar"], "no chevron button at the far end, before or after"
    click(browser, ONIT_TAB)
    assert state(browser)["open"] == [ONIT_PANEL]
    # a read changes the counts and keeps the open list
    change(browser, motion=promises() + [line("one more")])
    assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 5'", 10.0)
    s = state(browser)
    assert s["open"] == [ONIT_PANEL] and selected(s) == ["false", "true"] and s["panels"][1]["rows"] == 5, s


def test_the_keyboard_moves_between_the_tabs_and_opens_the_one_reached(served, browser, monkeypatch):
    open_strip(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(MOVE_TAB + ".focus(); ''")
    for name, code, vk, want in (("ArrowRight", "ArrowRight", 39, "onit"), ("ArrowRight", "ArrowRight", 39, "move"), ("ArrowLeft", "ArrowLeft", 37, "onit"),
                                 ("Home", "Home", 36, "move"), ("End", "End", 35, "onit")):
        key(browser, name, code, vk)
        assert wait_for(browser, f"document.activeElement.id === 'chat-strip-tab-{want}'", 5.0), (name, state(browser))
        s = state(browser)
        assert [t["index"] for t in s["tabs"]] == (["0", "-1"] if want == "move" else ["-1", "0"]) and s["open"] == [], (name, s)      # moving opens nothing
    key(browser, "Enter", "Enter", 13, "\r")
    assert wait_for(browser, f"{ONIT_TAB}.getAttribute('aria-selected') === 'true'", 5.0), state(browser)
    assert state(browser)["open"] == [ONIT_PANEL] and state(browser)["focus"] == "chat-strip-tab-onit"
    key(browser, "ArrowLeft", "ArrowLeft", 37)
    assert state(browser)["open"] == [ONIT_PANEL]
    key(browser, " ", "Space", 32, " ")
    assert wait_for(browser, f"{MOVE_TAB}.getAttribute('aria-selected') === 'true'", 5.0), state(browser)
    assert state(browser)["open"] == [MOVE_PANEL]
    # a read leaves the focus and the Tab order where they were
    change(browser, motion=promises()[:2])
    assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 2'", 10.0)
    s = state(browser)
    assert s["focus"] == "chat-strip-tab-move" and [t["index"] for t in s["tabs"]] == ["0", "-1"], s


def test_enter_and_space_on_a_tab_open_and_close_its_list_and_turn_its_chevron(served, browser, monkeypatch):
    open_strip(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(MOVE_TAB + ".focus(); ''")
    key(browser, "Enter", "Enter", 13, "\r")
    assert wait_for(browser, f"{MOVE_TAB}.getAttribute('aria-expanded') === 'true'", 5.0), state(browser)
    s = state(browser)
    assert s["open"] == [MOVE_PANEL] and [(t["expanded"], t["up"]) for t in s["tabs"]] == [("true", True), ("false", False)], s
    key(browser, " ", "Space", 32, " ")
    assert wait_for(browser, f"{MOVE_TAB}.getAttribute('aria-expanded') === 'false'", 5.0), state(browser)
    s = state(browser)
    assert s["open"] == [] and [(t["expanded"], t["up"]) for t in s["tabs"]] == [("false", False)] * 2 and s["focus"] == "chat-strip-tab-move", s


CHEV_READ = """(() => {
  const rgb = (c) => c.match(/[\\d.]+/g).slice(0, 3).map(Number), lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, b) => { const x = lum(rgb(a)), y = lum(rgb(b)); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  let bg = document.querySelector('#chat-strip-wait'); while (bg && /rgba\\(0, 0, 0, 0\\)|transparent/.test(getComputedStyle(bg).backgroundColor)) bg = bg.parentElement;
  const back = getComputedStyle(bg || document.body).backgroundColor;
  return [...document.querySelectorAll('#chat-strip-wait .wait-tab')].map((t) => { const c = t.querySelector('.chev').getBoundingClientRect(), b = t.getBoundingClientRect(), cs = getComputedStyle(t.querySelector('.chev'));
    return { inside: c.left >= b.left && c.right <= b.right && c.top >= b.top && c.bottom <= b.bottom, colour: cs.borderBottomColor === getComputedStyle(t).color, contrast: ratio(cs.borderBottomColor, back),
             zero: t.classList.contains('zero'), wide: t.scrollWidth <= t.clientWidth + 1 }; }); })()"""


@pytest.mark.parametrize("dark", [False, True], ids=["light", "dark"])
@pytest.mark.parametrize("width", [1280, 390])
def test_each_chevron_is_inside_its_tab_in_the_tab_colour_and_readable_in_both_palettes(served, browser, monkeypatch, width, dark):
    open_strip(browser, served, monkeypatch, (width, 844))
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
    for step in (None, MOVE_TAB, ONIT_TAB):
        if step:
            click(browser, step)
        rested(browser)
        got = browser.evaluate(CHEV_READ)
        assert len(got) == 2 and all(g["inside"] and g["colour"] and g["wide"] for g in got), (step, got)
        assert all(g["contrast"] >= 3 for g in got if not g["zero"]), (step, got)         # a graphic needs 3:1; an empty list's tab is quiet by design


# ── the rows ─────────────────────────────────────────────────────────────────
ROWS ="""(() => { const probe = (v) => { const i = document.createElement('i'); i.style.color = 'var(' + v + ')'; document.body.append(i); const c = getComputedStyle(i).color; i.remove(); return c; };
  const warn = probe('--warn'), red = probe('--waiting'), tone = (n) => { const c = getComputedStyle(n).color; return c === warn ? 'amber' : c === red ? 'red' : ''; };
  const p = document.querySelector('#chat-strip-onit-panel'), shown = (n) => !!n && n.getClientRects().length > 0, sum = p.querySelector('.wait-sum');
  return { sum: shown(sum) ? sum.textContent : null, empty: shown(p.querySelector('.wait-empty')) ? p.querySelector('.wait-empty').textContent : null,
    list: shown(p.querySelector('.wait-list')), caps: p.querySelectorAll('.wait-cap').length,
    rows: [...p.querySelectorAll('.wait-row')].map((r) => { const a = r.querySelector('a'), id = r.querySelector('.wait-id'), t = r.querySelector('.wait-link, .wait-title');
      return { cls: r.className, id: id ? id.textContent : null, title: t.textContent, href: a ? a.getAttribute('href') : null, target: a ? a.target : null, tags: r.querySelectorAll('.new').length,
        inline: (() => { const m = r.querySelector('.wait-meta').getBoundingClientRect(), t = r.querySelector('.wait-link, .wait-title').getBoundingClientRect(), b = r.querySelector('.wait-line').getBoundingClientRect();
          return { above: m.bottom <= t.top + 0.5, left: m.left >= b.left - 0.5 && m.right <= b.right + 0.5, atTitleStart: Math.abs(t.left - b.left) <= 1 }; })(),
        tip: r.title, meta: [...r.querySelectorAll('.wait-meta > span')].map((s) => ({ cls: s.className.trim(), text: s.textContent, tip: s.title, tone: tone(s) })) }; }) }; })()"""


def aged(base: int) -> list[dict]:
    """The four lines of promises() as they read at `base` (epoch seconds): 4.5 hours ("5 hours ago", amber), 2 days, 3 minutes and none."""
    return [{"text": "Promise 11", "at": base - 9 * 1800}, {"text": "Promise 12", "at": base - (2 * DAY + 3600)},
            {"text": "Promise 13", "at": base - 180}, {"text": "Promise 14", "at": base}]


def freeze(browser, now: int) -> None:
    """The page's clock stands at `now` (epoch seconds) from here on, and the minute's repaint of the rows runs once, as the page's own timer would."""
    browser.evaluate(f"(() => {{ Date.now = () => {int(now) * 1000}; refreshChatOnit(); return ''; }})()")


@pytest.mark.parametrize("size", SIZES)
def test_a_row_shows_its_time_since_on_its_first_row_above_the_topic_in_the_tone_of_its_age(served, browser, monkeypatch, size):
    base = int(time.time())
    open_strip(browser, served, monkeypatch, size, motion=aged(base))
    click(browser, ONIT_TAB)
    freeze(browser, base)
    got = browser.evaluate(ROWS)
    assert got["sum"] == "2 open over 3 hours" and got["empty"] is None and got["list"] and got["caps"] == 0, got
    rows = got["rows"]
    assert [r["cls"] for r in rows] == ["wait-row back-row late", "wait-row back-row red", "wait-row back-row", "wait-row back-row"], rows
    assert [(r["id"], r["title"], r["href"]) for r in rows] == [(None, f"Promise {n}", None) for n in (11, 12, 13, 14)], rows      # plain text: no id, no link
    assert all(r["tags"] == 0 for r in rows), rows
    # the time is the page's own relative text, on the row's first row, above the title (which has the second row to itself); a late row's is in its tone, a fresh row's is muted
    assert [[(m["cls"], m["tone"], m["text"]) for m in r["meta"]] for r in rows] == [
        [("late", "amber", "5 hours ago")], [("red", "red", "2 days ago")], [("", "", "3 min ago")], [("", "", "just now")]], rows
    assert all(r["inline"]["above"] and r["inline"]["left"] and r["inline"]["atTitleStart"] for r in rows), rows
    # the exact time in the zone the server names (SALA_TZ; conftest sets Asia/Dubai, so its label is not KST): the clock, the date on an older day, then the label
    assert all(re.fullmatch(r"(\w{3}, \w{3} \d{1,2}, )?\d\d:\d\d \S+", m["tip"]) for r in rows for m in r["meta"]), got
    # the exact time stays on every row's tooltip, fresh or late
    assert all(re.fullmatch(r"(\w{3}, \w{3} \d{1,2}, )?\d\d:\d\d \S+", r["tip"]) for r in rows), rows
    # the minute's repaint moves the words in place: ten minutes on, "3 min ago" is "13 min ago"
    freeze(browser, base + 600)
    assert [r["meta"][0]["text"] for r in browser.evaluate(ROWS)["rows"]] == ["5 hours ago", "2 days ago", "13 min ago", "10 min ago"]
    # an item new to the first list since the page's first answer is tagged "new" there; a row of the second list never carries the tag
    change(browser, motion=promises() + [line("one more")], waiting=waiting(3))
    assert wait_for(browser, f"{PIN}.querySelectorAll('#{ONIT_PANEL} .wait-row').length === 5", 10.0)
    assert browser.evaluate(f"[document.querySelectorAll('#{ONIT_PANEL} .new').length, document.querySelectorAll('#{MOVE_PANEL} .new').length]") == [0, 1]
    # the lines are in that one list and nowhere else in the strip
    assert browser.evaluate(f"[document.querySelectorAll('#chat-pane .motion, #chat-pane .mo').length, document.querySelector('#chat-strip').textContent.includes('Promise')]") == [0, False]


FIT = """(() => { const rows = [...document.querySelectorAll('#chat-strip-onit-panel .wait-row')], vw = document.documentElement.clientWidth;
  return rows.map((r) => { const t = r.querySelector('.wait-subj'), ti = r.querySelector('.wait-link, .wait-title'), m = r.querySelector('.wait-meta > span').getBoundingClientRect(), tb = ti.getBoundingClientRect(), b = r.getBoundingClientRect();
    return { text: t.textContent.slice(0, 12), height: b.height, ellipsis: getComputedStyle(ti).textOverflow, clipped: ti.scrollWidth > ti.clientWidth,
      above: m.bottom <= tb.top + 0.5, inside: m.right <= b.right + 0.5 && b.right <= vw + 0.5 && m.left >= b.left }; }); })()"""


@pytest.mark.parametrize("width", [1280, 390, 360])
def test_a_very_long_title_is_cut_with_an_ellipsis_and_the_row_stays_two_rows_with_its_time_on_the_first(served, browser, monkeypatch, width):
    long_text = "a promise that keeps going and going " * 12
    open_strip(browser, served, monkeypatch, (width, 800 if width > 700 else 844), motion=[line("Short", 3600), line(long_text, 3600)])
    click(browser, ONIT_TAB)
    short, long = browser.evaluate(FIT)
    # the long title is cut, not wrapped: clipped, with an ellipsis, in a row exactly as high as the short title's row (a third line would add 20 px)
    assert long["ellipsis"] == "ellipsis" and long["clipped"] and not short["clipped"], (short, long)
    assert abs(long["height"] - short["height"]) <= 1 and long["height"] <= 66, (short, long)
    # the time is above the title, on the first row, inside the row, long title or short
    assert short["above"] and short["inside"] and long["above"] and long["inside"], (short, long)


LINKED = """(() => { const sel = (id) => [...document.querySelectorAll('#' + id + ' .wait-row')].map((r) => { const a = r.querySelector('a'), id = r.querySelector('.wait-id');
  const cs = a ? getComputedStyle(a) : null;
  return { id: id ? id.className + '|' + id.textContent : null, link: a ? { cls: a.className, href: a.getAttribute('href'), target: a.target, rel: a.rel, text: a.textContent, title: a.title,
    color: cs.color, deco: cs.textDecorationLine } : null, plain: r.querySelector('.wait-title') ? r.querySelector('.wait-title').textContent : null }; });
  return { move: sel('chat-strip-wait-panel'), onit: sel('chat-strip-onit-panel') }; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_a_line_that_belongs_to_a_board_item_links_to_it_like_a_row_of_the_first_list_and_a_line_without_one_does_not(served, browser, monkeypatch, size):
    item = {"id": "demo#1", "url": "https://example.com/moves/1"}
    motion = [dict(line("Report on the first move", 3600), item=item), line("A line with no item", 60)]
    open_strip(browser, served, monkeypatch, size, motion=motion)
    click(browser, ONIT_TAB)
    got = browser.evaluate(LINKED)
    first = got["move"][0]
    linked, plain = got["onit"]
    assert first["link"] and first["link"]["target"] == "_blank" and first["link"]["rel"] == "noopener noreferrer", first
    assert linked["id"] == first["id"] == "wait-id|demo#1", got
    # the same classes, address, target, rel, colour and underline as the first list's link; only the words differ (the line's own text)
    assert {k: v for k, v in linked["link"].items() if k != "text"} == {k: v for k, v in first["link"].items() if k != "text"}, got
    assert linked["link"]["text"] == "Report on the first move"
    assert plain == {"id": None, "link": None, "plain": "A line with no item"}, plain
    # the row is the same under the second theme as under the first: the link keeps the first list's colour there too
    for theme in ("light", "dark"):
        browser.evaluate("document.documentElement.setAttribute('data-theme', %s); ''" % json.dumps(theme))
        both = browser.evaluate(LINKED)
        assert both["onit"][0]["link"]["color"] == both["move"][0]["link"]["color"], (theme, both)
        assert both["onit"][0]["link"]["deco"] == both["move"][0]["link"]["deco"], (theme, both)


@pytest.mark.parametrize("size", SIZES)
def test_a_linked_line_shows_its_items_number_once_and_a_line_naming_another_item_keeps_that_number(served, browser, monkeypatch, size):
    item = {"id": "demo#1", "url": "https://example.com/moves/1"}
    motion = [dict(line("Report on the first move (demo#1)", 3600), item=item), dict(line("Report on demo#2 for the first move", 60), item=item)]
    open_strip(browser, served, monkeypatch, size, motion=motion)
    click(browser, ONIT_TAB)
    text = browser.evaluate("[...document.querySelectorAll('#chat-strip-onit-panel .wait-row .wait-subj')].map((n) => n.textContent)")
    assert text == ["demo#1Report on the first move", "demo#1Report on demo#2 for the first move"], text


@pytest.mark.parametrize("size", SIZES)
def test_a_line_taken_off_leaves_the_list_and_the_count_and_the_dot_follow(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    click(browser, ONIT_TAB)
    change(browser, motion=promises()[2:])
    assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 2'", 10.0)
    s = state(browser)
    assert not s["dot"] and s["tabs"][1]["label"] == "On it · 2" and s["open"] == [ONIT_PANEL], s
    got = browser.evaluate(ROWS)
    assert [r["title"] for r in got["rows"]] == ["Promise 13", "Promise 14"] and got["sum"] is None, got


@pytest.mark.parametrize("size", SIZES)
def test_with_nothing_in_progress_the_tab_is_a_quiet_zero_and_with_both_lists_empty_nothing_is_drawn(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size, motion=[])
    s = state(browser)
    assert s["bar"] and [t["text"] for t in s["tabs"]] == ["Your move · 2", "On it · 0"] and [t["zero"] for t in s["tabs"]] == [False, True] and not s["dot"], s
    click(browser, ONIT_TAB)
    got = browser.evaluate(ROWS)
    assert state(browser)["open"] == [ONIT_PANEL] and got["empty"] == NOTHING and got["caps"] == 0 and not got["list"] and got["sum"] is None and got["rows"] == [], got
    # only the second list has rows: the bar stands, the owner's tab is the quiet one
    change(browser, waiting=[], motion=[line("one")])
    assert wait_for(browser, f"{MOVE_TAB}.textContent.trim() === 'Your move · 0' && {ONIT_TAB}.textContent.trim() === 'On it · 1'", 10.0)
    s = state(browser)
    assert s["pin"] and [t["zero"] for t in s["tabs"]] == [True, False] and s["open"] == [ONIT_PANEL] and browser.evaluate(ROWS)["empty"] is None, s
    change(browser, motion=[])
    assert wait_for(browser, f"{PIN}.hidden", 10.0)
    s = state(browser)
    assert not s["pin"] and s["h"] == 0, s


@pytest.mark.parametrize("size", SIZES)
def test_a_korean_page_names_the_tab_and_words_the_rows_the_empty_line_and_the_help_line(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    click(browser, ONIT_TAB)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    tab = cp(0xC9C4, 0xD589, 0x20, 0xC911)
    assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === {json.dumps(tab + ' · 4')}", 10.0), state(browser)
    s = state(browser)
    assert s["tabs"][0]["text"] == cp(0xB0B4, 0x20, 0xCC28, 0xB840) + " · 2" and s["tablist"] == cp(0xCC44, 0xD305, 0x20, 0xBAA9, 0xB85D) and s["open"] == [ONIT_PANEL], s
    got = browser.evaluate(ROWS)
    assert got["rows"][0]["title"] == "Promise 11" and got["rows"][0]["meta"][0]["text"].endswith(cp(0xC804)), got
    assert got["caps"] == 0 and got["sum"] == cp(0x33, 0xC2DC, 0xAC04, 0x20, 0xB118, 0xAC8C, 0x20, 0xC5F4, 0xB9B0, 0x20, 0xAC83, 0x20, 0x32, 0xAC74), got
    assert [r["meta"][0]["text"] for r in got["rows"][:2]] == [f"4{cp(0xC2DC, 0xAC04)} {cp(0xC804)}", f"2{cp(0xC77C)} {cp(0xC804)}"] and got["rows"][2]["meta"][0]["text"] == f"1{cp(0xC2DC, 0xAC04)} {cp(0xC804)}", got
    click(browser, HELP_BTN)
    h = browser.evaluate(HELP)
    assert h["label"] == cp(0xC774, 0x20, 0xBAA9, 0xB85D, 0x20, 0xC124, 0xBA85) and h["text"] == NOTE_KO and h["expanded"] == "true" and h["pop"], h
    change(browser, motion=[])
    nothing = cp(0xC9C0, 0xAE08, 0x20, 0xC9C4, 0xD589, 0x20, 0xC911, 0xC778, 0x20, 0xC77C, 0xC774, 0x20, 0xC5C6, 0xC2B5, 0xB2C8, 0xB2E4)
    assert wait_for(browser, f"document.querySelector('#{ONIT_PANEL} .wait-empty').textContent === {json.dumps(nothing)}", 10.0), browser.evaluate(ROWS)


def on_second_list(browser) -> None:
    """The second list is the open one (a press on its tab opens it; a press on it while open would close it)."""
    if state(browser)["open"] != [ONIT_PANEL]:
        click(browser, ONIT_TAB)


@pytest.mark.parametrize("size", SIZES)
def test_the_help_line_is_behind_a_question_mark_that_shows_it_on_a_press_and_not_on_its_own(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    # with no list open: no (?), no note, and neither note is anywhere on the page
    h = helped(browser)
    assert not h["btn"] and not h["pop"] and not h["elsewhere"] and h["expanded"] == "false" and h["caps"] == 0, h
    # each list has the one (?), in the bar (not among the tabs), named by its words, shut, and no note drawn under the list
    for tab, note in ((MOVE_TAB, MOVE_NOTE), (ONIT_TAB, NOTE)):
        click(browser, tab)
        browser.settle(PIN)
        h = helped(browser)
        assert h["btn"] and (h["tag"], h["type"]) == ("BUTTON", "button") and h["inBar"] and not h["inTabs"], h
        assert h["label"] == HELP_LABEL and h["controls"] == h["popId"] == "chat-strip-onit-help" and h["role"] == "note", h
        assert h["expanded"] == "false" and not h["pop"] and not h["elsewhere"] and h["caps"] == 0, h
        # a press shows exactly that list's note, under the bar; a second press shuts it
        click(browser, HELP_BTN)
        h = helped(browser)
        assert h["expanded"] == "true" and h["pop"] and h["text"] == note and h["box"]["below"], h
        click(browser, HELP_BTN)
        h = helped(browser)
        assert h["expanded"] == "false" and not h["pop"] and not h["elsewhere"], h


@pytest.mark.parametrize("size", SIZES)
def test_the_help_line_shuts_on_a_press_elsewhere_on_escape_and_with_its_list(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    click(browser, ONIT_TAB)
    # a press anywhere else, the line itself included: inside the pinned bar (a row, the line) the list stays open; outside it (the thread, the page) the list closes too
    for away, closes in (("document.querySelector('#chat-strip-onit-panel .wait-row')", False), ("document.querySelector('#chat')", True), ("document.body", True),
                         ("document.querySelector('#chat-pane')", True), ("document.querySelector('#chat-strip-wait .wait-pop')", False)):
        on_second_list(browser)
        click(browser, HELP_BTN)
        assert helped(browser)["pop"], away
        click(browser, away)
        h = helped(browser)
        assert not h["pop"] and h["expanded"] == "false", (away, h)
        assert (state(browser)["open"] == []) == closes, (away, closes, state(browser))
    # Escape shuts it, with the focus on the (?) and Enter to open it; with nothing shown Escape changes nothing
    browser.evaluate(HELP_BTN + ".focus(); ''")
    key(browser, "Enter", "Enter", 13, "\r")
    assert wait_for(browser, "!document.querySelector('#chat-strip-wait .wait-pop').hidden", 5.0), helped(browser)
    key(browser, "Escape", "Escape", 27)
    assert wait_for(browser, "document.querySelector('#chat-strip-wait .wait-pop').hidden", 5.0), helped(browser)
    h = helped(browser)
    assert h["expanded"] == "false" and browser.evaluate("document.activeElement.className") == "wait-help", h
    key(browser, "Escape", "Escape", 27)
    assert state(browser)["open"] == [ONIT_PANEL]
    # a read leaves it shown; it shuts with its list (the other tab, a press on the open tab), and with no list open the (?) goes too
    for leave in (MOVE_TAB, ONIT_TAB):
        on_second_list(browser)
        click(browser, HELP_BTN)
        change(browser, motion=promises()[:3])
        assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 3'", 10.0)
        assert helped(browser)["pop"], "a read leaves it shown"
        change(browser, motion=promises())
        assert wait_for(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 4'", 10.0)
        click(browser, leave)
        h = helped(browser)
        assert not h["pop"] and h["expanded"] == "false" and h["btn"] == (leave == MOVE_TAB) and not h["elsewhere"], (leave, h)   # the other list has its own
    # and it does not come back by itself when the list is opened again
    on_second_list(browser)
    h = helped(browser)
    assert h["btn"] and not h["pop"] and h["expanded"] == "false", h


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_help_line_stays_inside_the_window_wraps_and_adds_no_sideways_scroll(served, browser, monkeypatch, width, lang):
    group = {"en": "G" * 40, "ko": cp(0xACB0) * 40}
    open_strip(browser, served, monkeypatch, (width, 800 if width > 700 else 844), waiting=waiting(12, long=True), motion=hostile(12), group=group)
    if width < 700:
        phone(browser, width)
    if lang == "ko":
        browser.evaluate("SalaI18n.setLang('ko'); ''")
    click(browser, ONIT_TAB)
    click(browser, HELP_BTN)
    browser.settle(PIN)
    h = helped(browser)
    where = f"{width} px, {lang}: {h}"
    assert h["pop"] and h["text"] == (NOTE_TEXT if lang == "en" else NOTE_KO_TEXT).replace("{group}", group[lang]), where
    box = h["box"]
    assert box["left"] >= 0 and box["right"] <= box["vw"] + 0.5 and box["bottom"] <= box["vh"] and box["w"] <= 320.5 and box["below"], where
    assert box["scrollW"] <= box["clientW"] + 1, f"the line scrolls sideways: {where}"
    assert box["w"] <= width - 24 + 0.5, where                                                              # never wider than the bar less 12 px each side
    got = browser.evaluate(WIDE)
    assert got["doc"][0] <= got["doc"][1] and got["body"][0] <= got["body"][1] and got["pane"][0] <= got["pane"][1] and got["over"] == [] and got["wide"] == [] and got["outRow"] == [], (where, got)
    check(browser.evaluate(MEASURE), where)


# ── the app's own answer ─────────────────────────────────────────────────────
def read_until(browser, expr: str, timeout: float = 20.0) -> bool:
    """The page reads api/chat again and again until `expr` holds."""
    end = time.time() + timeout
    while time.time() < end:
        browser.evaluate("loadChatMarks(); ''")
        if wait_for(browser, expr, 0.5):
            return True
    return False


@pytest.mark.parametrize("size", SIZES)
def test_the_sessions_own_lines_reach_the_tab_and_a_done_one_leaves(served, browser, monkeypatch, size):
    path = served["settings"].motion_dir / f"{NAME}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    late, fresh = line("research on X", 30 * DAY), line("research on Y")
    path.write_text(json.dumps({"v": 1, "lines": [late, fresh]}))
    open_page(browser, served, monkeypatch, size)
    assert read_until(browser, f"!!{ONIT_TAB} && {ONIT_TAB}.textContent.trim() === 'On it · 2'"), state(browser)
    click(browser, ONIT_TAB)
    assert [r["title"] for r in browser.evaluate(ROWS)["rows"]] == ["research on X", "research on Y"] and state(browser)["dot"]
    path.write_text(json.dumps({"v": 1, "lines": [fresh]}))
    assert read_until(browser, f"{ONIT_TAB}.textContent.trim() === 'On it · 1'"), state(browser)
    assert [r["title"] for r in browser.evaluate(ROWS)["rows"]] == ["research on Y"] and not state(browser)["dot"]


# ── only the chat session ────────────────────────────────────────────────────
# Every element outside the pinned box, as laid out, then again with every style rule that names the box deleted from the page's sheets: in one evaluation, so
# nothing else can move between the two. (A sheet from another origin cannot be read and holds none of the app's rules.)
UNSTYLED = """(() => {
  const read = () => [...document.querySelectorAll('body, body *')].filter((n) => !n.closest('#chat-strip-wait')).map((n) => { const r = n.getBoundingClientRect(), c = getComputedStyle(n);
    return [n.tagName, n.id, n.getAttribute('class'), r.left, r.top, r.width, r.height, c.display, c.position, c.zIndex, c.paddingTop, c.paddingBottom, c.marginTop, c.marginBottom, c.overflowY].join(' '); });
  const before = read(); let gone = 0;
  const strip = (list) => { for (let i = list.cssRules.length - 1; i >= 0; i--) { const r = list.cssRules[i];
    if (r.selectorText !== undefined) { if (r.selectorText.includes('#chat-strip-wait')) { list.deleteRule(i); gone++; } } else if (r.cssRules) strip(r); } };
  for (const sheet of document.styleSheets) { try { sheet.cssRules; } catch (e) { continue; } strip(sheet); }
  const after = read();
  return { gone, nodes: before.length, changed: before.map((x, i) => [x, after[i]]).filter(([a, b]) => a !== b).slice(0, 5) }; })()"""


@pytest.mark.parametrize("finger", [False, True], ids=["mouse", "touch"])
@pytest.mark.parametrize("size", SIZES)
def test_a_second_session_has_no_tabs_and_looks_the_same_with_lines_or_without(served, browser, monkeypatch, size, finger):
    transcript_file(served).write_text(code_transcript())
    seen = []
    for extra in ({"motion": []}, {"motion": promises()}):
        open_page(browser, served, monkeypatch, size, api_chat(session="demo-someone-else", waiting=waiting(), **extra), chat="demo-someone-else")
        assert wait_for(browser, "!document.querySelector('#side-chat').hidden", 8.0)
        if finger:
            browser.touch()
        assert wait_for(browser, f"matchMedia('(pointer: coarse)').matches === {json.dumps(finger)}", 10.0)
        browser.settle("document.querySelector('#chat')")
        strip = browser.evaluate("""(() => { const p = document.querySelector('#chat-strip-wait');
          return { hidden: p.hidden, rects: p.getClientRects().length, tabs: document.querySelectorAll('#chat-pane [role=tab], #chat-pane [role=tablist]').length, kids: p.children.length,
                   strip: document.querySelector('#chat-strip').hidden }; })()""")
        assert strip == {"hidden": True, "rects": 0, "tabs": 0, "kids": 0, "strip": True}, (extra, strip)
        seen.append((browser.evaluate(MEASURE_PARITY), browser.evaluate("""Math.round(document.querySelector('#chat').getBoundingClientRect().top
          - document.querySelector('#chat-pane').getBoundingClientRect().top + document.querySelector('#chat-pane').scrollTop)""")))
        bare = browser.evaluate(UNSTYLED)
        assert bare["gone"] > 40 and bare["nodes"] > 40 and bare["changed"] == [], (extra, bare)      # no rule of the box reaches this session's view
    assert seen[0] == seen[1], seen


@pytest.mark.parametrize("size", SIZES)
def test_markup_in_a_line_is_drawn_as_text(served, browser, monkeypatch, size):
    bad = '<img src=x onerror="window.__ran=1"><b>bold</b>'
    open_strip(browser, served, monkeypatch, size, motion=[line(bad), line(bad + " https://example.com/x")])
    click(browser, ONIT_TAB)
    rows = browser.evaluate(ROWS)["rows"]
    assert [(r["title"], r["href"]) for r in rows] == [(bad, None), (bad + " https://example.com/x", None)], rows
    assert browser.evaluate(f"[document.querySelectorAll('#chat-strip-wait img, #chat-strip-wait b, #{ONIT_PANEL} a').length, window.__ran === undefined]") == [0, True]


@pytest.mark.parametrize("which", ["closed", "move", "onit"])
@pytest.mark.parametrize("drawer", [False, True], ids=["drawer-shut", "drawer-open"])
@pytest.mark.parametrize("width", WIDTHS)
def test_no_sideways_scroll_with_the_bar_closed_and_on_each_tab_and_hostile_text(served, browser, monkeypatch, width, drawer, which):
    group = {"en": "G" * 40, "ko": cp(0xACB0) * 40}
    open_strip(browser, served, monkeypatch, (width, 800 if width > 700 else 844), waiting=waiting(12, long=True), motion=hostile(12), group=group)
    assert wait_for(browser, f"{PIN}.querySelectorAll('#{ONIT_PANEL} .wait-row').length === 12", 10.0)
    if width < 700:
        phone(browser, width)
        if drawer:
            drawer_open(browser)
    if which != "closed":
        click(browser, MOVE_TAB if which == "move" else ONIT_TAB)
    browser.settle(PIN)
    where = f"{width} px, drawer {'open' if drawer else 'shut'}, {which}"
    got = browser.evaluate(WIDE)
    assert got["vw"] == width and got["parts"] == (2 if which == "closed" else 3) and got["open"] == {"closed": [], "move": [MOVE_PANEL], "onit": [ONIT_PANEL]}[which], (where, got)
    assert got["doc"][0] <= got["doc"][1] and got["body"][0] <= got["body"][1] and got["pane"][0] <= got["pane"][1], f"{where}: the page or the pane scrolls sideways: {got}"
    assert got["over"] == [] and got["wide"] == [] and got["outRow"] == [] and not got["overlap"], f"{where}: something of the strip is wider than its place: {got}"
    check(browser.evaluate(MEASURE), where)


@pytest.mark.parametrize("width", WIDTHS)
def test_open_the_second_list_stays_within_40vh_scrolls_inside_and_the_bar_stays_put(served, browser, monkeypatch, width):
    open_strip(browser, served, monkeypatch, (width, 800 if width > 700 else 844), motion=hostile(30))
    if width < 700:
        phone(browser, width)
    click(browser, ONIT_TAB)
    browser.settle(PIN)
    got = browser.evaluate("""(() => { const p = document.querySelector('#chat-strip-wait'), w = document.querySelector('#chat-strip-onit-panel'), bar = p.querySelector('.wait-bar');
      const before = bar.getBoundingClientRect().top; w.style.scrollBehavior = 'auto'; w.scrollTop = w.scrollHeight; const rows = w.querySelectorAll('.wait-row');
      return { h: p.getBoundingClientRect().height, vh: innerHeight, room: w.scrollHeight - w.clientHeight, at: Math.round(w.scrollTop), over: getComputedStyle(w).overflowY + ' ' + getComputedStyle(w).overflowX,
               bar: [before, bar.getBoundingClientRect().top, p.getBoundingClientRect().top], barH: bar.getBoundingClientRect().height,
               under: Math.round(w.getBoundingClientRect().bottom - rows[rows.length - 1].getBoundingClientRect().bottom),
               thread: document.querySelector('#chat-pane').getBoundingClientRect().height - p.getBoundingClientRect().height }; })()""")
    assert got["h"] <= 0.4 * got["vh"] + 0.5 and got["room"] > 0 and got["at"] > 0 and got["over"] == "auto hidden", got
    assert got["bar"][0] == got["bar"][1] and abs(got["bar"][1] - got["bar"][2]) < 1 and got["barH"] >= 36, got       # the bar is not squeezed or scrolled away
    assert got["under"] >= 12 and got["thread"] > 0.25 * got["vh"], got


@pytest.mark.parametrize("width", [390, 360, 320])
def test_on_a_touch_screen_the_tabs_and_every_row_give_a_44px_target(served, browser, monkeypatch, width):
    open_strip(browser, served, monkeypatch, (width, 844))
    phone(browser, width)
    browser.touch()
    assert wait_for(browser, "matchMedia('(pointer: coarse)').matches", 10.0)
    read = """(() => { const p = document.querySelector('#chat-strip-wait'), box = (n) => n.getBoundingClientRect(), shown = (n) => n.getClientRects().length > 0;
      return { tabs: [...p.querySelectorAll('.wait-tab')].map((t) => box(t).height),
               help: shown(p.querySelector('.wait-help')) ? [box(p.querySelector('.wait-help')).width, box(p.querySelector('.wait-help')).height] : null,
               rows: [...p.querySelectorAll('.wait-row')].filter(shown).map((r) => box(r).height), links: [...p.querySelectorAll('.wait-link')].filter(shown).map((a) => box(a).height) }; })()"""
    for tab, rows, links in ((ONIT_TAB, 4, 0), (MOVE_TAB, 2, 2)):
        click(browser, tab)
        browser.settle(PIN)
        got = browser.evaluate(read)
        assert len(got["tabs"]) == 2 and all(h >= 43.9 for h in got["tabs"] + got["rows"]), got
        assert len(got["rows"]) == rows and len(got["links"]) == links and all(h >= 44 for h in got["links"]), got
        # the (?) is there on either list, and gives a finger 44 px too
        assert got["help"] is not None and all(v >= 43.9 for v in got["help"]), got


# The first list's title links as a finger meets them (the second list has none). Each link is scrolled to the middle of the list; at five places along each of its
# lines the run of pixels that elementFromPoint gives to that same link is counted upwards and downwards (`short`: the places with under 44). `overlap`: two links'
# boxes that cross. `row`: whether a point of the row beside its link answers as the link. `heights`: the rows whose title is one line.
TAPS = """(() => { const w = document.getElementById('__PANEL__'); w.style.scrollBehavior = 'auto';
  const links = [...w.querySelectorAll('.wait-link')], lines = (a) => [...a.getClientRects()].filter((r) => r.width >= 2);
  const boxes = links.map(lines), overlap = [], short = [], row = [], heights = [];
  boxes.forEach((one, i) => boxes.slice(i + 1).forEach((other, k) => { for (const a of one) for (const b of other) {
    const x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top); if (x > 0.1 && y > 0.1) overlap.push([i, i + 1 + k, y]); } }));
  links.forEach((a, i) => {
    const q = a.getBoundingClientRect(), b = w.getBoundingClientRect(); w.scrollTop += Math.round((q.top + q.bottom - b.top - b.bottom) / 2);
    const own = (x, y) => document.elementFromPoint(x, y) === a;
    lines(a).forEach((r, n) => { for (const t of [0, 0.25, 0.5, 0.75, 1]) {
      const x = r.left + 1 + (r.width - 2) * t, mid = Math.floor((r.top + r.bottom) / 2); let up = mid, down = mid, high = 0;
      if (own(x, mid)) { while (own(x, up - 1)) up--; while (own(x, down + 1)) down++; high = down - up + 1; }
      if (high < 44) short.push([i, n, t, high]); } });
    const li = a.closest('.wait-row'), lr = li.getBoundingClientRect(), all = lines(a), first = all[0];
    const now = a.getBoundingClientRect();
    for (const x of [lr.left + 3, lr.right - 3]) if (x < now.left - 1 || x > now.right + 1) row.push(own(x, (first.top + first.bottom) / 2));
    if (all.length === 1) heights.push(li.getBoundingClientRect().height);
  });
  return { links: links.length, wrapped: boxes.filter((x) => x.length > 1).length, overlap, short, row, heights }; })()"""


def tight_rows() -> list[dict]:
    """The first list: one-line rows next to each other, where tap areas are closest, and one title too long for its line."""
    subjects = ["Short one", "Short two", "Short three", "A title that wraps: " + "an item subject that keeps going and going " * 6, "Short five", "Short six"]
    return [{"id": f"demo#{i}", "subject": t, "url": f"https://example.com/moves/{i}"} for i, t in enumerate(subjects, 1)]


@pytest.mark.parametrize("size", SIZES)
def test_on_a_touch_screen_every_title_link_has_44px_of_its_own(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size, waiting=tight_rows())
    if size[0] < 700:
        phone(browser, size[0])
    browser.touch()
    assert wait_for(browser, "matchMedia('(pointer: coarse)').matches", 10.0)
    click(browser, MOVE_TAB)
    browser.settle(PIN)
    got = browser.evaluate(TAPS.replace("__PANEL__", MOVE_PANEL))
    assert got["links"] == 6 and got["wrapped"] == 0, got      # a long title is cut with an ellipsis, never wrapped
    assert got["short"] == [], ("under 44 px of the link's own at these places (link, line, how far along, px)", got)
    assert got["overlap"] == [], got
    assert got["row"] and not any(got["row"]), ("only the link is the link, not its row", got)
    assert len(got["heights"]) == 6 and max(got["heights"]) <= 72, got      # every row is two rows (20 and the title's 44) and no more: a title of two lines would add 20 px


def test_with_a_mouse_a_title_link_has_no_padding_of_its_own(served, browser, monkeypatch):
    open_strip(browser, served, monkeypatch, DESKTOP, waiting=tight_rows())
    assert browser.evaluate("matchMedia('(pointer: coarse)').matches") is False
    got = browser.evaluate("""[...document.querySelectorAll('#chat-strip-wait .wait-link')].map((a) => { const c = getComputedStyle(a); return [c.paddingTop, c.paddingBottom, c.position].join(' '); })""")
    assert got == ["0px 0px static"] * 6, got


@pytest.mark.parametrize("size", SIZES)
def test_a_list_scrolled_to_its_end_is_cut_below_the_selected_tabs_underline_not_on_it(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size, waiting=waiting(30), motion=hostile(30))
    if size[0] < 700:
        phone(browser, size[0])
    for tab, panel in ((MOVE_TAB, MOVE_PANEL), (ONIT_TAB, ONIT_PANEL)):
        click(browser, tab)
        browser.settle(PIN)
        got = browser.evaluate(CUT.replace("__PANEL__", panel))
        assert got["scrolled"] > 0 and got["gap"] >= 3.5 and got["inside"] == [] and got["below"] == 3, (panel, got)
        assert 3.5 <= got["rest"] <= 6.5, (panel, "at rest the list starts about where it did", got)


# ── the state of an open line ───────────────────────────────────────────────
READY_AT = int(time.time()) - 100


def states() -> list[dict]:
    """A working line, two ready ones, and a ready one that carries a board item."""
    now = int(time.time())
    return [{"text": "Working line", "at": now - 400}, {"text": "Ready line", "at": now - 300, "ready": READY_AT},
            {"text": "Ready, second", "at": now - 200, "ready": READY_AT},
            {"text": "Item line", "at": now - 100, "ready": READY_AT, "item": {"id": "demo#7", "url": "https://example.com/moves/seven"}}]


SPY = """(() => { window.__errs = []; window.__opened = [];
  window.addEventListener('error', (e) => window.__errs.push(String(e.message)));
  window.addEventListener('unhandledrejection', (e) => window.__errs.push(String(e.reason)));
  const ce = console.error; console.error = (...a) => { window.__errs.push(a.join(' ')); ce.apply(console, a); };
  document.addEventListener('click', (e) => { if (e.target.closest && e.target.closest('#chat-strip-wait a')) e.preventDefault(); });   // no new tab
})()"""
# a tap sends the session a turn (POST api/outbox/<name>): the page's fetch records each one and answers it as taken (queued), or as refused when `__refuse` is set;
# with `__keep` set it also holds each taken turn and lists it (GET api/outbox/<name>) the way the server does, so the page's own refresh does not find the turn gone
SPY_POST = """(() => { window.__posts = []; window.__refuse = false; window.__keep = false; const box = [], real = window.fetch;
  const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  window.fetch = (u, o) => {
    const url = String(u);
    if (url.startsWith("api/outbox/") && window.__keep && (!o || o.method !== "POST")) return Promise.resolve(json({ ok: true, messages: box }));
    if (!url.startsWith("api/outbox/") || !o || o.method !== "POST") return real(u, o);
    const body = JSON.parse(o.body);
    __posts.push(body.text);
    if (window.__refuse) return Promise.resolve(json({ ok: false, error: "refused", messages: [] }, 500));
    const now = Date.now();
    const message = { id: "p" + __posts.length, cid: body.cid, text: body.text, uploads: [], state: "queued", reason: null, detail: "", error: "", created: now, updated: now, reply: body.reply };
    if (window.__keep) box.push(message);
    return Promise.resolve(json({ ok: true, message, messages: window.__keep ? box : [] }));
  };
  return ''; })()"""
ROW = "[...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].find((r) => r.textContent.includes(%s))"
STATE_ROWS = """(() => { const probe = (c) => { const i = document.createElement('i'); i.style.color = c; document.body.append(i); const v = getComputedStyle(i).color; i.remove(); return v; };
  const accent = probe('var(--accent)');
  return { sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth,
    rows: [...document.querySelectorAll('#chat-strip-onit-panel .wait-row')].map((r) => { const s = r.querySelector('.back-state'), b = r.getBoundingClientRect(), l = s.getBoundingClientRect(), cs = getComputedStyle(s);
      return { title: r.querySelector('.wait-title, .wait-link').textContent, label: s.textContent, role: r.getAttribute('role'), tab: r.getAttribute('tabindex'),
        inside: l.left >= b.left - 0.5 && l.right <= b.right + 0.5 && l.height > 0, bar: getComputedStyle(r).borderLeftColor === accent, pill: cs.backgroundColor !== 'rgba(0, 0, 0, 0)',
        weight: cs.fontWeight, cursor: getComputedStyle(r).cursor }; }) }; })()"""


def open_states(browser, served, monkeypatch, size, motion=None):
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SPY})
    open_strip(browser, served, monkeypatch, size, waiting=[], motion=states() if motion is None else motion)
    if size[0] < 700:
        phone(browser, size[0])
    click(browser, ONIT_TAB)
    browser.settle(PIN)


@pytest.mark.parametrize("width", WIDTHS)
def test_a_working_row_and_a_ready_row_are_worded_and_drawn_apart_and_only_a_ready_row_is_a_button(served, browser, monkeypatch, width):
    open_states(browser, served, monkeypatch, (width, 844))
    got = browser.evaluate(STATE_ROWS)
    rows = {r["title"]: r for r in got["rows"]}
    assert got["sideways"] is False and len(rows) == 4, got
    assert [rows[t]["label"] for t in ("Working line", "Ready line", "Ready, second", "Item line")] == ["Working", "Reply ready", "Reply ready", "Reply ready"], got
    assert all(r["inside"] for r in got["rows"]), got                                                      # the label is on the row at every width
    work, ready = rows["Working line"], rows["Ready line"]
    assert (work["role"], work["tab"], work["pill"], work["bar"], work["cursor"] == "pointer") == (None, None, False, False, False), work
    assert (ready["role"], ready["tab"], ready["pill"], ready["bar"], ready["cursor"]) == ("button", "0", True, True, "pointer"), ready
    assert ready["weight"] != work["weight"]


def test_the_state_words_are_korean_on_a_korean_page(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP)
    browser.evaluate("SalaI18n.setLang('ko'); ''")
    want = [cp(0xC791, 0xC5C5, 0x20, 0xC911)] + [cp(0xB2F5, 0xBCC0, 0x20, 0xC900, 0xBE44, 0xB428)] * 3
    assert wait_for(browser, "[...document.querySelectorAll('#chat-strip-onit-panel .back-state')].map((n) => n.textContent).join('|') === " + json.dumps("|".join(want)), 10.0)


NOTE_ERR ="document.querySelector('#chat-strip-onit-panel .wait-err')?.textContent || ''"
STATES = "[...document.querySelectorAll('#chat-strip-onit-panel .back-state')].map((n) => n.textContent)"


def test_a_press_on_a_ready_row_sends_one_turn_lights_no_reply_and_the_console_stays_quiet(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(SPY_POST)
    row = ROW % json.dumps("Ready, second")
    browser.evaluate(row + ".click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 5.0)
    time.sleep(0.3)
    posts = browser.evaluate("window.__posts")
    assert len(posts) == 1 and posts[0].split("\n")[0].startswith("[ready-tap] ") and posts[0].split("\n")[0].endswith(" ready · Ready, second"), posts
    assert browser.evaluate("[window.__errs, document.querySelectorAll('.search-hit').length]") == [[], 0]


def test_a_turn_the_server_refuses_says_so_under_the_list_and_leaves_the_row_a_plain_ready_row(served, browser, monkeypatch):
    open_states(browser, served, monkeypatch, DESKTOP)
    browser.evaluate(SPY_POST)
    browser.evaluate("window.__refuse = true; ''")
    row = ROW % json.dumps("Ready line")
    browser.evaluate(row + ".click(); ''")
    assert wait_for(browser, "(" + NOTE_ERR + ").length > 0", 10.0), "a tap that fails is not silent"
    assert browser.evaluate(row + ".querySelector('.back-state').textContent") == "Reply ready" and browser.evaluate(row + ".className.includes('tapped')") is False
    assert browser.evaluate(f"{row}.getAttribute('role')") == "button"


@pytest.mark.parametrize("width", [1280, 390])
def test_a_press_a_tap_or_a_key_on_a_ready_row_sends_a_turn_each_time_and_the_item_link_inside_does_not_press_the_row(served, browser, monkeypatch, width):
    open_states(browser, served, monkeypatch, (width, 844))
    browser.evaluate(SPY_POST)
    ready = ROW % json.dumps("Ready line")
    browser.evaluate(ready + ".click(); ''")
    assert wait_for(browser, "window.__posts.length === 1", 5.0)
    turn = browser.evaluate("window.__posts[0]")
    assert turn.split("\n")[0].endswith(" ready · Ready line") and turn.split("\n")[1].startswith("The owner tapped this ready row."), turn
    assert all(ord(c) < 0x1100 for c in turn), "no Hangul in the turn"
    # a working row is no button
    browser.evaluate(ROW % json.dumps("Working line") + ".click(); ''")
    time.sleep(0.2)
    assert browser.evaluate("window.__posts.length") == 1
    # Enter and Space on the focused row press it, once each (the page's answer to the turn is queued; the row is plain until the server says tapped)
    assert wait_for(browser, "chatView.confirming.size === 0", 5.0)
    browser.evaluate(ready + ".focus(); ''")
    key(browser, "Enter", "Enter", 13, "\r")
    assert wait_for(browser, "window.__posts.length === 2", 5.0)
    assert wait_for(browser, "chatView.confirming.size === 0", 5.0), "a second tap while the first is on its way sends nothing; this one waits for it"
    browser.evaluate(ready + ".focus(); ''")               # the strip is drawn again after a turn goes out, which takes the focus
    key(browser, " ", "Space", 32, " ")
    assert wait_for(browser, "window.__posts.length === 3", 5.0)
    # the item's link keeps its own click: the row is not pressed (the page's own handler is replaced by a spy, so the link opens nothing)
    link = ROW % json.dumps("Item line") + ".querySelector('a.wait-link')"
    assert browser.evaluate(f"[{link}.getAttribute('href'), {link}.target]") == ["https://example.com/moves/seven", "_blank"]
    browser.evaluate(link + ".click(); ''")
    time.sleep(0.2)
    assert browser.evaluate("window.__posts.length") == 3
    # the rest of the same row presses it
    assert wait_for(browser, "chatView.confirming.size === 0", 5.0)
    browser.evaluate(ROW % json.dumps("Item line") + ".querySelector('.back-state').click(); ''")
    assert wait_for(browser, "window.__posts.length === 4", 5.0)
    assert browser.evaluate("window.__errs") == []


# ── a tap outside the open list closes it ────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_a_tap_in_the_thread_closes_the_open_list_and_a_tap_on_a_tab_or_a_scroll_does_not(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    click(browser, ONIT_TAB)
    assert state(browser)["open"] == [ONIT_PANEL]
    # a scroll by wheel over the thread makes no click
    browser.send("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 200, "y": 400, "deltaX": 0, "deltaY": 300})
    browser.evaluate("(() => { const c = document.querySelector('#chat'); c.scrollTop = c.scrollTop + 50; return ''; })()")
    assert state(browser)["open"] == [ONIT_PANEL]
    # a tap on the other tab switches (no close); a tap on the open list's own panel keeps it
    click(browser, MOVE_TAB)
    assert state(browser)["open"] == [MOVE_PANEL]
    click(browser, "document.querySelector('#chat-strip-wait-panel')")
    assert state(browser)["open"] == [MOVE_PANEL]
    # a tap in the thread closes it, and a press on the tab then opens it again as before
    click(browser, "document.querySelector('#chat')")
    assert state(browser)["open"] == []
    click(browser, MOVE_TAB)
    assert state(browser)["open"] == [MOVE_PANEL]


PIN_RECT = "(() => { const r = document.querySelector('#chat-strip-wait').getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; })()"


@pytest.mark.parametrize("size", SIZES)
def test_a_press_anywhere_in_the_open_panels_box_keeps_it_and_a_press_below_it_closes_it(served, browser, monkeypatch, size):
    open_strip(browser, served, monkeypatch, size)
    click(browser, MOVE_TAB)
    assert state(browser)["open"] == [MOVE_PANEL]
    r = browser.evaluate(PIN_RECT)
    mid = (r["top"] + r["bottom"]) / 2
    # the empty strip at the right end of the box (beside a row), its left end and its bottom edge
    for x, y in ((r["right"] - 4, mid), (r["left"] + 2, mid), (r["right"] - 4, r["bottom"] - 3)):
        press_at(browser, x, y)
        assert state(browser)["open"] == [MOVE_PANEL], (x, y, r)
    # a press in the thread, below the box, closes it
    press_at(browser, (r["left"] + r["right"]) / 2, r["bottom"] + 12)
    assert state(browser)["open"] == [], r


# These tests check what only the old page (/old/) has (the chat strip, the sidebar's own list and entries, ...): v3 draws other
# markup for them, so their browser opens "/" and the view paths on the old page until stage 3 decides.
import pytest as _pytest  # noqa: E402

pytestmark = _pytest.mark.old_page
