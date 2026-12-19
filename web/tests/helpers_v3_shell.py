"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json

import pytest
import shutil
from sala_web import app as A
from sala_web import wheresight as WS
from sala_web.config import Settings
from starlette.testclient import TestClient

NODE = shutil.which("node")

needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

INDEX = A.STATIC / "index.html"


def app_client(tmp_path, advanced: bool = False, help_session: str = "", **kw) -> TestClient:
    """`advanced`: the saved Advanced setting is on, where a session's name is an address (outside it /s/<name> is a redirect). `help_session`: the registry has a
    row for a session of that name (the Overview's Get Help chip is in the page only with one: its address is the row's id)."""
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True, exist_ok=True)
    (claude / "projects").mkdir(exist_ok=True)
    if advanced:
        (tmp_path / "state").mkdir(exist_ok=True)
        (tmp_path / "state" / "prefs.json").write_text('{"v3Advanced": true}')
    settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                        tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], **kw)
    if help_session:
        row_id = "9a4e6c20-1b3d-4f58-8a7c-2d5e0f1a3b4c"
        settings.sala_state_dir.mkdir(parents=True, exist_ok=True)
        (settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {row_id: {
            "id": row_id, "name": help_session, "aliases": [], "project": "projects/demo-help", "role": "back", "state": "live",
            "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": []}}}))
    return TestClient(A.create_app(settings))


@pytest.fixture(autouse=True)
def visits(monkeypatch):
    """No visit is recorded on this box (`sala where`)."""
    monkeypatch.setattr(WS, "note", lambda request, settings: None)
