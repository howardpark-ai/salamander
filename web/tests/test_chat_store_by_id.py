"""The one-time sweep of the chat store (`python3 -m sala_web.chatstore adopt-all`) and the end of the name key: a file kept under a name moves to its session's registry
id when exactly one live registry row owns the name, and every other file stays where it is. Names are `demo-*`, ids are made up here; the state dirs are pytest's."""

from __future__ import annotations

import gzip
import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from sala_web import chatstore as CS
from sala_web import sessionref as SR


def registry(root: Path, *rows: dict) -> None:
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def row(rid: str, name: str, aliases=(), state: str = "live") -> dict:
    return {"id": rid, "name": name, "state": state, "aliases": list(aliases), "created": "2026-01-01T00:00:00Z"}


def put(root: Path, stem: str, session: str, *bodies: str) -> None:
    """Lines of `session`, kept in the file `stem`, as an older version left them (a writer now files a session with a row under its id)."""
    d = CS._dir(root)
    d.mkdir(parents=True, exist_ok=True)
    scratch = f"scratch-{uuid.uuid4().hex[:8]}"
    for b in bodies:
        CS.append(root, scratch, frm=session, to="user", body=b, src="hook-stop")
    data = (d / f"{scratch}.jsonl").read_bytes().replace(f"r:{scratch}:".encode(), f"r:{session}:".encode())
    with open(d / f"{stem}.jsonl", "ab") as f:
        f.write(data)
    os.unlink(d / f"{scratch}.jsonl")
    os.unlink(d / f"{scratch}.lock")


def ids_in(root: Path, *stems: str) -> set[str]:
    return CS._count_lines(CS._dir(root), list(stems))[1]


def snapshot(root: Path) -> dict[str, bytes]:
    d = CS._dir(root)
    return {n: (d / n).read_bytes() for n in sorted(os.listdir(d)) if not n.endswith(".lock")}


@pytest.fixture
def rids():
    return [f"demo-id-{i}" for i in (1, 2, 3, 4)]


def test_the_sweep_moves_a_resolvable_name_file_and_keeps_every_line_id(tmp_path, rids):
    put(tmp_path, "demo-a", "demo-a", "one", "two")
    put(tmp_path, "demo-b", "demo-b", "three")
    d = CS._dir(tmp_path)
    with gzip.open(d / "demo-a.2025-12-01.0.jsonl.gz", "wb") as g:      # a rolled file of the first session moves with it
        g.write(b'{"v":1,"id":"r:demo-a:0","seq":0,"from":"demo-a","to":"user","kind":"text","status":"ok","body":"old","ts":1,"day":"2025-12-01","src":"hook-stop"}\n')
    registry(tmp_path, row(rids[0], "demo-a"), row(rids[1], "demo-b"))
    before = ids_in(tmp_path, "demo-a", "demo-b")
    out = CS.sweep(tmp_path)
    assert (out["moved"], out["errors"], out["ids_lost"]) == (2, 0, 0)
    assert out["lines_before"] == out["lines_after"] == 4
    assert ids_in(tmp_path, rids[0], rids[1]) == before and len(before) == 4
    assert sorted(n for n in os.listdir(d) if not n.endswith(".lock")) == sorted([f"{rids[0]}.jsonl", f"{rids[0]}.2025-12-01.0.jsonl.gz", f"{rids[1]}.jsonl"])
    assert [r["body"] for r in CS.lines(tmp_path, "demo-a")] == ["one", "two"]      # a reader finds it by the name, under the id


def test_a_name_that_no_live_row_owns_alone_is_left_untouched(tmp_path, rids):
    put(tmp_path, "demo-orphan", "demo-orphan", "no row")
    put(tmp_path, "demo-gone", "demo-gone", "retired row")
    put(tmp_path, "demo-twice", "demo-twice", "two rows")
    put(tmp_path, "demo-ok", "demo-ok", "fine")
    registry(tmp_path, row(rids[0], "demo-gone", state="retired"), row(rids[1], "demo-twice"), row(rids[2], "demo-twice"), row(rids[3], "demo-ok"))
    left = {n: b for n, b in snapshot(tmp_path).items() if n != "demo-ok.jsonl"}
    out = CS.sweep(tmp_path)
    assert (out["moved"], out["left_no_row"], out["left_retired"], out["left_ambiguous"], out["ids_lost"]) == (1, 1, 1, 1, 0)
    after = snapshot(tmp_path)
    assert {n: after[n] for n in left} == left                      # the three files are the very bytes they were
    assert f"{rids[3]}.jsonl" in after and "demo-ok.jsonl" not in after
    assert [r["body"] for r in CS.lines(tmp_path, "demo-orphan")] == ["no row"]      # no row: the name is its key, as before
    assert CS.lines(tmp_path, "demo-gone") == []      # a retired row owns the name: read under its id, where nothing is, never from the old name file


def test_a_second_run_moves_nothing(tmp_path, rids):
    put(tmp_path, "demo-a", "demo-a", "one")
    put(tmp_path, "demo-orphan", "demo-orphan", "x")
    registry(tmp_path, row(rids[0], "demo-a"))
    assert CS.sweep(tmp_path)["moved"] == 1
    snap = snapshot(tmp_path)
    again = CS.sweep(tmp_path)
    assert (again["moved"], again["errors"], again["ids_lost"], again["left_no_row"]) == (0, 0, 0, 1)
    assert snapshot(tmp_path) == snap


def test_it_merges_into_an_id_file_that_is_already_there(tmp_path, rids):
    put(tmp_path, rids[0], "demo-old", "on the id")
    put(tmp_path, "demo-a", "demo-a", "by the name", "again")
    registry(tmp_path, row(rids[0], "demo-a"))
    before = ids_in(tmp_path, rids[0], "demo-a")
    out = CS.sweep(tmp_path)
    assert (out["moved"], out["merged"], out["ids_lost"]) == (1, 1, 0)
    assert ids_in(tmp_path, rids[0]) == before and len(before) == 3
    assert sorted(r["body"] for r in CS.lines(tmp_path, "demo-a")) == ["again", "by the name", "on the id"]
    assert not (CS._dir(tmp_path) / "demo-a.jsonl").exists()


def test_a_move_that_stops_after_the_id_file_is_written_loses_nothing(tmp_path, rids, monkeypatch):
    put(tmp_path, "demo-a", "demo-a", "one", "two")
    registry(tmp_path, row(rids[0], "demo-a"))
    before = ids_in(tmp_path, "demo-a")
    real = os.unlink

    def boom(p, *a, **k):
        if str(p).endswith("demo-a.jsonl"):
            raise OSError("stopped")
        return real(p, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(CS.os, "unlink", boom)
        out = CS.sweep(tmp_path)
    assert out["errors"] == 1 and out["ids_lost"] == 0
    d = CS._dir(tmp_path)
    assert (d / "demo-a.jsonl").is_file() and (d / f"{rids[0]}.jsonl").is_file()      # both there: the id file is whole, the old one was not removed
    assert ids_in(tmp_path, rids[0]) == before
    again = CS.sweep(tmp_path)                                      # a rerun finishes it
    assert again["errors"] == 0 and again["ids_lost"] == 0 and not (d / "demo-a.jsonl").exists()
    assert ids_in(tmp_path, rids[0]) == before and len(CS.lines(tmp_path, "demo-a")) == 2


def test_a_dry_run_changes_nothing(tmp_path, rids, capsys):
    put(tmp_path, "demo-a", "demo-a", "one")
    put(tmp_path, "demo-orphan", "demo-orphan", "x")
    registry(tmp_path, row(rids[0], "demo-a"))
    snap = snapshot(tmp_path)
    listing = sorted(os.listdir(CS._dir(tmp_path)))
    assert CS.main(["adopt-all", "--root", str(tmp_path), "--dry-run"]) == 0
    printed = capsys.readouterr().out
    assert "moved=1" in printed and "left_no_row=1" in printed and "demo-" not in printed and "one" not in printed      # counts only
    assert snapshot(tmp_path) == snap and sorted(os.listdir(CS._dir(tmp_path))) == listing
    assert CS.main(["adopt-all", "--root", str(tmp_path)]) == 0
    assert "moved=1" in capsys.readouterr().out and (CS._dir(tmp_path) / f"{rids[0]}.jsonl").is_file()


def test_a_file_left_under_a_name_is_not_read_through_an_old_name_or_the_name(tmp_path, rids):
    """No fallback: with a row, a reader looks at the id file only. An unswept name file is not a source (the sweep, or a write, moves it)."""
    put(tmp_path, "demo-a", "demo-a", "kept under the name")
    registry(tmp_path, row(rids[0], "demo-b", aliases=["demo-a"]))
    assert CS.write_stem(tmp_path, "demo-b") == rids[0] and CS.write_stem(tmp_path, "demo-a") == rids[0]
    assert CS.lines(tmp_path, "demo-b") == []
    assert CS.sweep(tmp_path)["moved"] == 1
    assert [r["body"] for r in CS.lines(tmp_path, "demo-b")] == ["kept under the name"]


def test_a_session_with_no_row_stays_under_its_name(tmp_path):
    CS.append(tmp_path, "demo-a", frm="demo-a", to="user", body="x", src="hook-stop")
    assert CS.write_stem(tmp_path, "demo-a") == "demo-a"
    assert [r["body"] for r in CS.lines(tmp_path, "demo-a")] == ["x"]


def test_the_chat_session_setting_may_be_an_id_or_a_name():
    rid = str(uuid.uuid4())
    s = SimpleNamespace(name="demo-a", agent_id=rid)
    assert SR.is_ref(s, rid) and SR.is_ref(s, "demo-a") and SR.is_ref(s, rid[:8])
    assert not SR.is_ref(s, "") and not SR.is_ref(s, "demo-b") and not SR.is_ref(SimpleNamespace(name="", agent_id=None), "")
    other = SimpleNamespace(name="demo-b", agent_id=str(uuid.uuid4()))
    assert SR.pick([other, s], rid) is s and SR.pick([other, s], "demo-a") is s
