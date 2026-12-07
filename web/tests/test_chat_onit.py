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
    assert with_item(done, known) == {**done, "item": {"id": "demo#7", "url": "https://example.com/things/7", "named": True}}   # its text names demo#7
    assert "item" not in with_item({**done, "item": "demo#9"}, known) and "item" not in with_item({"text": "t", "at": 1, "done": 2}, known)


def test_no_done_row_is_drawn_for_the_owner_and_nothing_is_left_to_confirm():
    """The page has no card for a done line and no confirm call; the count of moves is the first list's length alone."""
    assert "chatMineRow" not in APP_JS and "confirmMine" not in APP_JS and "/api/chat/motion/confirm" not in APP_JS
    assert "const chatMoveCount = (d) => (d.waiting || []).length;" in APP_JS
    assert "d.mine" not in APP_JS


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
  n.attrs = {}; n.dataset = {};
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
        + cut(SHARED_JS, r"^function relTime\(t, now = Date.now\(\)\) \{.*?\n\}\n"),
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
def test_a_line_whose_text_names_its_item_draws_no_id_label_and_keeps_its_text_and_link():
    got = helpers(r"""
const item = { id: "ops#12", url: "https://example.com/things/12" };
const row = (m) => chatBackRow(m, Date.now()).kids[0].kids[0].kids.map((k) => [k.cls, k.text]);
console.log(JSON.stringify([
  row({ text: "ops#12 report on the parser", item: { ...item, named: true }, at: 1 }),
  row({ text: "report on the parser", item, at: 1 }),
]));
""")
    named, unnamed = got
    assert named == [["wait-link", "ops#12 report on the parser"]]    # no label: the text says it; the whole text is still the link, and is not cut
    assert unnamed == [["wait-id", "ops#12"], ["wait-link", "report on the parser"]]   # the label as given, once


HOME = "ops"
OTHER = "pier"
OLD = "board" + "#"   # the older id form, built so no item id sits in this public file


def page(base, n):
    return base + "/it" + "ems/" + str(n)


@pytest.mark.parametrize("text,item,named", [
    (HOME + "#12 report", HOME + "#12", True),
    ("report (" + HOME + "#12)", HOME + "#12", True),
    ("report [" + OTHER + "#7] now", OTHER + "#7", True),
    (OLD + "12 report", HOME + "#12", True),            # the older form of the same number on the home board
    ("report " + HOME + "#12", OLD + "12", True),       # a stored older id, the text names it in the new form
    ("report " + HOME + "#12", "12", True),             # a stored bare number is the home board's
    (OTHER + "#12 report", HOME + "#12", False),        # same number, another board
    (OLD + "12 report", OTHER + "#12", False),          # the older form is the home board's only
    (HOME + "#123 report", HOME + "#12", False),        # another number that starts the same
    ("report x" + HOME + "#12", HOME + "#12", False),   # part of a longer word
    ("report on the parser", HOME + "#12", False),
    ("(" + HOME + "#7) for " + HOME + "#12", HOME + "#12", True),
])
def test_names_item_is_the_same_board_and_number_with_the_older_form_the_home_boards(monkeypatch, text, item, named):
    from sala_web.chatpage import names_item
    monkeypatch.setenv("SALA_WEB_HOME_BOARD", HOME)
    assert names_item(text, item) is named


def test_the_strip_row_carries_the_id_as_given_once_and_links_to_its_own_board(monkeypatch, tmp_path):
    """`--item ops#N` shows ops#N (not board#N), links the home board's page; `pier#N` links the other board's; the id is dropped when the text names it."""
    from sala_web.chatpage import on_it
    monkeypatch.setenv("SALA_WEB_HOME_BOARD", HOME)
    boards = tmp_path / "boards.toml"
    boards.write_text('[boards.pier]\nurl = "https://dev.example.test"\nweb = "https://dev-web.example.test"\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    lines = [{"text": HOME + "#12 report", "at": 1, "item": HOME + "#12"},
             {"text": "check the parser", "at": 2, "item": HOME + "#12"},
             {"text": "dev work", "at": 3, "item": OTHER + "#7"},
             {"text": OTHER + "#7 dev work", "at": 4, "item": OTHER + "#7"},
             {"text": "older row", "at": 5, "item": OLD + "12"}]
    got = [x["item"] for x in on_it(lines, {}, None, "https://web.example.test")]
    assert got == [
        {"id": HOME + "#12", "url": page("https://web.example.test", 12), "named": True},
        {"id": HOME + "#12", "url": page("https://web.example.test", 12)},
        {"id": OTHER + "#7", "url": page("https://dev-web.example.test", 7), "ref": OTHER + "#7"},
        {"id": OTHER + "#7", "url": page("https://dev-web.example.test", 7), "ref": OTHER + "#7", "named": True},
        {"id": OLD + "12", "url": page("https://web.example.test", 12)},
    ]
    assert on_it([lines[0]], {}, None, "")[0]["text"] == lines[0]["text"]   # the text is never changed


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
@pytest.mark.parametrize("lang,working,ready,waiting", [("en", "Working", "Reply ready", "Waiting"), ("ko", cp(0xC791, 0xC5C5, 0x20, 0xC911), cp(0xB2F5, 0xBCC0, 0x20, 0xC900, 0xBE44, 0xB428), cp(0xB300, 0xAE30, 0x20, 0xC911))])
def test_an_open_line_says_working_until_it_is_marked_ready_and_a_ready_row_is_a_button(lang, working, ready, waiting):
    got = helpers(r"""
const label = (r) => r.kids[0].kids.filter((k) => k.cls.startsWith("back-state")).map((k) => [k.cls, k.text]);
const plain = chatBackRow({ text: "t", at: 1 }, 2000);
const marked = chatBackRow({ text: "t", at: 1, ready: 5 }, 2000);
const bad = ["x", 0, -3, 1.5, null, true].map((v) => chatBackRow({ text: "t", at: 1, ready: v }, 2000)).map(label);
const tapped = chatBackRow({ text: "t", at: 1, ready: 5, tapped: true }, 2000), working = chatBackRow({ text: "t", at: 1, tapped: true }, 2000);
console.log(JSON.stringify([label(plain), plain.attrs, plain.cls, label(marked), marked.attrs, marked.cls, bad, label(tapped), tapped.attrs, tapped.cls, label(working), working.cls]));
""", lang)
    assert got[0] == [["back-state working", working]] and got[1] == {} and got[2] == "wait-row back-row"
    assert got[3] == [["back-state ready", ready]] and got[4] == {"role": "button", "tabindex": "0"} and got[5] == "wait-row back-row ready"
    assert all(b == [["back-state working", working]] for b in got[6])           # anything but a positive whole number of seconds is not ready
    assert got[7:10] == [[["back-state tapped", waiting]], {}, "wait-row back-row tapped"], "a ready row whose turn waits says Waiting, is no button and is not gray"
    assert got[10:] == [[["back-state working", working]], "wait-row back-row"], "`tapped` on a line that is not ready changes nothing"


@needs_node
@pytest.mark.parametrize("lang,words", [("en", {"working": "Working", "arrived": "Arrived", "stuck": "Stuck", "answered": "Answered"}),
                                        ("ko", {"working": cp(0xC791, 0xC5C5, 0x20, 0xC911), "arrived": cp(0xB3C4, 0xCC29, 0xD568), "stuck": cp(0xB9C9, 0xD798), "answered": cp(0xB2F5, 0xBCC0, 0xB428)})])
def test_a_computed_row_says_working_arrived_stuck_or_answered_and_is_never_a_button(lang, words):
    got = helpers(r"""
const label = (r) => r.kids[0].kids.filter((k) => k.cls.startsWith("back-state")).map((k) => [k.cls, k.text]);
const rows = ["open", "working", "arrived", "stuck", "closed", "unknown"].map((state) => chatBackRow({ text: "t", at: 1, state, why: "" }, 2000));
const old = chatBackRow({ text: "t", at: 1 }, 1000 * 3600 * 30), closed = chatBackRow({ text: "t", at: 1, state: "closed" }, 1000 * 3600 * 30);
console.log(JSON.stringify([rows.map(label), rows.map((r) => r.attrs), rows.map((r) => r.cls), old.cls, closed.cls]));
""", lang)
    w = words
    assert got[0] == [[["back-state working", w["working"]]], [["back-state working", w["working"]]], [["back-state arrived", w["arrived"]]],
                      [["back-state stuck", w["stuck"]]], [["back-state answered", w["answered"]]], [["back-state working", w["working"]]]]
    assert got[1] == [{}] * 6, "no computed row is pressable"
    assert got[2] == ["wait-row back-row"] * 6
    assert "red" in got[3] and "red" not in got[4], "a computed answered line is never late, a stored old line still is"


@needs_node
def test_the_old_reveal_has_no_helpers_left_in_the_page():
    got = helpers(r"""
console.log(JSON.stringify([typeof chatBackShow, typeof releaseReply, typeof chatReleased, typeof logReadyTap, typeof chatThreadAgain, "boot" in chatView, "rel" in chatView, typeof tapReady]));
""")
    assert got == ["undefined"] * 5 + [False, False, "function"]


@needs_node
def test_a_press_on_a_ready_row_sends_one_new_turn_naming_the_line_the_keys_do_the_same_a_link_does_not_a_working_row_and_a_tapped_row_do_nothing():
    got = helpers(r"""
const sent = [], marks = [];
globalThis.pendingSeq = 0;
globalThis.state = { pending: [] };
globalThis.$ = () => null;
globalThis.redrawPending = (p) => { p.node = {}; };
globalThis.placeBubble = () => {};
globalThis.pinToBottom = () => {};
globalThis.loadChatMarks = () => marks.push(1);
const dropped = [];
globalThis.dropPending = (p) => dropped.push(p.cid);
let failNext = false;
globalThis.SalaWaiting = { readyTapText: (line, when) => "TURN|" + when + "|" + line, newCid: () => "cid-" + (sent.length + 1),
  post: async (p) => { sent.push(p); if (failNext) p.status = "failed"; } };
chatView.confirming = new Set(); chatView.ui = { waitNote: { textContent: "" }, onitNote: { textContent: "" } };
const row = chatBackRow({ text: "t", at: 1, ready: 5 }, 2000), work = chatBackRow({ text: "t", at: 1 }, 2000), tapped = chatBackRow({ text: "t", at: 1, ready: 5, tapped: true }, 2000);
const link = { closest: (s) => (s === "a, button" ? {} : null) }, plainKid = { closest: () => null };
const fire = (r, t, e) => (r.listeners[t] || []).forEach((f) => f(e));
const settle = () => new Promise((r) => setImmediate(r));
(async () => {
  const out = {};
  fire(row, "click", { target: plainKid }); await settle(); out.click = sent.length;
  fire(row, "click", { target: link }); await settle(); out.link = sent.length;
  let prevented = 0;
  fire(row, "keydown", { target: row, key: "Enter", preventDefault() { prevented++; } }); await settle(); out.enter = sent.length;
  fire(row, "keydown", { target: row, key: " ", preventDefault() { prevented++; } }); await settle(); out.space = sent.length;
  fire(row, "keydown", { target: link, key: "Enter", preventDefault() { prevented++; } }); fire(row, "keydown", { target: row, key: "a", preventDefault() { prevented++; } }); await settle(); out.other = sent.length;
  out.prevented = prevented;
  out.working = (work.listeners.click || []).length + (work.listeners.keydown || []).length;
  out.tapped = (tapped.listeners.click || []).length + (tapped.listeners.keydown || []).length;
  failNext = true; fire(row, "click", { target: plainKid }); await settle(); out.failed = [sent.length, chatView.ui.onitNote.textContent, marks.length, chatView.confirming.size];
  out.dropped = dropped;
  console.log(JSON.stringify([sent.map((p) => [p.session, p.text, p.status, p.ob, p.images.length, p.cid, p.reply]), out, state.pending.length]));
})();
""")
    sent, out, pending = got
    assert sent[0][1].split("|")[1].endswith("KST") and sent[0][1].endswith("|t"), "the turn names the line and the time it became ready, in the page's zone"
    # one bubble of the owner's own through the outbox: the chat session, `ob`, no image, and the row's line, its time and its ready time as the reference
    assert [p[0] for p in sent] == ["chat-test-ada"] * 4 and all(p[3] is True and p[4] == 0 for p in sent)
    assert [p[5] for p in sent[:3]] == ["cid-1", "cid-2", "cid-3"] and all(p[6] == {"text": "t", "at": 1, "ready": 5} for p in sent)
    assert [p[2] for p in sent] == ["sending", "sending", "sending", "failed"]
    # a link inside the row keeps its own press; keys other than Enter and Space do nothing; a working row has only the long press's own click guard; a tapped row has no press at all
    assert out == {"click": 1, "link": 1, "enter": 2, "space": 3, "other": 3, "prevented": 2, "working": 1, "tapped": 1,
                   "failed": [4, "Could not send the question. The list was read again.", 4, 0], "dropped": ["cid-4"]}
    assert pending == 4


@needs_node
def test_a_second_tap_while_the_first_one_is_on_its_way_sends_nothing_and_a_tapped_row_is_waiting_not_pressable_and_never_gray():
    got = helpers(r"""
const sent = [];
globalThis.pendingSeq = 0; globalThis.state = { pending: [] }; globalThis.$ = () => null;
globalThis.redrawPending = (p) => { p.node = {}; }; globalThis.placeBubble = () => {}; globalThis.pinToBottom = () => {}; globalThis.loadChatMarks = () => {};
let release;
globalThis.SalaWaiting = { readyTapText: (l, w) => w + l, newCid: () => "c", post: (p) => { sent.push(p); return new Promise((r) => { release = r; }); } };
chatView.confirming = new Set(); chatView.ui = { waitNote: { textContent: "" }, onitNote: { textContent: "" } };
const m = { text: "t", at: 1, ready: 5 };
const row = chatBackRow(m, 2000);
const tapped = chatBackRow({ ...m, tapped: true }, 2000);
const state_of = (r) => r.kids[0].kids.filter((k) => k.cls.startsWith("back-state")).map((k) => [k.cls, k.text]);
const click = () => row.listeners.click.forEach((f) => f({ target: { closest: () => null } }));
(async () => {
  click(); click(); await new Promise((r) => setImmediate(r));
  const during = sent.length;
  release(); await new Promise((r) => setImmediate(r));
  click(); await new Promise((r) => setImmediate(r));
  console.log(JSON.stringify([during, sent.length, tapped.cls, tapped.attrs, state_of(tapped), (tapped.kids[0].kids.find((k) => k.cls === "back-undo") || null)]));
})();
""")
    assert got[:2] == [1, 2], "one tap at a time; once it is through, the next tap is a new one"
    assert got[2] == "wait-row back-row tapped" and got[3] == {} and got[4] == [["back-state tapped", "Waiting"]] and got[5] is None, "no gray class, no Undo button, no role"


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
