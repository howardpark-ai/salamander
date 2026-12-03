"""The owner's side of a done motion line: a done line stays on the list until the owner confirms it (MO.confirm, POST /api/chat/motion/confirm),
its result link is the given link or the first reply at or after its done time (chatpage.reply_pos, the `mine` list of GET /api/chat). A reply found is kept
and a miss reads only what the transcript gained since; the link `motion done --link` takes is one that lands somewhere (the CLI's rule and the page's, held
to the anchors static/address.js reads, under node when it is there).

All names are invented. Nothing here reaches the network: the app runs on 127.0.0.1 (conftest's served fixture) and the transcript is written by the test.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import NAME, SID, transcript_file
from sala_web import chatpage as CP
from sala_web import config as CF
from sala_web import motion as MO
from test_addresses import run_node


def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def reply_line(uuid: str, ms: int) -> str:
    return json.dumps({"type": "assistant", "uuid": uuid, "timestamp": iso(ms),
                       "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "done"}]}}) + "\n"


def filler_line(uuid: str, ms: int) -> str:
    return json.dumps({"type": "user", "uuid": uuid, "timestamp": iso(ms), "origin": {"kind": "human"}, "promptSource": "typed",
                       "message": {"role": "user", "content": "x" * 150}}) + "\n"


def write_motion(root, session, rows) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{session}.json").write_text(json.dumps({"v": 1, "lines": rows}))


# ---------- confirm (the one write of the owner's side) ----------

def test_confirm_removes_only_the_done_line_it_is_given(tmp_path):
    write_motion(tmp_path, "chat-a", [{"text": "a", "at": 5, "done": 7}, {"text": "b", "at": 6}])
    assert MO.confirm(tmp_path, "chat-a", "b", 6) == "unknown"          # not done: nothing to confirm
    assert MO.confirm(tmp_path, "chat-a", "a", 4) == "unknown"          # the wrong time is not that line
    assert MO.confirm(tmp_path, "chat-a", "zz", 5) == "unknown"         # no such line
    assert MO.confirm(tmp_path, "../x", "a", 5) == "unknown"            # a name that is not a session name
    assert MO.confirm(tmp_path, "chat-none", "a", 5) == "unknown"       # no file
    assert MO.confirm(tmp_path, "chat-a", "a", 5) == "ok"
    assert json.loads((tmp_path / "chat-a.json").read_text()) == {"v": 1, "lines": [{"text": "b", "at": 6}]}


def test_confirm_leaves_one_line_in_motion_log_beside_the_motion_folder(tmp_path):
    root = tmp_path / "state" / "motion"
    write_motion(root, "chat-a", [{"text": "a " + "x" * 200, "at": 5, "done": 7, "item": "demo#3"}])
    assert MO.confirm(root, "chat-a", "a " + "x" * 200, 5) == "ok"
    assert MO.confirm(root, "chat-a", "a " + "x" * 200, 5) == "unknown"          # a refusal leaves no line
    rows = [ln.split("\t") for ln in (tmp_path / "state" / "motion.log").read_text().splitlines()]
    assert len(rows) == 1 and not (root / "motion.log").exists()
    when, action, session, item, text, who = rows[0]
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d", when)
    assert (action, session, item, who) == ("confirm", "chat-a", "demo#3", "web") and text == ("a " + "x" * 200)[:120]


def test_motion_log_is_private_and_a_newline_in_the_text_makes_no_second_line(tmp_path):
    root = tmp_path / "state" / "motion"
    text = "one\n2026-01-01T00:00:00+00:00\tconfirm\tx"
    write_motion(root, "chat-a", [{"text": text, "at": 5, "done": 7}])
    assert MO.confirm(root, "chat-a", text, 5) == "ok"
    log = tmp_path / "state" / "motion.log"
    assert oct(log.stat().st_mode & 0o777) == "0o600"
    lines = log.read_text().splitlines()
    assert len(lines) == 1 and len(lines[0].split("\t")) == 6


def test_an_escape_code_or_c1_character_in_the_text_is_folded_to_a_space(tmp_path):
    root = tmp_path / "state" / "motion"
    text = "red\x1b[31m text\x9b end\x00"
    write_motion(root, "chat-a", [{"text": text, "at": 5, "done": 7}])
    assert MO.confirm(root, "chat-a", text, 5) == "ok"
    raw = (tmp_path / "state" / "motion.log").read_bytes()
    assert b"\x1b" not in raw and b"\x00" not in raw
    lines = raw.decode().splitlines()
    assert len(lines) == 1 and len(lines[0].split("\t")) == 6
    assert lines[0].split("\t")[4] == "red [31m text end"


def test_a_motion_log_that_cannot_be_written_does_not_fail_the_confirm(tmp_path):
    root = tmp_path / "state" / "motion"
    write_motion(root, "chat-a", [{"text": "a", "at": 5, "done": 7}])
    (tmp_path / "state" / "motion.log").mkdir()
    assert MO.confirm(root, "chat-a", "a", 5) == "ok"
    assert MO.read_lines(root, "chat-a") == []


def test_motion_log_past_1_mb_is_moved_to_a_second_file(tmp_path):
    root = tmp_path / "state" / "motion"
    write_motion(root, "chat-a", [{"text": "a", "at": 5, "done": 7}])
    log = tmp_path / "state" / "motion.log"
    log.write_bytes(b"a" * (1024 * 1024 + 1))
    assert MO.confirm(root, "chat-a", "a", 5) == "ok"
    assert (tmp_path / "state" / "motion.log.1").stat().st_size == 1024 * 1024 + 1 and len(log.read_text().splitlines()) == 1


def test_a_line_confirmed_twice_is_a_clean_refusal(tmp_path):
    write_motion(tmp_path, "chat-a", [{"text": "a", "at": 5, "done": 7}])
    assert MO.confirm(tmp_path, "chat-a", "a", 5) == "ok"
    assert MO.confirm(tmp_path, "chat-a", "a", 5) == "unknown"


def test_confirm_keeps_the_item_closed_mark_of_the_lines_it_leaves(tmp_path):
    # `sala motion notify` marks a line it told ("told": the item id); the owner's confirm rewrites the file and must not drop the mark, or the notice would be sent again
    write_motion(tmp_path, "chat-a", [{"text": "a", "at": 5, "done": 7}, {"text": "b", "at": 6, "item": "demo#3", "told": "demo#3"}])
    assert MO.confirm(tmp_path, "chat-a", "a", 5) == "ok"
    assert json.loads((tmp_path / "chat-a.json").read_text())["lines"] == [{"text": "b", "at": 6, "item": "demo#3", "told": "demo#3"}]
    assert MO.read_lines(tmp_path, "chat-a") == [{"text": "b", "at": 6, "item": "demo#3"}]    # the page's reader ignores the mark


def test_confirm_keeps_the_stale_reminder_mark_of_the_lines_it_leaves(tmp_path):
    # `sala motion notify` marks a line it reminded ("nudged": epoch seconds); the owner's confirm rewrites the file and must not drop the mark, or the reminder would be sent again at once
    write_motion(tmp_path, "chat-a", [{"text": "a", "at": 5, "done": 7}, {"text": "b", "at": 6, "nudged": 1800000000}])
    assert MO.confirm(tmp_path, "chat-a", "a", 5) == "ok"
    assert json.loads((tmp_path / "chat-a.json").read_text())["lines"] == [{"text": "b", "at": 6, "nudged": 1800000000}]
    assert MO.read_lines(tmp_path, "chat-a") == [{"text": "b", "at": 6}]    # the page's reader ignores the mark


# ---------- reply_pos (the first reply at or after a done time, by a backward scan) ----------

def test_reply_pos_is_the_first_reply_at_or_after_the_done_time(tmp_path):
    t0 = 1_800_000_000_000
    path = tmp_path / "t.jsonl"
    first = filler_line("u1", t0)
    a1 = reply_line("a1", t0 + 1_000)
    a2 = reply_line("a2", t0 + 5_000)
    path.write_text(first + a1 + a2)
    got = CP.reply_pos(path, t0 + 2_000, False, {})
    assert got == (len((first + a1).encode()), "a2")
    assert CP.reply_pos(path, t0 + 9_000, False, {}) is None           # no reply yet at or after it


def test_reply_pos_reads_back_far_enough_for_a_reply_further_up(tmp_path, monkeypatch):
    monkeypatch.setattr(CP, "REPLY_WINDOW_FIRST", 256)                 # force the doubling
    t0 = 1_800_000_000_000
    path = tmp_path / "t.jsonl"
    body = reply_line("early", t0 + 10_000) + "".join(filler_line(f"u{i}", t0 + 20_000 + i) for i in range(200)) + reply_line("late", t0 + 150_000)
    path.write_text(body)
    got = CP.reply_pos(path, t0 + 100_000, False, {})
    assert got is not None and got[1] == "late"
    assert CP.reply_pos(path, t0 + 5_000, False, {})[1] == "early"    # older than the whole window: found at the start


@pytest.fixture
def reads(monkeypatch):
    """What reply_pos reads of a transcript: one [path, offset it sought to, bytes it got] per open."""
    seen: list[list] = []

    class Counted:
        def __init__(self, path, mode):
            self.f, self.row = open(path, mode), [str(path), 0, 0]
            seen.append(self.row)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.f.close()

        def seek(self, at):
            self.row[1] = at
            return self.f.seek(at)

        def read(self, n=-1):
            got = self.f.read(n)
            self.row[2] += len(got)
            return got

        def __iter__(self):
            for line in self.f:
                self.row[2] += len(line)
                yield line

    monkeypatch.setattr(CP, "open", Counted, raising=False)    # chatpage's own `open` only
    return seen


def append(path, text: str) -> None:
    with path.open("a") as f:
        f.write(text)


T0 = 1_800_000_000_000


def test_reply_pos_keeps_a_reply_it_found_while_the_transcript_grows(tmp_path, reads):
    path = tmp_path / "t.jsonl"
    path.write_text(reply_line("a1", T0 + 1_000))
    cache: dict = {}
    first = CP.reply_pos(path, T0, False, cache)
    assert first == (0, "a1") and len(reads) == 1
    for i in range(3):
        append(path, reply_line(f"later{i}", T0 + 2_000 + i))
        assert CP.reply_pos(path, T0, False, cache) == first
    assert CP.reply_pos(path, T0, False, cache) == first
    assert len(reads) == 1 and len(cache) == 1


def test_reply_pos_after_a_miss_reads_only_what_was_appended(tmp_path, reads):
    path = tmp_path / "t.jsonl"
    body = "".join(filler_line(f"u{i}", T0 - 1_000 + i) for i in range(20))
    path.write_text(body)
    cache: dict = {}
    assert CP.reply_pos(path, T0, False, cache) is None and reads == [[str(path), 0, len(body)]]
    assert CP.reply_pos(path, T0, False, cache) is None and len(reads) == 1              # nothing new: nothing read
    more = filler_line("u-new", T0 + 1_000)
    append(path, more)
    assert CP.reply_pos(path, T0, False, cache) is None and reads[1:] == [[str(path), len(body), len(more)]]
    reply = reply_line("a1", T0 + 2_000)
    append(path, reply[:40])                                                             # a line still being written
    at = len(body) + len(more)
    assert CP.reply_pos(path, T0, False, cache) is None and reads[2] == [str(path), at, 40]
    assert CP.reply_pos(path, T0, False, cache) is None and len(reads) == 3
    append(path, reply[40:])
    assert CP.reply_pos(path, T0, False, cache) == (at, "a1") and reads[3] == [str(path), at, len(reply)]


def test_reply_pos_takes_the_first_of_the_appended_replies_and_not_one_before_the_done_time(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text(filler_line("u1", T0 - 1_000))
    cache: dict = {}
    assert CP.reply_pos(path, T0, False, cache) is None
    append(path, reply_line("old", T0 - 500) + reply_line("a1", T0 + 1) + reply_line("a2", T0 + 2))
    got = CP.reply_pos(path, T0, False, cache)
    assert got is not None and got[1] == "a1" and got == CP.reply_pos(path, T0, False, {})


@pytest.mark.parametrize("how", ["shrunk", "replaced"])
def test_reply_pos_looks_afresh_at_a_transcript_that_shrank_or_was_replaced(tmp_path, how):
    path = tmp_path / "t.jsonl"
    path.write_text(filler_line("u1", T0 - 1_000) + reply_line("a1", T0 + 1_000))
    cache: dict = {}
    assert CP.reply_pos(path, T0, False, cache)[1] == "a1"
    if how == "shrunk":
        path.write_text(reply_line("b1", T0 + 3_000))
    else:   # another file under the same name, and a longer one
        other = tmp_path / "new.jsonl"
        other.write_text("".join(filler_line(f"n{i}", T0 - 100 + i) for i in range(9)) + reply_line("b1", T0 + 3_000))
        assert other.stat().st_size > path.stat().st_size
        os.replace(other, path)
    got = CP.reply_pos(path, T0, False, cache)
    assert got is not None and got[1] == "b1" and got == CP.reply_pos(path, T0, False, {})


def test_reply_pos_never_links_a_later_reply_when_the_first_is_out_of_reach(tmp_path, reads, monkeypatch):
    monkeypatch.setattr(CP, "REPLY_WINDOW_FIRST", 256)
    monkeypatch.setattr(CP, "REPLY_WINDOW_MAX", 512)
    path = tmp_path / "t.jsonl"
    path.write_text(reply_line("first", T0 + 1_000) + "".join(filler_line(f"u{i}", T0 + 2_000 + i) for i in range(10)))
    cache: dict = {}
    assert CP.reply_pos(path, T0, False, cache) is None
    looked = len(reads)
    append(path, reply_line("later", T0 + 9_000))
    assert CP.reply_pos(path, T0, False, cache) is None and len(reads) == looked


def test_reply_pos_records_nothing_when_the_read_fails(tmp_path, monkeypatch):
    path = tmp_path / "t.jsonl"
    path.write_text(reply_line("a1", T0 + 1_000))
    cache: dict = {}

    def refuse(*args):
        raise OSError("no")

    monkeypatch.setattr(CP, "open", refuse, raising=False)
    assert CP.reply_pos(path, T0, False, cache) is None and cache == {}
    monkeypatch.delattr(CP, "open")
    assert CP.reply_pos(path, T0, False, cache) == (0, "a1")


# ---------- the link `motion done --link` takes: the CLI's rule (lib/motion.py) and the page's reader (motion.py) ----------

spec = importlib.util.spec_from_file_location("sala_lib_motion", Path(__file__).resolve().parents[2] / "lib" / "motion.py")
CLI = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CLI)

ANCHORS = ["#s=chat-a", "#s=a%2Fb", "#lane=subscription-1", "#sessions", "#schedules", "#machines", "#usage", "#new", "#search", "#search?q=zebra&hours=24",
           "#side=", "#side=from:chat-a", "#side=item%2338"]
WEB = "https://board.example.invalid"   # the board's web address as the setting SALA_STACKSHOT_WEB gives it (a made-up host)
TAKEN = ANCHORS + ["https://example.com/r", "https://example.com/r#nope", "/", "/mockup/4", "/s/chat-a#x",
                       "https://board.example.invalid/board/items/42", "https://board.example.invalid/board/canvas/17", WEB + "/items/43",
                       "https://board.example.invalid/canvas/9/", "https://example.com/board/item/1", "https://notboard.example.invalid/board/item/1", "/board/item/42"]
REFUSED = ["#", "#nope", "#s=", "#lane=", "#lane=a&b", "#session", "#sessions2", "#searching", "#side", "#new?x", "s=chat-a", "mockup/4", "//example.com/x",
           "/\\example.com/x", "http://example.com/r", "javascript:alert", "#s=a b", "https://", "", "/" + "x" * 500,
           "https://board.example.invalid/board/item/42", "https://board.example.invalid/board/canvas/abc", "https://board.example.invalid/items/",
           "https://board.example.invalid/board/items/42/../x", "https://board.example.invalid", "https://board.example.invalid/", "https://BOARD.example.invalid/board",
           "https://board.example.invalid/board/items/42?x=1", "https://board.example.invalid/board/items/42#top", "https://board.example.invalid/../items/1"]


SETTINGS = [None, "", "SALA_CHAT_SESSION=chat-a\n", 'export SALA_CHAT_SESSION="chat-a"   # note\n', "  SALA_CHAT_SESSION='chat-a'\n",
            "SALA_CHAT_SESSION=chat-a # note\n", "SALA_CHAT_SESSION=old\nSALA_CHAT_SESSION=chat-a\n", "SALA_CHAT_SESSION=chat-a\nSALA_CHAT_SESSION=\n",
            "#SALA_CHAT_SESSION=chat-a\n", ': "${SALA_CHAT_SESSION:=chat-a}"\n', "SALA_CHAT_SESSION=two words\n", "SALA_CHAT_SESSION=$HOME\n",
            "SALA_CHAT_SESSION=~\n", 'SALA_CHAT_SESSION="chat-a\n']


@pytest.mark.parametrize("env", [None, "", "chat-env", " chat-env ", "no good"])
@pytest.mark.parametrize("config", SETTINGS)
def test_the_cli_and_the_page_name_the_same_chat_session(tmp_path, monkeypatch, env, config):
    path = tmp_path / "config"
    if config is not None:
        path.write_text(config)
    monkeypatch.setenv("SALA_CONFIG", str(path))
    if env is None:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    else:
        monkeypatch.setenv("SALA_CHAT_SESSION", env)
    assert CLI.chat_session() == CF.chat_session()


def test_no_line_the_cli_keeps_holds_what_a_reply_is_refused_for():
    for code in [*range(0x20), *range(0x7F, 0xA0)]:
        kept = CLI.clean_text(f"a{chr(code)}b")
        assert kept in ("ab", "a b") and not re.search(r"[\x00-\x1f\x7f-\x9f]", kept), (code, kept)


@pytest.mark.parametrize("link", TAKEN)
def test_a_link_that_lands_somewhere_is_taken_by_both(link, monkeypatch):
    monkeypatch.setenv("SALA_STACKSHOT_WEB", WEB)
    assert CLI.link_ok(link) and MO._link_ok(link, WEB)


@pytest.mark.parametrize("link", REFUSED)
def test_a_link_that_lands_nowhere_is_refused_by_both(link, monkeypatch):
    monkeypatch.setenv("SALA_STACKSHOT_WEB", WEB)
    assert not CLI.link_ok(link) and not MO._link_ok(link, WEB)


@pytest.mark.parametrize("web", ["", "not an address", "http://board.example.invalid", "https://other.example.invalid/x"])
def test_with_no_board_host_set_no_address_is_held_to_the_board_forms(web, monkeypatch):
    monkeypatch.setenv("SALA_STACKSHOT_WEB", web)
    link = "https://board.example.invalid/board/item/42"   # refused above, where the board's host is set
    assert CLI.link_ok(link) and MO._link_ok(link, web)


def test_the_page_marks_a_done_line_that_links_an_item_on_the_board_host():
    assert MO.board_item(WEB + "/board/items/42", WEB) == "42" and MO.board_item(WEB + "/items/43/", WEB + "/") == "43"
    for link in (WEB + "/board/items/42?x=1", "https://example.com/item/9", "/items/9", None):
        assert MO.board_item(link, WEB) is None
    assert MO.board_item(WEB + "/items/9", "") is None


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_every_anchor_that_is_taken_is_a_view_the_page_reads():
    got = run_node(f"""const page = load("https://sala.example.test/");
      console.log(JSON.stringify({json.dumps(ANCHORS + ["#nope", "#"])}.map((v) => page.A.path(v))));""")
    assert all(isinstance(p, str) and p for p in got[:-2]) and got[-2:] == [None, None], got


def test_a_stored_anchor_that_names_no_view_is_dropped_on_read(tmp_path):
    write_motion(tmp_path, "chat-a", [{"text": "a", "at": 5, "done": 7, "link": "#nope"}, {"text": "b", "at": 6, "done": 7, "link": "#usage"}])
    assert [r.get("link") for r in MO.read_lines(tmp_path, "chat-a")] == [None, "#usage"]
    assert [r.get("link") for r in CLI.load(str(tmp_path / "chat-a.json"))] == [None, "#usage"]


# ---------- the route: POST /api/chat/motion/confirm ----------

def post(url: str, body: bytes, headers: dict) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


JSON = {"Content-Type": "application/json"}


@pytest.fixture
def chat_on(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return served


def test_confirm_route_refusals_and_the_one_clear(chat_on):
    base = chat_on["url"] + "/api/chat/motion/confirm"
    root = chat_on["settings"].motion_dir
    write_motion(root, NAME, [{"text": "drawing slide 4", "at": 100, "done": 200}])
    good = json.dumps({"text": "drawing slide 4", "at": 100}).encode()
    status, _ = post(base, good, {"Content-Type": "application/json", "Origin": "http://evil.example"})
    assert status == 403
    status, _ = post(base, good, {"Content-Type": "text/plain"})
    assert status == 415
    status, _ = post(base, b"{not json", JSON)
    assert status == 400
    status, _ = post(base, json.dumps({"text": "x" * 5000, "at": 100}).encode(), JSON)
    assert status == 413
    status, _ = post(base, json.dumps({"text": "a", "at": True}).encode(), JSON)
    assert status == 400
    status, _ = post(base, json.dumps({"text": "nothing", "at": 100}).encode(), JSON)
    assert status == 409
    status, body = post(base, good, JSON)
    assert status == 200 and json.loads(body) == {"ok": True}
    status, _ = post(base, good, JSON)                                   # confirmed twice: a clean refusal
    assert status == 409


def test_a_done_line_is_on_mine_with_the_reply_it_links_to(chat_on):
    now_s = int(time.time())                  # motion.py's times are epoch seconds; the transcript's are written in ms below
    write_motion(chat_on["settings"].motion_dir, NAME, [
        {"text": "drawing slide 4", "at": now_s - 600, "done": now_s - 300},
        {"text": "open line", "at": now_s - 60},
        {"text": "with a link", "at": now_s - 600, "done": now_s - 300, "link": "/mockup/4"},
    ])
    transcript_file(chat_on).write_text(reply_line("a-late", (now_s - 100) * 1000))
    with urllib.request.urlopen(chat_on["url"] + "/api/chat", timeout=20) as r:
        d = json.loads(r.read())
    assert [m["text"] for m in d["motion"]] == ["open line"]
    by = {m["text"]: m for m in d["mine"]}
    assert by["drawing slide 4"]["jump"]["uuid"] == "a-late"
    assert by["drawing slide 4"]["jump"]["session"] == SID
    assert "jump" not in by["with a link"] and by["with a link"]["link"] == "/mockup/4"


def test_the_replies_found_outlive_the_polls_of_a_growing_transcript(chat_on, monkeypatch):
    # eight done lines are more entries than the transcript counts keep: the counts being emptied must not take them along
    now_s = int(time.time())
    write_motion(chat_on["settings"].motion_dir, NAME, [{"text": f"line {i}", "at": now_s - 600, "done": now_s - 300 + i} for i in range(8)])
    transcript_file(chat_on).write_text(reply_line("a-late", (now_s - 100) * 1000))
    looked: list = []
    real = CP._reply_back
    monkeypatch.setattr(CP, "_reply_back", lambda *args: looked.append(args[2]) or real(*args))
    for i in range(12):
        append(transcript_file(chat_on), filler_line(f"more{i}", now_s * 1000))
        with urllib.request.urlopen(chat_on["url"] + "/api/chat", timeout=20) as r:
            d = json.loads(r.read())
        assert [m["jump"]["uuid"] for m in d["mine"]] == ["a-late"] * 8
    assert len(looked) == 8, "one first look for each done line, however often the transcript grew"


def test_a_ready_open_line_carries_ready_and_no_jump_to_a_reply(chat_on):
    # `sala motion ready`: the line stays open (it is in `motion`, not `mine`) and carries the ready time; no answer is written ahead, so a ready line links to no reply (a tap sends a turn)
    now_s = int(time.time())
    write_motion(chat_on["settings"].motion_dir, NAME, [
        {"text": "ready line", "at": now_s - 600, "ready": now_s - 300},
        {"text": "open line", "at": now_s - 60},
        {"text": "done line", "at": now_s - 600, "done": now_s - 300},
    ])
    transcript_file(chat_on).write_text(reply_line("a-late", (now_s - 100) * 1000))
    with urllib.request.urlopen(chat_on["url"] + "/api/chat", timeout=20) as r:
        d = json.loads(r.read())
    by = {m["text"]: m for m in d["motion"]}
    assert set(by) == {"ready line", "open line"}
    assert by["ready line"]["ready"] == now_s - 300
    assert "jump" not in by["ready line"] and "released" not in by["ready line"] and "tapped" not in by["ready line"]
    assert "ready" not in by["open line"] and "jump" not in by["open line"]
    assert [m["text"] for m in d["mine"]] == ["done line"] and "ready" not in d["mine"][0]
    assert d["mine"][0]["jump"]["uuid"] == "a-late"


def test_a_ready_open_line_with_a_reply_before_its_time_has_ready_and_no_jump(chat_on):
    now_s = int(time.time())
    write_motion(chat_on["settings"].motion_dir, NAME, [{"text": "ready line", "at": now_s - 600, "ready": now_s - 30}])
    transcript_file(chat_on).write_text(reply_line("a-early", (now_s - 100) * 1000))
    with urllib.request.urlopen(chat_on["url"] + "/api/chat", timeout=20) as r:
        d = json.loads(r.read())
    assert d["motion"][0]["ready"] == now_s - 30 and "jump" not in d["motion"][0]


def test_the_reader_keeps_ready_on_an_open_line_only_and_drops_a_bad_one(tmp_path):
    write_motion(tmp_path, "chat-a", [
        {"text": "a", "at": 5, "ready": 9},
        {"text": "b", "at": 6, "ready": True},
        {"text": "c", "at": 7, "ready": "9"},
        {"text": "d", "at": 8, "ready": 9, "done": 10},
    ])
    assert MO.read_lines(tmp_path, "chat-a") == [{"text": "a", "at": 5, "ready": 9}, {"text": "b", "at": 6}, {"text": "c", "at": 7}, {"text": "d", "at": 8, "done": 10}]
