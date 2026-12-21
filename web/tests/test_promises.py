"""The promise record (promises.py): one open record per `[pre-answer]` reply, opened in the same locked write as the reply's store line.

Held here: a `[pre-answer]` reply writes its record with the line (id, reply_id, text, state); other replies write none; a write that fails (the line's or the
record's) leaves both or neither; a refused reply voids its record; the same id opened twice is one record. Names and texts are invented; every temporary folder is
removed as the test ends."""

from __future__ import annotations

import os
import shutil

import pytest

from sala_web import chatstore as CS
from sala_web import promises as PM

NAME = "demo-chat"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def state(tmp_path):
    d = tmp_path / "state"
    d.mkdir(exist_ok=True)
    return d


def test_a_pre_answer_reply_opens_one_record_with_its_line(tmp_path):
    root = state(tmp_path)
    rid = CS.write_reply(root, NAME, "[pre-answer] Looking into the sync. Back soon.", ts_ms=5)
    (rec,) = PM.all_records(root)
    assert rec == {"id": rid, "session": NAME, "sid": NAME, "reply_id": rid, "opened_at": 5, "text": "Looking into the sync.", "state": "open"}
    assert rid == f"r:{NAME}:1" and [r["id"] for r in CS.read(root, NAME)] == [rid]


def test_a_reply_with_another_label_or_none_opens_no_record(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "[answer] Done.")
    CS.write_reply(root, NAME, "No label.")
    CS.write_turn_end(root, NAME)
    assert PM.all_records(root) == []


def test_each_pre_answer_gets_its_own_record_numbered_with_its_line(tmp_path):
    root = state(tmp_path)
    a = CS.write_reply(root, NAME, "[pre-answer] One.")
    CS.write_reply(root, NAME, "[answer] Two.")
    b = CS.write_reply(root, NAME, "[pre-answer] Three.")
    assert [r["id"] for r in PM.all_records(root)] == [a, b] and a != b


def test_a_failed_line_write_leaves_no_record(tmp_path, monkeypatch):
    root = state(tmp_path)
    real = os.write

    def failing(fd, data):
        if b'"kind":"text"' in data:
            raise OSError("disk says no")
        return real(fd, data)

    monkeypatch.setattr(CS.os, "write", failing)
    with pytest.raises(OSError):
        CS.append(root, NAME, frm=NAME, to="user", body="Looking.", label="pre-answer", within=lambda line, stem: PM.open_for(root, NAME, line, stem))
    assert PM.all_records(root) == [] and CS.read(root, NAME) == []
    assert CS.safely(CS.write_reply, root, NAME, "[pre-answer] Looking.") is None
    assert PM.all_records(root) == [] and CS.read(root, NAME) == []


def test_a_failed_record_write_leaves_no_line(tmp_path, monkeypatch):
    root = state(tmp_path)

    def failing(*a, **k):
        raise OSError("no room for the record")

    monkeypatch.setattr(PM, "_write", failing)
    assert CS.safely(CS.write_reply, root, NAME, "[pre-answer] Looking.") is None
    assert PM.all_records(root) == [] and CS.read(root, NAME) == []


def test_a_refused_reply_voids_its_record(tmp_path):
    root = state(tmp_path)
    rid = CS.write_reply(root, NAME, "[pre-answer] First try.")
    CS.write_reply(root, NAME, "[pre-answer] Second try.")
    first, second = PM.all_records(root)
    assert first["state"] == second["state"] == "open"
    assert CS.void_last(root, NAME) is not None      # the last stored reply is the second try
    first, second = PM.all_records(root)
    assert (first["id"], first["state"]) == (rid, "open") and second["state"] == "void"
    assert CS.void_last(root, NAME) is None and PM.all_records(root)[1]["state"] == "void"


def test_voiding_a_reply_that_never_had_a_record_changes_nothing(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "Plain reply.")
    assert CS.void_last(root, NAME) is not None and PM.all_records(root) == []


def test_a_reply_stored_refused_opens_a_void_record(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "[pre-answer] Looking.", status="refused")
    (rec,) = PM.all_records(root)
    assert rec["state"] == "void"


def test_opening_one_id_twice_is_one_record(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "[pre-answer] Looking. More.", ts_ms=7)
    (line,) = CS.read(root, NAME)
    again = {"id": line["id"], "seq": line["seq"], "ts": line["ts"], "body": line["body"], "status": "ok"}
    PM.open_for(root, NAME, again, NAME)
    assert len(PM.all_records(root)) == 1 and sorted(os.listdir(root / "chat-record" / "promises")) == [f"{NAME}.1.json"]


def test_a_repeated_write_of_the_same_text_is_a_second_line_with_its_own_record(tmp_path):
    root = state(tmp_path)
    a = CS.write_reply(root, NAME, "[pre-answer] Looking.")
    b = CS.write_reply(root, NAME, "[pre-answer] Looking.")
    assert [r["id"] for r in PM.all_records(root)] == [a, b]
    assert len({r["id"] for r in PM.all_records(root)}) == 2
