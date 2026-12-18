"""The second tab of the chat strip ("On it"): the page's own helpers for a row, in node.

What is held: no row is ever late or red (the age is only the words of its time), the time since in the page's own relative words (shared.js relTime) on every
row, and a row drawn from the topic alone, as text, with no id, no link, no name and no "new" tag. The rows themselves are computed from the transcript
(test_strip_source.py); the page in a browser is test_chat_onit_ui.py. All names are invented; Korean is built from code points."""

import json
import re

import pytest

from i18n_node import STATIC, prelude
from test_i18n import needs_node, run_node



def cp(*codes):
    return "".join(chr(c) for c in codes)


# ---------- the page's helpers for a row, in node ----------

APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
SHARED_JS = (STATIC / "shared.js").read_text(encoding="utf-8")

HARNESS = r"""
const zone = { name: %(zone)s, label: "KST" };
%(zone_format)s
const el = (tag, attrs = {}, ...kids) => {
  const n = { tag, cls: attrs.class || "", text: attrs.text, title: attrs.title, href: attrs.href, target: attrs.target, rel: attrs.rel, kids: kids.filter(Boolean), listeners: {} };
  const has = (c) => n.cls.split(" ").includes(c);
  n.classList = {
    add: (c) => { if (!has(c)) n.cls = n.cls ? n.cls + " " + c : c; },
    toggle: (c, on) => { const want = on === undefined ? !has(c) : !!on; if (want) n.classList.add(c); else n.cls = n.cls.split(" ").filter((x) => x && x !== c).join(" "); return want; },
    contains: (c) => has(c),
  };
  n.attrs = {}; n.dataset = {};
  n.setAttribute = (k, v) => { n.attrs[k] = String(v); };
  n.append = (...k) => n.kids.push(...k);
  n.prepend = (...k) => n.kids.unshift(...k);
  n.replaceChildren = (...k) => { n.kids = k.filter(Boolean); };
  n.addEventListener = (t, f) => { (n.listeners[t] = n.listeners[t] || []).push(f); };
  return n;
};
document.createElementNS = (ns, tag) => el(tag);   // the state mark of a row is an svg
const chatView = { data: { session: "chat-test-ada", name: "Ada" }, fresh: new Set(["demo#1", undefined]) };
const timers = [], intervals = [];
const setTimeout = (f) => { timers.push(f); return timers.length; };
const clearTimeout = () => {};
const setInterval = (f, ms) => { intervals.push([f, ms]); return 0; };
const chatEntryOn = () => true;
const paintChatWait = () => {};
%(helpers)s
const at = (iso) => Date.parse(iso) / 1000;
"""


def helpers(body: str, lang: str = "en", zone: str = "Asia/Seoul"):
    cut = lambda src, pattern: re.search(pattern, src, re.S | re.M).group(0)
    program = prelude(lang) + HARNESS % {
        "zone": json.dumps(zone),
        "zone_format": cut(SHARED_JS, r"^function zoneFormat\(locale, opts\) \{.*?\n\}\n")
        + cut(SHARED_JS, r"^const zoneNameFmt.*?(?=^// the time a session went)")
        + cut(SHARED_JS, r"^const sleptFmt.*?\n\}\n")
        + cut(SHARED_JS, r"^function relTime\(t, now = Date.now\(\)\) \{.*?\n\}\n"),
        "helpers": cut(APP_JS, r"^const CHAT_YMD = .*?(?=^function paintChatStrip\(\))"),
    }
    return run_node(program + body)


@needs_node
def test_no_row_is_late_or_red_whatever_its_age_and_the_page_has_no_clock_for_it():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00"), s = now / 1000, h = 3600;
const rows = [0, 3 * h + 1, 24 * h + 1, 40 * 24 * h].map((ago) => chatBackRow({ text: "t", at: s - ago }, now));
console.log(JSON.stringify([rows.map((r) => r.cls), typeof chatBackTone, typeof chatBackAge, typeof lateDot, typeof CHAT_LATE_HOURS]));
""")
    assert got == [["wait-row back-row"] * 4, "undefined", "undefined", "undefined", "undefined"]


@needs_node
def test_every_row_shows_the_pages_own_relative_time_minutes_included():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00") / 1000;
const text = (ago) => chatBackRow({ text: "t", at: now - ago }, now * 1000).meta.kids[0].text;
console.log(JSON.stringify([0, 44, 45, 59, 180, 3599, 3 * 3600 + 1, 86399, 7 * 86400, 40 * 86400 + 3599].map(text)));
""")
    assert got == ["just now", "just now", "1 min ago", "1 min ago", "3 min ago", "1 hour ago", "3 hours ago", "1 day ago", "7 days ago", "40 days ago"]


@needs_node
def test_a_korean_page_words_the_relative_time_in_korean_with_the_unit_and_no_count_twice():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00");
console.log(JSON.stringify([4 * 3600, 2 * 86400, 180].map((ago) => chatBackRow({ text: "t", at: now / 1000 - ago }, now).meta.kids[0].text)));
""", lang="ko")
    jeon = cp(0xC804)
    assert got == [f"4{cp(0xC2DC, 0xAC04)} {jeon}", f"2{cp(0xC77C)} {jeon}", f"3{cp(0xBD84)} {jeon}"]


@needs_node
def test_a_board_items_row_says_last_progress_with_its_progress_time_and_a_requests_row_shows_its_sent_time_alone():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00"), s = now / 1000;
const words = (m) => chatBackRow(m, now).meta.kids.map((k) => k.text);
console.log(JSON.stringify([
  words({ text: "t", sent: s - 7200, at: s - 7200 }),
  words({ text: "t", item: { id: "demo#1" }, sent: s - 7200, at: s - 300 }),
  words({ text: "t", item: { id: "demo#2" }, at: s - 10 }),
  words({ text: "t", item: { id: "demo#3" }, sent: s - 600 }),
  words({ text: "t", item: { id: "demo#4" } }),
]));
""")
    assert got == [["2 hours ago"], ["asked 2 hours ago \u00b7 last progress 5 min ago"], ["last progress just now"], ["asked 10 min ago"], []]


@needs_node
def test_a_korean_page_words_an_items_last_progress_in_korean():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00");
console.log(JSON.stringify(chatBackRow({ text: "t", item: { id: "demo#1" }, at: now / 1000 - 180 }, now).meta.kids[0].text));
""", lang="ko")
    assert got == cp(0xB9C8, 0xC9C0, 0xB9C9) + " " + cp(0xC9C4, 0xD589) + " 3" + cp(0xBD84) + " " + cp(0xC804)


@needs_node
def test_an_item_row_with_progress_and_a_creation_time_shows_the_progress_and_one_with_only_a_creation_time_says_asked():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00"), s = now / 1000;
const words = (m) => chatBackRow(m, now).meta.kids.map((k) => k.text);
console.log(JSON.stringify([
  words({ text: "t", item: { id: "demo#1" }, sent: s - 15 * 3600, at: s - 3600 }),
  words({ text: "t", item: { id: "demo#2" }, sent: s - 15 * 3600 }),
  words({ text: "t", item: { id: "demo#3" }, sent: s - 3600 - 20, at: s - 3600 }),
  words({ text: "t", item: { id: "demo#4" }, sent: s - 3600, at: s - 15 * 3600 }),
]));
""")
    assert got == [["asked 15 hours ago \u00b7 last progress 1 hour ago"], ["asked 15 hours ago"], ["last progress 1 hour ago"], ["last progress 15 hours ago"]]


@needs_node
def test_a_korean_page_words_an_items_creation_time_as_asked_never_as_last_progress():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00");
console.log(JSON.stringify(chatBackRow({ text: "t", item: { id: "demo#1" }, sent: now / 1000 - 180 }, now).meta.kids[0].text));
""", lang="ko")
    assert got == cp(0xC694, 0xCCAD) + " 3" + cp(0xBD84) + " " + cp(0xC804)


@needs_node
def test_a_row_is_the_topic_as_text_and_its_time_since_with_no_id_no_link_no_name_and_no_new_tag():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00");
const rows = [
  { text: "<img src=x onerror=1> https://tracker.example.test/promises/1", at: at("2027-01-01T08:00:00+09:00") },
  { text: "research on X", at: at("2027-01-08T09:05:00+09:00") },
  { text: "late", at: at("2027-01-08T08:00:00+09:00") },
  { text: "no time" },
].map((m) => chatBackRow(m, now));
const flat = (n) => ({ tag: n.tag, cls: n.cls, text: n.text, href: n.href, title: n.title, kids: n.kids.map(flat) });
console.log(JSON.stringify([rows.map((r) => Object.assign(flat(r.kids[1]), { cls: r.cls, rowTitle: r.title })), chatWaitRow({ id: "demo#1", subject: "s", url: "" }).kids[0].kids[0].kids.map((k) => k.cls)]));
""")
    rows, first_list = got
    assert [r["cls"] for r in rows] == ["wait-row back-row"] * 4
    subj, meta, state = rows[0]["kids"]
    assert (state["cls"], state["text"]) == ("back-state working", "Working")                 # the state word after the time
    assert [(k["tag"], k["cls"], k.get("text")) for k in subj["kids"]] == [("span", "wait-title", "<img src=x onerror=1> https://tracker.example.test/promises/1")]
    assert [(k["cls"], k.get("text")) for k in meta["kids"]] == [("", "7 days ago")]          # the count once, in the time text
    assert [(k["cls"], k.get("text")) for k in rows[1]["kids"][1]["kids"]] == [("", "3 hours ago")] and rows[1]["rowTitle"] == "since 09:05 KST"   # a fresh row: its time in no tone, its exact time on the row
    assert [(k["cls"], k.get("text")) for k in rows[2]["kids"][1]["kids"]] == [("", "4 hours ago")]
    assert rows[3]["kids"][1]["kids"] == []                                                      # no time, no label
    assert not [k for r in rows for part in r["kids"] for k in part["kids"] if k.get("href")]
    assert [k["title"] for k in rows[0]["kids"][1]["kids"]] == ["since Fri, Jan 1, 08:00 KST"]     # the date too, on an older day
    assert first_list == ["wait-id", "wait-title", "new"]                                    # the first list keeps its id and its tag


@needs_node
def test_the_minute_repaints_each_row_in_place_and_the_list_keeps_the_same_rows():
    got = helpers(r"""
const m = { text: "t", at: Date.now() / 1000 - 4 * 86400 };
const row = chatBackRow(m, Date.now());
const list = { children: [row] };
chatView.ui = { onitList: list };
const meta = row.meta, before = row.meta.kids[0].text;
m.at -= 3 * 86400;                                   // three days on: now a week old
refreshChatOnit();
console.log(JSON.stringify([before, row.meta.kids[0].text, row.cls, list.children[0] === row, row.meta === meta, intervals.map(([f, ms]) => [f.name, ms])]));
""")
    assert got == ["4 days ago", "7 days ago", "wait-row back-row", True, True, [["refreshChatOnit", 60000]]]


@needs_node
def test_a_touch_long_press_shows_the_exact_time_and_swallows_the_click_and_a_mouse_press_does_not():
    got = helpers(r"""
const now = Date.now();
const row = chatBackRow({ text: "t", at: now / 1000 - 4 * 3600 }, now);
row.listeners.pointerdown[0]({ pointerType: "mouse" });
const mouseTimers = timers.length;
row.listeners.pointerdown[0]({ pointerType: "touch" });
timers.pop()();
const shown = row.meta.kids.map((k) => [k.cls, k.text]);
let prevented = false;
row.listeners.pointerup[0]();
row.listeners.click[0]({ preventDefault() { prevented = true; }, stopPropagation() {} });
row.listeners.pointerdown[0]({ pointerType: "touch" });
timers.pop()();
const hidden = row.meta.kids.length;
const fresh = chatBackRow({ text: "t", at: now / 1000 - 3600 }, now);
fresh.listeners.pointerdown[0]({ pointerType: "touch" });
timers.pop()();
console.log(JSON.stringify([mouseTimers, shown, prevented, hidden, fresh.meta.kids.map((k) => k.cls)]));
""")
    mouse_timers, shown, prevented, hidden, fresh = got
    assert mouse_timers == 0 and prevented is True and hidden == 1
    assert shown[0] == ["", "4 hours ago"] and shown[1][0] == "wait-exact" and fresh == ["", "wait-exact"]
    assert re.fullmatch(r"since (\w{3}, \w{3} \d{1,2}, )?\d\d:\d\d KST", shown[1][1]), shown


@needs_node
def test_a_line_whose_text_names_its_item_draws_no_id_label_and_keeps_its_text_and_link():
    got = helpers(r"""
const item = { id: "ops#12", url: "https://example.com/things/12" };
const row = (m) => chatBackRow(m, Date.now()).kids[1].kids[0].kids.map((k) => [k.cls, k.text ?? (k.kids[0] && k.kids[0].text)]);   // the id's link holds its words in a span
console.log(JSON.stringify([
  row({ text: "ops#12 report on the parser", item: { ...item, named: true }, at: 1 }),
  row({ text: "report on the parser", item, at: 1 }),
]));
""")
    named, unnamed = got
    assert named == [["wait-link", "ops#12 report on the parser"]]    # no label: the text says it; the whole text is still the link, and is not cut
    assert unnamed == [["wait-id", "ops#12"], ["wait-link", "report on the parser"]]   # the label as given, once


# ---------- the state of a row ----------

@needs_node
@pytest.mark.parametrize("lang,words", [("en", {"working": "Working", "arrived": "Arrived", "stuck": "Stuck"}),
                                        ("ko", {"working": cp(0xC791, 0xC5C5, 0x20, 0xC911), "arrived": cp(0xB3C4, 0xCC29, 0xD568), "stuck": cp(0xB9C9, 0xD798)})])
def test_a_computed_row_says_working_arrived_or_stuck_and_is_never_a_button(lang, words):
    got = helpers(r"""
const label = (r) => r.kids[1].kids.filter((k) => k.cls.startsWith("back-state")).map((k) => [k.cls, k.text]);
const rows = ["open", "working", "arrived", "stuck", "unknown"].map((state) => chatBackRow({ text: "t", at: 1, state, why: "" }, 2000));
const old = chatBackRow({ text: "t", at: 1 }, 1000 * 3600 * 30);
console.log(JSON.stringify([rows.map(label), rows.map((r) => r.attrs), rows.map((r) => r.cls), old.cls]));
""", lang)
    w = words
    assert got[0] == [[["back-state working", w["working"]]], [["back-state working", w["working"]]], [["back-state arrived", w["arrived"]]],
                      [["back-state stuck", w["stuck"]]], [["back-state working", w["working"]]]]
    assert got[1] == [{}] * 5, "no computed row is pressable"
    assert got[2] == ["wait-row back-row"] * 5
    assert got[3] == "wait-row back-row", "an old row has no tone: the age is only its words"


@needs_node
def test_the_old_reveal_and_the_tap_on_a_ready_row_have_no_helpers_left_in_the_page():
    got = helpers(r"""
console.log(JSON.stringify([typeof chatBackShow, typeof releaseReply, typeof chatReleased, typeof logReadyTap, typeof chatThreadAgain, "boot" in chatView, "rel" in chatView, typeof tapReady, typeof cancelTap]));
""")
    assert got == ["undefined"] * 5 + [False, False, "undefined", "undefined"]


@needs_node
def test_a_tap_closes_the_open_list_only_when_it_lands_outside_the_pinned_part_on_a_node_still_in_the_page():
    program = prelude("en") + cut_close_helper() + r"""
const inside = { isConnected: true, closest: () => null }, outside = { isConnected: true, closest: () => null }, gone = { isConnected: false, closest: () => null };
const sheet = { isConnected: true, closest: (sel) => (sel === "#v3-item" ? {} : null) };
const pin = { contains: (n) => n === inside };
console.log(JSON.stringify([
  shouldCloseStrip(outside, pin, true), shouldCloseStrip(inside, pin, true), shouldCloseStrip(outside, pin, false),
  shouldCloseStrip(gone, pin, true), shouldCloseStrip(null, pin, true), shouldCloseStrip(outside, null, true), shouldCloseStrip(sheet, pin, true)]));
"""
    assert run_node(program) == [True, False, False, False, False, False, False]


@needs_node
def test_a_real_press_inside_the_open_panels_rectangle_does_not_close_it_even_on_empty_space_and_beside_the_v3_bars_buttons():
    program = prelude("en") + cut_close_helper() + r"""
const thread = { isConnected: true, closest: () => null };
const rect = (left, top, right, bottom) => ({ left, top, right, bottom });
const pin = (bar) => ({ contains: () => false, getBoundingClientRect: () => rect(0, 40, 300, 240), closest: (sel) => (sel === "#v3-bar" ? bar : null) });
const bar = { getBoundingClientRect: () => rect(0, 0, 390, 37) };
const at = (x, y) => ({ clientX: x, clientY: y });
console.log(JSON.stringify([
  shouldCloseStrip(thread, pin(null), true, at(150, 100)),   // empty space inside the panel
  shouldCloseStrip(thread, pin(null), true, at(150, 260)),   // the thread below it
  shouldCloseStrip(thread, pin(bar), true, at(350, 100)),    // /v3: under the bar's buttons, beside the strip, level with the open list
  shouldCloseStrip(thread, pin(bar), true, at(350, 260)),    // /v3: the thread below the list
  shouldCloseStrip(thread, pin(bar), true, null)]));          // a script's click() has no position: its target decides
"""
    assert run_node(program) == [False, True, False, True, True]


def cut_close_helper() -> str:
    return re.search(r"^function shouldCloseStrip\(.*?\n\}\n", APP_JS, re.M | re.S).group(0)
