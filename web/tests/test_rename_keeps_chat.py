"""A rename keeps what a session holds: its held messages, its replies and its unread count, found by its registry id.

The registry rows carry no alias, so nothing here can be found through an old name. Names are `demo-*`, ids are made up.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from sala_web import chatstore as CS
from sala_web import chatunread as CU
from helpers_outbox_send import NAME, env, until  # noqa: F401  (the fixture)
from test_chat_store_by_id import registry as registry_of
from test_outbox_by_id import RID, registry, row, texts

NOW = int(time.time() * 1000)


def said(root: Path, session: str, body: str, ts_ms: int) -> None:
    CS.append(root, session, frm="user", to=session, body="go", src="web", ts_ms=ts_ms - 1)
    CS.append(root, session, frm=session, to="user", body=body, src="hook-stop", ts_ms=ts_ms)


def test_a_held_message_is_sent_after_a_rename(env):
    registry(env, row(RID, NAME))
    env.pane.mode = "dialog"
    assert env.client.post(f"/api/outbox/{NAME}", json={"text": "held"}).status_code == 200
    registry(env, row(RID, "demo-b"))
    env.register(name="demo-b")
    assert texts(env, "demo-b") == ["held"]
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["held"])


def test_replies_and_the_unread_count_stay_after_a_rename(tmp_path):
    registry_of(tmp_path, row(RID, "demo-a"))
    said(tmp_path, "demo-a", "one", NOW - 2_000)
    said(tmp_path, "demo-a", "two", NOW - 1_000)
    registry_of(tmp_path, row(RID, "demo-b"))
    assert [r["body"] for r in CU.store_replies(tmp_path, "demo-b")] == ["one", "two"]
    assert CU.store_count_since(tmp_path, "demo-b", NOW - 2_000, owner="Owner") == 1


def test_a_reply_stored_before_a_rename_can_still_be_voided_and_is_not_stored_twice(tmp_path):
    registry_of(tmp_path, row(RID, "demo-a"))
    said(tmp_path, "demo-a", "one", NOW - 2_000)
    registry_of(tmp_path, row(RID, "demo-b"))
    assert CS.has_reply(tmp_path, "demo-b", "one", NOW - 2_000)
    assert CS.append_recovered(tmp_path, "demo-b", "one", NOW - 2_000) is None
    assert CS.void_last(tmp_path, "demo-b") is not None
    assert [r["status"] for r in CS.lines(tmp_path, "demo-b") if r["body"] == "one"] == ["refused"]



def test_a_cancel_after_a_rename_voids_the_line_when_the_session_is_gone(env):
    registry(env, row(RID, NAME))
    env.pane.mode = "dialog"
    mid = env.client.post(f"/api/outbox/{RID}", json={"text": "never read"}).json()["message"]["id"]
    registry(env, row(RID, "demo-b"))
    (env.settings.claude_dir / "sessions" / f"{os.getpid()}.json").unlink()
    assert env.client.post(f"/api/outbox/{RID}/{mid}/cancel").status_code == 200
    assert [r["status"] for r in CS.lines(env.settings.sala_state_dir, RID) if r["body"] == "never read"] == ["refused"]
