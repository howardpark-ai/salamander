"""GET /api/chat/session, what the chat view reads in place of the session list: its rows are the list's own rows."""

from __future__ import annotations

import json
import urllib.request

from conftest import NAME, SID


def got(served, path: str) -> dict:
    with urllib.request.urlopen(served["url"] + path, timeout=30) as r:
        return json.load(r)


def test_the_chat_session_s_row_is_the_one_the_list_gives(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    registry = served["settings"].sala_state_dir / "sessions.json"
    doc = json.loads(registry.read_text())
    doc["sessions"]["agent-demo"] = {"id": "agent-demo", "name": NAME, "aliases": ["demo-old-name"], "project": "projects/demo", "role": "back",
                                     "state": "live", "transcripts": [{"id": SID}]}
    registry.write_text(json.dumps(doc))
    # the row first: what the list's read leaves behind must not be what completes it
    rows = got(served, "/api/chat/session")["sessions"]
    listed = [r for g in got(served, "/api/sessions")["groups"] for r in g["sessions"] if r["name"] == NAME]
    assert [r["agentId"] for r in listed] == ["agent-demo"]
    assert rows == listed
