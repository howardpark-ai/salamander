"""The second tab of the chat strip ("On it") lists what the chat session has promised to report back: its own `sala motion` lines.

What is held: GET /api/chat carries the configured chat session's lines as `motion`, oldest first, each with the time it was first added, however old, until the
session takes it off; never another session's, and no request names a session; nothing with no chat session; and, in node, the page's own helpers for a row: late
after 3 hours and red after 24, never for a line with no time, the time since in the page's own relative words (shared.js relTime) on every row, and a row drawn from the topic alone, as text, with no id, no link, no name and no
"new" tag. The reader of the file is test_chatpage.py, the CLI that writes it tests/motion.sh, the page in a browser test_chat_onit_ui.py. All names are invented;
Korean is built from code points."""

import json
import os
import re
import time

import pytest
from starlette.testclient import TestClient

from i18n_node import STATIC, prelude
from sala_web import sessions as S
from sala_web.app import create_app
from sala_web.config import Settings
from test_i18n import needs_node, run_node

SESSION = "chat-test-ada"
OTHER = "demo-other-session"
DAY = 86400


def cp(*codes):
    return "".join(chr(c) for c in codes)


# ---------- GET /api/chat end to end ----------

def write_motion(settings, session, rows):
    settings.motion_dir.mkdir(parents=True, exist_ok=True)
    (settings.motion_dir / f"{session}.json").write_text(json.dumps({"v": 1, "lines": rows}))


@pytest.fixture
def chat_app(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    for name, sid, pid in ((SESSION, "bbbbbbbb-0000-4000-8000-000000000002", os.getpid()), (OTHER, "cccccccc-0000-4000-8000-000000000003", os.getppid())):
        (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": sid, "name": name, "cwd": "/x", "status": "idle", "tmux": "x:@0.%0", "procStart": S.proc_start(pid)}))
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    settings = Settings(claude_dir=claude, state_dir=tmp_path / "state", admin_key=tmp_path / "none-key", roles_cmd=["false"], sala_models=tmp_path / "none.tsv", stackshot_web="")
    assert settings.motion_dir.is_relative_to(tmp_path)          # never this machine's own state
    return create_app(settings), settings


def test_api_chat_carries_the_chat_sessions_lines_oldest_first_with_their_first_time_however_old(chat_app):
    app, settings = chat_app
    now = int(time.time())
    lines = [{"text": "a promise from last month", "at": now - 30 * DAY}, {"text": "research on X", "at": now - 60}]
    write_motion(settings, SESSION, lines)
    write_motion(settings, OTHER, [{"text": "another session's promise", "at": now}])
    with TestClient(app) as c:
        r = c.get("/api/chat")
    assert r.status_code == 200 and r.json()["session"] == SESSION and r.json()["motion"] == lines
    assert "onIt" not in r.json() and "another session's promise" not in r.text


def test_a_line_that_names_a_board_item_carries_its_id_and_address_from_the_first_lists_source_and_no_other_line_does(chat_app, monkeypatch):
    app, settings = chat_app
    now = int(time.time())
    write_motion(settings, SESSION, [
        {"text": "plain line", "at": now - 5},
        {"text": "on a move", "at": now - 4, "item": "demo#1"},
        {"text": "item the lists do not know", "at": now - 3, "item": "demo#99"},
        {"text": "bad id", "at": now - 2, "item": "no good <b>"},
        {"text": "done one", "at": now - 1, "done": now, "item": "demo#1"},
    ])
    monkeypatch.setattr(app.state.your_move, "items", lambda: [{"id": "demo#1", "subject": "Approve", "url": "https://example.com/moves/1"}])
    with TestClient(app) as c:
        body = c.get("/api/chat").json()
    assert body["motion"] == [
        {"text": "plain line", "at": now - 5},
        {"text": "on a move", "at": now - 4, "item": {"id": "demo#1", "url": "https://example.com/moves/1"}},
        {"text": "item the lists do not know", "at": now - 3},
        {"text": "bad id", "at": now - 2},
    ]


def test_on_it_finds_an_item_in_the_board_feed_when_the_your_move_list_lacks_it():
    from sala_web.chatpage import on_it
    board = {"sessions": {"demo-a": {"items": [{"id": "demo#7", "url": "https://example.com/things/7"}, {"id": "demo#8", "url": ""}]}}}
    lines = [{"text": "a", "at": 1, "item": "demo#7"}, {"text": "b", "at": 2, "item": "demo#8"}, {"text": "c", "at": 3, "item": "demo#1"}]
    got = on_it(lines, board, [{"id": "demo#1", "url": "https://example.com/moves/1"}])
    assert [x.get("item") for x in got] == [{"id": "demo#7", "url": "https://example.com/things/7"}, None, {"id": "demo#1", "url": "https://example.com/moves/1"}]
    assert [x.get("item") for x in on_it(lines, board, None)] == [{"id": "demo#7", "url": "https://example.com/things/7"}, None, None]


def test_an_item_the_lists_no_longer_know_keeps_its_number_and_link_under_the_boards_web_address():
    """A completed item has left the board feed and the Your move list: its line still shows the number, linked to the item's page (board.item_url)."""
    from sala_web.chatpage import on_it
    board = {"sessions": {"demo-a": {"items": [{"id": "demo#7", "url": "https://example.com/things/7"}]}}}
    tmp = "board-" + "tmp-box#5"   # a temporary id, built at run time so no literal one sits in this public file
    lines = [{"text": "a", "at": 1, "item": "demo#7"}, {"text": "b", "at": 2, "item": "demo#12"}, {"text": "c", "at": 3}, {"text": "d", "at": 4, "item": "demo-tmp#5"},
             {"text": "e", "at": 5, "item": tmp}]
    got = on_it(lines, board, None, "https://web.example.com/")
    assert [x.get("item") for x in got] == [
        {"id": "demo#7", "url": "https://example.com/things/7"},                     # the lists' own address wins
        {"id": "demo#12", "url": "https://web.example.com/items/12"},              # a board's name is not in the page address
        None,
        {"id": "demo-tmp#5", "url": "https://web.example.com/items/5"},            # a plain name that happens to say tmp
        {"id": tmp, "url": "https://web.example.com/items/board-tmp-box-5"}]       # a temporary id keeps its dashed form
    assert [x.get("item") for x in on_it(lines[1:2], board, None, "")] == [None]      # no web address set: no link, as before


def test_a_done_line_carries_its_item_like_an_open_one_and_keeps_its_text(tmp_path):
    from sala_web.chatpage import known_items, with_item
    board = {"sessions": {"demo-a": {"items": [{"id": "demo#7", "url": "https://example.com/things/7"}]}}}
    known = known_items(board, [{"id": "demo#1", "url": "https://example.com/moves/1"}])
    done = {"text": "fixed the form (demo#7)", "at": 1, "done": 2, "item": "demo#7", "link": "https://example.com/r"}
    assert with_item(done, known) == {**done, "item": {"id": "demo#7", "url": "https://example.com/things/7"}}
    assert "item" not in with_item({**done, "item": "demo#9"}, known) and "item" not in with_item({"text": "t", "at": 1, "done": 2}, known)


@needs_node
def test_a_done_row_is_the_item_card_with_the_id_once_before_its_title():
    got = helpers(r"""
const flat = (n) => ({ cls: n.cls, text: n.text, href: n.href, kids: n.kids.map(flat) });
const d = { session: "demo" };
const item = { id: "demo#7", url: "https://example.com/things/7" };
const open = chatWaitRow({ id: item.id, subject: "fixed the form", url: item.url }, false);
const done = chatMineRow({ text: "fixed the form (demo#7)", at: 1, done: 2, link: "https://example.com/r", item }, d);
const plain = chatMineRow({ text: "fixed the form (demo#7)", at: 1, done: 2 }, d);
console.log(JSON.stringify([flat(open.kids[0].kids[0]), flat(done.kids[0].kids[0]), done.cls, flat(done.kids[0].kids[1]), flat(plain.kids[0].kids[0]), plain.cls]));
""")
    first, subj, cls, meta, plain, plain_cls = got
    assert subj == first and [k["cls"] for k in subj["kids"]] == ["wait-id", "wait-link"] and subj["kids"][1]["text"] == "fixed the form"
    assert cls.split() == ["wait-row", "mine-row"] and meta["cls"] == "wait-meta"
    assert [k["cls"] for k in meta["kids"]] == ["mine-state", "wait-link mine-result", "mine-acts"]
    assert [k["cls"] for k in meta["kids"][2]["kids"]] == ["mine-reply", "mine-confirm"]
    assert [k["cls"] for k in plain["kids"]] == ["wait-title"] and plain["kids"][0]["text"] == "fixed the form (demo#7)" and plain_cls.split() == ["wait-row", "mine-row"]


@needs_node
def test_a_row_with_an_item_is_drawn_by_the_first_lists_row_and_a_row_without_one_is_not_linked():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00");
const flat = (n) => ({ tag: n.tag, cls: n.cls, text: n.text, href: n.href, target: n.target, rel: n.rel, kids: n.kids.map(flat) });
const first = chatWaitRow({ id: "demo#1", subject: "on a move", url: "https://example.com/moves/1" }, false);
const withItem = chatBackRow({ text: "on a move", at: at("2027-01-08T09:05:00+09:00"), item: { id: "demo#1", url: "https://example.com/moves/1" } }, now);
const plain = chatBackRow({ text: "on a move", at: at("2027-01-08T09:05:00+09:00") }, now);
console.log(JSON.stringify([flat(first.kids[0].kids[0]), flat(withItem.kids[0].kids[0]), flat(plain.kids[0].kids[0])]));
""")
    first, with_item, plain = got
    assert with_item == first and [k["cls"] for k in with_item["kids"]] == ["wait-id", "wait-link"]
    assert with_item["kids"][1]["href"] == "https://example.com/moves/1" and with_item["kids"][1]["target"] == "_blank" and with_item["kids"][1]["rel"] == "noopener noreferrer"
    assert [k["cls"] for k in plain["kids"]] == ["wait-title"] and not plain["kids"][0].get("href")


def test_a_line_taken_off_is_gone_at_the_next_read_and_with_no_line_the_list_is_empty(chat_app):
    app, settings = chat_app
    now = int(time.time())
    one, two = {"text": "one", "at": now - 5}, {"text": "two", "at": now - 4}
    with TestClient(app) as c:
        assert c.get("/api/chat").json()["motion"] == []
        write_motion(settings, SESSION, [one, two])
        assert c.get("/api/chat").json()["motion"] == [one, two]
        write_motion(settings, SESSION, [two])
        assert c.get("/api/chat").json()["motion"] == [two]
        write_motion(settings, SESSION, [])
        assert c.get("/api/chat").json()["motion"] == []


def test_no_request_can_name_the_session_whose_lines_are_read(chat_app):
    app, settings = chat_app
    now = int(time.time())
    write_motion(settings, SESSION, [{"text": "mine", "at": now}])
    write_motion(settings, OTHER, [{"text": "theirs", "at": now}])
    with TestClient(app) as c:
        for query in (f"?key={OTHER}", f"?session={OTHER}&name={OTHER}", f"?s={OTHER}"):
            d = c.get("/api/chat" + query).json()
            assert d["session"] == SESSION and [m["text"] for m in d["motion"]] == ["mine"], query
        assert [m["text"] for m in c.get("/api/chat", headers={"X-Sala-Chat-Session": OTHER}).json()["motion"]] == ["mine"]


def test_with_no_chat_session_no_line_is_served(chat_app, monkeypatch):
    app, settings = chat_app
    write_motion(settings, SESSION, [{"text": "mine", "at": int(time.time())}])
    monkeypatch.delenv("SALA_CHAT_SESSION")
    with TestClient(app) as c:
        assert c.get("/api/chat").json() == {"configured": False}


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
  n.attrs = {};
  n.setAttribute = (k, v) => { n.attrs[k] = String(v); };
  n.append = (...k) => n.kids.push(...k);
  n.replaceChildren = (...k) => { n.kids = k.filter(Boolean); };
  n.addEventListener = (t, f) => { (n.listeners[t] = n.listeners[t] || []).push(f); };
  return n;
};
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
        + cut(SHARED_JS, r"^function relTime\(t, now = Date.now\(\)\) \{.*?\n\}\n")
        + cut(SHARED_JS, r"^function itemText\(text, id\) \{.*?\n\}\n"),
        "helpers": cut(APP_JS, r"^const CHAT_LATE_HOURS = .*?(?=^function paintChatStrip\(\))"),
    }
    return run_node(program + body)


@needs_node
def test_a_row_is_late_after_3_hours_red_after_24_and_never_when_it_has_no_time():
    got = helpers(r"""
const now = Date.parse("2027-01-08T12:00:00+09:00"), s = now / 1000, h = 3600;
const rows = [0, 3 * h, 3 * h + 1, 24 * h, 24 * h + 1, 40 * 24 * h].map((ago) => ({ at: s - ago }));
rows.push({});
console.log(JSON.stringify(rows.map((m) => [chatBackTone(m, now), Math.floor(chatBackAge(m, now))])));
""")
    assert got == [["", 0], ["", 3], ["late", 3], ["late", 24], ["red", 24], ["red", 960], ["", 0]]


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
console.log(JSON.stringify([rows.map((r) => Object.assign(flat(r.kids[0]), { cls: r.cls, rowTitle: r.title })), chatWaitRow({ id: "demo#1", subject: "s", url: "" }).kids[0].kids[0].kids.map((k) => k.cls)]));
""")
    rows, first_list = got
    assert [r["cls"] for r in rows] == ["wait-row back-row red", "wait-row back-row", "wait-row back-row late", "wait-row back-row"]
    subj, meta, state = rows[0]["kids"]
    assert (state["cls"], state["text"]) == ("back-state working", "Working")                 # the state word after the time
    assert [(k["tag"], k["cls"], k.get("text")) for k in subj["kids"]] == [("span", "wait-title", "<img src=x onerror=1> https://tracker.example.test/promises/1")]
    assert [(k["cls"], k.get("text")) for k in meta["kids"]] == [("red", "7 days ago")]          # the count once, in the time text
    assert [(k["cls"], k.get("text")) for k in rows[1]["kids"][1]["kids"]] == [("", "3 hours ago")] and rows[1]["rowTitle"] == "09:05 KST"   # a fresh row: its time in no tone, its exact time on the row
    assert [(k["cls"], k.get("text")) for k in rows[2]["kids"][1]["kids"]] == [("late", "4 hours ago")]
    assert rows[3]["kids"][1]["kids"] == []                                                      # no time, no label
    assert not [k for r in rows for part in r["kids"] for k in part["kids"] if k.get("href")]
    assert [k["title"] for k in rows[0]["kids"][1]["kids"]] == ["Fri, Jan 1, 08:00 KST"]     # the date too, on an older day
    assert first_list == ["wait-id", "wait-title", "new"]                                    # the first list keeps its id and its tag


@needs_node
def test_the_minute_repaints_each_row_in_place_and_the_list_keeps_the_same_rows():
    got = helpers(r"""
const m = { text: "t", at: Date.now() / 1000 - 4 * 86400 };
const row = chatBackRow(m, Date.now());
const list = { children: [row] };
chatView.ui = { onitList: list };
const meta = row.meta, before = row.meta.kids[0].text;
m.at -= 3 * 86400;                                   // three days on: now a week old, red
refreshChatOnit();
console.log(JSON.stringify([before, row.meta.kids[0].text, row.cls, list.children[0] === row, row.meta === meta, intervals.map(([f, ms]) => [f.name, ms])]));
""")
    assert got == ["4 days ago", "7 days ago", "wait-row back-row red", True, True, [["refreshChatOnit", 60000]]]


@needs_node
def test_the_minute_turns_a_fresh_row_late_in_place_when_it_crosses_3_hours():
    got = helpers(r"""
const m = { text: "t", at: Date.now() / 1000 - 2 * 3600 - 3590 };
const row = chatBackRow(m, Date.now());
const list = { children: [row] };
chatView.ui = { onitList: list };
const meta = row.meta, before = [row.cls, row.meta.kids.length, row.title];
m.at -= 20;                                          // twenty seconds on: past 3 hours
refreshChatOnit();
console.log(JSON.stringify([before, row.cls, row.meta.kids.map((k) => [k.cls, k.text]), list.children[0] === row, row.meta === meta]));
""")
    assert got[0][:2] == ["wait-row back-row", 1] and got[1:] == ["wait-row back-row late", [["late", "3 hours ago"]], True, True]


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
    assert shown[0] == ["late", "4 hours ago"] and shown[1][0] == "wait-exact" and fresh == ["", "wait-exact"]
    assert re.fullmatch(r"(\w{3}, \w{3} \d{1,2}, )?\d\d:\d\d KST", shown[1][1]), shown


@needs_node
def test_a_line_shows_its_items_number_once_the_label_stays_and_other_numbers_and_unlinked_lines_keep_their_text():
    got = helpers(r"""
const item = { id: "demo#12", url: "https://example.com/things/12" };
const texts = [
  "Report on the parser (demo#12)", "Report on the parser [demo#12]", "demo#12 report on the parser", "Report demo#12 on the parser",
  "Report on the parser demo#12", "demo#12", "(demo#12)", "Twice demo#12 and (demo#12)",
  "Report on the parser (demo#123)", "Report on the parser (demo#1)", "Report on the parser (other#12)", "Report (demo#7) for demo#12",
  "Report on x.demo#12 and xdemo#12", "Report on the parser", "a+b (demo#12)", "demo#12: report", "Report demo#12: the parser",
];
const out = texts.map((t) => itemText(t, item.id));
const row = (m) => chatBackRow(m, Date.now()).kids[0].kids[0].kids.map((k) => [k.cls, k.text]);
console.log(JSON.stringify([
  out,
  row({ text: "Report (demo#12)", item, at: 1 }),
  row({ text: "Report (demo#12)", at: 1 }),
  row({ text: "demo#12", item, at: 1 }),
  itemText("Report (a.b#1) and (axb#1)", "a.b#1"),
]));
""")
    out, linked, unlinked, only_id, dotted = got
    assert out == ["Report on the parser", "Report on the parser", "report on the parser", "Report on the parser", "Report on the parser", "", "",
                   "Twice and",
                   "Report on the parser (demo#123)", "Report on the parser (demo#1)", "Report on the parser (other#12)", "Report (demo#7) for",
                   "Report on x.demo#12 and xdemo#12", "Report on the parser", "a+b", "report", "Report: the parser"]
    assert linked == [["wait-id", "demo#12"], ["wait-link", "Report"]]                  # the label once, the text without the number
    assert unlinked == [["wait-title", "Report (demo#12)"]]                              # no item, no link: the text as it is
    assert only_id == [["wait-link", "demo#12"]]                                        # nothing left of the text: the id is the title, once
    assert dotted == "Report and (axb#1)"                                                # the id is matched literally, not as a pattern


@needs_node
def test_an_items_name_shows_its_board_id_once_on_every_row_whatever_board_name_the_text_or_the_label_carries():
    """The label is the item's id; the text of a line, a done line or a waiting row may already start with it, or (the label being the older board#N a bare
    number gets) with the same number under a board's name. Neutral ids only."""
    OLD = "board" + "#12"   # built, so no real-looking item id sits in this public file
    got = helpers(r"""
const OLD = "board" + "#12", old = { id: OLD, url: "" }, named = { id: "example#12", url: "" };
const shown = (r) => r.kids[0].kids[0].kids.map((k) => [k.cls, k.text]);
console.log(JSON.stringify([
  ["example#12 Report on the parser", "(example#12) Report", "Report example#12", "example#12: Report", "Report (example#13)", "example#123 Report", "Report"].map((t) => itemText(t, OLD)),
  [OLD + " Report on the parser", "example#12 Report on the parser", "Report on the parser"].map((t) => itemText(t, "example#12")),
  itemText("Report example#12", ""), itemText(null, OLD),
  shown(chatBackRow({ text: "example#12 Report", item: old, at: 1 }, Date.now())),
  shown(chatBackRow({ text: "example#12 Report", item: named, at: 1 }, Date.now())),
  shown(chatBackRow({ text: "Report", item: named, at: 1 }, Date.now())),
  shown(chatMineRow({ text: "(example#12) Report", item: named, at: 1, done: 2 }, { session: "chat-test-ada" })),
  shown(chatMineRow({ text: "example#12 Report", item: old, at: 1, done: 2 }, { session: "chat-test-ada" })),
  shown(chatWaitRow({ id: "example#12", subject: "example#12 Report", url: "" }, false)),
  shown(chatWaitRow({ id: "example#12", subject: "example#12", url: "" }, false)),
  shown(chatWaitRow({ id: "example#12", subject: "Report", url: "" }, false)),
]));
""")
    assert got[0] == ["Report on the parser", "Report", "Report", "Report", "Report (example#13)", "example#123 Report", "Report"]   # the older label takes any board's name
    assert got[1] == [OLD + " Report on the parser", "Report on the parser", "Report on the parser"]                                # a named label cuts its own id only
    assert got[2] == "Report example#12" and got[3] == ""
    for shown in got[4:6] + got[7:9]:
        assert [c for c, _ in shown] == ["wait-id", "wait-title"] and shown[1][1] == "Report", shown
    assert got[4][0][1] == OLD and got[5][0][1] == "example#12" and got[7][0][1] == "example#12" and got[8][0][1] == OLD
    assert got[6] == [["wait-id", "example#12"], ["wait-title", "Report"]]
    assert got[9] == [["wait-id", "example#12"], ["wait-title", "Report"]]
    assert got[10] == [["wait-title", "example#12"]]                                                                                  # nothing left: the id is the title, once
    assert got[11] == [["wait-id", "example#12"], ["wait-title", "Report"]]


def test_a_bare_number_item_shows_as_the_board_rows_id_on_open_and_done_lines():
    """`sala motion add --item <number>` stores a bare number. The On it row and the done row must carry the id the board rows show (the older form, same link source)."""
    from sala_web.chatpage import known_items, on_it, with_item
    shown = lambda n: "board" + "#" + n   # built, so no real-looking item id sits in this public file
    web = "https://web.example.com"
    page = lambda n: web + "/it" + "ems/" + n
    board = {"sessions": {"demo-a": {"items": [{"id": shown("9101"), "url": "https://example.com/things/a"}]}}}
    lines = [{"text": "a", "at": 1, "item": "9101"}, {"text": "b", "at": 2, "item": "9102"}, {"text": "c", "at": 3, "item": "demo#9"}]
    got = on_it(lines, board, None, web)
    assert [x["item"] for x in got] == [
        {"id": shown("9101"), "url": "https://example.com/things/a"},
        {"id": shown("9102"), "url": page("9102")},
        {"id": "demo#9", "url": page("9")}]
    done = with_item({"text": "d", "at": 4, "done": 5, "item": "9102"}, known_items(board), web)
    assert done["item"] == {"id": shown("9102"), "url": page("9102")}


# ---------- the state of an open line: working, or ready ----------

@needs_node
@pytest.mark.parametrize("lang,working,ready", [("en", "Working", "Reply ready"), ("ko", cp(0xC791, 0xC5C5, 0x20, 0xC911), cp(0xB2F5, 0xBCC0, 0x20, 0xC900, 0xBE44, 0xB428))])
def test_an_open_line_says_working_until_it_is_marked_ready_and_a_ready_row_is_a_button(lang, working, ready):
    got = helpers(r"""
const label = (r) => r.kids[0].kids.filter((k) => k.cls.startsWith("back-state")).map((k) => [k.cls, k.text]);
const plain = chatBackRow({ text: "t", at: 1 }, 2000);
const marked = chatBackRow({ text: "t", at: 1, ready: 5 }, 2000);
const bad = ["x", 0, -3, 1.5, null, true].map((v) => chatBackRow({ text: "t", at: 1, ready: v }, 2000)).map(label);
console.log(JSON.stringify([label(plain), plain.attrs, plain.cls, label(marked), marked.attrs, marked.cls, bad]));
""", lang)
    assert got[0] == [["back-state working", working]] and got[1] == {} and got[2] == "wait-row back-row"
    assert got[3] == [["back-state ready", ready]] and got[4] == {"role": "button", "tabindex": "0"} and got[5] == "wait-row back-row ready"
    assert all(b == [["back-state working", working]] for b in got[6])           # anything but a positive whole number of seconds is not ready


@needs_node
def test_the_reply_to_show_is_the_one_the_done_lines_result_jump_opens_and_none_before_it_is_in_the_transcript():
    got = helpers(r"""
const jump = { pos: 4096, uuid: "u-1", session: "sid-1" };
console.log(JSON.stringify([chatBackShow({ text: "t", ready: 5, jump }, "chat-test-ada"), chatBackShow({ text: "t", ready: 5 }, "chat-test-ada"),
  chatBackShow({ text: "t", jump }, "chat-test-ada"), chatBackShow({ text: "t", ready: 5, jump: { pos: 1 } }, "chat-test-ada"), chatBackShow({ text: "t", ready: 5, jump }, "")]));
""")
    assert got == [["chat-test-ada", "u-1", {"pos": 4096, "session": "sid-1"}], None, None, None, None]


@needs_node
def test_a_press_on_a_ready_row_releases_its_held_reply_then_opens_it_the_keys_do_the_same_a_link_does_not_and_a_row_without_a_jump_says_nothing_to_show():
    got = helpers(r"""
const opened = [], posts = [], marks = [];
const openAt = (...a) => opened.push(a);
const loadChatMarks = () => marks.push(1);
let answer = { ok: true };
const taps = [];   // every tap is logged to api/debug/ready-tap, apart from the release posts
const apiFetch = async (url, opts) => { if (url === "api/debug/ready-tap") { taps.push(JSON.parse(opts.body)); return { ok: true }; } posts.push([url, opts.method, JSON.parse(opts.body)]); return answer; };
globalThis.document = { querySelector: () => null }; globalThis.CSS = { escape: (x) => x };   // the reply is held back: not in the thread
chatView.confirming = new Set(); chatView.ui = { waitNote: { textContent: "" }, onitNote: { textContent: "" } };
const jump = { pos: 4096, uuid: "u-1", session: "sid-1" };
const row = chatBackRow({ text: "t", at: 1, ready: 5, jump }, 2000), none = chatBackRow({ text: "t", at: 1, ready: 5 }, 2000), work = chatBackRow({ text: "t", at: 1, jump }, 2000);
const link = { closest: (s) => (s === "a, button" ? {} : null) }, plainKid = { closest: () => null };
const fire = (r, t, e) => (r.listeners[t] || []).forEach((f) => f(e));
const settle = () => new Promise((r) => setImmediate(r));
(async () => {
  const out = {};
  fire(row, "click", { target: plainKid }); await settle(); out.click = [posts.length, opened.length];
  fire(row, "click", { target: link }); await settle(); out.link = [posts.length, opened.length];
  let prevented = 0;
  fire(row, "keydown", { target: row, key: "Enter", preventDefault() { prevented++; } }); await settle(); out.enter = [posts.length, opened.length];
  fire(row, "keydown", { target: row, key: " ", preventDefault() { prevented++; } }); await settle(); out.space = [posts.length, opened.length];
  fire(row, "keydown", { target: link, key: "Enter", preventDefault() { prevented++; } }); fire(row, "keydown", { target: row, key: "a", preventDefault() { prevented++; } }); await settle(); out.other = [posts.length, opened.length];
  out.prevented = prevented;
  fire(none, "click", { target: plainKid }); fire(none, "keydown", { target: none, key: "Enter", preventDefault() {} }); await settle(); out.noJump = [posts.length, opened.length, chatView.ui.onitNote.textContent];
  out.working = (work.listeners.click || []).length + (work.listeners.keydown || []).length;
  answer = { ok: false }; fire(row, "click", { target: plainKid }); await settle();
  out.refused = [posts.length, opened.length, chatView.ui.onitNote.textContent, marks.length];
  await settle(); out.taps = taps.map((t) => [t.row, t.state, t.found, t.showed, t.hasReply]);
  console.log(JSON.stringify([opened, posts, out]));
})();
""")
    opened, posts, out = got
    assert opened == [["chat-test-ada", "u-1", {"pos": 4096, "session": "sid-1", "chat": True}]] * 3   # chat: the press stays on the chat view (openAt)
    assert posts == [["api/chat/released", "POST", {"session": "chat-test-ada", "uuid": "u-1", "undo": False}]] * 4
    # a working row has only the long press's own click guard; a refusal opens nothing and reads the list again
    assert out == {"click": [1, 1], "link": [1, 1], "enter": [2, 2], "space": [3, 3], "other": [3, 3], "prevented": 2, "noJump": [3, 3, "No reply to show for this line yet."], "working": 1,
                   "refused": [4, 3, "Could not change that. The list was read again.", 4],
                   # every tap is logged once: the three presses and the refused one on the row (held back, shown or failed), the two on the row with no reply (a note)
                   "taps": [["at-1", "ready", "held", "opened", True]] * 3 + [["at-1", "ready", "nothing", "note", False]] * 2 + [["at-1", "ready", "held", "failed", True]]}


@needs_node
def test_a_released_row_is_gray_has_no_press_of_its_own_and_an_undo_button_that_makes_it_ready_again_and_leaves_the_shown_reply():
    got = helpers(r"""
const posts = [], marks = [], layer = [];
const loadChatMarks = () => marks.push(1);
globalThis.SalaThreadLayer = { refresh: () => layer.push(1) };
const apiFetch = async (url, opts) => { if (url !== "api/debug/ready-tap") posts.push([url, JSON.parse(opts.body)]); return { ok: true }; };   // an undo is not logged as a tap
const openAt = () => { throw new Error("an undo opens nothing"); };
chatView.confirming = new Set(); chatView.ui = { waitNote: { textContent: "" }, onitNote: { textContent: "" } };
globalThis.document = { querySelector: () => null }; globalThis.CSS = { escape: (x) => x };
const jump = { pos: 4096, uuid: "u-1", session: "sid-1" };
const sent = chatBackRow({ text: "t", at: 1, ready: 5, jump, released: 9 }, 2000);
const line = sent.kids[0], state = line.kids.filter((k) => k.cls.startsWith("back-state")).map((k) => [k.cls, k.text]), undo = line.kids.find((k) => k.cls === "back-undo");
(async () => {
  undo.listeners.click.forEach((f) => f({}));
  await new Promise((r) => setImmediate(r));
  console.log(JSON.stringify([sent.cls, sent.attrs, (sent.listeners.keydown || []).length, state, undo.tag, undo.attrs.type, undo.text, posts, layer.length, marks.length]));
})();
""")
    # gray (the `released` class, never `ready`), not a button itself (no role, no key), the state word, and one Undo button that posts the undo, reads the thread and the list again (the shown reply stays: nothing is opened)
    assert got[:4] == ["wait-row back-row released", {}, 0, [["back-state released", "In chat"]]]
    assert got[4] == "button" and got[6] == "Undo" and got[7:] == [[["api/chat/released", {"session": "chat-test-ada", "uuid": "u-1", "undo": True}]], 1, 1]


@needs_node
def test_the_rows_of_replies_released_before_this_page_loaded_are_not_drawn_and_a_change_made_elsewhere_reads_the_thread_again():
    got = helpers(r"""
const layer = [];
globalThis.SalaThreadLayer = { refresh: () => layer.push(1) };
chatView.boot = null; chatView.rel = null;
const row = (u, released) => ({ text: u, at: 1, ready: 5, jump: { pos: 1, uuid: u, session: "s" }, ...(released ? { released } : {}) });
const step = (motion) => { const d = { motion }; chatReleased(d); return [d.motion.map((m) => m.text), layer.length]; };
const w = { text: "w", at: 1 };
console.log(JSON.stringify([
  step([row("a", 9), row("b"), w]),        // the page's first answer: "a" was released before it loaded
  step([row("a", 9), row("b", 12), w]),    // "b" released in another tab
  step([row("a", 9), row("b"), w]),        // and undone there
  step([row("a"), row("b"), w]),           // "a" undone: its row shows again
  step([row("a"), row("b"), w]),           // nothing changed: nothing read
]));
""")
    assert got == [[["b", "w"], 0], [["b", "w"], 1], [["b", "w"], 2], [["a", "b", "w"], 3], [["a", "b", "w"], 3]]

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
