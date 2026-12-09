"""The reader of the Stop hook's reply class record (replyclass.py; the hook writes it, lib/hook.sh THE REPLY CLASS, tests/replyclass.sh).

What a wrong version costs: the answer gate (a later stage) would read a turn's class wrong, or fail on a damaged file. Held here:

- `records` gives a session's records oldest first and skips a line that is not a record; a missing file, an unreadable one and a session id that
  could name another path read as none;
- `last_at_or_before` gives the newest record at or before a time (a record at exactly that time counts) and None when none is that old;
- the state folder follows XDG_STATE_HOME.

All names are invented."""

from __future__ import annotations

import json

from sala_web import replyclass as RC


def rec(at, cls="answer", open_lines=0, background=0, session="s1"):
    return {"v": 1, "session": session, "at": at, "open_lines": open_lines, "background": background, "class": cls}


def write(folder, session, lines):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{session}.jsonl").write_text("\n".join(l if isinstance(l, str) else json.dumps(l) for l in lines) + "\n", encoding="utf-8")


def test_records_oldest_first_and_skips_bad_lines(tmp_path):
    write(tmp_path, "s1", [rec(300, "pre-answer", 1), "not json", rec(100), json.dumps({"class": "answer"}), json.dumps(rec(200, "other")), "[1]",
                           json.dumps({**rec(250), "at": True}), rec(200, "pre-answer", 0, 2)])
    got = RC.records("s1", tmp_path)
    assert [r["at"] for r in got] == [100, 200, 300]
    assert got[1]["background"] == 2 and got[2]["class"] == "pre-answer"


def test_a_record_without_open_lines_reads_as_a_record(tmp_path):
    write(tmp_path, "s1", [{"v": 1, "session": "s1", "at": 5, "background": 1, "class": "pre-answer"}, rec(6, "answer", 3)])
    assert [r["at"] for r in RC.records("s1", tmp_path)] == [5, 6]


def test_missing_unreadable_and_unsafe_ids_read_as_none(tmp_path):
    assert RC.records("nope", tmp_path) == []
    (tmp_path / "bin.jsonl").write_bytes(b"\xff\xfe\x00")
    assert RC.records("bin", tmp_path) == []
    write(tmp_path, "s1", [rec(1)])
    for bad in ("", ".", "..", "../s1", "a/b", ".hidden"):
        assert RC.records(bad, tmp_path) == []
    assert RC.last_at_or_before("", 10, tmp_path) is None


def test_a_bad_byte_spoils_its_line_only_and_a_long_file_is_read_by_its_tail(tmp_path):
    (tmp_path / "s1.jsonl").write_bytes(json.dumps(rec(1)).encode() + b"\n\xff\xfe bad\n" + json.dumps(rec(2)).encode() + b"\n")
    assert [r["at"] for r in RC.records("s1", tmp_path)] == [1, 2]
    lines = [rec(i) for i in range(1, 20000)]   # about 3 MB: more than the tail
    write(tmp_path, "big", lines)
    got = RC.records("big", tmp_path)
    assert 0 < len(got) < len(lines) and got[-1]["at"] == 19999
    assert [r["at"] for r in got] == list(range(got[0]["at"], 20000))   # no half line, no gap


def test_last_at_or_before(tmp_path):
    write(tmp_path, "s1", [rec(100, "answer"), rec(200, "pre-answer", 1), rec(300, "answer")])
    assert RC.last_at_or_before("s1", 99, tmp_path) is None
    assert RC.last_at_or_before("s1", 100, tmp_path)["class"] == "answer"
    assert RC.last_at_or_before("s1", 250, tmp_path)["at"] == 200
    assert RC.last_at_or_before("s1", 250.5, tmp_path)["class"] == "pre-answer"
    assert RC.last_at_or_before("s1", 10**9, tmp_path)["at"] == 300
    assert RC.last_at_or_before("other", 10**9, tmp_path) is None


def test_folder_follows_xdg_state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    write(tmp_path / "salamander" / "replyclass", "s1", [rec(5, "pre-answer", 2)])
    assert RC.records("s1")[0]["open_lines"] == 2
    assert RC.last_at_or_before("s1", 5)["class"] == "pre-answer"
