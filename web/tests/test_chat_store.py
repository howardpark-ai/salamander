"""The chat store (chatstore.py), stage 1: the store is written and read, and the screen is not switched to it.

The case that started it: a chat session wrote a reply in a turn another session started, with no `[for <owner>]` mark. The screen path (chatthread.answer) hides
such a reply, so the owner never saw it. Here that reply is a store line, the screen path does not draw it, and `compare` flags it.

Held here: the failing case end to end; numbering and the lock with two writers (threads and processes); a write with no web server and no network at all; a refused
reply is stored refused and never flagged; `[pre-answer]` and `[answer]` are stored as labels (no request is closed here); input lines from the terminal and from the
web, the terminal's copy of a web message claimed instead of doubled, a delivered message told from typed input; a write that fails never raises into the caller;
the reader's root refusal; the command line. Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import gzip
import json
import multiprocessing
import os
import shutil
import socket
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatstore as CS
from sala_web import chatturns as CT
from sala_web import transcript as TR
from test_chat_thread import write
from test_chatturns import OWNER, assistant, human, peer

SID = "11111111-2222-3333-4444-555555555555"
NAME = "demo-chat"
CWD = "/w/demo"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    """The older tests write lines stamped with small invented times; the age limits stay out of them (the limits' own tests set them)."""
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


def state(tmp_path) -> Path:
    d = tmp_path / "state"
    d.mkdir(exist_ok=True)
    return d


def projects(tmp_path, lines) -> Path:
    p = tmp_path / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"
    p.parent.mkdir(parents=True)
    write(p, lines)
    return tmp_path / "projects"


SESS = SimpleNamespace(cwd=CWD, session_id=SID, status="idle")


def cmp(tmp_path, root, lines):
    return CS.compare(root, NAME, sess=SESS, projects_dir=projects(tmp_path, lines), owner=OWNER)


# ── the case that started it ─────────────────────────────────────────────────────────────────────────────────
def test_a_reply_without_the_owners_mark_in_a_turn_another_session_started_is_stored_and_flagged(tmp_path):
    root = state(tmp_path)
    reply = "Plan B is ready: the migration needs two steps."
    lines = [human("hello", 1), assistant("Hi.", 2),
             peer("Another Claude session sent a message:\nfrom: demo-other\n\nplan b?", 5), assistant(reply, 6)]
    # before: the screen path draws the owner's turn and hides the reply of the turn the other session started
    screen = CS.drawn_by_screen(root, NAME, sess=SESS, projects_dir=projects(tmp_path, lines), owner=OWNER)
    assert ("assistant", reply) not in screen and ("assistant", "Hi.") in screen
    # after: the Stop hook's write is a store line
    CS.write_reply(root, NAME, "Hi.", ts_ms=1)
    rid = CS.write_reply(root, NAME, reply, ts_ms=2)
    assert rid == f"r:{NAME}:2"
    stored = CS.read(root, NAME)
    assert [r["body"] for r in stored] == ["Hi.", reply] and stored[1]["to"] == "user" and stored[1]["status"] == "ok"
    # and compare says which one the screen does not draw
    rows = CS.compare(root, NAME, sess=SESS, projects_dir=tmp_path / "projects", owner=OWNER)
    assert [(r["id"], r["drawn"], r["flag"]) for r in rows] == [(f"r:{NAME}:1", True, False), (f"r:{NAME}:2", False, True)]


def test_a_reply_with_the_mark_is_drawn_and_not_flagged(tmp_path):
    root = state(tmp_path)
    text = f"[for {OWNER}] The build is green."
    CS.write_reply(root, NAME, text, ts_ms=1)
    rows = cmp(tmp_path, root, [peer("Another Claude session sent a message:\nfrom: demo-other\n\nbuild?", 5), assistant(text, 6)])
    assert [(r["drawn"], r["flag"]) for r in rows] == [(True, False)]


def test_a_sessions_only_reply_is_never_flagged(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "[sessions only] ack, done.", ts_ms=1)
    (r,) = cmp(tmp_path, root, [peer("Another Claude session sent a message:\nfrom: demo-other\n\nping", 5), assistant("ack, done.", 6)])
    assert r["to"] == "sessions" and r["flag"] is False


def test_compare_is_read_only(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "Hi.", ts_ms=1)
    before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    cmp(tmp_path, root, [human("hello", 1), assistant("Hi.", 2)])
    assert {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


# ── numbering and the lock ───────────────────────────────────────────────────────────────────────────────────
def test_numbers_follow_each_other_per_session(tmp_path):
    root = state(tmp_path)
    ids = [CS.write_reply(root, "alpha", f"one {i}") for i in range(3)] + [CS.write_reply(root, "beta", "x")]
    assert ids == ["r:alpha:1", "r:alpha:2", "r:alpha:3", "r:beta:1"]
    row = CS.read(root, "alpha")[0]
    assert row["v"] == 1 and row["seq"] == 1 and row["from"] == "alpha" and row["kind"] == "text" and isinstance(row["ts"], int)
    assert len(row["day"]) == 10 and row["label"] is None and row["bg"] == 0


def _worker(root: str, n: int) -> None:
    for i in range(n):
        CS.append(Path(root), "alpha", frm="alpha", to="user", body=f"{os.getpid()}-{i}", src="hook-stop")


def test_two_writers_never_take_the_same_number_threads(tmp_path):
    root = state(tmp_path)
    ts = [threading.Thread(target=_worker, args=(str(root), 40)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    seqs = [r["seq"] for r in CS.read(root, "alpha")]
    assert seqs == list(range(1, 161))


def test_two_writers_never_take_the_same_number_processes(tmp_path):
    root = state(tmp_path)
    ps = [multiprocessing.get_context("fork").Process(target=_worker, args=(str(root), 40)) for _ in range(3)]
    [p.start() for p in ps]
    [p.join(60) for p in ps]
    assert all(p.exitcode == 0 for p in ps)
    seqs = [r["seq"] for r in CS.read(root, "alpha")]
    assert seqs == list(range(1, 121))
    assert len({r["id"] for r in CS.read(root, "alpha")}) == 120


def test_a_cut_short_last_line_is_ended_first_and_the_number_goes_on(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "one")
    f = root / "chat-record" / "store" / f"{NAME}.jsonl"
    f.write_bytes(f.read_bytes() + b'{"v":1,"id":"r:demo-chat:2","seq"')
    assert CS.write_reply(root, NAME, "two") == f"r:{NAME}:2"
    assert [r["body"] for r in CS.read(root, NAME)] == ["one", "two"]


def test_the_last_number_is_found_in_a_large_file_without_a_whole_read(tmp_path):
    root = state(tmp_path)
    f = root / "chat-record" / "store" / "big.jsonl"
    f.parent.mkdir(parents=True)
    pad = json.dumps({"id": "r:big:%d", "seq": 0, "body": "x" * 500})
    f.write_text("".join(pad % i + "\n" for i in range(1, 400)) + json.dumps({"id": "r:big:400", "seq": 400, "body": "end"}) + "\n")
    assert CS.write_reply(root, "big", "next") == "r:big:401"


def test_a_bad_session_name_writes_nothing(tmp_path):
    root = state(tmp_path)
    with pytest.raises(ValueError):
        CS.append(root, "../x", frm="a", to="user")
    assert not (root / "chat-record").exists()


# ── limits and names ─────────────────────────────────────────────────────────────────────────────────────────
DAY = 86400 * 1000


def store(root, name=NAME) -> Path:
    return root / "chat-record" / "store" / f"{CS._stem(name)}.jsonl"


def rolled(root, name=NAME) -> list[Path]:
    return [p for _, _, p in CS._archives(CS._dir(root), CS._stem(name))]


def fill(root, n, name=NAME, body="x" * 400, **kw):
    for i in range(n):
        CS.append(root, name, frm=name, to="user", body=f"{i} {body}", src="hook-stop", **kw)


def test_a_file_past_the_size_rolls_its_old_lines_and_no_line_is_lost_and_the_number_goes_on(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    root = state(tmp_path)
    fill(root, 120)
    assert rolled(root), "a roll happened"
    assert store(root).stat().st_size <= 20000
    live = CS.read(root, NAME)
    both = CS.read(root, NAME, archive=True)
    assert [r["seq"] for r in both] == list(range(1, 121)), "every number once, in order"
    assert [r["body"][:3].split()[0] for r in both] == [str(i) for i in range(120)]
    assert live and [r["seq"] for r in live] == [r["seq"] for r in both][-len(live):], "the live window is the end of the whole"
    assert live[-1]["seq"] == 120 and CS.write_reply(root, NAME, "next") == f"r:{NAME}:121"


def test_the_reader_of_the_live_window_does_not_open_the_gz_files(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    root = state(tmp_path)
    fill(root, 80)
    for p in rolled(root):
        p.write_bytes(b"not a gz at all")
    assert CS.read(root, NAME)[-1]["seq"] == 80      # no failure on the damaged archive
    assert [r["seq"] for r in CS.read(root, NAME, archive=True)][-1] == 80      # the damaged one is skipped, the live window still comes
    store(root).with_name("x.jsonl.gz").write_bytes(b"stray")
    assert CS.write_reply(root, NAME, "after") == f"r:{NAME}:81"


def test_a_roll_that_died_between_its_two_steps_leaves_no_doubled_line(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    root = state(tmp_path)
    fill(root, 60)
    gz = rolled(root)[0]
    # the rolled lines are back in the live file, as a roll that stopped after writing the gz and before replacing the live file leaves it
    store(root).write_bytes(gzip.decompress(gz.read_bytes()) + store(root).read_bytes())
    seqs = [r["seq"] for r in CS.read(root, NAME, archive=True)]
    assert seqs == list(range(1, 61))


def test_a_roll_by_age_keeps_the_days_inside_the_window(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 90)
    monkeypatch.setattr(CS, "SIDE_DAYS", 14)
    root = state(tmp_path)
    now = int(CS.time.time() * 1000)
    for i, age in enumerate((200, 150, 100, 20, 1)):
        CS.append(root, NAME, frm=NAME, to="user", body=f"b{i}", ts_ms=now - age * DAY)
    assert [r["body"] for r in CS.read(root, NAME)] == ["b3", "b4"]
    assert [r["body"] for r in CS.read(root, NAME, archive=True)] == ["b0", "b1", "b2", "b3", "b4"]
    assert len(rolled(root)) >= 1


def test_the_newest_line_is_kept_even_when_it_alone_is_past_the_size(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_BYTES", 100)
    monkeypatch.setattr(CS, "KEEP_BYTES", 50)
    root = state(tmp_path)
    CS.write_reply(root, NAME, "a" * 300)
    CS.write_reply(root, NAME, "b" * 300)
    assert [r["seq"] for r in CS.read(root, NAME)] == [2]
    assert CS.write_reply(root, NAME, "c") == f"r:{NAME}:3"


def test_a_roll_that_fails_is_logged_and_the_new_line_is_written_and_the_roll_is_retried(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    root = state(tmp_path)
    real = CS.os.replace
    boom = {"on": True}

    def replace(a, b):
        if boom["on"]:
            raise OSError("disk says no")
        return real(a, b)

    monkeypatch.setattr(CS.os, "replace", replace)
    with caplog.at_level("WARNING", logger="sala.chatstore"):
        fill(root, 70)
    assert "roll failed" in caplog.text and not rolled(root)
    assert [r["seq"] for r in CS.read(root, NAME)] == list(range(1, 71)), "every reply is in the file, none lost, none doubled"
    assert not list(store(root).parent.glob("*.jsonl.gz")), "no gz left from the failed roll"
    boom["on"] = False
    assert CS.write_reply(root, NAME, "after") == f"r:{NAME}:71"
    assert rolled(root) and [r["seq"] for r in CS.read(root, NAME, archive=True)] == list(range(1, 72))


@pytest.mark.parametrize("name", ["a b", "ha llo/..", "with  two  spaces", "tab\x01", "x" * 100, "a.b c", "~tilde", ".dot"])
def test_a_name_outside_the_name_rule_is_stored_and_read_back(tmp_path, name):
    root = state(tmp_path)
    if "/" in name or "\x01" in name or name.startswith("."):
        with pytest.raises(ValueError):
            CS.write_reply(root, name, "x")
        return
    assert CS.write_reply(root, name, "one") == f"r:{name}:1"
    assert CS.write_reply(root, name, "two") == f"r:{name}:2"
    assert [r["body"] for r in CS.read(root, name)] == ["one", "two"]
    f = store(root, name)
    assert f.is_file() and f.parent == root / "chat-record" / "store" and f.name == CS._stem(name) + ".jsonl" and f.name == f.name.strip()
    assert CS._stem(name) == CS._stem(name) and "/" not in f.name


def test_two_odd_names_never_share_a_file_and_a_plain_name_keeps_its_own(tmp_path):
    root = state(tmp_path)
    assert CS._stem("alpha-1") == "alpha-1"
    assert CS._stem("a b") != CS._stem("a_b") != CS._stem("a  b") and CS._stem("a b") == CS._stem("a b")
    CS.write_reply(root, "a b", "spaced")
    CS.write_reply(root, "a_b", "under")
    assert [r["body"] for r in CS.read(root, "a b")] == ["spaced"] and [r["body"] for r in CS.read(root, "a_b")] == ["under"]


def test_an_odd_names_file_rolls_too_and_a_longer_name_is_not_mixed_in(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    root = state(tmp_path)
    fill(root, 80, name="odd name")
    fill(root, 80, name="alpha")
    fill(root, 80, name="alpha.2026-01-01.5")      # a name that looks like alpha's archive
    assert [r["seq"] for r in CS.read(root, "odd name", archive=True)] == list(range(1, 81))
    assert [r["seq"] for r in CS.read(root, "alpha", archive=True)] == list(range(1, 81))
    assert [r["seq"] for r in CS.read(root, "alpha.2026-01-01.5", archive=True)] == list(range(1, 81))


def test_a_session_without_a_chat_screen_keeps_fourteen_days_live_and_the_chat_session_ninety(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 90)
    monkeypatch.setattr(CS, "SIDE_DAYS", 14)
    monkeypatch.setenv("SALA_CHAT_SESSION", "front-chat")
    root = state(tmp_path)
    now = int(CS.time.time() * 1000)
    for name in ("front-chat", "side-one"):
        for i, age in enumerate((60, 30, 20, 10, 1)):
            CS.append(root, name, frm=name, to="user", body=f"b{i}", ts_ms=now - age * DAY)
    assert [r["body"] for r in CS.read(root, "side-one")] == ["b3", "b4"]
    assert [r["body"] for r in CS.read(root, "side-one", archive=True)] == ["b0", "b1", "b2", "b3", "b4"], "rolled to a gz, never dropped"
    assert rolled(root, "side-one")
    assert [r["body"] for r in CS.read(root, "front-chat")] == ["b0", "b1", "b2", "b3", "b4"], "inside 90 days: nothing rolls"
    assert CS.write_reply(root, "side-one", "next") == "r:side-one:6", "the number goes on"


def test_a_side_session_never_loses_an_archive_or_a_line_inside_the_window_to_a_size_roll(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 90)
    monkeypatch.setattr(CS, "SIDE_DAYS", 14)
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    monkeypatch.setenv("SALA_CHAT_SESSION", "front-chat")
    root = state(tmp_path)
    now = int(CS.time.time() * 1000)
    CS.append(root, "side-one", frm="side-one", to="user", body="ancient", ts_ms=now - 400 * DAY)
    CS.append(root, "side-one", frm="side-one", to="user", body="old", ts_ms=now - 30 * DAY)
    first = rolled(root, "side-one")
    assert len(first) == 1
    for i in range(80):
        CS.append(root, "side-one", frm="side-one", to="user", body=f"n{i:03d}" + "x" * 400, ts_ms=now - 60000 + i)
    assert first[0].exists(), "an older archive is never deleted"
    assert len(rolled(root, "side-one")) > 1, "a side file over the size rolled to a gz"
    got = [r["body"][:4] for r in CS.read(root, "side-one", archive=True)]
    assert got == ["anci", "old"] + [f"n{i:03d}" for i in range(80)], "every line is still there"


def test_the_archive_read_takes_a_gz_that_a_roll_finished_after_the_listing(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_BYTES", 20000)
    monkeypatch.setattr(CS, "KEEP_BYTES", 8000)
    root = state(tmp_path)
    fill(root, 60)
    assert rolled(root), "the writes rolled"
    real = CS._archives
    calls = {"n": 0}

    def listing(d, stem):
        calls["n"] += 1
        # The first listing runs before the roll finished (no gz yet); the live file is read after it, and the roll's gz is there by the second listing.
        return [] if calls["n"] == 1 else real(d, stem)

    monkeypatch.setattr(CS, "_archives", listing)
    assert [r["seq"] for r in CS.read(root, NAME, archive=True)] == list(range(1, 61))


def test_with_no_chat_session_configured_every_session_keeps_the_long_window(tmp_path, monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 90)
    monkeypatch.setattr(CS, "SIDE_DAYS", 14)
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "none"))
    root = state(tmp_path)
    now = int(CS.time.time() * 1000)
    for i, age in enumerate((60, 20, 1)):
        CS.append(root, "any", frm="any", to="user", body=f"b{i}", ts_ms=now - age * DAY)
    assert len(CS.read(root, "any")) == 3


# ── labels, background count, refused ────────────────────────────────────────────────────────────────────────
def test_pre_answer_and_answer_are_stored_as_labels_with_the_count_at_write_time(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "[pre-answer] Looking into it.", bg=2)
    CS.write_reply(root, NAME, f"[for {OWNER}] [answer] Found it.", bg=0)
    CS.write_reply(root, NAME, "No label here.")
    a, b, c = CS.read(root, NAME)
    assert (a["label"], a["bg"], a["body"]) == ("pre-answer", 2, "Looking into it.")
    assert (b["label"], b["bg"]) == ("answer", 0) and "Found it." in b["body"] and b["body"].startswith(f"[for {OWNER}]")
    assert c["label"] is None


def test_a_refused_reply_is_stored_refused_and_never_flagged(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "The whole answer.", ts_ms=1, status="refused")
    (r,) = CS.read(root, NAME)
    assert r["status"] == "refused"
    (c,) = cmp(tmp_path, root, [human("go", 1)])
    assert c["drawn"] is False and c["flag"] is False and c["status"] == "refused"


def test_a_stop_that_continues_a_blocked_one_voids_the_reply_before_it(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "First try.")
    assert CS.void_last(root, NAME) == f"r:{NAME}:2"      # the control line takes a number too
    CS.write_reply(root, NAME, "Second try.")
    assert [(r["body"], r["status"]) for r in CS.read(root, NAME)] == [("First try.", "refused"), ("Second try.", "ok")]
    assert CS.void_last(root, NAME) is not None and CS.void_last(root, NAME) is None, "a reply is voided once"


def test_a_turn_end_line_takes_a_number_and_is_no_message(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "Done.", 2)
    assert CS.write_turn_end(root, NAME, 2) == f"r:{NAME}:2"      # a control line takes a number too
    CS.write_input(root, NAME, "next", "web")
    assert [(r["id"], r["body"]) for r in CS.read(root, NAME)] == [(f"r:{NAME}:1", "Done."), (f"r:{NAME}:3", "next")]
    raw = [json.loads(x) for x in CS.live_path(root, NAME).read_text().splitlines()]
    assert (raw[1]["kind"], raw[1]["bg"], raw[1]["from"], raw[1]["src"]) == ("turn_end", 2, NAME, "hook-stop")


def test_turn_mark_is_the_newest_line_that_speaks_of_the_turn(tmp_path):
    root = state(tmp_path)
    path = CS.live_path(root, NAME)
    assert CS.turn_mark(path) is None                              # no file
    CS.write_input(root, NAME, "go", "hook-prompt", ts_ms=1000)
    assert CS.turn_mark(path) == ("input", 1000)
    CS.write_reply(root, NAME, "Done.", ts_ms=2000)
    assert CS.turn_mark(path) == ("input", 1000)                   # the session's own reply says nothing
    CS.write_turn_end(root, NAME, ts_ms=2001)
    CS.void_last(root, NAME)
    assert CS.turn_mark(path) == ("end", 2001)
    CS.write_input(root, NAME, "Another Claude session sent a message:\nfrom: demo-x\n\nhi", "hook-prompt", ts_ms=3000)
    assert CS.turn_mark(path) == ("input", 3000)                   # a delivered message starts a turn too


def test_an_empty_reply_writes_nothing(tmp_path):
    root = state(tmp_path)
    assert CS.write_reply(root, NAME, "  \n") is None and CS.write_reply(root, NAME, None) is None
    assert CS.read(root, NAME) == []


# ── input ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_web_input_and_terminal_input_are_lines_of_the_owner(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "typed in the page\n\n<system-reminder>sent from: phone</system-reminder>", "web")
    CS.write_input(root, NAME, "typed in the terminal", "hook-prompt")
    a, b = CS.read(root, NAME)
    assert (a["from"], a["to"], a["src"], a["body"]) == ("user", NAME, "web", "typed in the page")
    assert (b["from"], b["to"], b["src"], b["body"]) == ("user", NAME, "hook-prompt", "typed in the terminal")


def test_the_terminals_copy_of_a_web_message_is_claimed_not_doubled(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "same words\n\n<system-reminder>sent from: phone</system-reminder>", "web", ts_ms=1000)
    CS.write_input(root, NAME, "same words\n\n<system-reminder>sent from: phone</system-reminder>", "hook-prompt", ts_ms=2000)
    CS.write_input(root, NAME, "same words", "hook-prompt", ts_ms=3000)     # a second copy: nothing left to claim, it is the terminal's own
    rows = CS.read(root, NAME)
    assert [(r["src"], r["body"]) for r in rows] == [("web", "same words"), ("hook-prompt", "same words")]


PASTE = "made up line one\nline two\nline three\nline four"


def numbered(text: str, line_id: str) -> str:
    """`text` as the web chat types it: the stamp ends it, naming the store line."""
    return f"{text}\n\n<system-reminder>sent from: PC web; msg {line_id.rsplit(':', 1)[1]}</system-reminder>"


def pasted(text: str) -> str:
    """A long paste as Claude Code puts it in the prompt: the stamp that ends it is inside the tags."""
    return f'<pasted_content id="c7ce">\n{text}\n</pasted_content id="c7ce">'


def claims(root) -> list[str]:
    return [r["ref"] for r in CS._raw(root, NAME, stem=CS.write_stem(root, NAME)) if r.get("kind") == "claim"]


def test_a_wrapped_paste_is_claimed_by_the_number_in_its_stamp(tmp_path):
    root = state(tmp_path)
    image = [("/srv/demo/work/shot.png", True)]     # the chip that opens the prompt is this upload's
    CS.write_input(root, NAME, PASTE, "web", ts_ms=1000, uploads=image)
    second = CS.write_input(root, NAME, PASTE, "web", ts_ms=1500, uploads=image)     # the same words twice: only the number tells them apart
    CS.write_input(root, NAME, "[Image #1] \n\n" + pasted(numbered(PASTE, second)), "hook-prompt", ts_ms=2000)
    assert claims(root) == [second]
    assert [r["src"] for r in CS.read(root, NAME)] == ["web", "web"]


def test_a_wrapped_paste_with_no_stamp_is_claimed_by_its_words(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)     # a client nobody knows is not stamped
    CS.write_input(root, NAME, pasted(PASTE), "hook-prompt", ts_ms=2000)
    assert claims(root) == [web] and [r["src"] for r in CS.read(root, NAME)] == ["web"]


def test_a_message_typed_again_while_its_turn_runs_is_claimed_again(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)
    prompt = pasted(numbered(PASTE, web))
    CS.write_input(root, NAME, prompt, "hook-prompt", ts_ms=2000)
    CS.write_input(root, NAME, prompt, "hook-prompt", ts_ms=3000)     # taken back with another message and typed again
    assert claims(root) == [web, web] and [r["src"] for r in CS.read(root, NAME)] == ["web"]
    CS.write_turn_end(root, NAME, ts_ms=4000)
    CS.write_input(root, NAME, prompt, "hook-prompt", ts_ms=5000)     # sent once more from the terminal's history: a prompt of its own
    assert [r["src"] for r in CS.read(root, NAME)] == ["web", "hook-prompt"]


def test_a_number_that_names_a_cancelled_line_claims_nothing(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)
    CS.append(root, NAME, frm="user", to=NAME, kind="void", ref=web, src="web", ts_ms=1500)
    CS.write_input(root, NAME, pasted(numbered(PASTE, web)), "hook-prompt", ts_ms=2000)
    assert claims(root) == [] and [(r["src"], r["status"]) for r in CS.read(root, NAME)] == [("web", "refused"), ("hook-prompt", "ok")]


def test_a_stamp_quoted_inside_the_words_names_no_line(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, "a made up message still on its way", "web", ts_ms=1000)
    CS.write_input(root, NAME, pasted(numbered("an old one", web) + "\nwhat did that mean?"), "hook-prompt", ts_ms=2000)
    assert claims(root) == [] and [r["src"] for r in CS.read(root, NAME)] == ["web", "hook-prompt"]


def test_a_recalled_message_with_new_words_is_stored(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)
    CS.write_input(root, NAME, pasted(numbered(PASTE, web)), "hook-prompt", ts_ms=2000)
    other = "other words typed over the recalled ones"     # the turn was interrupted, so no turn end is written
    CS.write_input(root, NAME, numbered(other, web), "hook-prompt", ts_ms=3000)
    assert [(r["src"], r["body"]) for r in CS.read(root, NAME)] == [("web", PASTE), ("hook-prompt", other)] and claims(root) == [web]


def test_words_added_to_a_message_that_never_went_in_are_stored(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)
    longer = PASTE + "\nand one more line added at the terminal"
    CS.write_input(root, NAME, pasted(numbered(longer, web)), "hook-prompt", ts_ms=2000)
    assert [r["body"] for r in CS.read(root, NAME)][0] == PASTE and len(CS.read(root, NAME)) == 2 and claims(root) == []


def test_a_stamp_copied_from_elsewhere_claims_no_line_with_other_words(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, "a made up message still on its way", "web", ts_ms=1000)
    CS.write_input(root, NAME, numbered("different words", web), "hook-prompt", ts_ms=1000 + 3 * CS.DAY_MS)
    assert [r["src"] for r in CS.read(root, NAME)] == ["web", "hook-prompt"] and claims(root) == []


def test_words_typed_above_a_web_message_in_one_prompt_are_stored(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)
    CS.write_input(root, NAME, "typed at the terminal first\n" + numbered(PASTE, web), "hook-prompt", ts_ms=2000)
    rows = CS.read(root, NAME)
    assert [r["src"] for r in rows] == ["web", "hook-prompt"] and rows[1]["body"].startswith("typed at the terminal first") and claims(root) == []


def test_a_recalled_message_never_claims_another_line_with_the_same_words(tmp_path):
    root = state(tmp_path)
    first = CS.write_input(root, NAME, PASTE, "web", ts_ms=1000)
    CS.write_input(root, NAME, pasted(numbered(PASTE, first)), "hook-prompt", ts_ms=1500)
    CS.write_turn_end(root, NAME, ts_ms=2000)
    second = CS.write_input(root, NAME, PASTE, "web", ts_ms=3000)     # still waiting when the first is sent again from history
    CS.write_input(root, NAME, pasted(numbered(PASTE, first)), "hook-prompt", ts_ms=4000)
    CS.write_input(root, NAME, pasted(numbered(PASTE, second)), "hook-prompt", ts_ms=5000)
    assert claims(root) == [first, second] and [r["src"] for r in CS.read(root, NAME)] == ["web", "web", "hook-prompt"]


@pytest.mark.parametrize("stamped", [True, False])
def test_a_message_cut_in_the_store_is_still_claimed_by_all_its_words(tmp_path, stamped):
    root = state(tmp_path)
    long = "made up line\n" * (CT.TEXT_MAX // 10) + "the end"
    web = CS.write_input(root, NAME, long, "web", ts_ms=1000)
    assert len(CS.read(root, NAME)[0]["body"]) == CT.TEXT_MAX
    CS.write_input(root, NAME, pasted(numbered(long, web) if stamped else long), "hook-prompt", ts_ms=2000)
    assert claims(root) == [web] and len(CS.read(root, NAME)) == 1


def test_words_changed_past_the_cut_are_not_claimed(tmp_path):
    root = state(tmp_path)
    long = "made up line\n" * (CT.TEXT_MAX // 10) + "the end"
    web = CS.write_input(root, NAME, long, "web", ts_ms=1000)
    CS.write_input(root, NAME, pasted(numbered(long + " and more", web)), "hook-prompt", ts_ms=2000)
    assert claims(root) == [] and [r["src"] for r in CS.read(root, NAME)] == ["web", "hook-prompt"]


def test_characters_the_terminal_drops_do_not_part_the_two_copies(tmp_path):
    root = state(tmp_path)
    web = CS.write_input(root, NAME, "a cafe" + chr(0x301) + " note" + chr(0x200B) + "\ntwo\nthree\nfour", "web", ts_ms=1000)
    CS.write_input(root, NAME, pasted(numbered("a caf" + chr(0xE9) + " note\ntwo\nthree\nfour", web)), "hook-prompt", ts_ms=2000)
    assert claims(root) == [web] and len(CS.read(root, NAME)) == 1


def test_a_delivered_message_is_not_the_owners_input(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "Another Claude session sent a message:\nfrom: demo-other\n\nhello", "hook-prompt")
    CS.write_input(root, NAME, "<task-notification><task-id>t1</task-id></task-notification>", "hook-prompt")
    assert [r["from"] for r in CS.read(root, NAME)] == ["other", "other"]


TIMER = "# Autonomous loop check\n\nYou're being invoked on a timer while the user is away or occupied. Keep the work moving."


@pytest.mark.parametrize("text", [TIMER, "[write-up check] On your previous reply, a claim has no source.",
                                  "This session is being continued from a previous conversation that ran out of context.",
                                  "[Cross-session delivery notice] A made-up message was not delivered.",
                                  '[Cross-session idle notice] "made-up-peer" has finished.',
                                  '<agent-notification from="made-up-peer">done</agent-notification>',
                                  '<agent-message from="made-up-peer">done</agent-message>',
                                  '<teammate-message teammate_id="made-up-peer">done</teammate-message>'])
def test_a_prompt_the_harness_wrote_is_delivered_not_the_owners_input(tmp_path, text):
    root = state(tmp_path)
    CS.write_input(root, NAME, text, "hook-prompt")
    CS.write_input(root, NAME, "a made up question", "hook-prompt")
    assert [r["from"] for r in CS.read(root, NAME)] == ["other", "user"]


ENVELOPES = ["from: demo-router\n[stackshot] you have had no turn for a while",
             "from: demo-router (router)\n[stackshot] router: notice about a session",
             "from: demo-peer\n[stackshot message] from demo-peer · 2026-01-02 03:04 KST\n\nhello",
             "from: demo-script (a script on a host)\n[stackshot message] from demo-script",
             "from: demo-hub\n[anchor] GitHub: a pull request was merged"]


@pytest.mark.parametrize("text", ENVELOPES)
def test_a_message_in_a_from_envelope_is_delivered_not_the_owners_input(tmp_path, text):
    root = state(tmp_path)
    CS.write_input(root, NAME, text, "hook-prompt")
    assert [(r["from"], r["body"]) for r in CS.read(root, NAME)] == [("other", text)]


def test_a_typed_line_that_only_begins_with_from_stays_the_owners_input(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "from: mom, can you check this", "hook-prompt")
    CS.write_input(root, NAME, "from: mom\nplease check this [one]", "hook-prompt")
    assert [r["from"] for r in CS.read(root, NAME)] == ["user", "user"]


def test_a_web_line_in_an_envelope_shape_is_never_reclassified(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "from: x\n[stackshot] typed in the page", "web")
    [r] = CS.read(root, NAME)
    assert (r["from"], r["src"]) == ("user", "web")


def test_an_envelope_line_stored_as_the_owners_reads_back_as_other_and_is_not_flagged(tmp_path):
    root = state(tmp_path)
    old = ENVELOPES[0]
    CS.append(root, NAME, frm="user", to=NAME, body=old, src="hook-prompt", ts_ms=1)
    CS.append(root, NAME, frm="user", to=NAME, body="from: mom, can you check this", src="hook-prompt", ts_ms=2)
    CS.append(root, NAME, frm="user", to=NAME, body=old, src="web", ts_ms=3)
    assert [d["from"] for d in CS._raw(root, NAME)] == ["user", "user", "user"]      # the file is not rewritten
    assert [r["from"] for r in CS.read(root, NAME)] == ["other", "user", "user"]
    rows = cmp(tmp_path, root, [])
    assert [(r["from"], r["flag"], r["why"]) for r in rows][0] == ("other", False, "delivered message: not drawn by design")
    assert [r["flag"] for r in rows][1:] == [True, True]


@pytest.mark.parametrize("body", [None, 7])
def test_a_stored_body_that_is_not_text_skips_the_envelope_check_and_is_read_back(tmp_path, body):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "one")
    f = root / "chat-record" / "store" / f"{NAME}.jsonl"
    line = {"id": "x-2", "from": "user", "to": NAME, "src": "hook-prompt", "kind": "text", "body": body}
    f.write_bytes(f.read_bytes() + json.dumps(line).encode() + b"\n")
    rows = CS.read(root, NAME)
    assert [r["from"] for r in rows][-1] == "user"
    assert rows[-1]["body"] == body


SHOT = "/state/uploads/shot.png"
DOC = "/state/uploads/ab12/notes.txt"


def _kinds(root):
    return [d["kind"] for d in CS._raw(root, NAME)]


def test_a_web_message_with_an_upload_is_claimed_by_the_terminals_prompt_that_carries_the_file(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "look at this one", "web", ts_ms=1000, uploads=[(SHOT, True)])
    CS.write_input(root, NAME, SHOT + "\nlook at this one", "hook-prompt", ts_ms=2000)
    assert [(r["src"], r["body"]) for r in CS.read(root, NAME)] == [("web", "look at this one")]
    assert _kinds(root) == ["text", "claim"]


def test_the_same_short_words_are_still_claimed(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "ok", "web", ts_ms=1000)
    CS.write_input(root, NAME, "ok", "hook-prompt", ts_ms=2000)
    assert _kinds(root) == ["text", "claim"]


def test_a_short_web_message_does_not_claim_a_later_prompt_that_only_ends_with_it(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "yes", "web", ts_ms=1000)
    CS.write_input(root, NAME, "I think so, yes", "hook-prompt", ts_ms=2000)
    assert [(r["src"], r["body"]) for r in CS.read(root, NAME)] == [("web", "yes"), ("hook-prompt", "I think so, yes")]
    assert _kinds(root) == ["text", "text"]


def test_a_web_message_without_uploads_does_not_claim_a_prompt_with_a_path_before_it(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "look", "web", ts_ms=1000)
    CS.write_input(root, NAME, SHOT + " look", "hook-prompt", ts_ms=2000)
    assert _kinds(root) == ["text", "text"]


def test_an_upload_message_does_not_claim_a_prompt_with_a_different_path_before_the_text(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "look", "web", ts_ms=1000, uploads=[(DOC, False)])
    CS.write_input(root, NAME, "/state/uploads/other.txt\nlook", "hook-prompt", ts_ms=2000)
    CS.write_input(root, NAME, "see this: " + DOC + " look", "hook-prompt", ts_ms=3000)
    assert _kinds(root) == ["text", "text", "text"]


def test_a_path_token_per_upload_in_order_then_the_text_claims(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "both files", "web", ts_ms=1000, uploads=[(DOC, False), (SHOT, True)])
    CS.write_input(root, NAME, SHOT + " " + DOC + " both files", "hook-prompt", ts_ms=2000)      # wrong order
    assert _kinds(root) == ["text", "text"]
    CS.write_input(root, NAME, "both files", "web", ts_ms=3000, uploads=[(DOC, False), (SHOT, True)])
    CS.write_input(root, NAME, DOC + "  " + SHOT + "\nboth files", "hook-prompt", ts_ms=4000)
    assert _kinds(root) == ["text", "text", "text", "claim"]


def test_an_image_upload_is_claimed_by_the_prompt_with_its_chip(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "what is this", "web", ts_ms=1000, uploads=[(SHOT, True)])
    CS.write_input(root, NAME, "[Image #3] what is this", "hook-prompt", ts_ms=2000)
    assert _kinds(root) == ["text", "claim"]


def test_a_chip_stands_for_an_image_only_never_for_a_file(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "read this", "web", ts_ms=1000, uploads=[(DOC, False)])
    CS.write_input(root, NAME, "[Image #1] read this", "hook-prompt", ts_ms=2000)
    assert _kinds(root) == ["text", "text"]


SPACED = "/state/uploads/ab12/my notes.txt"
SPACED_IMG = "/state/uploads/a b.png"


def test_a_path_with_a_space_is_one_path_when_the_terminals_prompt_claims_the_web_line(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "read this", "web", ts_ms=1000, uploads=[(SPACED, False)])
    CS.write_input(root, NAME, SPACED + " read this", "hook-prompt", ts_ms=2000)
    CS.write_input(root, NAME, "see", "web", ts_ms=3000, uploads=[(SPACED_IMG, True), (SPACED, False)])
    CS.write_input(root, NAME, SPACED_IMG + "  " + SPACED + "\nsee", "hook-prompt", ts_ms=4000)
    assert _kinds(root) == ["text", "claim", "text", "claim"]


def test_a_spaced_path_does_not_claim_a_prompt_with_only_part_of_it(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "read this", "web", ts_ms=1000, uploads=[(SPACED, False)])
    CS.write_input(root, NAME, "/state/uploads/ab12/my read this", "hook-prompt", ts_ms=2000)
    assert _kinds(root) == ["text", "text"]


def test_an_upload_only_message_is_stored_with_its_files(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "", "web", ts_ms=1000, uploads=[(SPACED_IMG, True), (DOC, False)])
    rows = CS.read(root, NAME)
    assert [(r["src"], r["from"], r["body"]) for r in rows] == [("web", "user", "")]
    assert rows[0]["uploads"] == [{"path": SPACED_IMG, "image": True}, {"path": DOC, "image": False}]
    assert CS.write_input(root, NAME, "  ", "web", ts_ms=1500) is None      # no text and no files: nothing to store


def test_an_upload_only_message_is_one_line_when_the_terminals_prompt_arrives(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "", "web", ts_ms=1000, uploads=[(SPACED_IMG, True)])
    CS.write_input(root, NAME, SPACED_IMG, "hook-prompt", ts_ms=2000)
    CS.write_input(root, NAME, "", "web", ts_ms=3000, uploads=[(SPACED_IMG, True)])
    CS.write_input(root, NAME, "[Image #2]", "hook-prompt", ts_ms=4000)
    CS.write_input(root, NAME, "", "web", ts_ms=5000, uploads=[(DOC, False)])
    CS.write_input(root, NAME, "[Image #3]", "hook-prompt", ts_ms=6000)      # a chip never stands for a file
    assert _kinds(root) == ["text", "claim", "text", "claim", "text", "text"]
    assert len(CS.read(root, NAME)) == 4


def test_an_upload_only_line_is_not_flagged_by_compare(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "", "web", ts_ms=1, uploads=[(SHOT, True)])
    rows = cmp(tmp_path, root, [human("hello", 1)])
    assert [r["flag"] for r in rows] == [False]


def test_input_is_not_flagged_when_the_screen_draws_it_and_delivered_never(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "hello", "web", ts_ms=1)
    CS.write_input(root, NAME, "Another Claude session sent a message:\nfrom: demo-other\n\nhi", "hook-prompt", ts_ms=2)
    rows = cmp(tmp_path, root, [human("hello", 1), peer("Another Claude session sent a message:\nfrom: demo-other\n\nhi", 2)])
    assert [(r["from"], r["drawn"], r["flag"]) for r in rows] == [("user", True, False), ("other", False, False)]


# ── never raises ─────────────────────────────────────────────────────────────────────────────────────────────
def test_a_failing_write_is_logged_and_returns_none(tmp_path, caplog):
    root = state(tmp_path)
    (root / "chat-record").write_text("a file where the folder goes")
    with caplog.at_level("WARNING", logger="sala.chatstore"):
        assert CS.safely(CS.write_reply, root, NAME, "text") is None
    assert any("write failed" in r.message and "OSError" in r.message or "write failed" in r.message for r in caplog.records)
    assert "text" not in caplog.text.replace("chat store: write failed", ""), "the reply's words are not logged"


def test_a_read_of_an_absent_store_is_empty_and_a_bad_line_is_skipped(tmp_path):
    root = state(tmp_path)
    assert CS.read(root, NAME) == []
    CS.write_reply(root, NAME, "one")
    f = root / "chat-record" / "store" / f"{NAME}.jsonl"
    f.write_bytes(f.read_bytes() + b"not json\n\xff\xfe\n")
    CS.write_reply(root, NAME, "two")
    assert [r["body"] for r in CS.read(root, NAME)] == ["one", "two"]


# ── the root ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_wrong_root_is_refused_not_read_as_empty(tmp_path):
    with pytest.raises(ValueError, match="not a directory"):
        CS.read(tmp_path / "nowhere", NAME)
    root = state(tmp_path)
    CS.write_reply(root, NAME, "x")
    with pytest.raises(ValueError, match="state dir"):
        CS.read(root / "chat-record", NAME)


# ── no network ───────────────────────────────────────────────────────────────────────────────────────────────
def test_a_write_uses_no_network(tmp_path, monkeypatch):
    def nope(*a, **k):
        raise AssertionError("the store write opened a socket")
    monkeypatch.setattr(socket, "socket", nope)
    monkeypatch.setattr(socket, "create_connection", nope)
    root = state(tmp_path)
    CS.write_reply(root, NAME, "written with nothing listening")
    CS.write_input(root, NAME, "and typed", "hook-prompt")
    assert len(CS.read(root, NAME)) == 2


# ── the command line ─────────────────────────────────────────────────────────────────────────────────────────
def test_the_command_line_lists_and_flags(tmp_path, capsys):
    root = state(tmp_path)
    reply = "Plan B is ready."
    CS.write_reply(root, NAME, reply, ts_ms=1)
    pd = projects(tmp_path, [peer("Another Claude session sent a message:\nfrom: demo-other\n\nplan b?", 5), assistant(reply, 6)])
    assert CS.main(["tail", "--root", str(root), "--session", NAME]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[0])["body"] == reply
    rc = CS.main(["compare", "--root", str(root), "--session", NAME, "--projects-dir", str(pd), "--cwd", CWD, "--session-id", SID, "--owner", OWNER])
    out = capsys.readouterr().out
    assert rc == 1 and "NOT DRAWN" in out and "FLAG" in out
    assert CS.main(["tail", "--root", str(tmp_path / "nowhere"), "--session", NAME]) == 2


def test_the_command_line_compare_finds_the_drawn_lines_and_the_strip_source_reads_its_session(tmp_path, capsys, caplog):
    root = state(tmp_path)
    reply = f"[for {OWNER}] Done, nothing else is open."
    CS.write_input(root, NAME, "is it done", "web", ts_ms=1)
    CS.write_reply(root, NAME, reply, ts_ms=2)
    pd = projects(tmp_path, [human("is it done", 1), assistant(reply, 2)])
    rc = CS.main(["compare", "--root", str(root), "--session", NAME, "--projects-dir", str(pd), "--cwd", CWD, "--session-id", SID, "--owner", OWNER])
    rows = [ln.split("\t") for ln in capsys.readouterr().out.splitlines()]
    assert not [r for r in caplog.records if "strip-source" in r.getMessage()]      # the stub session lacked sleeping and pid: the strip's facts failed and were logged
    assert rc == 0 and [(r[0], r[3]) for r in rows] == [(f"r:{NAME}:1", "drawn"), (f"r:{NAME}:2", "drawn")]


# ── compare measures what the live screen serves ─────────────────────────────────────────────────────────────
def ms(minute: int, second: int = 0) -> int:
    """The epoch milliseconds of the minute test_chatturns.ts(minute) writes."""
    return int(datetime(2026, 10, 14, 10, minute, second, tzinfo=timezone.utc).timestamp() * 1000)


@pytest.fixture
def screen_from_store(monkeypatch):
    """The default of the route: the store draws the screen (the suite's conftest pins the old path)."""
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)


def test_compare_follows_the_switch_the_route_uses(tmp_path, monkeypatch):
    root = state(tmp_path)
    reply = "Plan B is ready: the migration needs two steps."
    CS.write_reply(root, NAME, reply, ts_ms=ms(6))
    pd = projects(tmp_path, [peer("Another Claude session sent a message:\nfrom: demo-other\n\nplan b?", 5), assistant(reply, 6)])
    monkeypatch.setenv("SALA_CHAT_FROM", "transcript")
    (old,) = CS.compare(root, NAME, sess=SESS, projects_dir=pd, owner=OWNER)
    assert (old["drawn"], old["flag"]) == (False, True), "the old path hides a relayed answer"
    monkeypatch.delenv("SALA_CHAT_FROM")
    (new,) = CS.compare(root, NAME, sess=SESS, projects_dir=pd, owner=OWNER)
    assert (new["drawn"], new["flag"]) == (True, False), "the store path draws it, and compare says what the screen serves"


def test_a_refused_line_with_the_same_words_does_not_take_the_screen_message_of_its_retry(tmp_path, screen_from_store):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "Same words again.", ts_ms=ms(1))
    CS.void_last(root, NAME)
    CS.write_reply(root, NAME, "Same words again.", ts_ms=ms(2))
    rows = CS.compare(root, NAME, sess=None, projects_dir=tmp_path / "projects", owner=OWNER)
    assert [(r["id"], r["status"], r["drawn"], r["flag"]) for r in rows if r["status"] == "ok"] == [(f"r:{NAME}:3", "ok", True, False)]


def test_a_delivered_message_does_not_take_the_screen_message_of_a_short_reply(tmp_path, screen_from_store):
    root = state(tmp_path)
    CS.write_input(root, NAME, "Another Claude session sent a message:\nfrom: demo-other\n\nplease say ok when you are done", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "ok", ts_ms=ms(2))
    rows = CS.compare(root, NAME, sess=None, projects_dir=tmp_path / "projects", owner=OWNER)
    # the reply to a delivered message is stored for sessions only (the Stop hook's choice): not drawn, not flagged, and the delivered message did not take its screen message
    assert [(r["from"], r["drawn"], r["flag"]) for r in rows] == [("other", False, False), (NAME, False, False)]


def test_an_input_stored_twice_and_a_pasted_wrapper_are_one_drawn_message(tmp_path, screen_from_store):
    root = state(tmp_path)
    words = "the table is broken and the notes are too long"
    CS.write_input(root, NAME, words, "web", ts_ms=ms(1))
    CS.write_input(root, NAME, f'[Image #1] <pasted_content id="a1"><system-reminder>sent from the web</system-reminder>{words}</pasted_content id="a1">',
                   "hook-prompt", ts_ms=ms(1, 1))
    pd = projects(tmp_path, [human(words, 1)])
    rows = CS.compare(root, NAME, sess=SESS, projects_dir=pd, owner=OWNER)
    assert len(rows) == 2 and [r["flag"] for r in rows] == [False, False] and all(r["drawn"] for r in rows)


# ── a void reply the screen hides on purpose is not flagged ──────────────────────────────────────────────────
VOID = "No response requested."
DELIVERED = "Another Claude session sent a message:\nfrom: alpha-session\n\nplease check the table"


def _old_void(root, ts):
    """A stub reply already on disk (written before write_reply stopped writing one for a delivered message's turn): the screen still hides it."""
    CS.append(root, NAME, frm=NAME, to="user", body=VOID, src="hook-stop", ts_ms=ts)


def test_a_void_reply_after_a_delivered_message_is_not_drawn_by_design_and_not_flagged(tmp_path, screen_from_store):
    root = state(tmp_path)
    CS.write_input(root, NAME, DELIVERED, "hook-prompt", ts_ms=ms(1))
    _old_void(root, ms(2))
    rows = CS.compare(root, NAME, sess=None, projects_dir=tmp_path / "projects", owner=OWNER)
    assert [(r["from"], r["drawn"], r["flag"]) for r in rows] == [("other", False, False), (NAME, False, False)]
    assert [r["why"] for r in rows] == ["delivered message: not drawn by design", "void reply of a delivered message's turn: not drawn by design"]
    assert all(r["why"].endswith("not drawn by design") for r in rows)


def test_a_void_reply_does_not_take_the_screen_message_with_the_same_words(tmp_path, screen_from_store):
    root = state(tmp_path)
    CS.write_input(root, NAME, "say it again", "web", ts_ms=ms(1))
    _old_void(root, ms(2))
    CS.write_input(root, NAME, DELIVERED, "hook-prompt", ts_ms=ms(3))
    _old_void(root, ms(4))
    rows = CS.compare(root, NAME, sess=None, projects_dir=tmp_path / "projects", owner=OWNER)
    assert [(r["drawn"], r["flag"]) for r in rows] == [(True, False), (True, False), (False, False), (False, False)]


def test_a_void_reply_of_a_turn_the_owner_started_is_drawn_and_flagged_when_the_screen_lacks_it(tmp_path, screen_from_store, monkeypatch):
    root = state(tmp_path)
    CS.write_input(root, NAME, "anything to report", "web", ts_ms=ms(1))
    _old_void(root, ms(2))
    rows = CS.compare(root, NAME, sess=None, projects_dir=tmp_path / "projects", owner=OWNER)
    assert [(r["drawn"], r["flag"], r["why"]) for r in rows] == [(True, False, "drawn")] * 2
    full = CS._screen_messages
    monkeypatch.setattr(CS, "_screen_messages", lambda *a, **k: [m for m in full(*a, **k) if m["role"] == "user"])
    rows = CS.compare(root, NAME, sess=None, projects_dir=tmp_path / "projects", owner=OWNER)
    assert [(r["drawn"], r["flag"]) for r in rows] == [(True, False), (False, True)]
    assert rows[1]["why"] == "not drawn by the screen path"


# ── a reply of a delivered message's turn with nothing to read is never for the owner ─────────────────────────
PEER_IN = '<cross-session-message from="demo-peer">\n[result] the demo job is done\n</cross-session-message>'


def _texts(root) -> list[str]:
    return [r["body"] for r in CS.lines(root, NAME) if r["kind"] == "text" and r["from"] == NAME]


def test_a_stub_reply_to_a_delivered_message_is_not_for_the_owner(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, PEER_IN, "hook-prompt")
    CS.write_reply(root, NAME, "No response requested.")
    CS.write_reply(root, NAME, "[pre-answer] No response requested.\n\nWrite-up: none")
    assert [r["to"] for r in CS.lines(root, NAME) if r["from"] == NAME] == ["sessions", "sessions"]


def test_a_reply_to_a_delivered_message_with_words_is_written(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, PEER_IN, "hook-prompt")
    assert CS.write_reply(root, NAME, "[for %s] The demo job is done." % OWNER) is not None
    assert CS.write_reply(root, NAME, "The demo job is done; the result is attached.") is not None      # no mark: kept in the record, not sent to his chat
    assert len(_texts(root)) == 2
    assert [r["to"] for r in CS.lines(root, NAME) if r["from"] == NAME] == ["user", "sessions"]


def test_a_stub_reply_to_the_owners_own_prompt_is_written(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "hello there", "web")
    CS.write_input(root, NAME, "hello there", "hook-prompt")      # the terminal's copy: a claim
    assert CS.write_reply(root, NAME, "No response requested.") is not None
    CS.write_input(root, NAME, PEER_IN, "hook-prompt")
    CS.write_input(root, NAME, "and a typed line in the terminal", "hook-prompt")
    assert CS.write_reply(root, NAME, "No response requested.") is not None
    assert _texts(root) == ["No response requested.", "No response requested."]


def test_a_web_message_typed_while_a_delivered_message_ran_does_not_make_its_stub_his(tmp_path):
    """The merged case: a delivered message starts the turn, the owner types in the web chat before the Stop, so his line sits between the delivered one and the
    stub. The terminal's copy (the claim) arrives only after the Stop, so he has not reached the session yet and the turn is still the delivered message's."""
    root = state(tmp_path)
    CS.write_input(root, NAME, PEER_IN, "hook-prompt")
    CS.write_input(root, NAME, "a question typed meanwhile", "web")
    CS.write_reply(root, NAME, "No response requested.")
    CS.write_input(root, NAME, "a question typed meanwhile", "hook-prompt")      # now his turn starts
    CS.write_reply(root, NAME, "No response requested.")
    assert [r["to"] for r in CS.lines(root, NAME) if r["from"] == NAME] == ["sessions", "user"]


def test_a_reply_ending_in_a_kept_marker_stores_the_ids_on_its_line(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "All done.\n<!-- kept: q:r:demo:3,q:r:demo:5 -->", ts_ms=1)
    CS.write_reply(root, NAME, "Done.\n<!-- kept: q:r:demo:7 -->\n<!-- addressed: i:a1 -->", ts_ms=2)
    CS.write_reply(root, NAME, "No marker here.", ts_ms=3)
    CS.write_reply(root, NAME, "An aside.\n<!-- kept: q:none -->\n<!-- addressed: i:a1 -->", ts_ms=4)
    rows = [r for r in CS.lines(root, NAME) if r["kind"] == "text" and r["from"] == NAME]
    assert [r.get("kept") for r in rows] == [["r:demo:3", "r:demo:5"], ["r:demo:7"], None, None]
    assert "kept" not in rows[2] and "kept" not in rows[3]


# ── a send, then the turn's final reply ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kind, interim, lands", [("answer", False, "sessions"), ("urgent", False, "sessions"), ("answer", True, "user"), ("news", False, "user")])
def test_what_a_send_leaves_for_the_final_reply_of_its_turn(tmp_path, kind, interim, lands):
    root = state(tmp_path)
    CS.write_input(root, NAME, "where are we?", src="hook-prompt", ts_ms=1000)
    rid, wrote = CS.write_send(root, NAME, "A first word.", send=kind, owner=OWNER, interim=interim, reason="writes fail now" if kind == "urgent" else "", ts_ms=2000)
    CS.write_reply(root, NAME, "Done for now.", ts_ms=3000)
    first, last = [r for r in CS.lines(root, NAME) if r["from"] == NAME]
    assert wrote and (first["id"], first["src"], first["send"], first["to"]) == (rid, "send", kind, "user")
    assert last["to"] == lands


def test_the_chat_sessions_final_reply_is_a_record_only(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    root = state(tmp_path)
    assert CS.sends_only_since(root, NAME) is None
    CS.write_input(root, NAME, "where are we?", src="hook-prompt", ts_ms=1000)
    CS.write_reply(root, NAME, "[pre-answer] Looking now.", ts_ms=2000)
    CS.write_reply(root, NAME, "All green.", ts_ms=3000)
    replies = [r for r in CS.lines(root, NAME) if r["from"] == NAME]
    assert [(r["to"], r.get("unsent")) for r in replies] == [("sessions", True)] * 2
    assert CS.sends_only_since(root, NAME) == 1000      # the start of the first turn under the rule, and a later Stop leaves it
    assert CS.sends_only_since(root, "beta") is None
    assert CS.void_last(root, NAME) is None


def test_another_sessions_final_reply_is_stored_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "some-other-chat")
    root = state(tmp_path)
    CS.write_input(root, NAME, "where are we?", src="hook-prompt", ts_ms=1000)
    CS.write_reply(root, NAME, "All green.", ts_ms=2000)
    (reply,) = [r for r in CS.lines(root, NAME) if r["from"] == NAME]
    assert reply["to"] == "user" and "unsent" not in reply and CS.sends_only_since(root, NAME) is None


@pytest.mark.parametrize("text, is_command", [("/compact", True), ("/model opus", True), ("/tmp is full", False), ("/compacted the logs", False),
                                              ("/srv/data is gone", False)])
def test_only_a_built_in_command_name_is_a_command(text, is_command):
    assert CS._is_command({"type": "attachment"}, text) is is_command


def test_a_refused_send_adds_no_line(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "where are we?", src="hook-prompt", ts_ms=1000)
    before = CS.lines(root, NAME)
    with pytest.raises(ValueError):
        CS.write_send(root, NAME, "The disk is full.", send="urgent", owner=OWNER, ts_ms=2000)
    assert CS.lines(root, NAME) == before
