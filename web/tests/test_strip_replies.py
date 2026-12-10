"""A read-only call tells, per hand-off message id, whether the reply to it was drawn in the chat and when (`stripproject.reply_status`, `stripsource.replies`,
GET /api/chat/replies?ids=m-...,m-...).

What the facts hold: a peer's reply names the message it answers (` · re m-...`), stripfacts keeps the time and the turn of the first one (`replied`), the
session's own reply of that turn is the reply to it, and chat-rendered.log says when the screen drew it. Nothing new is written for this: the answer is
computed from the transcript and that log on each read.

Held here: the status of an id with no reply yet, with a reply written and not drawn, and with a reply drawn (and the time it was drawn); an id the chat never
sent; a reply with no words (void) is no reply; the answer is the same on a cold read; the route (the ids it takes, how many, none in the query, no chat session
set, nothing written, no token in the answer). All names are invented."""

from __future__ import annotations

import json
import os

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import sessions as S
from sala_web import stripproject as SP
from sala_web import stripsource as SSRC
from sala_web.app import create_app
from sala_web.config import Settings
from test_strip_facts import T0, assistant, peer, say, sent
from test_strip_source import NAME, SID, message_turn, w  # noqa: F401  (w: the fixture)

MID = "m-0a1b2c3d"
OTHER = "m-1a2b3c4d"


def answered(*extra):
    return [*message_turn(sent("toolu_M", 2, MID)), peer("p", 20, f" · id m-99887766 · re {MID}"), assistant("a3", 21, say("They looked at it.")), *extra]


def status(w, now_s, cold=False):
    if cold:
        w.cache = {}
    return SSRC.replies(w.sess, w.projects, w.state, T0 + now_s, w.cache)


def test_an_id_with_no_reply_yet_is_not_replied_and_not_drawn(w):
    w.lines(*message_turn(sent("toolu_M", 2, MID)))
    assert status(w, 60) == {}


def test_a_reply_written_and_not_drawn_says_so(w):
    w.lines(*answered())
    assert status(w, 60) == {MID: {"replied_at": T0 + 20, "drawn": False, "drawn_at": None}}


def test_a_reply_the_screen_drew_says_when(w):
    w.lines(*answered())
    w.draw("a3", 25)
    assert status(w, 60) == {MID: {"replied_at": T0 + 20, "drawn": True, "drawn_at": T0 + 25}}
    assert status(w, 60, cold=True) == status(w, 60)


def test_a_fact_dated_after_now_is_not_known_yet(w):
    w.lines(*answered())
    w.draw("a3", 25)
    assert status(w, 23) == {MID: {"replied_at": T0 + 20, "drawn": False, "drawn_at": None}}
    assert status(w, 10) == {}


def test_a_reply_with_no_words_is_no_reply(w):
    w.lines(*message_turn(sent("toolu_M", 2, MID)), peer("p", 20, f" · re {MID}"), assistant("a3", 21, say("")))
    w.draw("a3", 25)
    assert status(w, 60) == {MID: {"replied_at": T0 + 20, "drawn": False, "drawn_at": None}}


def test_two_messages_of_one_launch_are_told_apart(w):
    w.lines(*message_turn(sent("toolu_M", 2, MID, OTHER)), peer("p", 20, f" · re {MID}"), assistant("a3", 21, say("The first.")))
    w.draw("a3", 25)
    got = status(w, 60)
    assert list(got) == [MID] and got[MID]["drawn"] is True


def test_no_session_or_no_state_dir_has_no_status(w):
    assert SSRC.replies(None, w.projects, w.state, T0, {}) == {}
    assert SSRC.replies(w.sess, w.projects, None, T0, {}) is None


def test_the_pure_function_reads_the_facts_alone():
    facts = {"replied": [{"id": MID, "ts": 5, "turn": "t1"}], "replies": [{"uuid": "r1", "ts": 6, "turn": "t1", "text": "x"}], "drawn": [{"uuid": "r1", "ts": 9}]}
    assert SP.reply_status(facts, 10) == {MID: {"replied_at": 5, "drawn": True, "drawn_at": 9}}
    assert SP.reply_status(facts, 7) == {MID: {"replied_at": 5, "drawn": False, "drawn_at": None}}
    assert SP.reply_status({}, 10) == {}


# ---------- the route ----------

@pytest.fixture
def served_chat(tmp_path, monkeypatch, w):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    claude = w.projects.parent      # the world's folder is the claude dir: its projects/ holds the transcript
    (claude / "sessions").mkdir(parents=True)
    pid = os.getpid()
    (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": SID, "name": NAME, "cwd": "/w", "status": "idle", "tmux": "x:@0.%0", "procStart": S.proc_start(pid)}))
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    stack = FakeStackshot(tmp_path / "stackshot-cfg")
    settings = Settings(claude_dir=claude, state_dir=tmp_path / "state", stackshot_token=stack.token_file, stackshot_url=stack.url_file,
                        stackshot_web="https://tracker.example.test", admin_key=tmp_path / "none-key", roles_cmd=["false"], sala_models=tmp_path / "none.tsv",
                        sala_state_dir=w.state)
    yield create_app(settings), w
    stack.close()


def test_the_route_answers_each_id_asked(served_chat):
    app, w = served_chat
    w.lines(*answered())
    w.draw("a3", 25)
    with TestClient(app) as c:
        r = c.get(f"/api/chat/replies?ids={MID},{OTHER}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    got = r.json()["replies"]
    assert got[MID]["drawn"] is True and isinstance(got[MID]["drawn_at"], (int, float)) and got[MID]["replied"] is True
    assert got[OTHER] == {"replied": False, "drawn": False, "replied_at": None, "drawn_at": None}


@pytest.mark.parametrize("query", ["", "?ids=", "?ids=nonsense", "?ids=" + ",".join(f"m-{i:08x}" for i in range(61))])
def test_the_route_refuses_what_is_no_list_of_message_ids(served_chat, query):
    app, w = served_chat
    with TestClient(app) as c:
        assert c.get("/api/chat/replies" + query).status_code == 400


def test_the_route_is_read_only(served_chat):
    app, w = served_chat
    with TestClient(app) as c:
        assert c.post("/api/chat/replies?ids=" + MID).status_code == 405
        assert c.get("/api/chat/replies?ids=" + MID).status_code == 200
    assert not (w.state / "chat-rendered.log").exists()
