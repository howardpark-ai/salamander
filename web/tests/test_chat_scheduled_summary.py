"""The summary a scheduled turn asks for shows at once whichever turn it goes out on: that turn's own, a background
agent's return, another session's reply.

The real hooks write the store, the real `sala chat send` reads the transcript, which holds the record shapes Claude
Code writes (invented words)."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime

import pytest

from sala_web import chatstore as CS
from sala_web import chatunread as CU
from test_chat_send import (  # noqa: F401
    NAME,
    OTHER,
    SID,
    _rm_tmp,
    answered_then,
    box,
    hook,
    ok,
    scheduled,
    send,
    sent,
    state_of_last_send,
)

CALL, TASK = "toolu_01AgentLaunch", "a0123456789abcdef"
PEER = (f'<cross-session-message from="uds:/srv/demo/peer.sock" from-name="{OTHER}" from-mode="auto">\n'
        "The counts are in.\n</cross-session-message>")


class Session:
    """One session's turns, each line written to the transcript as it happens."""

    def __init__(self, box, tmp_path):
        self.box, self.path, self.n = box, tmp_path / "projects" / "demo" / f"{SID}.jsonl", 0
        self.path.parent.mkdir(parents=True)
        self.path.touch()

    def write(self, kind: str, **d) -> None:
        self.n += 1
        time.sleep(0.01)
        now = datetime.now(UTC).isoformat()
        line = {"type": kind, "uuid": f"u-{self.n}", "isSidechain": False, "timestamp": now, **d}
        with self.path.open("a") as f:
            f.write(json.dumps(line, separators=(",", ":")) + "\n")
        time.sleep(0.01)

    def scheduled(self) -> None:
        text = scheduled("morning")
        hook(self.box, "prompt", prompt=text)
        self.write("user", isMeta=True, origin={"kind": "peer"}, message={"role": "user", "content": text})

    def peer(self, text: str = PEER) -> None:
        hook(self.box, "prompt", prompt=text)
        self.write("user", isMeta=True, origin={"kind": "peer"}, message={"role": "user", "content": text})

    def typed(self, text: str) -> None:
        hook(self.box, "prompt", prompt=text)
        self.write("user", origin={"kind": "human"}, promptSource="typed", message={"role": "user", "content": text})

    def call(self, name: str, inp: dict, result: str, call: str = CALL) -> None:
        self.write("assistant", message={"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "tool_use",
                                         "content": [{"type": "tool_use", "id": call, "name": name, "input": inp}]})
        done = {"type": "tool_result", "tool_use_id": call, "content": [{"type": "text", "text": result}]}
        self.write("user", message={"role": "user", "content": [done]})

    def agent(self, call: str = CALL, task: str = TASK) -> None:
        self.call("Agent", {"description": "count", "prompt": "Count the rows.", "run_in_background": True},
                  f"Async agent launched successfully.\nagentId: {task} (internal ID)", call)

    def message(self) -> None:
        self.call("SendMessage", {"to": OTHER, "message": "Send the counts.", "summary": "counts"}, '{"success":true}')

    def board_message(self) -> None:
        self.call("mcp__stackshot__message", {"to": OTHER, "text": "Send the counts."}, "sent, message id m-1234abcd")

    def notice(self, call: str = CALL, task: str = TASK, summary: str = 'Agent "count" completed',
               queued: bool = False) -> None:
        ids = f"<task-id>{task}</task-id>\n" + (f"<tool-use-id>{call}</tool-use-id>\n" if call else "")
        text = (f"<task-notification>\n{ids}<status>completed</status>\n<summary>{summary}</summary>\n"
                "<result>12 rows</result>\n</task-notification>")
        if queued:      # it arrived while a turn ran: an attachment, and no prompt hook
            queued_line = {"type": "queued_command", "commandMode": "task-notification", "prompt": text}
            self.write("attachment", attachment=queued_line)
            return
        hook(self.box, "prompt", prompt=text)
        self.write("user", origin={"kind": "task-notification"}, message={"role": "user", "content": text})

    def end(self, reply: str = "Waiting for it.", **payload) -> None:
        self.write("assistant", message={"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
                                         "content": [{"type": "text", "text": reply}]})
        hook(self.box, "stop", last_assistant_message=reply, **payload)

    def news(self, text: str = "Two things need a look today.", *args: str) -> str:
        ok(send(self.box, text, *(args or ("--kind", "news")), SALA_PROJECTS=str(self.path.parents[1])))
        return state_of_last_send(self.box)


@pytest.fixture
def s(box, tmp_path):
    answered_then(box)
    return Session(box, tmp_path)


def started(s, launch) -> None:
    s.scheduled()
    launch(s)
    s.end()


@pytest.mark.parametrize("kind", ["news", "answer"])
def test_the_summary_sent_on_the_agents_return_shows_at_once(s, kind):
    started(s, Session.agent)
    s.notice()
    assert s.news("The count is done.", "--kind", kind) == "shown"


def test_a_notice_with_no_call_id_is_tied_by_its_task_id(s):
    started(s, Session.agent)
    s.notice(call="")
    assert s.news() == "shown"


def test_a_notice_queued_into_an_open_turn_counts(s):
    started(s, Session.agent)
    s.peer()
    s.notice(queued=True)
    assert s.news() == "shown"


@pytest.mark.parametrize("launch, reply", [
    (Session.message, PEER),
    (Session.message, f"Another Claude session sent a message:\n{PEER}"),
    (Session.board_message, f"[stackshot message] from {OTHER} · re m-1234abcd\nThe counts are in."),
], ids=["native", "prefixed", "by-message-id"])
def test_the_summary_sent_on_another_sessions_reply_shows_at_once(s, launch, reply):
    started(s, launch)
    s.peer(reply)
    assert s.news() == "shown"


def test_work_started_by_a_return_turn_is_followed_back(s):
    started(s, Session.agent)
    s.notice()
    s.agent("toolu_01Second", "b0123456789abcdef")
    s.end()
    s.notice("toolu_01Second", "b0123456789abcdef")
    assert s.news() == "shown"


def test_a_blocked_stop_on_the_return_keeps_it(s):
    started(s, Session.agent)
    s.notice()
    s.end()
    assert s.news() == "shown"


OUTSIDE = [(Session.agent, Session.notice), (Session.message, Session.peer)]


@pytest.mark.parametrize("launch, back", OUTSIDE, ids=["agent", "message"])
def test_work_started_outside_a_scheduled_turn_waits(s, launch, back):
    s.typed("Count the rows when you can.")
    s.news("On it.", "--kind", "answer")
    launch(s)
    s.end()
    back(s)
    assert s.news() == "waiting"


def test_an_unrelated_event_in_between_neither_takes_nor_spends_it(s):
    started(s, Session.agent)
    s.peer(PEER.replace(OTHER, "demo-other"))
    assert s.news("A release went out.") == "waiting"
    s.end()
    s.notice()
    assert s.news("The count is done.", "--kind", "news", "--other-topic", str(sent(s.box)[-1]["seq"])) == "shown"


def test_a_second_news_send_after_the_summary_waits(s):
    started(s, Session.agent)
    s.notice()
    assert s.news() == "shown"
    s.end()
    s.notice()
    assert s.news("One more row came in.") == "waiting"


def test_a_summary_sent_in_the_scheduled_turn_itself_closes_it(s):
    s.scheduled()
    s.agent()
    assert s.news() == "shown"
    s.end()
    s.notice()
    assert s.news("One more row came in.") == "waiting"


def test_an_interim_send_does_not_close_it(s):
    s.scheduled()
    s.agent()
    s.news("Counting now.", "--kind", "answer", "--interim")
    s.end()
    s.notice()
    assert s.news("The count is done.", "--kind", "news") == "shown"


def test_an_agent_waiting_on_its_own_children_is_no_return(s):
    started(s, Session.agent)
    s.notice(summary='Agent "count" is waiting on its own background work')
    assert s.news() == "waiting"


def test_the_summary_is_a_scheduled_reply_for_the_count_and_the_push(s):
    started(s, Session.agent)
    s.notice()
    s.news()
    assert [r["scheduled"] for r in CU.store_replies(s.box[0], NAME) if r["sent"]][-1] is True
    asked = next(r["id"] for r in CS.lines(s.box[0], NAME) if "[scheduled-turn]" in r.get("body", ""))
    assert sent(s.box)[-1]["summary_of"] == asked
