"""The promise record (promises.py): one open record per `[pre-answer]` reply, opened in the same locked write as the reply's store line.

Held here: a `[pre-answer]` reply writes its record with the line (id, reply_id, text, state); other replies write none; a failed line write leaves no record; a failed
record write keeps the line and logs it; a crash between the two leaves a line with no record; a refused reply voids its record; the same id opened twice is one record. Names and texts are invented; every temporary folder is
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


def test_only_a_written_pre_answer_opens_a_record_whatever_runs_in_the_background(tmp_path):
    root = state(tmp_path)
    CS.write_reply(root, NAME, "[answer] Here is the whole comparison. The rest of the work is on the board.", bg=2)
    CS.write_reply(root, NAME, "Here is the whole comparison. The rest of the work is on the board.", bg=2)
    assert PM.all_records(root) == []
    owed = CS.write_reply(root, NAME, "[pre-answer] Filed on the board. I will explain here why the line was missing.", bg=0)
    assert [r["id"] for r in PM.all_records(root)] == [owed]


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


def test_a_failed_record_write_keeps_the_line_and_logs_once_with_its_id(tmp_path, monkeypatch, caplog):
    root = state(tmp_path)

    def failing(*a, **k):
        raise OSError("no room for the record")

    monkeypatch.setattr(PM, "_write", failing)
    with caplog.at_level("WARNING", logger="sala.chatstore"):
        rid = CS.write_reply(root, NAME, "[pre-answer] Looking.")
    assert rid == f"r:{NAME}:1" and [r["id"] for r in CS.read(root, NAME)] == [rid]
    assert PM.all_records(root) == []
    assert [r.getMessage() for r in caplog.records if rid in r.getMessage()] == [f"chat store: record for {rid} failed: OSError"]


def test_an_unwritable_record_folder_keeps_the_reply(tmp_path):
    root = state(tmp_path)
    (root / "chat-record").mkdir()
    (root / "chat-record" / "promises").write_text("a file where the folder should be")
    rid = CS.write_reply(root, NAME, "[pre-answer] Looking.")
    assert [r["id"] for r in CS.read(root, NAME)] == [rid] and PM.all_records(root) == []


class Crash(BaseException):
    """Stands for the process dying between the line and the record."""


def test_a_crash_between_line_and_record_leaves_a_line_with_no_record(tmp_path, monkeypatch):
    root = state(tmp_path)
    with monkeypatch.context() as m:
        def dies(*a, **k):
            raise Crash()
        m.setattr(PM, "open_for", dies)
        with pytest.raises(Crash):
            CS.write_reply(root, NAME, "[pre-answer] First.")
    assert [r["id"] for r in CS.read(root, NAME)] == [f"r:{NAME}:1"] and PM.all_records(root) == []
    rid = CS.write_reply(root, NAME, "[pre-answer] Second.")
    (rec,) = PM.all_records(root)
    assert rid == f"r:{NAME}:2" and rec["id"] == rec["reply_id"] == rid and rec["text"] == "Second."


def test_a_failed_record_write_leaves_no_temporary_file(tmp_path, monkeypatch):
    root = state(tmp_path)

    def failing(src, dst):
        raise OSError("rename refused")

    monkeypatch.setattr(PM.os, "replace", failing)
    CS.write_reply(root, NAME, "[pre-answer] Looking.")
    assert os.listdir(root / "chat-record" / "promises") == []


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


def test_a_void_whose_record_cannot_be_written_still_writes_its_void_line(tmp_path, monkeypatch, caplog):
    root = state(tmp_path)
    rid = CS.write_reply(root, NAME, "[pre-answer] Looking.")

    def failing(*a, **k):
        raise OSError("no room for the record")

    monkeypatch.setattr(PM, "_write", failing)
    with caplog.at_level("WARNING", logger="sala.chatstore"):
        vid = CS.void_last(root, NAME)
    assert vid is not None and [(r["id"], r["status"]) for r in CS.read(root, NAME)] == [(rid, "refused")]
    assert PM.all_records(root)[0]["state"] == "open"
    assert any(vid in r.getMessage() for r in caplog.records)
