"""The move-list handoff (`handoff.py`): a reply held for a day files one board item, once, and only then.

Held here, on made-up transcripts and a fake post (the board is never called):
  - a row that is not due (held three hours) files nothing;
  - a due row (held a day) files one item through the post, with the reply's uuid in the request id; a second tick files nothing, and a new process
    (an empty attempts dict, the same state file) files nothing either;
  - a post that fails is not recorded: the next tick inside ten minutes does not try again, the first one after them does, and one that then works is recorded;
  - a filing whose record cannot be written is not counted, and is tried again after the same wait;
  - a reply that is drawn (the row is gone from the strip) files nothing, before the day or after it, and a reply drawn after its item was filed files nothing more;
  - the words: plain English, a subject of at most 80 characters with the scope in front, no reply text, what to do;
  - the board client's call: the arguments it is run with, the item read from stdout, a refusal raised.

All names are invented. Each test writes under its own tmp_path, which pytest removes."""

from __future__ import annotations

import json
import subprocess

from sala_web import handoff as HO
from helpers_chat_held import HELD, held_world, w  # noqa: F401  (w is the fixture)

DAY = 24 * 3600


class Board:
    """The post, faked: records what it was asked and answers `item-N`, or raises while `fail` is set."""

    def __init__(self):
        self.calls: list[tuple[str, str, str]] = []
        self.fail = False

    def __call__(self, subject, text, rid):
        self.calls.append((subject, text, rid))
        if self.fail:
            raise RuntimeError("the board was not reached")
        return f"item-{len(self.calls)}"


def due_rows(w):
    held_world(w)
    rows = w.rows(DAY + 60)
    assert [(r["state"], r["due_handoff"], r["answer"]) for r in rows] == [("answer-ready", True, "rB")]
    return rows


def test_a_row_held_three_hours_files_nothing(w, tmp_path):
    held_world(w)
    rows = w.rows(3 * 3600)
    post, state = Board(), tmp_path / HO.FILE_NAME
    assert HO.tick(rows, 1000.0, state, post, {}) == []
    assert post.calls == [] and not state.exists()


def test_a_due_row_files_one_item_and_a_second_tick_files_nothing(w, tmp_path):
    rows = due_rows(w)
    post, state, tried = Board(), tmp_path / HO.FILE_NAME, {}
    assert HO.tick(rows, 1000.0, state, post, tried, "Ava", "alpha") == ["rB"]
    assert HO.tick(rows, 1060.0, state, post, tried, "Ava", "alpha") == []
    assert HO.tick(rows, 9999.0, state, post, tried, "Ava", "alpha") == []        # long after the retry wait too: filed rows are never filed again
    assert [c[2] for c in post.calls] == ["handoff-rB"]
    assert json.loads(state.read_text())["filed"] == {"rB": "item-1"}


def test_a_restart_keeps_the_record(w, tmp_path):
    rows = due_rows(w)
    state = tmp_path / HO.FILE_NAME
    HO.tick(rows, 1000.0, state, Board(), {})
    later = Board()                                                      # a new process: nothing in memory, the same state file
    assert HO.tick(rows, 99999.0, state, later, {}) == []
    assert later.calls == []


def test_a_failed_post_is_not_recorded_and_is_retried_after_ten_minutes(w, tmp_path):
    rows = due_rows(w)
    post, state, tried = Board(), tmp_path / HO.FILE_NAME, {}
    post.fail = True
    assert HO.tick(rows, 1000.0, state, post, tried) == []
    assert not state.exists() and len(post.calls) == 1
    assert HO.tick(rows, 1000.0 + HO.RETRY_S - 1, state, post, tried) == []        # inside the cap: no new attempt
    assert len(post.calls) == 1
    post.fail = False
    assert HO.tick(rows, 1000.0 + HO.RETRY_S, state, post, tried) == ["rB"]        # the cap passed: tried again, and it worked
    assert len(post.calls) == 2 and post.calls[0][2] == post.calls[1][2]
    assert HO.load(state) == {"rB": "item-2"}


def test_a_failure_is_logged_in_the_web_log(w, tmp_path, caplog):
    rows = due_rows(w)
    post = Board()
    post.fail = True
    with caplog.at_level("WARNING", logger="sala_web"):
        HO.tick(rows, 1000.0, tmp_path / HO.FILE_NAME, post, {})
    assert any("not filed" in r.getMessage() and "not reached" in r.getMessage() for r in caplog.records)


def test_six_failed_attempts_stop_the_retries_and_say_so_once(w, tmp_path, caplog):
    rows = due_rows(w)
    post, state, tried, fails = Board(), tmp_path / HO.FILE_NAME, {}, {}
    post.fail = True
    with caplog.at_level("WARNING", logger="sala_web"):
        for i in range(HO.MAX_FAILS + 3):
            HO.tick(rows, 1000.0 + i * HO.RETRY_S, state, post, tried, fails=fails)
    assert len(post.calls) == HO.MAX_FAILS                                 # no seventh attempt
    assert sum("not trying again" in r.getMessage() for r in caplog.records) == 1
    post.fail = False
    assert HO.tick(rows, 99999.0, state, post, tried, fails=fails) == [] and len(post.calls) == HO.MAX_FAILS
    assert HO.tick(rows, 99999.0, state, post, {}, fails={}) == ["rB"]     # a restart (memory only) starts over


def test_a_record_that_cannot_be_written_is_not_counted(w, tmp_path):
    rows = due_rows(w)
    blocker = tmp_path / "file-not-folder"
    blocker.write_text("x")
    state, post, tried = blocker / HO.FILE_NAME, Board(), {}
    assert HO.tick(rows, 1000.0, state, post, tried) == []
    assert HO.tick(rows, 1000.0 + HO.RETRY_S, state, post, tried) == []
    assert len(post.calls) == 2                                           # tried again after the wait, the same request id each time
    assert {c[2] for c in post.calls} == {"handoff-rB"}


def test_a_reply_drawn_before_the_day_files_nothing(w, tmp_path):
    held_world(w)
    w.draw("rB", 3600)
    rows = w.rows(DAY + 60)
    assert rows == []
    post = Board()
    assert HO.tick(rows, 1000.0, tmp_path / HO.FILE_NAME, post, {}) == [] and post.calls == []


def test_a_reply_drawn_after_it_was_filed_files_nothing_more(w, tmp_path):
    rows = due_rows(w)
    post, state, tried = Board(), tmp_path / HO.FILE_NAME, {}
    HO.tick(rows, 1000.0, state, post, tried)
    w.draw("rB", DAY + 120)
    rows = w.rows(DAY + 180)
    assert rows == []
    assert HO.tick(rows, 5000.0, state, post, tried) == [] and len(post.calls) == 1
    assert HO.load(state) == {"rB": "item-1"}                            # the record stays; nothing is closed from here


def test_the_words_are_plain_and_the_subject_is_short(w):
    [row] = due_rows(w)
    subject, text = HO.words(row, "Ava", "alpha")
    assert subject == "[alpha] A reply from Ava has waited a day unread"
    assert "waited a day" in text and "Ask about it in the chat" in text
    assert HELD not in text and HELD not in subject and "starts" not in text      # no reply text travels with the item
    long_subject, _ = HO.words(row, "N" * 200, "alpha")
    assert len(long_subject) <= HO.SUBJECT_MAX
    bare, _ = HO.words({}, "", "")
    assert bare == "A reply from chat has waited a day unread"


def test_the_client_call_and_its_refusal(w):
    seen = {}

    def run(args, **kw):
        seen["args"], seen["kw"] = args, kw
        return subprocess.CompletedProcess(args, 0, "item-7\n", "")

    post = HO.client_post(["python3", "client.py"], "proj", run)
    assert post("[alpha] Subject", "the text", "handoff-rB") == "item-7"
    a = seen["args"]
    assert a[:6] == ["python3", "client.py", "post", "question", "--project", "proj"]
    assert a[a.index("--request-id") + 1] == "handoff-rB" and a[a.index("--subject") + 1] == "[alpha] Subject"
    assert a[a.index("--recommended") + 1] == "Read it" and seen["kw"]["input"] == "the text"

    def refuse(args, **kw):
        return subprocess.CompletedProcess(args, 1, "", "stackshot: question not filed [400] no")

    try:
        HO.client_post(["python3", "client.py"], "proj", refuse)("s", "t", "r")
    except RuntimeError as e:
        assert "client exit 1" in str(e)
    else:
        raise AssertionError("a refusal must raise")
    try:
        HO.client_post([], "proj", run)("s", "t", "r")
    except RuntimeError as e:
        assert "no stackshot client" in str(e)
    else:
        raise AssertionError("no client must raise")
