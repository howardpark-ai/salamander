"""A further answer while the owner is in the chat (chatactive.py): it shows at once when he typed or tapped in the
last five minutes and the chat page is on a screen, and waits on its row in every other case. Temporary state
folders only; names and words are invented."""

from __future__ import annotations

import os
import re
import time

import pytest

from sala_web import chatstore as CS
from sala_web import chatsuperseded as SUP
from sala_web import deliveryqueue as DQ
from sala_web import promisewatch as PW
from test_chat_send import NAME, _rm_tmp, box, hook, lines, ok, send, sent      # noqa: F401 - fixtures
from test_chat_send_queue import URGENT, naming, queue
from test_chat_scheduled_summary import BRIEF, last, s  # noqa: F401 - fixtures

STAMP = "chat-on-screen"      # what an open chat page's stream touches
LOG = "chat-active.log"
MINUTE_MS = 60_000


def on_screen(box, ago: float = 0.0) -> None:
    f = box[0] / STAMP
    f.touch()
    os.utime(f, (time.time() - ago,) * 2)


def typed(box, minutes_ago: int) -> None:
    CS.write_input(box[0], NAME, "What happened?", "web", ts_ms=int(time.time() * 1000) - minutes_ago * MINUTE_MS)


def two_answers(box, *args) -> str:
    """Answer A, then answer B: B's state."""
    ok(send(box, "Answer A.", "--kind", "answer"))
    ok(send(box, "Answer B.", "--kind", "answer", *naming(box), *args))
    return queue(box)["Answer B."]


def decisions(box) -> list:
    f = box[0] / LOG
    return f.read_text().splitlines() if f.exists() else []


def test_a_further_answer_shows_while_he_has_just_typed_and_the_chat_is_on_screen(box):
    hook(box, "prompt", prompt="What happened?")
    on_screen(box)
    assert two_answers(box) == DQ.SHOWN
    (line,) = decisions(box)      # the first answer would not wait, so only the second was asked about
    assert re.fullmatch(rf"\d+\t{sent(box)[-1]['id']}\tshown=1 msg=1 tap=0 screen=1", line)


def test_a_tap_counts_as_much_as_a_message(box):
    typed(box, 10)
    SUP.add(box[0], ["row-1"], key="released")
    on_screen(box)
    assert two_answers(box) == DQ.SHOWN
    assert decisions(box)[-1].endswith("shown=1 msg=0 tap=1 screen=1")


def test_a_line_the_server_writes_on_its_own_is_no_tap(box, monkeypatch):
    closed = {"id": "row-1", "why": PW.PM.SHOWN, "closed_at": int(time.time() * 1000)}
    typed(box, 10)
    with monkeypatch.context() as m:      # one held "on it" whose record closed
        m.setattr(PW.PM, "of_session", lambda root, name: [(None, closed)])
        m.setattr(PW.SS, "held", lambda *a: [{"past": False, "ids": ["row-1"], "release": ["row-1"]}])
        m.setattr(PW.CS, "lines", lambda root, name: [{"id": "row-1", "label": "pre-answer"}])
        PW.drop_held(box[0], NAME, object(), box[0], "Rowan", {}, closed["closed_at"])
    assert "row-1" in SUP.released(box[0])
    on_screen(box)
    assert two_answers(box) == DQ.WAITING
    assert decisions(box)[-1].endswith("shown=0 msg=0 tap=0 screen=1")


def test_a_tap_that_asks_for_a_fresh_writing_counts(box):
    typed(box, 10)
    SUP.add_tap(box[0], ["row-1"], ["row-1"], "tag")
    on_screen(box)
    assert two_answers(box) == DQ.SHOWN
    assert decisions(box)[-1].endswith("shown=1 msg=0 tap=1 screen=1")


@pytest.mark.parametrize("minutes,tap_ago,screen_ago,flags", [
    (1, None, None, "msg=1 tap=0 screen=0"),      # no page was ever seen: unknown, so it waits
    (1, None, 60, "msg=1 tap=0 screen=0"),        # the page left the screen a minute ago
    (6, None, 0, "msg=0 tap=0 screen=1"),         # on screen, but nothing from him for over five minutes
    (6, 360, 0, "msg=0 tap=0 screen=1"),          # an old tap too
], ids=["no-page", "page-gone", "idle", "old-tap"])
def test_it_waits_as_before_without_both_signals(box, minutes, tap_ago, screen_ago, flags):
    typed(box, minutes)
    if tap_ago is not None:
        SUP.add(box[0], ["row-1"], key="released", now=time.time() - tap_ago)
    if screen_ago is not None:
        on_screen(box, screen_ago)
    assert two_answers(box) == DQ.WAITING
    assert decisions(box)[-1].endswith("shown=0 " + flags)


def test_what_already_waits_stays_waiting_and_a_repeat_asks_nothing(box):
    hook(box, "prompt", prompt="What happened?")
    assert two_answers(box) == DQ.WAITING
    on_screen(box)
    ok(send(box, "Answer B.", "--kind", "answer", *naming(box)))      # the same words in the same turn
    assert queue(box)["Answer B."] == DQ.WAITING and len(decisions(box)) == 1


def test_urgent_shows_as_before_and_is_not_asked_about(box):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "Answer A.", "--kind", "answer"))
    ok(send(box, "The disk is full.", *URGENT, *naming(box)))
    assert queue(box)["The disk is full."] == DQ.SHOWN and not decisions(box)


def test_the_line_that_supersedes_a_tapped_draft_is_no_new_tap(box):
    typed(box, 10)
    assert two_answers(box) == DQ.WAITING
    draft = sent(box)[-1]
    SUP.add_tap(box[0], [draft["id"]], [draft["id"]], "tag", now=time.time() - 360)
    on_screen(box)
    ok(send(box, "Fresh B.", "--kind", "answer", "--tapped", str(draft["seq"])))
    assert draft["id"] in SUP.uuids(box[0]) and queue(box)["Fresh B."] == DQ.SHOWN
    ok(send(box, "Answer C.", "--kind", "answer", *naming(box)))
    assert queue(box)["Answer C."] == DQ.WAITING
    assert decisions(box)[-1].endswith("shown=0 msg=0 tap=0 screen=1")


def answered_then_peer(s) -> None:
    """A scheduled message is owed, he has just typed and been answered, and another turn is running."""
    s.scheduled()
    s.typed("Is the backup done?")
    s.news("Yes.", "--kind", "answer")
    s.end()
    s.peer()
    on_screen(s.box)


def test_the_owed_message_shows_without_being_asked_about(s):
    answered_then_peer(s)
    assert s.news("Three things today.", *BRIEF) == "shown"
    assert "summary_of" in sent(s.box)[-1] and not decisions(s.box)


def test_a_copy_that_showed_while_he_was_in_the_chat_is_left_as_delivered(s):
    answered_then_peer(s)
    assert s.news("Three things today.") == "shown"      # no flag: the message is still owed
    plain = sent(s.box)[-1]
    assert s.news("Three things today.", *BRIEF) == "shown"      # not taken back: he has it twice
    assert "summary_of" in sent(s.box)[-1]
    assert CS.send_states(CS.lines(s.box[0], NAME), {})[plain["id"]] == DQ.SHOWN


def test_with_nothing_owed_the_briefing_flag_asks_like_any_news(box):
    hook(box, "prompt", prompt="What happened?")
    ok(send(box, "Answer A.", "--kind", "answer"))
    on_screen(box)
    ok(send(box, "Three things today.", "--kind", "news", "--briefing", *naming(box)))
    assert queue(box)["Three things today."] == DQ.SHOWN and decisions(box)[-1].endswith("shown=1 msg=1 tap=0 screen=1")


def test_the_log_holds_no_words(box):
    hook(box, "prompt", prompt="What happened?")
    on_screen(box)
    two_answers(box)
    text = (box[0] / LOG).read_text()
    assert text and not any(w in text for w in ("Answer", "happened", "Rowan"))
    assert all(r["body"] not in text for r in lines(box))


def test_the_help_of_the_command_says_it(box):
    assert "while he is in the chat" in ok(send(box, "", "--help")).stdout
