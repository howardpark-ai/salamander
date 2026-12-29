"""SALA_CHAT_SESSION and SALA_HELP_SESSION hold a session's registry id or its name (config._session_named): an id,
or a unique prefix of 8 or more characters, gives the name the session has now, so the page, the chat store and the
Get Help chip follow a rename. Names and ids are invented (`demo-*`)."""

from __future__ import annotations

import json
import shutil

import pytest

from sala_web import config as CFG

RID = "11111111-1111-4111-8111-111111111111"
GONE = "22222222-2222-4222-8222-222222222222"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def registry(path, name):
    rows = [{"id": RID, "name": name, "state": "live", "aliases": ["demo-old"]},
            {"id": GONE, "name": "demo-gone", "state": "retired", "aliases": []}]
    path.write_text(json.dumps({"sessions": {r["id"]: r for r in rows}}))


@pytest.mark.parametrize("setting,read", [("SALA_CHAT_SESSION", CFG.chat_session),
                                          ("SALA_HELP_SESSION", CFG.help_session)])
def test_an_id_gives_the_name_the_session_has_now(tmp_path, monkeypatch, setting, read):
    path = tmp_path / "sessions.json"
    monkeypatch.setenv("SALA_SESSIONS_FILE", str(path))
    for value in (RID, RID[:8]):
        monkeypatch.setenv(setting, value)
        registry(path, "demo-a")
        assert read() == "demo-a"
        registry(path, "demo-renamed")
        assert read() == "demo-renamed"


@pytest.mark.parametrize("value", ["demo-a", "demo-old", GONE])
def test_a_name_and_an_id_of_no_live_session_stay_as_written(tmp_path, monkeypatch, value):
    registry(tmp_path / "sessions.json", "demo-a")
    monkeypatch.setenv("SALA_SESSIONS_FILE", str(tmp_path / "sessions.json"))
    monkeypatch.setenv("SALA_CHAT_SESSION", value)
    assert CFG.chat_session() == value
