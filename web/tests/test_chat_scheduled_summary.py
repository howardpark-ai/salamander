"""The summary a scheduled turn asks for shows at once whichever turn it goes out on: that turn's own, a background
agent's return, another session's reply.

The real hooks write the store, the real `sala chat send` reads the transcript, which holds the record shapes Claude
Code writes (invented words)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime

import pytest

from sala_web import chatstore as CS
from sala_web import chatunread as CU
from test_chat_send import (  # noqa: F401
    NAME,
    OTHER,
    ROOT,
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


# ---- the owed scheduled message: sent late with --briefing, and never set aside after a refusal ----

BRIEF = ("--kind", "news", "--briefing")
SEND = "sala chat send --kind news --briefing <<'EOF'\nThree things today.\nEOF"


def refused(s, command: str = SEND, call: str = "toolu_01Send") -> None:
    """A send that a PreToolUse hook refused: the transcript holds the call and its error result, the store nothing."""
    s.write("assistant", message={"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "tool_use",
                                  "content": [{"type": "tool_use", "id": call, "name": "Bash",
                                               "input": {"command": command}}]})
    done = {"type": "tool_result", "tool_use_id": call, "is_error": True,
            "content": "chat send refused: a claim with no source"}
    s.write("user", message={"role": "user", "content": [done]})


def stop(s, via_sala: bool = False, **payload) -> str:
    """One Stop with the transcript named; what the hook printed."""
    cmd = [sys.executable, "-I", "-S", str(ROOT / "lib" / "chatstore.py"), "stop"]
    if via_sala:
        cmd = ["bash", str(ROOT / "bin" / "salamander"), "hook", "stop"]
    data = {"session_id": SID, "transcript_path": str(s.path), "last_assistant_message": "No response requested.",
            "background_tasks": [], **payload}
    r = subprocess.run(cmd, input=json.dumps(data), capture_output=True, text=True,
                       env={**os.environ, **s.box[1]}, timeout=60)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def last(s) -> str:
    """The number of the newest sent message, which the next send has to name."""
    return str(sent(s.box)[-1]["seq"])


def blocked(out: str) -> bool:
    return bool(out) and json.loads(out)["decision"] == "block"


def test_the_owed_message_shows_at_once_after_he_typed_during_the_scheduled_turn(s):
    s.scheduled()
    s.typed("Is the backup done?")
    assert s.news("Yes.", "--kind", "answer") == "shown"
    s.end()
    s.peer()
    assert s.news("Three things today.", *BRIEF) == "shown"


def test_the_right_is_used_once(s):
    s.scheduled()
    s.end()
    s.peer()
    assert s.news("Three things today.", *BRIEF) == "shown"
    s.end()
    s.peer()
    assert s.news("One more thing.", *BRIEF, "--other-topic", last(s)) == "waiting"


def test_ordinary_news_does_not_use_the_owed_right(s):
    s.scheduled()
    s.typed("Is the backup done?")
    s.news("Yes.", "--kind", "answer")      # he is answered: what follows would wait
    s.end()
    s.peer()
    assert s.news("The report came in.") == "waiting"
    assert s.news("Three things today.", *BRIEF, "--other-topic", last(s)) == "shown"


def test_with_no_message_owed_the_flag_gives_nothing(s):
    s.peer()
    assert s.news("Three things today.", *BRIEF) == "waiting"


def test_the_same_words_sent_first_without_the_flag_still_get_the_right(s):
    s.scheduled()
    s.typed("Is the backup done?")
    s.news("Yes.", "--kind", "answer")      # he is answered: what follows would wait
    s.end()
    s.peer()
    assert s.news("Three things today.") == "waiting"
    assert s.news("Three things today.", *BRIEF, "--other-topic", last(s)) == "shown"


NOT_NEWS = [("--kind", "answer"), ("--kind", "urgent", "--reason", "writes fail now"),
            ("--kind", "answer", "--interim")]


@pytest.mark.parametrize("args", NOT_NEWS)
def test_the_flag_goes_with_news_only(s, args):
    r = send(s.box, "Three things today.", *args, "--briefing")
    assert r.returncode == 2 and "--briefing goes with --kind news" in r.stderr


@pytest.mark.parametrize("via_sala", [False, True])
def test_a_refused_scheduled_send_blocks_the_stop(s, via_sala):
    s.scheduled()
    refused(s)
    out = stop(s, via_sala=via_sala)
    assert blocked(out) and "--briefing" in json.loads(out)["reason"]
    assert stop(s, via_sala=via_sala, stop_hook_active=True) == ""      # once a turn


def test_one_refusal_blocks_once_also_after_a_plain_resend(s):
    s.scheduled()
    s.typed("Is the backup done?")      # so the plain resend does not count as the scheduled turn's summary
    refused(s)
    assert blocked(stop(s))
    s.news("Three things today.")      # sent again without the flag
    s.peer()
    assert stop(s) == ""


def test_a_new_refusal_on_a_later_turn_blocks_again(s):
    s.scheduled()
    refused(s)
    assert blocked(stop(s))
    s.peer()
    refused(s, call="toolu_02Send")
    assert blocked(stop(s))


SEARCHES = ['grep -rn "sala chat send --kind news --briefing" docs/', "rg 'salamander chat send --briefing' lib",
            'echo "timeout 60 sala chat send --kind news --briefing"',
            "echo then sala chat send --kind news --briefing"]


@pytest.mark.parametrize("command", SEARCHES)
def test_a_failed_search_for_the_command_is_not_a_refusal(s, command):
    s.scheduled()
    refused(s, command)
    assert stop(s) == ""


LATER = [f"cd /tmp && {SEND}", "printf x | SALA_X=1 bin/salamander chat send --kind news --briefing",
         f"timeout 60 {SEND}", f"timeout -k 5 --signal=INT 2m {SEND}", f"env -u SALA_X {SEND}", f"env SALA_X=1 {SEND}",
         f"SALA_X=1 {SEND}", f"nohup {SEND}", f"if true; then {SEND}\nfi", f"for i in 1; do {SEND}\ndone",
         f"if false; then :; else {SEND}\nfi", f"! {SEND}"]


@pytest.mark.parametrize("command", LATER)
def test_a_refused_send_later_in_a_command_blocks(s, command):
    s.scheduled()
    refused(s, command)
    assert blocked(stop(s))


@pytest.mark.parametrize("hours, at_once", [(5, True), (7, False), (72, False)])
def test_only_a_recent_scheduled_message_is_owed(s, hours, at_once):
    s.scheduled()
    s.end()
    s.peer()
    later = int((time.time() + hours * 3600) * 1000)
    rid, _ = CS.write_send(s.box[0], NAME, "Three things today.", send="news", owner="Rowan",
                           briefing=True, ts_ms=later)
    line = next(r for r in sent(s.box) if r["id"] == rid)
    assert (bool(line.get("at_once")), "summary_of" in line) == (at_once, at_once)


@pytest.mark.parametrize("named", ["--other-topic", "--same-topic"])
def test_the_flag_takes_over_the_waiting_copy(s, named):
    s.scheduled()
    s.typed("Is the backup done?")
    s.news("Yes.", "--kind", "answer")      # he is answered: what follows would wait
    s.end()
    s.peer()
    assert s.news("Three things today.") == "waiting"
    plain = sent(s.box)[-1]["id"]
    assert s.news("Three things today.", *BRIEF, named, last(s)) == "shown"
    states = CS.send_states(CS.lines(s.box[0], NAME), {})
    assert states[plain] == "folded"
    assert sent(s.box)[-1]["replaces"] == [plain] and named[2:].replace("-", "_") not in sent(s.box)[-1]


def test_the_flag_leaves_a_delivered_copy_alone(s):
    s.scheduled()
    s.typed("Is the backup done?")
    assert s.news("Three things today.") == "shown"
    plain = sent(s.box)[-1]["id"]
    s.end()
    s.peer()
    assert s.news("Three things today.", *BRIEF, "--other-topic", last(s)) == "shown"
    assert CS.send_states(CS.lines(s.box[0], NAME), {})[plain] == "shown" and "replaces" not in sent(s.box)[-1]
