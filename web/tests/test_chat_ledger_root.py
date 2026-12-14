"""chatledger.rows refuses a folder that is not sala's state dir (the chat-record folder inside it, or a path that does not exist) instead of returning 0 rows.
A real state dir with no ledger yet, or an empty one, still gives []. Synthetic data; each test writes under its own tmp_path."""

from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatledger as LG
from sala_web import chatrecord as RC

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def test_the_chat_record_folder_is_refused(tmp_path):
    LG.append(tmp_path, [LG.event("open", "p:u1", NOW, src="web", session="chat-x")], ZONE)
    with pytest.raises(ValueError, match="state"):
        LG.rows(tmp_path / RC.DIR_NAME, NOW, zone=ZONE)


def test_a_missing_path_is_refused(tmp_path):
    with pytest.raises(ValueError, match="state"):
        LG.rows(tmp_path / "nope", NOW, zone=ZONE)


def test_a_state_dir_with_no_ledger_gives_no_rows(tmp_path):
    assert LG.rows(tmp_path, NOW, zone=ZONE) == []


def test_a_state_dir_with_an_empty_ledger_gives_no_rows(tmp_path):
    (tmp_path / RC.DIR_NAME / LG.DIR_NAME).mkdir(parents=True)
    assert LG.rows(tmp_path, NOW, zone=ZONE) == []


def test_a_state_dir_with_a_day_file_gives_its_rows(tmp_path):
    LG.append(tmp_path, [LG.event("open", "p:u1", NOW, src="web", session="chat-x")], ZONE)
    assert [r["id"] for r in LG.rows(tmp_path, NOW, zone=ZONE)] == ["p:u1"]


def test_a_writer_still_starts_on_a_state_dir_that_is_not_made_yet(tmp_path):
    root = tmp_path / "fresh"
    assert LG.open_web(root, "ab12", "a made up request", NOW, "chat-x", ZONE) == 1
    assert [r["id"] for r in LG.rows(root, NOW, zone=ZONE)] == ["o:ab12"]
