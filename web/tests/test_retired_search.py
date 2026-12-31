"""Search finds text in the archived chats of retired sessions (search.py, retired.py): last, newest first, within the
same deadline, marked, and only what the read-only view serves. All values are invented; the tree is pytest's own
temporary folder."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import pytest

from sala_web import front as FR
from sala_web import retired as RT
from sala_web import search as SR
from sala_web import sessionref as SREF
from sala_web import transcript as TR
from test_search import NOW, SID_FRONT, iso, line

ROWS = [
    "a0000000-0000-4000-8000-00000000000a",
    "b0000000-0000-4000-8000-00000000000b",
    "c0000000-0000-4000-8000-00000000000c",
]
CIDS = [
    "99999999-2222-3333-4444-555555555555",
    "bbbbbbbb-0000-4000-8000-000000000002",
    "cccccccc-0000-4000-8000-000000000003",
]


def row(i: int, retired_h: float, **over) -> dict:
    return {
        "id": ROWS[i],
        "name": f"gone-{i}",
        "aliases": [],
        "project": "projects/demo",
        "retired_at": iso(NOW - retired_h * 3600),
        "transcripts": [{"id": CIDS[i], "at": iso(NOW - (retired_h + 1) * 3600)}],
        **over,
    }


def tree(top: Path, rows: list[dict], registry: dict | None = None, lines: dict[str, float] | None = None):
    state, projects = top / "sala", top / "projects"
    (state / RT.FOLDER).mkdir(parents=True)
    projects.mkdir()
    (state / RT.FOLDER / "index.json").write_text(json.dumps(rows))
    (state / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": registry or {}}))
    for r in rows:
        for t in r["transcripts"]:
            ago = (lines or {}).get(t["id"], 3)
            (state / RT.FOLDER / f"{t['id']}.jsonl").write_text(
                line("user", f"a needle in {r['name']}", ago, "u-" + t["id"][:8])
            )
    return state, projects


def run(state: Path, projects: Path, archive: bool = True, **kw):
    params = SR.Params(words=["needle"], since=NOW - 48 * 3600, until=NOW, **kw.pop("params", {}))
    return SR.run(params, projects, state / "sessions.json", {}, now=NOW, archive=archive, **kw)


def test_an_archived_chat_is_found_and_marked_with_where_it_opens(tmp_path):
    state, projects = tree(tmp_path, [row(0, 2)])
    [hit] = run(state, projects)["results"]
    assert (hit["retired"], hit["agent"], hit["session"], hit["name"], hit["role"], hit["pos"]) == (
        True,
        ROWS[0],
        CIDS[0],
        "gone-0",
        "front",
        0,
    )


def test_only_what_the_read_only_view_serves(tmp_path, monkeypatch):
    live = {
        "id": "d0000000-0000-4000-8000-00000000000d",
        "name": "awake",
        "state": "live",
        "transcripts": [{"id": CIDS[1]}],
    }
    state, projects = tree(tmp_path, [row(0, 2), row(1, 2), row(2, 2)], {live["id"]: live})
    (state / RT.FOLDER / "eeeeeeee-0000-4000-8000-000000000009.jsonl").write_text(
        line("user", "a needle nobody lists", 3, "u-x")
    )
    monkeypatch.setattr(TR, "HIDDEN", TR.HIDDEN | {hashlib.sha256(CIDS[2].encode()).hexdigest()})
    assert [h["session"] for h in run(state, projects)["results"]] == [CIDS[0]]


def original(projects: Path, sid: str, words: str = "a needle in gone-0") -> None:
    (projects / "p").mkdir(exist_ok=True)
    (projects / "p" / f"{sid}.jsonl").write_text(line("user", words, 3, "u-" + sid[:8]))


@pytest.mark.parametrize(
    "registry", [{}, {ROWS[0]: {"id": ROWS[0], "name": "gone-0", "state": "retired", "transcripts": []}}]
)
def test_an_original_that_only_the_archive_row_lists_goes_by_that_row(tmp_path, registry):
    state, projects = tree(tmp_path, [row(0, 2)], registry)
    original(projects, CIDS[0])
    [hit] = run(state, projects, archive=False, params={"agents": {"front"}})["results"]
    assert (hit["name"], hit["agent"], hit["role"], hit["retired"]) == ("gone-0", ROWS[0], "front", True)
    assert run(state, projects)["results"] == []  # found once: the archive's part leaves what the rest reads


def test_the_ordinary_search_opens_no_archived_file_and_says_there_is_an_archive(tmp_path, monkeypatch):
    state, projects = tree(tmp_path, [row(0, 2)])
    original(projects, SID_FRONT, "an ordinary needle")
    monkeypatch.setattr(RT, "archived", lambda s, cid: pytest.fail("opened"))
    got = run(state, projects, archive=False)
    assert ([h["session"] for h in got["results"]], got["archived"], "archive" in got) == ([SID_FRONT], True, False)
    assert run(tmp_path / "none", projects, archive=False)["archived"] is False


def test_the_archive_s_part_reads_newest_retired_first_and_stops_at_its_deadline(tmp_path, monkeypatch):
    state, projects = tree(tmp_path, [row(0, 20), row(1, 2), row(2, 10)])
    original(projects, SID_FRONT, "an ordinary needle")
    opened = []
    real = RT.archived
    monkeypatch.setattr(RT, "archived", lambda s, cid: opened.append(cid) or real(s, cid))
    ticks = iter(range(1000))  # each look at the clock is a second on
    got = run(state, projects, clock=lambda: next(ticks), deadline_s=2.5)
    assert opened == [CIDS[1], CIDS[2]] and (got["timedOut"], got["archive"]) == (True, True)
    assert {h["session"] for h in got["results"]} == {CIDS[1], CIDS[2]}


def test_a_search_nobody_waits_for_stops(tmp_path):
    state, projects = tree(tmp_path, [row(0, 2)])
    assert run(state, projects, cancelled=lambda: True)["files"]["scanned"] == 0


def test_an_index_over_the_cap_gives_no_rows_and_is_said_once(tmp_path, monkeypatch, caplog):
    state, projects = tree(tmp_path, [row(0, 2)])
    assert RT.INDEX_BYTES == 20 << 20 and len(RT.load_archive_rows(state)) == 1
    monkeypatch.setattr(RT, "INDEX_BYTES", 10)
    assert RT.load_archive_rows(state) == [] == RT.load_archive_rows(state)
    assert len([r for r in caplog.records if r.name == "sala_web.retired"]) == 1


LIVE_ID = "abcd1234-0000-4000-8000-00000000000a"


@pytest.mark.parametrize("state_of", ["live", "sleeping"])
@pytest.mark.parametrize("ref", ["old-name", "abcd1234"])
def test_an_archive_row_takes_no_address_from_a_session_that_is_not_retired(state_of, ref):
    awake = {"id": LIVE_ID, "name": "new-name", "aliases": ["old-name"], "state": state_of}
    archive = {
        "id": "abcd1234-ffff-4000-8000-00000000000b",
        "name": "old-name",
        "aliases": [],
        "state": "retired",
        "archived": True,
    }
    assert SREF.find([awake, archive], ref)["id"] == LIVE_ID
    assert SREF.find([archive], "old-name") == archive and SREF.find([awake, archive], archive["id"]) == archive


def test_a_chat_retired_before_the_range_is_not_opened(tmp_path, monkeypatch):
    state, projects = tree(tmp_path, [row(0, 100)], lines={CIDS[0]: 101})
    monkeypatch.setattr(RT, "archived", lambda s, cid: pytest.fail("opened"))
    assert run(state, projects)["results"] == []


def test_another_machine_s_retired_mark_comes_across():
    hit = {
        "name": "gone",
        "kind": "messages",
        "role": "front",
        "ts": int(time.time() * 1000),
        "session": CIDS[0],
        "snippet": [["x", 1]],
    }
    got = FR.clean_search(
        {"results": [{**hit, "retired": True}, hit, {**hit, "retired": "yes"}]}, "vm-a", set(), time.time()
    )
    assert [h.get("retired") for h in got["results"]] == [True, None, None]
