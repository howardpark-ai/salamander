"""The chat store (chatstore.py), stage 1: the store is written and read, and the screen is not switched to it.

The case that started it: a chat session wrote a reply in a turn another session started, with no `[for <owner>]` mark. The screen path (chatthread.answer) hides
such a reply, so the owner never saw it. Here that reply is a store line, the screen path does not draw it, and `compare` flags it.

Held here: the failing case end to end; numbering and the lock with two writers (threads and processes); a write with no web server and no network at all; a refused
reply is stored refused and never flagged; `[pre-answer]` and `[answer]` are stored as labels (no request is closed here); input lines from the terminal and from the
web, the terminal's copy of a web message claimed instead of doubled, a delivered message told from typed input; a write that fails never raises into the caller;
the reader's root refusal; the command line. Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import multiprocessing
import os
import shutil
import socket
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatstore as CS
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


def test_a_delivered_message_is_not_the_owners_input(tmp_path):
    root = state(tmp_path)
    CS.write_input(root, NAME, "Another Claude session sent a message:\nfrom: demo-other\n\nhello", "hook-prompt")
    CS.write_input(root, NAME, "<task-notification><task-id>t1</task-id></task-notification>", "hook-prompt")
    assert [r["from"] for r in CS.read(root, NAME)] == ["other", "other"]


TIMER = "# Autonomous loop check\n\nYou're being invoked on a timer while the user is away or occupied. Keep the work moving."


@pytest.mark.parametrize("text", [TIMER, "[write-up check] On your previous reply, a claim has no source.",
                                  "This session is being continued from a previous conversation that ran out of context."])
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
