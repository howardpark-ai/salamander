"""api/chat's `unreadLoose`: the unread replies no row of the panel stands for, so the Chat entry's number counts each answer once. Invented data."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from sala_web import chatpage as CP
from sala_web import chatstore as CS
from sala_web import unread as UR

NAME = "demo-chat"
OWNER = "Rowan"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)     # the store path, which conftest turns off for the older tests
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def test_a_reply_that_a_row_stands_for_is_not_counted_again(tmp_path):
    root = tmp_path / "state"
    root.mkdir()
    marks = tmp_path / "read-state.json"
    marks.write_text(json.dumps({"version": 1, "sessions": {NAME: {"read": 1, "seen": 1, "store": True}}}))
    state = UR.ReadState(marks, tmp_path / "projects", chat=lambda: NAME, owner=lambda: OWNER, store_root=root)
    now = int(time.time() * 1000) - 60_000

    def doc():
        got = CP.assemble(name=NAME, display=NAME, owner=OWNER, sess=None, projects_dir=tmp_path / "projects", zone=None, now_ms=now + 10_000, board_doc={}, cache={},
                          rendered_dir=root, unseen=state.unseen_ids(NAME))
        return got["count"], got["unreadLoose"]

    CS.append(root, NAME, frm="user", to=NAME, body="check the demo build", ts_ms=now)
    first = CS.write_reply(root, NAME, "[pre-answer] Looking. Back soon.", ts_ms=now + 1000)
    assert len(state.unseen_ids(NAME)) == 1 and doc() == (1, 0)                  # the unread promise is the row
    CS.write_reply(root, NAME, "[answer] A note beside it.", ts_ms=now + 2000)
    assert doc() == (1, 1)                                                       # a reply straight in the chat
    CS.write_reply(root, NAME, f"[answer] Here it is. <!-- kept:q:{first} -->", ts_ms=now + 3000)
    assert len(state.unseen_ids(NAME)) == 3 and doc() == (1, 1)                  # the arrived row and its reply are one
    marks.write_text(json.dumps({"version": 1, "sessions": {NAME: {"read": now + 5000, "seen": 1, "store": True}}}))
    state = UR.ReadState(marks, tmp_path / "projects", chat=lambda: NAME, owner=lambda: OWNER, store_root=root)
    assert doc() == (1, 0)


def test_a_row_that_goes_from_being_prepared_to_ready_adds_no_second(tmp_path, monkeypatch):
    root = tmp_path / "state"
    root.mkdir()
    now = int(time.time() * 1000) - 60_000
    CS.append(root, NAME, frm="user", to=NAME, body="check the demo build", ts_ms=now)
    first = CS.write_reply(root, NAME, "[pre-answer] Looking. Back soon.", ts_ms=now + 1000)

    def total(unseen):
        got = CP.assemble(name=NAME, display=NAME, owner=OWNER, sess=None, projects_dir=tmp_path / "projects", zone=None, now_ms=now + 10_000, board_doc={}, cache={},
                          rendered_dir=root, unseen=unseen)
        return got["motion"][0]["state"], got["count"] + got["unreadLoose"]

    assert total([first]) == ("working", 1)
    done = CS.write_reply(root, NAME, f"[answer] Here it is. <!-- kept:q:{first} -->", ts_ms=now + 2000)
    assert total([first, done]) == ("arrived", 1)
    # a held reply (the "ready" row) is a row's too: the panel names every id it goes by
    held = {"answer": "u-held", "ids": ["u-held", done], "mid": "", "text": "", "head": "Here it is.", "sent": now // 1000, "pressable": True, "past": False}
    monkeypatch.setattr(CP.SS, "held", lambda *a, **k: [held])
    spoken: set = set()
    CP.panel(root, NAME, object(), tmp_path / "projects", OWNER, now + 10_000, {}, spoken)
    assert {"u-held", done, first} <= spoken
