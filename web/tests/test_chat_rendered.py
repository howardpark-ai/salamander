"""The delivered log: what the chat view put on a visible screen (chatrendered.py writes it, lib/chatlog.py and `sala chat log` read it).

Held here, with no browser (the page's report is test_chat_rendered_ui.py):
  - the writer: one tab-separated line for each message, never twice for one id (a retry, a reload, a second tab), a fold of tabs, newlines and escape codes, the
    prefix and the hash, the zone's offset in the time, a line only for the session it names, two writers at once lose and double nothing, the 1 MB cap rotates
    and the rotated copy still counts for the dedupe, the file is mode 600;
  - the reader: a missing file, a damaged line, since and until (HH:MM today and ISO), times shown in SALA_TZ, the JSON form, --check by id, id start, text,
    start of a longer text and hash;
  - the route: a good report, the refusals (cross-origin, not JSON, not an object, no items, a bad item, too many items, a body over the cap, a bad id or row,
    no chat session set), and the rate cap.
All names are invented. Each test writes under its own tmp_path, which pytest removes."""

from __future__ import annotations

import importlib.util
import io
import json
import multiprocessing
import os
import urllib.error
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from conftest import NAME
from test_addresses import NODE, needs_node
from sala_web import chatrendered as CR

_spec = importlib.util.spec_from_file_location("chatlog_cli", Path(__file__).resolve().parents[2] / "lib" / "chatlog.py")
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

DUBAI = ZoneInfo("Asia/Dubai")
SEOUL = ZoneInfo("Asia/Seoul")
LOG = "chat-rendered.log"


def item(i: str, text: str = "Hello there", kind: str = "assistant") -> dict:
    return {"id": i, "kind": kind, "text": text}


def lines(root: Path) -> list[list[str]]:
    return [x.split("\t") for x in (root / LOG).read_text().splitlines()]


def run(root: Path, *argv: str, tz: str = "Asia/Seoul", monkeypatch=None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    old = os.environ.get("SALA_TZ")
    os.environ["SALA_TZ"] = tz
    try:
        rc = CLI.main(list(argv), str(root), out, err)
    finally:
        if old is None:
            os.environ.pop("SALA_TZ", None)
        else:
            os.environ["SALA_TZ"] = old
    return rc, out.getvalue(), err.getvalue()


# ---------- the writer ----------

def test_a_message_is_one_line_with_time_session_id_kind_hash_and_prefix(tmp_path):
    t0 = datetime(2026, 12, 4, 18, 35, 10, tzinfo=SEOUL).timestamp()
    assert CR.record(tmp_path, "chat-a", [item("u-1", "  The deck is due\tat noon.\n")], SEOUL, now=t0) == 1
    [row] = lines(tmp_path)
    assert row[:4] == ["2026-12-04T18:35:10+09:00", "chat-a", "u-1", "assistant"]
    assert row[4] == CR.text_hash("The deck is due at noon.") and len(row[4]) == 12
    assert row[5] == "The deck is due at noon."
    assert oct((tmp_path / LOG).stat().st_mode & 0o777) == "0o600"


def test_a_long_text_is_cut_to_the_prefix_and_the_hash_covers_more(tmp_path):
    CR.record(tmp_path, "chat-a", [item("u-1", "word " * 200)], SEOUL)
    [row] = lines(tmp_path)
    assert len(row[5]) <= CR.PREFIX and row[5].startswith("word word")
    assert row[4] == CR.text_hash("word " * 200) != CR.text_hash("word " * 16)


def test_control_characters_never_reach_a_field(tmp_path):
    CR.record(tmp_path, "chat-a", [item("u-1", "a\x1b[31mred\x00\r\nb")], SEOUL)
    raw = (tmp_path / LOG).read_text()
    assert raw.count("\n") == 1 and "\x1b" not in raw and "\x00" not in raw and raw.count("\t") == 5


def test_an_id_is_logged_once_for_a_session_not_twice(tmp_path):
    assert CR.record(tmp_path, "chat-a", [item("u-1"), item("u-2"), item("u-1")], SEOUL) == 2     # twice in one report
    assert CR.record(tmp_path, "chat-a", [item("u-1"), item("u-3")], SEOUL) == 1                  # a reload reports it again
    assert CR.record(tmp_path, "chat-b", [item("u-1")], SEOUL) == 1                               # another session has its own record
    assert [r[2] for r in lines(tmp_path)] == ["u-1", "u-2", "u-3", "u-1"]
    assert CR.record(tmp_path, "chat-a", [item("u-1")], SEOUL) == 0


def test_a_row_is_known_by_its_at_and_its_text(tmp_path):
    items = CR.parse({"items": [{"kind": "row", "at": 1790000000, "text": "drawing slide 4"}]})
    assert isinstance(items, list) and items[0]["id"].startswith("row:1790000000:")
    assert CR.record(tmp_path, "chat-a", items, SEOUL) == 1
    assert CR.record(tmp_path, "chat-a", items, SEOUL) == 0
    again = CR.parse({"items": [{"kind": "row", "at": 1790000001, "text": "drawing slide 4"}]})
    assert CR.record(tmp_path, "chat-a", again, SEOUL) == 1                                       # the same words set again are another row


def test_the_time_carries_the_zones_offset(tmp_path):
    t0 = datetime(2026, 12, 4, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    CR.record(tmp_path, "chat-a", [item("u-1")], DUBAI, now=t0)
    assert lines(tmp_path)[0][0] == "2026-12-04T16:00:00+04:00"
    CR.record(tmp_path, "chat-a", [item("u-2")], None, now=t0)    # no zone: this machine's own, still with an offset
    assert datetime.fromisoformat(lines(tmp_path)[1][0]).utcoffset() is not None


def _writer(root: str, n: int, who: int) -> None:
    for i in range(n):
        CR.record(Path(root), "chat-a", [item(f"w{who}-{i}"), item(f"shared-{i}")], SEOUL)


def test_concurrent_writers_lose_nothing_and_double_nothing(tmp_path):
    ctx = multiprocessing.get_context("fork")
    ps = [ctx.Process(target=_writer, args=(str(tmp_path), 25, w)) for w in range(4)]
    for p in ps:
        p.start()
    for p in ps:
        p.join(60)
        assert p.exitcode == 0
    ids = [r[2] for r in lines(tmp_path)]
    assert len(ids) == len(set(ids)) == 4 * 25 + 25
    assert all(len(r) == 6 for r in lines(tmp_path))                  # no torn line


def test_the_file_rotates_at_the_cap_and_the_old_copy_still_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(CR, "LOG_CAP", 300)
    for i in range(8):
        CR.record(tmp_path, "chat-a", [item(f"u-{i}", "x" * 60)], SEOUL)
    assert (tmp_path / (LOG + ".1")).exists() and (tmp_path / LOG).stat().st_size < 600
    assert CR.record(tmp_path, "chat-a", [item("u-7")], SEOUL) == 0   # in the live file
    assert CR.record(tmp_path, "chat-a", [item("u-0")], SEOUL) in (0, 1)   # a message older than the rotated copy may be written again, never a crash
    rc, out, _ = run(tmp_path, "log", "--session", "chat-a")
    assert rc == 0 and "u-7" in out


def test_a_state_folder_that_cannot_be_written_raises_oserror(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(OSError):
        CR.record(blocker / "state", "chat-a", [item("u-1")], SEOUL)


# ---------- parse ----------

@pytest.mark.parametrize("body", [None, [], "x", {}, {"items": []}, {"items": "x"}, {"items": [1]}, {"items": [{"kind": "assistant", "id": "u1"}]},
                                  {"items": [{"kind": "other", "id": "u1", "text": "t"}]}, {"items": [{"kind": "assistant", "text": "t"}]},
                                  {"items": [{"kind": "assistant", "id": "a b", "text": "t"}]}, {"items": [{"kind": "assistant", "id": "../x", "text": "t"}]},
                                  {"items": [{"kind": "assistant", "id": 5, "text": "t"}]}, {"items": [{"kind": "row", "text": "t"}]},
                                  {"items": [{"kind": "row", "at": True, "text": "t"}]}, {"items": [{"kind": "row", "at": 10**12, "text": "t"}]}])
def test_a_bad_report_is_a_sentence_not_items(body):
    assert isinstance(CR.parse(body), str)


def test_a_report_over_the_batch_cap_is_refused():
    many = [{"id": f"u{i}", "kind": "user", "text": "t"} for i in range(CR.MAX_ITEMS + 1)]
    assert CR.parse({"items": many}).startswith("at most")
    assert isinstance(CR.parse({"items": many[:CR.MAX_ITEMS]}), list)


def test_the_rate_cap_allows_so_many_in_the_window_then_again_after_it():
    clock = [0.0]
    r = CR.Rate(lambda: clock[0])
    assert all(r.take() for _ in range(CR.RATE_MAX)) and not r.take()
    clock[0] += CR.RATE_WINDOW + 1
    assert r.take()


# ---------- the reader and the command ----------

def seed(root: Path) -> None:
    base = datetime(2026, 12, 4, 9, 0, 0, tzinfo=timezone.utc)   # 18:00 in Seoul
    for k, (i, kind, text) in enumerate([("m-first-one", "assistant", "The deck is due at noon."), ("m-second-two", "user", "What is due on Friday?"),
                                         ("row:1:rowhash", "row", "drawing slide 4")]):
        CR.record(root, "chat-a", [item(i, text, kind)], SEOUL, now=(base + timedelta(minutes=30 * k)).timestamp())
    CR.record(root, "chat-b", [item("u-other", "Elsewhere")], SEOUL, now=base.timestamp())


def test_log_prints_the_sessions_lines_in_the_owners_zone(tmp_path):
    seed(tmp_path)
    rc, out, _ = run(tmp_path, "log", "--session", "chat-a")
    rows = [x.split("\t") for x in out.splitlines()]
    assert rc == 0 and [r[1] for r in rows] == ["assistant", "user", "row"]
    assert rows[0][0] == "2026-12-04 18:00:00" and rows[1][0] == "2026-12-04 18:30:00"          # Seoul
    assert "Elsewhere" not in out
    rc, out, _ = run(tmp_path, "log", "--session", "chat-a", tz="Asia/Dubai")
    assert out.splitlines()[0].startswith("2026-12-04 13:00:00")                                # the same moment in another zone


def test_since_and_until_take_a_clock_time_or_an_iso_time(tmp_path):
    seed(tmp_path)
    def kinds(*a, **k):
        rc, out, err = run(tmp_path, "log", "--session", "chat-a", *a, **k)
        assert rc == 0, err
        return [x.split("\t")[1] for x in out.splitlines()]
    assert kinds("--since", "2026-12-04T18:15") == ["user", "row"]
    assert kinds("--until", "2026-12-04T18:15") == ["assistant"]
    assert kinds("--since", "2026-12-04T18:15", "--until", "2026-12-04T18:45") == ["user"]
    assert kinds("--since", "2026-12-04T09:15+00:00") == ["user", "row"]        # an offset says its own zone
    assert kinds("--since", "2026-12-05") == []
    assert kinds("--since=2026-12-04") == ["assistant", "user", "row"]
    assert CLI.parse_time("18:30", SEOUL, datetime(2026, 12, 4, 1, 0, tzinfo=SEOUL)) == datetime(2026, 12, 4, 18, 30, tzinfo=SEOUL)


def test_json_is_one_array_with_every_field(tmp_path):
    seed(tmp_path)
    rc, out, _ = run(tmp_path, "log", "--session", "chat-a", "--json")
    doc = json.loads(out)
    assert rc == 0 and [d["kind"] for d in doc] == ["assistant", "user", "row"]
    assert set(doc[0]) == {"time", "session", "id", "kind", "hash", "text"} and doc[0]["time"] == "2026-12-04T18:00:00+09:00"
    assert run(tmp_path, "log", "--session", "none", "--json")[1].strip() == "[]"


def test_a_missing_file_or_an_unknown_session_prints_nothing_and_exits_0(tmp_path):
    assert run(tmp_path / "nowhere", "log", "--session", "chat-a")[:2] == (0, "")
    seed(tmp_path)
    assert run(tmp_path, "log", "--session", "nobody")[:2] == (0, "")


def test_a_damaged_line_is_skipped_not_fatal(tmp_path):
    seed(tmp_path)
    with open(tmp_path / LOG, "a") as f:
        f.write("not a line\n\tchat-a\tx\n2026-99-99T00:00:00\tchat-a\tu-z\tuser\th\tt\n2026-12-04T19:00:00\tchat-a\tu-naive\tuser\th\tno zone\n\xff\n")
    rc, out, _ = run(tmp_path, "log", "--session", "chat-a")
    assert rc == 0 and len(out.splitlines()) == 3


@pytest.mark.parametrize("want,rc", [("m-first-one", 0), ("m-first-o", 1), ("m-fir", 1), ("m-zzzz-one", 1), ("the deck is due", 1), ("due at noon", 1), ("THE DECK IS  DUE at noon.", 0),
                                     ("What is due on Friday?", 0), ("drawing slide 4", 0), ("The deck is due at noon.", 0), ("never shown", 1), ("", 1),
                                     ("u-other", 1), ("Elsewhere", 1)])
def test_check_exits_0_for_a_message_that_was_shown_and_1_for_none_with_one_check_line(tmp_path, want, rc):
    seed(tmp_path)
    assert run(tmp_path, "log", "--session", "chat-a", "--check", want) == (rc, "check found\n" if rc == 0 else "check not found\n", "")


def test_check_takes_a_text_whole_not_as_a_piece_of_one(tmp_path):
    for i, t in enumerate(["ok", "ok then", "Looks ok to me", "Okay"]):
        CR.record(tmp_path, "chat-a", [item(f"u-{i}", t)], SEOUL)
    CR.record(tmp_path, "chat-b", [item("u-b", "ok")], SEOUL)
    ask = lambda w, session="chat-a": run(tmp_path, "log", "--session", session, "--check", w)[0]
    assert ask("ok") == 0 and ask("OK") == 0 and ask("ok then") == 0
    assert ask("o") == 1 and ask("then") == 1 and ask("ok t") == 1 and ask("look") == 1
    only = tmp_path / "only"
    only.mkdir()
    CR.record(only, "chat-a", [item("u-1", "ok then"), item("u-2", "Looks ok to me")], SEOUL)
    assert run(only, "log", "--session", "chat-a", "--check", "ok")[0] == 1          # "ok" is not a message the owner saw here
    assert run(only, "log", "--session", "chat-a", "--check", "ok then")[0] == 0


def test_check_takes_a_whole_id_or_a_whole_hash_only(tmp_path):
    CR.record(tmp_path, "chat-a", [item("0123456789abcdef", "Some words")], SEOUL)
    h = CR.text_hash("Some words")
    ask = lambda w: run(tmp_path, "log", "--session", "chat-a", "--check", w)[0]
    assert ask("0123456789abcdef") == 0 and ask(h) == 0
    assert ask("01234567") == 1 and ask(h[:11]) == 1 and ask("0123456789abcdef0") == 1


def test_check_cuts_a_longer_text_at_the_prefix(tmp_path):
    long = "Here is the whole plan for the quarter. " * 6
    CR.record(tmp_path, "chat-a", [item("u-long", long)], SEOUL)
    assert run(tmp_path, "log", "--session", "chat-a", "--check", long[:80] + "and a different ending")[0] == 0
    assert run(tmp_path, "log", "--session", "chat-a", "--check", long[:60])[0] == 1


def test_check_matches_a_longer_text_by_its_start_and_by_its_hash(tmp_path):
    long = "Here is the whole plan for the quarter. " * 6
    CR.record(tmp_path, "chat-a", [item("u-long", long)], SEOUL)
    assert run(tmp_path, "log", "--session", "chat-a", "--check", long + "plus a sentence that came later")[0] == 0   # begins with what was shown
    assert run(tmp_path, "log", "--session", "chat-a", "--check", long)[0] == 0
    assert run(tmp_path, "log", "--session", "chat-a", "--check", "Another plan for the quarter. " * 6)[0] == 1


def test_check_honours_since_and_until(tmp_path):
    seed(tmp_path)
    assert run(tmp_path, "log", "--session", "chat-a", "--check", "The deck is due at noon.", "--since", "2026-12-04T18:15")[0] == 1
    assert run(tmp_path, "log", "--session", "chat-a", "--check", "The deck is due at noon.", "--until", "2026-12-04T18:15")[0] == 0


@pytest.mark.parametrize("argv", [[], ["log"], ["log", "--session"], ["log", "--session", "a", "--bogus"], ["log", "--session", "a", "--since", "tomorrow"],
                                  ["log", "--session", "a", "--until", "25:00"], ["log", "--session", "a", "--check", "x", "--json"], ["nope"],
                                  ["log", "--since", "10:00"], ["log", "--session", "a", "--check"]])
def test_a_wrong_call_exits_2_with_a_line_on_stderr(tmp_path, argv):
    rc, out, err = run(tmp_path, *argv)
    assert rc == 2 and out == "" and err.strip()


def test_help_exits_0(tmp_path):
    assert run(tmp_path, "--help")[0] == 0 and run(tmp_path, "log", "--help")[0] == 0


# ---------- the route ----------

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


def report(*items: dict) -> bytes:
    return json.dumps({"items": list(items)}).encode()


def test_the_route_writes_the_report_for_the_configured_session_only(chat_on):
    url = chat_on["url"] + "/api/chat/rendered"
    root = chat_on["settings"].sala_state_dir
    body = json.dumps({"session": "someone-else", "items": [item("u-1", "Hello"), {"kind": "row", "at": 1790000000, "text": "drawing slide 4"}]}).encode()
    status, raw = post(url, body, JSON)
    assert status == 200 and json.loads(raw) == {"ok": True, "written": 2}
    assert [r[1] for r in lines(root)] == [NAME, NAME]                    # a session in the body is not heard
    status, raw = post(url, report(item("u-1", "Hello"), item("u-2", "More")), JSON)
    assert status == 200 and json.loads(raw)["written"] == 1              # the repeated id is not logged again
    rc, out, _ = run(root, "log", "--session", NAME, "--check", "Hello")
    assert rc == 0


def test_the_route_refuses_what_is_not_a_good_report_and_writes_nothing(chat_on):
    url = chat_on["url"] + "/api/chat/rendered"
    root = chat_on["settings"].sala_state_dir
    good = report(item("u-1"))
    assert post(url, good, {**JSON, "Origin": "http://evil.example"})[0] == 403
    assert post(url, good, {"Content-Type": "text/plain"})[0] == 415
    assert post(url, b"{nope", JSON)[0] == 400
    assert post(url, b"[]", JSON)[0] == 400
    assert post(url, b"[" * 20000, JSON)[0] == 400                                 # nested deeper than the parser goes, in 64 KB: a 400, not a 500
    assert post(url, b'{"items": ' + b"[" * 20000, JSON)[0] == 400
    assert post(url, b'{"items": []}', JSON)[0] == 400
    assert post(url, report({"kind": "assistant", "id": "bad id", "text": "t"}), JSON)[0] == 400
    assert post(url, report({"kind": "row", "text": "t"}), JSON)[0] == 400
    assert post(url, report(*[item(f"u{i}") for i in range(CR.MAX_ITEMS + 1)]), JSON)[0] == 413
    assert post(url, b'{"items": [' + b'{"id":"a","kind":"user","text":"' + b"x" * (CR.MAX_BODY + 10) + b'"}]}', JSON)[0] == 413
    assert not (root / LOG).exists()
    assert post(url, good, {**JSON, "Origin": chat_on["url"]})[0] == 200         # the page's own origin is let in
    assert post(chat_on["url"] + "/api/chat/rendered", b"", {})[0] in (415,)


def test_the_route_answers_404_with_no_chat_session(served, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    assert post(served["url"] + "/api/chat/rendered", report(item("u-1")), JSON)[0] == 404
    assert not (served["settings"].sala_state_dir / LOG).exists()


def test_the_route_answers_429_over_the_rate_cap(chat_on):
    url = chat_on["url"] + "/api/chat/rendered"
    codes = [post(url, report(item(f"u-{i}")), JSON)[0] for i in range(CR.RATE_MAX + 5)]
    assert codes[:CR.RATE_MAX] == [200] * CR.RATE_MAX and set(codes[CR.RATE_MAX:]) == {429}
    assert len(lines(chat_on["settings"].sala_state_dir)) == CR.RATE_MAX


def test_a_get_is_not_a_report(chat_on):
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(chat_on["url"] + "/api/chat/rendered", timeout=20)
    assert e.value.code == 405


def test_a_lone_surrogate_is_a_400_and_writes_nothing_not_a_500(chat_on):
    url = chat_on["url"] + "/api/chat/rendered"
    root = chat_on["settings"].sala_state_dir
    for kind, extra in (("user", {"id": "a5"}), ("assistant", {"id": "a6"}), ("row", {"at": 1790000000})):
        body = b'{"items":[{"kind":"%s","text":"\\ud800"%s}]}' % (kind.encode(), b"".join(b',"%s":%s' % (k.encode(), json.dumps(v).encode()) for k, v in extra.items()))
        assert post(url, body, JSON)[0] == 400, kind
    assert post(url, b'{"items":[{"id":"a7","kind":"user","text":"fine"},{"id":"a8","kind":"user","text":"x\\udc00y"}]}', JSON)[0] == 400
    assert not (root / LOG).exists()
    assert post(url, report(item("a9", "an emoji \U0001F600 pair is fine")), JSON)[0] == 200
    assert lines(root)[0][5] == "an emoji \U0001F600 pair is fine"


@needs_node
def test_the_page_cuts_its_text_at_400_code_points_never_inside_a_pair():
    src = (Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static" / "chatrendered.js").read_text()
    decl = src[src.index("const clean = "):]
    decl = decl[:decl.index(";\n") + 1]
    prog = decl + """
    const out = {};
    const at399 = "a".repeat(399) + "\\u{1F600}" + "tail";      // the emoji straddles unit 400
    out.cut = clean(at399);
    out.long = clean("b".repeat(500)).length;
    out.lone = clean("x\\ud800y\\udc00z");
    out.emoji = clean("\\u{1F600}".repeat(450));
    out.spaces = clean("  a \\n b  ");
    console.log(JSON.stringify(out));"""
    out = json.loads(subprocess.run([NODE, "-e", prog], capture_output=True, text=True, timeout=60, check=True).stdout)
    assert out["cut"] == "a" * 399 + "\U0001F600"                       # whole emoji kept, 400 code points
    assert out["long"] == 400 and out["emoji"] == "\U0001F600" * 400
    assert out["lone"] == "x�y�z" and out["spaces"] == "a b"
    for s in (out["cut"], out["lone"], out["emoji"]):
        s.encode("utf-8")                                                 # what the page sends can always be hashed


def test_the_hash_and_the_check_agree_for_an_astral_text_cut_at_the_limit(tmp_path):
    text = "a" * (CR.MAX_TEXT - 1) + "\U0001F600" + "more"
    written = CR.record(tmp_path, NAME, CR.parse({"items": [item("u-1", text, kind="user")]}))
    assert written == 1
    assert lines(tmp_path)[0][4] == CR.text_hash(text)
    assert run(tmp_path, "log", "--session", NAME, "--check", text)[0] == 0


def test_the_page_runs_no_interval_so_no_page_holds_a_short_standing_timer():
    src = (Path(__file__).resolve().parents[1] / "src" / "sala_web" / "static" / "chatrendered.js").read_text()
    assert "setInterval" not in src          # the safety net is a timeout that re-arms itself, and only ticks fast in the chat view
    tick = src[src.index("function tick()"):]
    tick = tick[:tick.index("\n  }\n")]
    assert "inChatView()" in tick and "visible()" in tick and "setTimeout(tick" in tick
