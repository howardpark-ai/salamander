"""`salamander move` (lib/movebundle.py) leaves a conversation the page never shows where it is. Every id is made up; its hash is put
into the set for the test, and everything is in pytest's temporary folder."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pytest

from sala_web import transcript as TR

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))
import movebundle as MB  # noqa: E402

GONE = "abcdef00-0000-4000-8000-0000000000aa"       # made up: the conversation left out
NEAR = "abcdef00-0000-4000-8000-0000000000bb"


def test_the_move_and_the_page_hold_the_same_set():
    assert MB.HIDDEN == TR.HIDDEN


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A session with two conversations, each a file and a folder beside it; `args(current)` is what `pack` is given."""
    monkeypatch.setattr(MB, "HIDDEN", MB.HIDDEN | {hashlib.sha256(GONE.encode()).hexdigest()})
    projects = tmp_path / "projects"
    for sid in (GONE, NEAR):
        (projects / "-w" / sid / "subagents").mkdir(parents=True)
        (projects / "-w" / f"{sid}.jsonl").write_text(f"words of {sid}\n")
        (projects / "-w" / sid / "subagents" / "agent-a.jsonl").write_text("made up\n")
    sessions = tmp_path / "sessions.json"
    sessions.write_text(json.dumps({"sessions": {"r1": {"id": "r1", "name": "demo", "state": "live", "transcripts": [{"id": GONE}, {"id": NEAR}]}}}))

    def args(current: str) -> argparse.Namespace:
        return argparse.Namespace(name="demo", uuid=current, cwd="/w", awake="0", lane="", model="", effort="", xfer=NEAR, sessions=str(sessions),
                                  projects=str(projects), chat=str(tmp_path / "chat"), uploads=str(tmp_path / "uploads"),
                                  out=str(tmp_path / "bundle"), bundle=str(tmp_path / "bundle"), into=str(tmp_path / "aside"))

    return args


def tree(folder: str) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in Path(folder).rglob("*") if p.is_file()}


def test_an_older_one_is_not_packed_and_stays_through_aside(box, capsys):
    a = box(NEAR)
    before = tree(a.projects)
    MB.stays(a)
    said = capsys.readouterr().out
    assert said == "one conversation was left out and stays on this machine\n" and GONE not in said
    MB.pack(a)
    meta, files = MB.load(a.bundle)
    carried = {e["path"]: b"".join(blocks) for e, _, blocks in files}
    assert set(carried) == {f"-w/{NEAR}.jsonl", f"-w/{NEAR}/subagents/agent-a.jsonl"}
    assert not any(f"words of {GONE}".encode() in data for data in carried.values())
    MB.aside(a)
    stayed = {k: v for k, v in before.items() if GONE in k}
    assert len(stayed) == 2 and tree(a.projects) == stayed and set(tree(a.into)) == set(carried)


def test_the_current_one_refuses_the_move_before_anything_is_written(box):
    a = box(GONE)
    before = tree(a.projects)
    for step in (MB.stays, MB.pack):
        with pytest.raises(SystemExit) as e:
            step(a)
        assert "resumed elsewhere" in str(e.value) and GONE not in str(e.value)
    assert not Path(a.out).exists() and tree(a.projects) == before


def test_aside_leaves_it_even_when_a_bundle_names_it(box, monkeypatch):
    a = box(NEAR)
    with monkeypatch.context() as m:
        m.setattr(MB, "HIDDEN", set())      # a bundle packed before the set held it
        MB.pack(a)
    MB.aside(a)
    assert set(tree(a.into)) == {f"-w/{NEAR}.jsonl", f"-w/{NEAR}/subagents/agent-a.jsonl"}
    assert (Path(a.projects) / "-w" / f"{GONE}.jsonl").is_file() and (Path(a.projects) / "-w" / GONE / "subagents" / "agent-a.jsonl").is_file()
