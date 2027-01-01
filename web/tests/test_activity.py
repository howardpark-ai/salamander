"""activity.py: the records of this machine being in use (a tap or a key, an open answer)."""

from __future__ import annotations

import stat

from starlette.testclient import TestClient

from sala_web import activity as ACT
from sala_web import outbox as OB
from sala_web.app import create_app
from sala_web.config import Settings


def test_only_a_tap_or_a_key_marks_typed(tmp_path):
    c = TestClient(create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state",
                                       claude_dir=tmp_path / "claude",
                                       tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])))
    typed = tmp_path / "typed"
    assert c.post("/api/push/presence", json={"page": "p", "visible": True}).status_code == 200 and not typed.exists()
    assert c.post("/api/push/presence", json={"page": "p", "visible": True, "input": True}).status_code == 200
    assert typed.exists() and typed.stat().st_mode & 0o077 == 0 and typed.read_bytes() == b""


def test_an_answer_is_open_while_a_message_is_on_its_way_or_being_answered():
    delivered, held = [("a", OB.DELIVERED)], [("a", OB.HELD)]
    assert ACT.answer_open(held, held, set())
    assert ACT.answer_open(delivered, [], {"a"})
    assert not ACT.answer_open(delivered, delivered, {"b"})
    assert not ACT.answer_open(held, [], {"a"})   # held for longer than a delivery takes
    assert not ACT.answer_open([("a", OB.WITHDRAWN)], [("a", OB.FAILED)], {"a"})
