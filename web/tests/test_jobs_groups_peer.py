"""The Jobs page puts every job in a section by its name, whichever machine it comes from.

The groups table (`job-groups.tsv`, in the page owner's config folder) lives on the machine that shows the page. The other machine is read
over ssh and sends no group for its jobs (it has no table of its own, or runs an older version), so the page must look each row's name up in
its own table, not trust the `group` a row arrives with. No browser, no real ssh; all names are invented and every file is in the test's
own temporary folder, which is locked while the test runs.
"""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path

import pytest

from sala_web import jobs as JB
from helpers_schedules import FAKE

MINE = "this-box"
PEER = "peer-box"
TABLE = ("@group\tSync jobs\tsync-ko\n"
         "@group\tBackups\n"
         "example-sync*\tSync jobs\n"
         "*-backup\tBackups\n"
         "mystery\tBackups\n")


@pytest.fixture(autouse=True)
def box(tmp_path, monkeypatch):
    """An own config folder (never the real one), held with flock while the test runs."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(JB.socket, "gethostname", lambda: MINE)
    (tmp_path / "xdg" / "salamander").mkdir(parents=True)
    (tmp_path / "xdg" / "salamander" / "job-groups.tsv").write_text(TABLE, encoding="utf-8")
    fd = os.open(tmp_path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def peer_job(name: str, **more) -> dict:
    return {"name": name, "use": "A synthetic job", "use_ko": "", "machine": PEER, "state": "on", "switchable": False, "lane": "api", "owner": None,
            "group": None, "schedule": "every day at 03:00", "plain_parts": None, "next": None, "last": None, **more}


def board_with(peer_jobs: list[dict], tmp_path: Path) -> dict:
    answer = json.dumps({"machine": PEER, "state": "ok", "jobs": peer_jobs})   # no "groups": the second machine has no table
    reading = {**FAKE, "groups": [], "timers": [{**t, "group": None} for t in FAKE["timers"]]}
    return JB.board(reading, tmp_path, JB.PeerCache(run=lambda argv, timeout: (0, answer), host=lambda: PEER))


def test_every_job_of_the_second_machine_gets_the_group_its_name_has_in_the_table(tmp_path):
    out = board_with([peer_job("example-sync"), peer_job("example-sync-weekly"), peer_job("example-backup"), peer_job("unlisted-thing")], tmp_path)
    theirs = {r["name"]: r["group"] for r in out["jobs"] if r["machine"] == PEER}
    assert theirs == {"example-sync": "Sync jobs", "example-sync-weekly": "Sync jobs", "example-backup": "Backups", "unlisted-thing": None}


def test_a_job_the_table_names_is_never_in_other_on_either_machine(tmp_path):
    out = board_with([peer_job("example-sync"), peer_job("nightly-backup")], tmp_path)
    titles = {g["title"] for g in out["groups"]}
    named = [r for r in out["jobs"] if r["name"] in ("example-sync", "nightly-backup", "mystery")]
    assert {r["machine"] for r in named} == {MINE, PEER}
    assert all(r["group"] in titles for r in named)


def test_the_answer_lists_the_table_s_headings_and_their_korean_titles(tmp_path):
    out = board_with([peer_job("example-sync")], tmp_path)
    assert out["groups"] == [{"title": "Sync jobs", "title_ko": "sync-ko"}, {"title": "Backups", "title_ko": None}]


def test_a_group_the_second_machine_sent_stays_when_the_table_does_not_name_the_job(tmp_path):
    out = board_with([peer_job("unlisted-thing", group="Own group")], tmp_path)
    assert [r["group"] for r in out["jobs"] if r["name"] == "unlisted-thing"] == ["Own group"]


def test_no_table_leaves_every_row_without_a_group(tmp_path):
    (tmp_path / "xdg" / "salamander" / "job-groups.tsv").unlink()
    out = board_with([peer_job("example-sync")], tmp_path)
    assert out["groups"] == [] and all(r["group"] is None for r in out["jobs"])
