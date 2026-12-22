"""Front-only chat, stage 1: the Stop hook picks the chat destination of a reply from the LAST PROMPT EVENT of its turn, at write time (chatstore.write_reply,
turn_origin, delivers_to_chat). A reply to a turn the owner's prompt started goes to his chat (`to` "user"); a reply to a turn a peer's message or a background task's
notice started does only when it opens with the owner's mark (else `to` "sessions": kept in the record, never in the chat). Nothing here reads the reply's words to tell whose turn it was, and nothing sends an
acknowledgement to a session. All names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

import test_chatturns as TT
from sala_web import chatstore as CS
from sala_web import chatunread as CU
from sala_web import notify as N
from test_chat_view import NAME as VIEW_NAME, OWNER, asked, home, ms

NAME = "demo-front"
SID = "sid-demo-1"
STUB = "No response requested."
# a stub with a footer line no known shape covers: the words are not what keeps it out of the chat, the turn's start is
STUB_FOOTER = STUB + "\n\nBoard: checked the demo queue, nothing moved"
PEER = '<cross-session-message from="demo-peer">\n[result] the demo job is done\n</cross-session-message>'
NOTICE = "<task-notification>\n<task-id>demo1</task-id>\n<status>completed</status>\n</task-notification>"
SCHEDULED = '<cross-session-message from="demo-timer">\n[scheduled-turn] the hourly demo check\n</cross-session-message>'
T = int(time.time() * 1000) - 60_000      # recent lines: an old one is rolled away at the write
LIB = Path(__file__).resolve().parents[2] / "lib" / "chatstore.py"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def _root(tmp_path) -> Path:
    d = tmp_path / "state"
    d.mkdir(exist_ok=True)
    return d


def _replies(root) -> list[dict]:
    return [r for r in CS.lines(root, NAME) if r["kind"] == "text" and r["from"] == NAME]


def _in_chat(root) -> list[str]:
    return [r["body"] for r in _replies(root) if r["to"] == "user" and r["status"] == "ok"]


def _hook(tmp_path, verb: str, payload: dict) -> None:
    """Run the real hook entry (lib/chatstore.py) the way a session's hook does: the payload on stdin, the registry and the state dir in the environment."""
    reg = tmp_path / "reg"
    reg.mkdir(exist_ok=True)
    (reg / "demo.json").write_text(json.dumps({"sessionId": SID, "name": NAME}), encoding="utf-8")
    env = {**os.environ, "SALA_STATE_DIR": str(_root(tmp_path)), "SALA_REG_DIR": str(reg)}
    env.pop("SALA_CHAT_STORE", None)
    r = subprocess.run([sys.executable, "-I", "-S", str(LIB), verb], input=json.dumps({"session_id": SID, **payload}), env=env, text=True, capture_output=True, timeout=60)
    assert r.returncode == 0 and r.stderr == "" and r.stdout == ""


# ── his prompt starts the turn: the reply is delivered ───────────────────────────────────────────────────────────

def test_a_reply_to_his_typed_prompt_is_delivered_whatever_it_says(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, "anything to report", "hook-prompt", ts_ms=T + 1)
    CS.write_reply(root, NAME, STUB_FOOTER, ts_ms=T + 2)
    CS.write_input(root, NAME, "and now", "hook-prompt", ts_ms=T + 3)
    CS.write_reply(root, NAME, "The demo queue is empty.", ts_ms=T + 4)
    assert _in_chat(root) == [STUB_FOOTER, "The demo queue is empty."]


def test_a_reply_to_his_web_line_the_terminal_claimed_is_delivered(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, "check the demo", "web", ts_ms=T + 1)
    CS.write_input(root, NAME, "check the demo", "hook-prompt", ts_ms=T + 2)      # the claim: the session took it
    CS.write_reply(root, NAME, "Checked.", ts_ms=T + 3)
    assert _in_chat(root) == ["Checked."]


def test_no_prompt_on_record_keeps_the_reply_delivered(tmp_path):
    root = _root(tmp_path)
    CS.write_reply(root, NAME, "Back after a restart.", ts_ms=T + 1)
    assert _in_chat(root) == ["Back after a restart."]


# ── a peer's message starts the turn: the reply is not delivered ─────────────────────────────────────────────────

def test_a_reply_to_a_peer_message_is_not_delivered(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, PEER, "hook-prompt", ts_ms=T + 1)
    CS.write_reply(root, NAME, "Noted: the demo job is done, so the table is ready.", ts_ms=T + 2)
    assert _in_chat(root) == []
    assert [r["to"] for r in _replies(root)] == ["sessions"]      # still in the record


def test_a_peer_turn_reply_that_opens_with_his_mark_is_delivered(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, PEER, "hook-prompt", ts_ms=T + 1)
    CS.write_reply(root, NAME, "[for demo-owner] The demo job is done.", ts_ms=T + 2)
    assert len(_in_chat(root)) == 1


def test_a_reply_to_a_scheduled_turn_is_delivered_as_before(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, SCHEDULED, "hook-prompt", ts_ms=T + 1)
    CS.write_reply(root, NAME, "The hourly demo check found nothing new.", ts_ms=T + 2)
    assert len(_in_chat(root)) == 1


# ── a background task's notice starts the turn: the reply is delivered only with his mark ────────────────────────

def test_an_unmarked_reply_to_a_background_task_notice_is_not_delivered(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, NOTICE, "hook-prompt", ts_ms=T + 1)
    CS.write_reply(root, NAME, "The demo task finished; the result looks fine.", ts_ms=T + 2)
    assert _in_chat(root) == []
    assert [r["to"] for r in _replies(root)] == ["sessions"]


@pytest.mark.parametrize("reply", ["[for demo-owner] The demo task finished.", "[for demo-owner] [answer] The demo task finished.",
                                   "[answer]\n[for demo-owner] The demo task finished."])
def test_a_marked_reply_to_a_background_task_notice_is_delivered(tmp_path, reply):
    _hook(tmp_path, "prompt", {"prompt": NOTICE})
    _hook(tmp_path, "stop", {"last_assistant_message": reply, "background_tasks": [], "session_crons": []})
    assert [r["to"] for r in _replies(_root(tmp_path))] == ["user"]


def test_a_marked_notice_reply_is_on_his_screen_and_counted_and_rings_only_when_urgent(tmp_path):
    """The whole path on the record shape of a background-notice turn: the transcript's lines, the store written by the writer, and the three readers."""
    def notice(minute):
        return TT.human(NOTICE, minute, origin={"kind": "task-notification"})

    turns = [(TT.human("check the demo table", 1), "[pre-answer] Started a background check."),
             (notice(3), "[for Rowan] [answer] The demo table has two rows."),
             (notice(5), "The demo cleanup finished."),
             (notice(7), "[for Rowan] urgent: the demo job failed")]
    lines = [line for i, (opens, reply) in enumerate(turns) for line in (opens, TT.assistant(reply, 2 * i + 2))]
    root, projects = home(tmp_path, lines)
    for i, (opens, reply) in enumerate(turns):
        CS.write_input(root, VIEW_NAME, opens["message"]["content"], "hook-prompt", ts_ms=ms(2 * i + 1))
        CS.write_reply(root, VIEW_NAME, reply, ts_ms=ms(2 * i + 2))
    assert asked(root, projects) == [("user", "check the demo table"), ("assistant", "Started a background check."),
                                     ("assistant", "The demo table has two rows."), ("assistant", "the demo job failed")]
    assert CU.store_count_since(root, VIEW_NAME, ms(2), owner=OWNER) == 2
    assert [N.Notifier._store_rings(r, OWNER) for r in CU.store_replies(root, VIEW_NAME)] == [True, False, False, True]


def test_his_prompt_after_a_notice_makes_the_next_reply_his(tmp_path):
    root = _root(tmp_path)
    CS.write_input(root, NAME, NOTICE, "hook-prompt", ts_ms=T + 1)
    CS.write_reply(root, NAME, "The demo task finished.", ts_ms=T + 2)
    CS.write_input(root, NAME, "how did it go", "hook-prompt", ts_ms=T + 3)
    CS.write_reply(root, NAME, "It went well.", ts_ms=T + 4)
    assert _in_chat(root) == ["It went well."]


# ── the replay: a peer turn, his web line one second before the stub is stored, the Stop with the stub ──────────────
# Shape of the chat record of that minute (synthetic text): a delivered message reaches the session (hook-prompt, from "other"); three seconds later a web line from the
# owner is stored but the session has not taken it (no claim yet); the peer turn ends with the stub; one second after the Stop the claim arrives and his own turn starts.

def _replay(tmp_path, stub: str) -> Path:
    root = _root(tmp_path)
    _hook(tmp_path, "prompt", {"prompt": PEER})
    CS.write_input(root, NAME, "a question typed meanwhile", "web")
    _hook(tmp_path, "stop", {"last_assistant_message": stub, "background_tasks": [], "session_crons": []})
    return root


def test_the_replayed_peer_turn_stub_does_not_reach_his_chat(tmp_path):
    root = _replay(tmp_path, STUB_FOOTER)
    assert _in_chat(root) == []
    assert [r["kind"] for r in CS.lines(root, NAME)] == ["text", "text", "text"]      # the peer message, his web line, the kept reply
    assert CS.turn_mark(CS.live_path(root, NAME))[0] == "end"
    _hook(tmp_path, "prompt", {"prompt": "a question typed meanwhile"})      # the claim: now his turn
    _hook(tmp_path, "stop", {"last_assistant_message": "Here is the answer.", "background_tasks": [], "session_crons": []})
    assert _in_chat(root) == ["Here is the answer."]


def test_the_replayed_plain_stub_stays_out_too(tmp_path):
    assert _in_chat(_replay(tmp_path, STUB)) == []
