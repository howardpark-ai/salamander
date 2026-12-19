"""The chat store's key (chatstore.key_of) and where a session's record is read: under its registry id, else its name when it has no row. There is no fallback to a name
file or to an old name once a row owns the session (the one-time sweep, chatstore.sweep, moves what is left; see test_chat_store_by_id.py). Names and ids are invented; the
state dirs are pytest's."""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatstore as CS
from sala_web import chatunread as CU


def registry(root: Path, *rows: dict) -> None:
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def row(rid: str, name: str, aliases=()) -> dict:
    return {"id": rid, "name": name, "state": "live", "aliases": list(aliases)}


def put_under_id(root: Path, name: str, rid: str, body: str) -> None:
    """The lines of `name`, kept under the id. Made by writing under a scratch name and moving the file."""
    CS.append(root, "scratch-tmp", frm=name, to="user", body=body, src="hook-stop")
    os.rename(CS._dir(root) / "scratch-tmp.jsonl", CS._dir(root) / f"{rid}.jsonl")


def bodies(root: Path, who) -> list[str]:
    return [d["body"] for d in CS.lines(root, who if isinstance(who, str) else who.name)]


def test_key_is_the_id_else_the_name():
    rid = str(uuid.uuid4())
    assert CS.key_of(SimpleNamespace(name="demo-a", agent_id=rid)) == rid
    assert CS.key_of(SimpleNamespace(name="demo-a", agent_id=None)) == "demo-a"
    assert CS.key_of(SimpleNamespace(name="demo-a")) == "demo-a"


def test_a_session_with_no_row_is_read_under_its_name(tmp_path):
    CS.append(tmp_path, "demo-a", frm="demo-a", to="user", body="by name", src="hook-stop")
    assert CS.live_path(tmp_path, "demo-a") == CS._dir(tmp_path) / "demo-a.jsonl"          # no registry file
    assert bodies(tmp_path, "demo-a") == ["by name"]
    registry(tmp_path, row("demo-id-9", "demo-other"))
    assert CS.live_path(tmp_path, "demo-a") == CS._dir(tmp_path) / "demo-a.jsonl"          # a registry, and no row of this name


def test_a_row_means_the_id_file_and_only_it(tmp_path):
    rid = str(uuid.uuid4())
    scratch = "demo-old"
    CS.append(tmp_path, "demo-a", frm="demo-a", to="user", body="old name file", src="hook-stop")
    registry(tmp_path, row(rid, "demo-a"))
    who = SimpleNamespace(name="demo-a", agent_id=rid, aliases=())
    assert CS.live_path(tmp_path, "demo-a") == CS._dir(tmp_path) / f"{rid}.jsonl" == CS.live_path(tmp_path, who)
    assert bodies(tmp_path, "demo-a") == []                                               # the name file is not read; the sweep or a write moves it
    put_under_id(tmp_path, scratch, rid, "id file")
    assert bodies(tmp_path, "demo-a") == ["id file"]
    sig = CU.signature(tmp_path, "demo-a")
    assert sig is not None and sig[1] == (CS._dir(tmp_path) / f"{rid}.jsonl").stat().st_size


def test_an_old_name_reads_the_id_file_of_its_session(tmp_path):
    rid = str(uuid.uuid4())
    registry(tmp_path, row(rid, "demo-b", aliases=["demo-a"]))
    put_under_id(tmp_path, "demo-b", rid, "id file")
    assert CS.live_path(tmp_path, "demo-a") == CS._dir(tmp_path) / f"{rid}.jsonl"
    assert bodies(tmp_path, "demo-a") == ["id file"]


def test_a_file_under_an_old_name_is_moved_by_a_write_not_read(tmp_path):
    rid = str(uuid.uuid4())
    CS.append(tmp_path, "demo-a", frm="demo-a", to="user", body="from before the rename", src="hook-stop")
    registry(tmp_path, row(rid, "demo-b", aliases=["demo-a"]))
    assert bodies(tmp_path, "demo-b") == []
    CS.append(tmp_path, "demo-b", frm="demo-b", to="user", body="a write", src="hook-stop")      # a write moves the old name's file under the id, and loses nothing
    assert bodies(tmp_path, "demo-b") == ["from before the rename", "a write"]
    assert not (CS._dir(tmp_path) / "demo-a.jsonl").exists()


def test_an_old_name_two_sessions_had_belongs_to_neither(tmp_path):
    registry(tmp_path, row(str(uuid.uuid4()), "demo-b", ["demo-a"]), row(str(uuid.uuid4()), "demo-c", ["demo-a"]))
    CS.append(tmp_path, "demo-b", frm="demo-b", to="user", body="b", src="hook-stop")
    assert CS.live_path(tmp_path, "demo-a") == CS._dir(tmp_path) / "demo-a.jsonl"


def test_a_bad_name_writes_and_reads_nothing(tmp_path):
    for bad in ("", "../x", ".hidden", "a/b", "x" * 300):
        with pytest.raises(ValueError):
            CS.write_stem(tmp_path, bad)
        with pytest.raises(ValueError):
            CS.append(tmp_path, bad, frm="user", to="demo-a", body="x", src="web")
    assert not CS._dir(tmp_path).exists() or list(CS._dir(tmp_path).iterdir()) == []
    assert CU.signature(tmp_path, "../x") is None


def test_an_alias_another_live_session_now_holds_is_not_this_sessions(tmp_path):
    """`demo-a` was once `demo-x`; `demo-b` holds that name now and has its file. A write by `demo-a` leaves `demo-b`'s file where it is."""
    ida, idb = str(uuid.uuid4()), str(uuid.uuid4())
    registry(tmp_path, row(ida, "demo-a", aliases=["demo-x"]), row(idb, "demo-x"))
    put_under_id(tmp_path, "demo-x", idb, "belongs to the new demo-x")
    assert bodies(tmp_path, "demo-a") == []
    assert bodies(tmp_path, "demo-x") == ["belongs to the new demo-x"]
    CS.append(tmp_path, "demo-a", frm="demo-a", to="user", body="mine", src="hook-stop")
    assert CS.live_path(tmp_path, "demo-a") == CS._dir(tmp_path) / f"{ida}.jsonl"
    assert (CS._dir(tmp_path) / f"{idb}.jsonl").is_file()
    assert bodies(tmp_path, "demo-a") == ["mine"] and bodies(tmp_path, "demo-x") == ["belongs to the new demo-x"]


def test_has_reply_reads_the_writers_file(tmp_path):
    """`has_reply` looks where the writer writes (the id once there is a row), and counts a line written under a name only this session had."""
    rid = str(uuid.uuid4())
    NOW = int(time.time() * 1000) - 60_000      # recent: an older line would roll out of the live file
    CS.write_reply(tmp_path, "demo-a", "The tide chart is updated.", ts_ms=NOW)      # no registry yet: the name's own file, as a session written before the move has
    registry(tmp_path, row(rid, "demo-b", aliases=["demo-a"]))
    assert not CS.has_reply(tmp_path, "demo-a", "The tide chart is updated.", NOW)      # not moved yet: the id file is where a writer writes, and `append_recovered` asks again after the move
    CS.write_reply(tmp_path, "demo-b", "By the name.", ts_ms=NOW)      # moves the old name's file under the id first
    assert (CS._dir(tmp_path) / f"{rid}.jsonl").is_file() and not (CS._dir(tmp_path) / "demo-a.jsonl").exists()
    assert CS.has_reply(tmp_path, "demo-b", "By the name.", NOW)
    assert CS.has_reply(tmp_path, "demo-b", "The tide chart is updated.", NOW)      # written under the name the session had: still its own reply
