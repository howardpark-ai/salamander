"""The chat store's key (chatstore.key_of) and the read fallback (chatstore.read_stem, read_path): a reader finds a session's file under its registry id, else its
name, else a name it had. Nothing writes the id file yet, so these tests put one there. Names are invented; the state dirs are temporary and removed at the end."""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatstore as CS
from sala_web import chatunread as CU


@pytest.fixture
def root():
    d = Path(os.environ.get("TMPDIR") or "/tmp") / f"chat-key-{uuid.uuid4().hex[:12]}"
    d.mkdir()
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def registry(root: Path, *rows: dict) -> None:
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def row(rid: str, name: str, aliases=()) -> dict:
    return {"id": rid, "name": name, "state": "live", "aliases": list(aliases)}


def put_under_id(root: Path, name: str, rid: str, body: str) -> None:
    """What a later phase will write: the lines of `name`, kept under the id. Made by writing under a scratch name and moving the file."""
    CS.append(root, "scratch-tmp", frm=name, to="user", body=body, src="hook-stop")
    os.rename(CS._dir(root) / "scratch-tmp.jsonl", CS._dir(root) / f"{rid}.jsonl")


def put_under(root: Path, stem: str, name: str, body: str) -> None:
    """A line of `name` kept in the file `stem`, as an earlier version left it (a writer now files a session with a registry row under its id)."""
    scratch = f"scratch-{uuid.uuid4().hex[:8]}"      # its own name, so the line's id is its own
    CS.append(root, scratch, frm=name, to="user", body=body, src="hook-stop")
    with open(CS._dir(root) / f"{stem}.jsonl", "ab") as f:
        f.write((CS._dir(root) / f"{scratch}.jsonl").read_bytes())
    os.unlink(CS._dir(root) / f"{scratch}.jsonl")


def bodies(root: Path, who) -> list[str]:
    return [d["body"] for d in CS.lines(root, who if isinstance(who, str) else who.name)]


def test_key_is_the_id_else_the_name():
    rid = str(uuid.uuid4())
    assert CS.key_of(SimpleNamespace(name="demo-a", agent_id=rid)) == rid
    assert CS.key_of(SimpleNamespace(name="demo-a", agent_id=None)) == "demo-a"
    assert CS.key_of(SimpleNamespace(name="demo-a")) == "demo-a"


def test_a_store_under_a_name_still_reads(root):
    rid = str(uuid.uuid4())
    CS.append(root, "demo-a", frm="demo-a", to="user", body="by name", src="hook-stop")
    assert CS.read_path(root, "demo-a") == CS._dir(root) / "demo-a.jsonl"          # no registry file
    assert bodies(root, "demo-a") == ["by name"]
    registry(root, row(rid, "demo-a"))                                              # a row, and still no id file
    assert CS.read_path(root, "demo-a") == CS._dir(root) / "demo-a.jsonl"
    assert bodies(root, "demo-a") == ["by name"]
    assert CS.read_path(root, SimpleNamespace(name="demo-a", agent_id=rid, aliases=())) == CS._dir(root) / "demo-a.jsonl"


def test_the_id_file_wins_when_both_exist(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    put_under(root, "demo-a", "demo-a", "old file")
    put_under_id(root, "demo-a", rid, "id file")
    assert CS.read_path(root, "demo-a") == CS._dir(root) / f"{rid}.jsonl"
    assert bodies(root, "demo-a") == ["id file"]
    assert CS.read_path(root, SimpleNamespace(name="demo-a", agent_id=rid, aliases=())) == CS._dir(root) / f"{rid}.jsonl"
    sig = CU.signature(root, "demo-a")
    assert sig is not None and sig[1] == (CS._dir(root) / f"{rid}.jsonl").stat().st_size


def test_an_old_name_finds_the_id_file(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-b", aliases=["demo-a"]))
    put_under_id(root, "demo-b", rid, "id file")
    assert CS.read_path(root, "demo-a") == CS._dir(root) / f"{rid}.jsonl"
    assert bodies(root, "demo-a") == ["id file"]


def test_a_file_under_an_old_name_is_read_when_there_is_no_other(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-b", aliases=["demo-a"]))
    put_under(root, "demo-a", "demo-a", "from before the rename")
    assert bodies(root, "demo-b") == ["from before the rename"]
    put_under(root, "demo-b", "demo-b", "by the new name")
    assert bodies(root, "demo-b") == ["by the new name"]                            # the name file comes before an old name's
    CS.append(root, "demo-b", frm="demo-b", to="user", body="a write", src="hook-stop")      # a write moves both under the id, and loses neither
    assert sorted(bodies(root, "demo-b")) == ["a write", "by the new name", "from before the rename"] and bodies(root, "demo-b")[-1] == "a write"


def test_an_old_name_two_sessions_had_belongs_to_neither(root):
    registry(root, row(str(uuid.uuid4()), "demo-b", ["demo-a"]), row(str(uuid.uuid4()), "demo-c", ["demo-a"]))
    CS.append(root, "demo-b", frm="demo-b", to="user", body="b", src="hook-stop")
    assert CS.read_path(root, "demo-a") == CS._dir(root) / "demo-a.jsonl"


def test_a_bad_name_writes_and_reads_nothing(root):
    for bad in ("", "../x", ".hidden", "a/b", "x" * 300):
        with pytest.raises(ValueError):
            CS.read_stem(root, bad)
        with pytest.raises(ValueError):
            CS.append(root, bad, frm="user", to="demo-a", body="x", src="web")
    assert not CS._dir(root).exists() or list(CS._dir(root).iterdir()) == []
    assert CU.signature(root, "../x") is None


def test_an_alias_another_live_session_now_holds_is_skipped(root):
    """`demo-a` was once `demo-x`; `demo-b` holds that name now and has its file. `demo-a` must not be handed `demo-b`'s chat."""
    ida, idb = str(uuid.uuid4()), str(uuid.uuid4())
    registry(root, row(ida, "demo-a", aliases=["demo-x"]), row(idb, "demo-x"))
    put_under(root, "demo-x", "demo-x", "belongs to the new demo-x")
    as_row = SimpleNamespace(name="demo-a", agent_id=ida, aliases=("demo-x",))
    as_row_no_id = SimpleNamespace(name="demo-a", agent_id=None, aliases=("demo-x",))
    for who in ("demo-a", as_row, as_row_no_id):
        assert CS.read_path(root, who) == CS._dir(root) / "demo-a.jsonl"
    assert bodies(root, "demo-a") == []
    assert bodies(root, "demo-x") == ["belongs to the new demo-x"]                  # the holder still reads its own file
    CS.append(root, "demo-a", frm="demo-a", to="user", body="mine", src="hook-stop")
    for who in ("demo-a", as_row):
        assert CS.read_path(root, who) == CS._dir(root) / f"{ida}.jsonl"            # the writer files it under the id; demo-x's file stays where it is
    assert (CS._dir(root) / "demo-x.jsonl").is_file()
    assert bodies(root, "demo-a") == ["mine"]


def test_an_alias_held_by_a_retired_row_or_by_nobody_still_resolves(root):
    ida, idb = str(uuid.uuid4()), str(uuid.uuid4())
    gone = row(idb, "demo-x")
    gone["state"] = "retired"
    registry(root, row(ida, "demo-a", aliases=["demo-x", "demo-b"]), gone)
    put_under(root, "demo-x", "demo-x", "old name file")
    assert bodies(root, "demo-a") == ["old name file"]                              # the row that held it is retired
    assert CS.read_path(root, SimpleNamespace(name="demo-a", agent_id=ida, aliases=("demo-x",))) == CS._dir(root) / "demo-x.jsonl"
    put_under(root, "demo-b", "demo-b", "genuine alias")
    registry(root, row(ida, "demo-a", aliases=["demo-b"]))                          # no other row holds the alias
    assert CS.read_path(root, "demo-a") == CS._dir(root) / "demo-b.jsonl"


def test_has_reply_reads_the_writers_file(root):
    """`has_reply` looks where the writer writes (the id once there is a row), and counts a line written under a name only this session had."""
    rid = str(uuid.uuid4())
    NOW = int(time.time() * 1000) - 60_000      # recent: an older line would roll out of the live file
    CS.write_reply(root, "demo-a", "The tide chart is updated.", ts_ms=NOW)      # no registry yet: the name's own file, as a session written before the move has
    registry(root, row(rid, "demo-b", aliases=["demo-a"]))
    assert not CS.has_reply(root, "demo-a", "The tide chart is updated.", NOW)      # not moved yet: the id file is where a writer writes, and `append_recovered` asks again after the move
    CS.write_reply(root, "demo-b", "By the name.", ts_ms=NOW)      # moves the old name's file under the id first
    assert (CS._dir(root) / f"{rid}.jsonl").is_file() and not (CS._dir(root) / "demo-a.jsonl").exists()
    assert CS.has_reply(root, "demo-b", "By the name.", NOW)
    assert CS.has_reply(root, "demo-b", "The tide chart is updated.", NOW)      # written under the name the session had: still its own reply
