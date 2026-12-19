"""The chat store's move to the session's id (chatstore.adopt_for, adopt_all, the writers' stem, the adopt-check command) on invented names and run-time ids, in temporary
state dirs that are removed at the end. Nothing here touches a real state dir."""

from __future__ import annotations

import gzip
import json
import multiprocessing
import os
import shutil
import statistics
import subprocess
import threading
import time
import uuid
from pathlib import Path

import pytest

from sala_web import chatstore as CS

REPO = Path(__file__).resolve().parents[2]
DAY = "2026-10-14"
T0 = int(time.time() * 1000) - 3_600_000      # recent, so no write rolls a line out of the live file


@pytest.fixture
def root():
    d = Path(os.environ.get("TMPDIR") or "/tmp") / f"chat-adopt-{uuid.uuid4().hex[:12]}"
    d.mkdir()
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def row(rid: str, name: str, aliases=(), state: str = "live") -> dict:
    return {"id": rid, "name": name, "state": state, "aliases": list(aliases)}


def registry(root: Path, *rows: dict) -> None:
    (root / "sessions.json").write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


def mk(name: str, seq: int, ts: int | None = None) -> bytes:
    line = {"v": 1, "id": f"r:{name}:{seq}", "seq": seq, "from": name, "to": "user", "kind": "text", "status": "ok", "label": None, "bg": 0, "body": f"{name} says {seq}",
            "ts": T0 + seq * 1000 if ts is None else ts, "day": DAY, "src": "hook-stop"}
    return (json.dumps(line, separators=(",", ":")) + "\n").encode()


def seed(root: Path, stem: str, name: str, seqs, archive_upto: int | None = None) -> None:
    """The live file `stem` holds lines `seqs` written under `name`; with `archive_upto`, the lines 1..N sit in a rolled file."""
    d = CS._dir(root)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{stem}.jsonl").write_bytes(b"".join(mk(name, n) for n in seqs))
    (d / f"{stem}.lock").write_bytes(b"")
    if archive_upto:
        with gzip.open(d / f"{stem}.{DAY}.{archive_upto}.jsonl.gz", "wb") as g:
            g.write(b"".join(mk(name, n) for n in range(1, archive_upto + 1)))


def held(root: Path, stem: str) -> list[str]:
    """The line ids of one file stem and its rolled files, whatever name or id a reader goes by."""
    return [r["id"] for r in CS._raw(root, "demo-a", True, stem=stem)]


def files(root: Path) -> dict[str, bytes]:
    d = CS._dir(root)
    return {p.name: p.read_bytes() for p in sorted(d.iterdir())} if d.is_dir() else {}


def ids(root: Path, name: str, archive: bool = True) -> list[str]:
    return [r["id"] for r in CS.lines(root, name, archive)]


def test_a_name_file_and_its_archives_move_to_the_id(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", range(5, 9), archive_upto=4)
    before = held(root, "demo-a")
    live = (CS._dir(root) / "demo-a.jsonl").read_bytes()
    assert before == [f"r:demo-a:{n}" for n in range(1, 9)]
    assert CS.adopt_for(root, row(rid, "demo-a")) == "moved"
    assert sorted(files(root)) == sorted([f"{rid}.jsonl", f"{rid}.lock", f"{rid}.{DAY}.4.jsonl.gz"])      # the name's files and its lock are gone
    assert (CS._dir(root) / f"{rid}.jsonl").read_bytes() == live      # byte for byte
    assert ids(root, "demo-a") == before
    assert CS.adopt_for(root, row(rid, "demo-a")) == "already"


def test_an_old_name_file_moves_and_the_numbers_go_on(root):
    rid = str(uuid.uuid4())
    seed(root, "demo-b", "demo-b", range(1, 4))
    registry(root, row(rid, "demo-a", aliases=["demo-b"]))
    new = CS.write_reply(root, "demo-a", "Fresh words.", ts_ms=T0 + 10_000)
    assert new == "r:demo-a:4"      # the old name's lines keep their ids; the number goes on past them
    assert sorted(f for f in files(root) if f.endswith(".jsonl")) == [f"{rid}.jsonl"]
    assert [r["id"] for r in CS.lines(root, "demo-a")] == ["r:demo-b:1", "r:demo-b:2", "r:demo-b:3", "r:demo-a:4"]


def test_both_files_there_merge_by_line_id(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", [1, 2, 3, 4])
    seed(root, rid, "demo-a", [1, 2, 5])      # the id file already holds 1, 2 and a later 5
    mine = {r["id"]: r for r in CS._raw(root, "demo-a", stem=rid)}
    assert CS.adopt_for(root, row(rid, "demo-a")) == "merged"
    got = CS._raw(root, "demo-a", stem=rid)
    assert [r["id"] for r in got] == [f"r:demo-a:{n}" for n in range(1, 6)]      # no id twice, ordered by number
    assert all(got[i] == mine[got[i]["id"]] for i in (0, 1, 4))      # the id file's own lines are kept as they were
    assert not (CS._dir(root) / "demo-a.jsonl").exists()
    assert CS.adopt_for(root, row(rid, "demo-a")) == "already"


@pytest.mark.parametrize("where", ["replace", "unlink"])
def test_a_stop_in_the_middle_leaves_the_same_lines_for_a_reader_at_every_step(root, monkeypatch, where):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", range(5, 9), archive_upto=4)
    want = [f"r:demo-a:{n}" for n in range(1, 9)]
    assert held(root, "demo-a") == want
    monkeypatch.setattr(CS.os, where, lambda *a, **k: (_ for _ in ()).throw(OSError("stop here")))
    with pytest.raises(OSError):
        CS.adopt_for(root, row(rid, "demo-a"))
    monkeypatch.undo()
    assert want in (held(root, "demo-a"), held(root, rid))      # after the stop: the old files, or the whole new one with the old ones beside it (a reader reads the id's)
    assert (CS._dir(root) / "demo-a.jsonl").exists()      # the sources are still there, whole
    assert CS.adopt_for(root, row(rid, "demo-a")) == ("moved" if where == "replace" else "merged")
    assert ids(root, "demo-a") == want
    assert not list(CS._dir(root).glob("demo-a.*")) and CS.adopt_for(root, row(rid, "demo-a")) == "already"


def test_a_stop_in_a_merge_is_finished_by_a_rerun(root, monkeypatch):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", range(1, 5))
    seed(root, rid, "demo-a", [1, 2, 5])
    monkeypatch.setattr(CS.os, "unlink", lambda *a, **k: (_ for _ in ()).throw(OSError("stop here")))
    with pytest.raises(OSError):
        CS.adopt_for(root, row(rid, "demo-a"))
    monkeypatch.undo()
    done = ids(root, "demo-a")      # the id file is whole by now
    assert done == [f"r:demo-a:{n}" for n in range(1, 6)]
    assert CS.adopt_for(root, row(rid, "demo-a")) == "merged" and ids(root, "demo-a") == done
    assert not (CS._dir(root) / "demo-a.jsonl").exists()


def test_a_stop_before_the_id_file_exists_keeps_the_old_files(root, monkeypatch):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", range(1, 6))
    before = held(root, "demo-a")
    monkeypatch.setattr(CS.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("stop here")))
    with pytest.raises(OSError):
        CS.adopt_for(root, row(rid, "demo-a"))
    monkeypatch.undo()
    assert held(root, "demo-a") == before and not (CS._dir(root) / f"{rid}.jsonl").exists()      # the old file is whole; a reader waits for the move (a write or the sweep) to finish
    assert CS.adopt_for(root, row(rid, "demo-a")) == "moved" and ids(root, "demo-a") == before


def test_a_source_is_never_removed_when_the_id_file_misses_a_line(root, monkeypatch):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", range(1, 4))
    monkeypatch.setattr(CS, "_write_atomic", lambda path, data: path.write_bytes(data.rsplit(b"\n", 2)[0] + b"\n"))      # a write that lost the last line
    with pytest.raises(OSError):
        CS.adopt_for(root, row(rid, "demo-a"))
    assert len((CS._dir(root) / "demo-a.jsonl").read_bytes().splitlines()) == 3


def test_two_writers_while_the_file_is_adopted_lose_nothing(root):
    rid = str(uuid.uuid4())
    seed(root, "demo-b", "demo-b", range(1, 11))
    registry(root, row(rid, "demo-a", aliases=["demo-b"]))
    start, errors = threading.Barrier(3), []

    def write(tag):
        try:
            start.wait()
            for i in range(25):
                CS.write_reply(root, "demo-a", f"{tag} {i}", ts_ms=T0 + 100_000 + i)
        except Exception as e:      # noqa: BLE001
            errors.append(e)

    def adopt():
        try:
            start.wait()
            for _ in range(25):
                CS.adopt_for(root, row(rid, "demo-a", aliases=["demo-b"]))
        except Exception as e:      # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=write, args=(t,)) for t in "xy"] + [threading.Thread(target=adopt)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert errors == []
    got = [json.loads(x) for x in (CS._dir(root) / f"{rid}.jsonl").read_text().splitlines()]
    seqs = [r["seq"] for r in got]
    assert len(got) == 60 and len({r["id"] for r in got}) == 60
    assert seqs == sorted(seqs) and len(set(seqs)) == 60      # strictly increasing in file order
    assert not (CS._dir(root) / "demo-b.jsonl").exists()


def test_a_leftover_source_does_not_make_two_lines_share_a_number(root, monkeypatch):
    rid = str(uuid.uuid4())
    seed(root, "demo-b", "demo-b", range(1, 4))
    registry(root, row(rid, "demo-a", aliases=["demo-b"]))
    monkeypatch.setattr(CS, "adopt_for", lambda *a, **k: (_ for _ in ()).throw(OSError("no move today")))
    assert CS.write_reply(root, "demo-a", "One.", ts_ms=T0 + 9_000) == "r:demo-a:4"      # written under the id, past the unmoved file's last number
    monkeypatch.undo()
    assert CS.adopt_for(root, row(rid, "demo-a", aliases=["demo-b"])) == "merged"
    assert ids(root, "demo-a") == ["r:demo-b:1", "r:demo-b:2", "r:demo-b:3", "r:demo-a:4"]


def test_an_alias_another_live_row_holds_is_never_taken(root):
    ra, rb, rc = (str(uuid.uuid4()) for _ in range(3))
    seed(root, "demo-x", "demo-x", [1, 2])
    registry(root, row(ra, "demo-a", aliases=["demo-x"]), row(rb, "demo-x"))
    before = files(root)
    assert CS.adopt_for(root, row(ra, "demo-a", aliases=["demo-x"])) == "already"
    assert files(root) == before
    registry(root, row(ra, "demo-a", aliases=["demo-x"]), row(rc, "demo-x", state="retired"))      # held by a retired row's name: still not this one's
    assert CS.adopt_for(root, row(ra, "demo-a", aliases=["demo-x"])) == "already" and files(root) == before
    registry(root, row(ra, "demo-a", aliases=["demo-x"]), row(rb, "demo-x"))
    assert CS.adopt_for(root, row(rb, "demo-x")) == "moved"      # its holder takes it
    assert f"{rb}.jsonl" in files(root) and "demo-x.jsonl" not in files(root)


def test_a_name_two_sessions_had_is_never_taken(root):
    ra, rb = str(uuid.uuid4()), str(uuid.uuid4())
    seed(root, "demo-x", "demo-x", [1, 2])
    registry(root, row(ra, "demo-a", aliases=["demo-x"]), row(rb, "demo-b", aliases=["demo-x"]))
    before = files(root)
    assert CS.adopt_all(root) == {"moved": 0, "merged": 0, "already": 2, "skipped": 0}
    assert files(root) == before


def test_a_file_that_belongs_to_no_row_is_untouched(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    seed(root, "demo-a", "demo-a", [1])
    seed(root, "demo-z", "demo-z", [1, 2, 3], archive_upto=2)      # a retired session's orphan: no row
    orphan = {k: v for k, v in files(root).items() if k.startswith("demo-z")}
    assert CS.adopt_all(root) == {"moved": 1, "merged": 0, "already": 0, "skipped": 0}
    assert {k: v for k, v in files(root).items() if k.startswith("demo-z")} == orphan


def test_adopt_all_counts_and_a_dry_run_changes_nothing(root):
    ra, rb, rc = (str(uuid.uuid4()) for _ in range(3))
    registry(root, row(ra, "demo-a"), row(rb, "demo-b"), row(rc, "demo-c"))
    seed(root, "demo-a", "demo-a", [1, 2])
    seed(root, "demo-b", "demo-b", [1, 2, 3])
    seed(root, rb, "demo-b", [1])
    before = files(root)
    assert CS.adopt_all(root, dry_run=True) == {"moved": 1, "merged": 1, "already": 1, "skipped": 0}
    assert files(root) == before
    assert CS.adopt_all(root) == {"moved": 1, "merged": 1, "already": 1, "skipped": 0}
    after = files(root)
    assert after != before and CS.adopt_all(root) == {"moved": 0, "merged": 0, "already": 3, "skipped": 0}
    assert files(root) == after


def test_a_session_with_no_row_writes_under_the_name(root):
    rid = str(uuid.uuid4())
    CS.write_reply(root, "demo-a", "No registry at all.", ts_ms=T0)
    registry(root, row(rid, "demo-b"))
    assert CS.write_stem(root, "demo-a") == "demo-a" and CS.write_stem(root, "demo-b") == rid
    assert "demo-a.jsonl" in files(root)


def _hook(root: Path, reg: Path, verb: str, payload: dict) -> None:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(root), "SALA_STATE_DIR": str(root), "SALA_REG_DIR": str(reg), "SALA_CONFIG": "/dev/null", "SALA_TZ": "Etc/UTC"}
    r = subprocess.run(["python3", "-I", "-S", str(REPO / "lib" / "chatstore.py"), verb], input=json.dumps(payload).encode(), env=env, capture_output=True, timeout=60)
    assert r.returncode == 0 and r.stdout == b"", r.stderr


def test_the_hook_and_the_web_writer_pick_the_same_stem_and_the_same_adopted_file(root):
    rid, sid = str(uuid.uuid4()), str(uuid.uuid4())
    hook_root, web_root = root / "hook", root / "web"
    for r in (hook_root, web_root):
        r.mkdir()
        registry(r, row(rid, "demo-a", aliases=["demo-b"]))
        seed(r, "demo-b", "demo-b", range(1, 4), archive_upto=2)
    reg = root / "reg"
    reg.mkdir()
    (reg / "1.json").write_text(json.dumps({"sessionId": sid, "name": "demo-a"}))
    _hook(hook_root, reg, "stop", {"session_id": sid, "last_assistant_message": "Hello.", "background_tasks": []})
    CS.write_reply(web_root, "demo-a", "Hello.")
    CS.write_turn_end(web_root, "demo-a")
    assert sorted(files(hook_root)) == sorted(files(web_root)) == sorted([f"{rid}.jsonl", f"{rid}.lock", f"{rid}.{DAY}.2.jsonl.gz"])
    shape = lambda r: [(x["id"], x["kind"], x.get("src")) for x in CS._raw(r, "demo-a", stem=rid)]
    assert shape(hook_root) == shape(web_root) and len(shape(hook_root)) == 5      # three moved lines, then the reply and the turn's end
    assert CS.write_stem(hook_root, "demo-a") == rid
    # with no id in the registry the hook keeps the name's file, as the web writer does
    nid = root / "noid"
    nid.mkdir()
    registry(nid, row(str(uuid.uuid4()), "demo-q"))      # no row holds the name the hook finds
    _hook(nid, reg, "prompt", {"session_id": sid, "prompt": "typed words"})
    assert [p.name for p in CS._dir(nid).glob("*.jsonl")] == ["demo-a.jsonl"]


def _copy_of_state(root: Path) -> Path:
    """A state dir with sessions of every kind: one to move, one to merge, one already done, an orphan."""
    ra, rb, rc = (str(uuid.uuid4()) for _ in range(3))
    registry(root, row(ra, "demo-a", aliases=["demo-o"]), row(rb, "demo-b"), row(rc, "demo-c"))
    seed(root, "demo-a", "demo-a", range(3, 6), archive_upto=2)
    seed(root, "demo-o", "demo-o", [1])
    seed(root, "demo-b", "demo-b", [1, 2, 3])
    seed(root, rb, "demo-b", [2, 4])
    seed(root, rc, "demo-c", [1, 2])
    seed(root, "demo-z", "demo-z", [1])
    return root


def test_adopt_check_runs_on_a_copy_and_prints_counts_only(root, capsys):
    (root / "copy").mkdir()
    copy = _copy_of_state(root / "copy")
    assert CS.main(["adopt-check", str(copy)]) == 0
    out = capsys.readouterr().out.strip()
    assert out == "sessions=3 moved=1 merged=1 already=1 skipped=0 mismatches=0"
    assert "demo" not in out and "r:" not in out


def test_adopt_check_flags_a_mismatch_and_exits_non_zero(root, capsys, monkeypatch):
    (root / "copy").mkdir()
    copy = _copy_of_state(root / "copy")
    real = CS.adopt_all

    def lossy(r, **k):
        out = real(r, **k)
        for p in CS._dir(r).glob("????????-*.jsonl"):
            p.write_bytes(b"".join(p.read_bytes().splitlines(keepends=True)[:-1]))      # a line goes missing
        return out

    monkeypatch.setattr(CS, "adopt_all", lossy)
    assert CS.main(["adopt-check", str(copy)]) == 1
    assert "mismatches=2" in capsys.readouterr().out


def test_adopt_check_refuses_the_live_dir_and_a_folder_with_no_store(root, capsys, monkeypatch):
    monkeypatch.setenv("HOME", str(root))
    live = root / ".local" / "state" / "salamander"
    (live / "chat-record" / "store").mkdir(parents=True)
    seed(live, "demo-a", "demo-a", [1])
    before = files(live)
    for target in (live, live / "chat-record", root / ".local" / "state", root / "nothing-here"):
        assert CS.main(["adopt-check", str(target)]) == 2
    link = root / "link"
    link.symlink_to(live)
    assert CS.main(["adopt-check", str(link)]) == 2
    assert files(live) == before and not (CS._dir(live) / "sessions.json").exists()
    assert "demo" not in capsys.readouterr().out


def _write_many(root: str, who: str, n: int) -> None:
    for i in range(n):
        CS.append(Path(root), who, frm=who, to="user", body=f"{who} {i}", src="hook-stop", ts_ms=T0 + 10_000 + i)


def test_a_writer_under_an_old_name_files_under_the_id_and_loses_nothing(root):
    rid = str(uuid.uuid4())
    me = row(rid, "demo-a", aliases=["demo-old"])
    registry(root, me)
    seed(root, rid, "demo-old", range(1, 6))      # the old name's lines, moved under the id earlier
    assert CS.write_stem(root, "demo-old") == rid
    ctx = multiprocessing.get_context("fork")
    procs = [ctx.Process(target=_write_many, args=(str(root), who, 100)) for who in ("demo-a", "demo-old")]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
        assert p.exitcode == 0
    assert not (CS._dir(root) / "demo-old.jsonl").exists()
    CS.adopt_for(root, me)
    got = [json.loads(x) for x in (CS._dir(root) / f"{rid}.jsonl").read_bytes().splitlines()]
    assert len(got) == 205 and len({r["id"] for r in got}) == 205
    for who in ("demo-a", "demo-old"):
        assert {r["body"] for r in got if r["from"] == who and r["ts"] >= T0 + 10_000} == {f"{who} {i}" for i in range(100)}
    assert CS.has_reply(root, "demo-old", "demo-old 3", T0) is True
    assert CS.live_path(root, "demo-old") == CS._dir(root) / f"{rid}.jsonl"


def test_an_old_name_only_one_live_row_has_is_the_only_one_resolved(root):
    ra, rb, rc = (str(uuid.uuid4()) for _ in range(3))
    registry(root, row(ra, "demo-a", aliases=["demo-old"]), row(rb, "demo-b", aliases=["demo-old"]))      # two sessions had it
    assert CS.write_stem(root, "demo-old") == "demo-old"
    registry(root, row(ra, "demo-a", aliases=["demo-old"]), row(rc, "demo-c", aliases=["demo-old"], state="retired"))      # a retired row had it too
    assert CS.write_stem(root, "demo-old") == "demo-old"
    registry(root, row(rc, "demo-c", aliases=["demo-old"], state="retired"))      # only a retired row has it
    assert CS.write_stem(root, "demo-old") == "demo-old"
    registry(root, row(ra, "demo-a", aliases=["demo-old"]), row(rb, "demo-old"))      # another row is named it now: that row's
    assert CS.write_stem(root, "demo-old") == rb
    registry(root, row(ra, "demo-a", aliases=["demo-old"]))
    assert CS.append(root, "demo-old", frm="demo-old", to="user", body="x") == "r:demo-old:1"
    assert sorted(files(root)) == sorted([f"{ra}.jsonl", f"{ra}.lock"])


def test_a_merge_keeps_a_line_whose_id_clashes_with_other_words_and_dedupes_the_same_line(root):
    rid = str(uuid.uuid4())
    me = row(rid, "demo-a", aliases=["demo-old"])
    registry(root, me)
    d = CS._dir(root)
    d.mkdir(parents=True)
    same, other = mk("demo-old", 1), mk("demo-old", 2, ts=T0 + 99_000)
    (d / f"{rid}.jsonl").write_bytes(mk("demo-old", 1) + mk("demo-old", 2) + mk("demo-a", 3))
    (d / "demo-old.jsonl").write_bytes(same + other)      # line 1 is the same line; line 2 has another time
    assert CS.adopt_for(root, me) == "merged"
    got = [json.loads(x) for x in (d / f"{rid}.jsonl").read_bytes().splitlines()]
    assert len(got) == 4 and len({r["id"] for r in got}) == 4
    assert sorted(r["ts"] for r in got if r["from"] == "demo-old") == sorted([T0 + 1000, T0 + 2000, T0 + 99_000])
    assert [r["id"] for r in got].count("r:demo-old:2") == 1 and "r:demo-old:4" in [r["id"] for r in got]
    (d / "demo-old.jsonl").write_bytes(same + other)      # the same source again (a stopped move): nothing is added
    assert CS.adopt_for(root, me) == "merged"
    assert len((d / f"{rid}.jsonl").read_bytes().splitlines()) == 4


@pytest.mark.skipif(not os.environ.get("SALA_PERF"), reason="a measurement, run by hand: SALA_PERF=1 pytest -s")
def test_append_to_a_large_id_file_costs_what_a_name_file_does(root):
    rid = str(uuid.uuid4())
    registry(root, row(rid, "demo-a"))
    big = b"".join(mk("demo-a", n) for n in range(1, 20001))
    for stem in (rid, "demo-n"):
        (CS._dir(root)).mkdir(parents=True, exist_ok=True)
        (CS._dir(root) / f"{stem}.jsonl").write_bytes(big)
    runs = {"id": [], "name": []}
    for _ in range(5):      # interleaved rounds, so a slow moment hits both
        for label, who in (("id", "demo-a"), ("name", "demo-n")):
            t = []
            for i in range(300):
                t0 = time.perf_counter()
                CS.append(root, who, frm=who, to="user", body="x", src="hook-stop")
                t.append(time.perf_counter() - t0)
            runs[label].append(statistics.median(t))
    a, b = statistics.median(runs["id"]), statistics.median(runs["name"])
    print(f"append median: id {a * 1e6:.1f} us, name {b * 1e6:.1f} us, ratio {a / b:.3f}")
    assert a <= b * 1.10
