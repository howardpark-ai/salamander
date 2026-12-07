"""Replay acceptance of the strip: a small made-up transcript (strip_replay_transcript.jsonl, no real text) and a chat-rendered log (strip_replay_chat_rendered.txt; a .log name is git-ignored) beside it are read by
`stripfacts.read_facts` and the rows `stripproject.project` returns are asserted at four moments.

The transcript (times are UTC, the log's are KST, 9 hours on): h1 asks and launches an Agent (answered in place at 01:00:06, which is drawn and must not close
the row); a peer line; h2 launches a background Bash that ends failed at 01:03:00 and is answered at 01:03:10 (not drawn); a notice that says the agent waits
on its own background work, a notice with no tool-use-id, a line of sala's own mark and a sidechain launch, none of which count; h4 sends a stackshot message
whose peer reply closes nothing; the Agent really ends at 01:10:00, its answer is written at 01:10:05 and drawn at 01:10:09."""

from __future__ import annotations

import calendar
from pathlib import Path

from sala_web import stripfacts as SF
from sala_web import stripproject as SP

HERE = Path(__file__).parent
T0 = calendar.timegm((2026, 12, 7, 1, 0, 0))


def at(minute: int, second: int = 0) -> float:
    return T0 + minute * 60 + second


def rows_at(now: float):
    facts = SF.read_facts(HERE / "strip_replay_transcript.jsonl", [HERE / "strip_replay_chat_rendered.nope", HERE / "strip_replay_chat_rendered.txt"], now, T0)
    facts["session"] = {"state": "alive"}
    return SP.project(facts, now)


def shape(rows):
    return [(r.message, r.text, r.state, r.why, r.since, r.answer) for r in rows]


H1 = "check the nightly build"
H2 = "run the export"
H4 = "tell the peer to look at the log"


def test_before_the_failure_two_rows_are_open():
    assert shape(rows_at(at(2, 30))) == [
        ("h1", H1, "open", "", at(0, 5), ""),
        ("h2", H2, "open", "", at(2, 5), ""),
    ]


def test_the_failed_export_is_stuck_and_the_in_place_answer_does_not_close_the_first_row():
    assert shape(rows_at(at(3, 5))) == [
        ("h1", H1, "open", "", at(0, 5), ""),            # a2 was drawn at 01:00:08 and answers nothing of the Agent
        ("h2", H2, "stuck", "failed", at(3, 0), ""),
    ]


def test_later_the_failed_one_is_answered_and_not_drawn_and_the_message_stays_open():
    assert shape(rows_at(at(9))) == [
        ("h1", H1, "open", "", at(0, 5), ""),             # the "waiting" notice at 01:05 is no end
        ("h2", H2, "arrived", "", at(3, 10), "a5"),       # answered, not known drawn
        ("h4", H4, "open", "", at(8, 5), ""),             # the peer's reply at 01:08:30 closes no message launch
    ]


def test_the_agent_ends_and_its_answer_is_drawn():
    assert shape(rows_at(at(10, 20))) == [
        ("h1", H1, "closed", "drawn", at(10, 9), "a6"),
        ("h2", H2, "arrived", "", at(3, 10), "a5"),
        ("h4", H4, "open", "", at(8, 5), ""),
    ]
    assert shape(rows_at(at(10, 20) + SP.ANSWERED_KEEP)) == [
        ("h2", H2, "arrived", "", at(3, 10), "a5"),
        ("h4", H4, "open", "", at(8, 5), ""),
    ]
