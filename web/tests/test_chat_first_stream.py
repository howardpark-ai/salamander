"""The chat view's stream (`?backlog=0`, app.js openStream) sends no old messages: chatlayer.js reads its thread from api/chat/thread and takes
from the stream's reset only the conversation's id and the model and effort of the header. Every other reader of the stream keeps the backlog."""

from __future__ import annotations

import http.client
import json
import os
from urllib.parse import urlsplit

import pytest

from conftest import NAME, SID, transcript_file, transcript_line


def reset_of(served, query: str = "") -> dict:
    conn = http.client.HTTPConnection(urlsplit(served["url"]).netloc, timeout=30)
    try:
        conn.request("GET", f"/api/s/{os.getpid()}/stream{query}")
        resp = conn.getresponse()
        assert resp.status == 200
        event = None
        for raw in resp:
            line = raw.decode().rstrip("\r\n")
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: ") and event == "reset":
                return json.loads(line[6:])
        raise AssertionError("the stream sent no reset")
    finally:
        conn.close()


@pytest.mark.parametrize("chat", [NAME, None], ids=["the chat session", "another session"])
def test_a_stream_asked_for_no_backlog_sends_the_model_and_no_message(served, monkeypatch, chat):
    if chat is None:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    else:
        monkeypatch.setenv("SALA_CHAT_SESSION", chat)
    # a turn of the owner's own, which the chat session's stream keeps as every other does
    transcript_file(served).write_text(transcript_line("user", [{"type": "text", "text": "Please check the demo build."}], "u-1", human=True)
                                       + transcript_line("assistant", [{"type": "text", "text": "The demo build passed."}], "a-1", model="claude-opus-5-5"))
    whole, bare = reset_of(served), reset_of(served, "?backlog=0")
    assert any(m["blocks"] for m in whole["messages"])   # the session view's backlog is as before
    assert [(m["role"], m["model"], m["blocks"]) for m in bare["messages"]] == [("assistant", "claude-opus-5-5", [])]
    assert bare["session"]["sessionId"] == whole["session"]["sessionId"] == SID
