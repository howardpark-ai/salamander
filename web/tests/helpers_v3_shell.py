"""Helpers that other web test files import, moved here from the test file that first defined them."""

import pytest
import shutil
from sala_web import app as A
from sala_web import wheresight as WS
from sala_web.config import Settings
from starlette.testclient import TestClient

NODE = shutil.which("node")

needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

INDEX = A.STATIC / "index.html"


def app_client(tmp_path, advanced: bool = False, **kw) -> TestClient:
    """`advanced`: the saved Advanced setting is on, where a session's name is an address (outside it /s/<name> is a redirect)."""
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True, exist_ok=True)
    (claude / "projects").mkdir(exist_ok=True)
    if advanced:
        (tmp_path / "state").mkdir(exist_ok=True)
        (tmp_path / "state" / "prefs.json").write_text('{"v3Advanced": true}')
    return TestClient(A.create_app(Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude,
                                            tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"], **kw)))


@pytest.fixture(autouse=True)
def visits(monkeypatch):
    """No visit is recorded on this box (`sala where`)."""
    monkeypatch.setattr(WS, "note", lambda request, settings: None)
