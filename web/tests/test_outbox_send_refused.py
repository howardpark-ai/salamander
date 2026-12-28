"""A message the pane's input box did not take through the mod: no Enter was pressed, so it is typed again,
a few times, and never reported as "can not tell". One whose outcome is unknown is delivered once the transcript
shows it.

The pane is the made-up screen of helpers_outbox_send.py; the mod is a stand-in for modbox.fill and modbox.draft.
"""
from __future__ import annotations

import time

import pytest
from sala_web import modbox as MB
from sala_web import outbox as OB
from helpers_outbox_send import append, cancel, env, settled, transcript, until, user_line  # noqa: F401  (a fixture)


@pytest.fixture
def mod(env):
    """The pane's mod over the made-up pane. `misses` fills of a text get no answer; `clear_answers` says whether
    the clear after one does. With `late`, the first look at the box after an Enter still sees the text, which then
    goes in."""
    state = {"misses": 0, "clear_answers": True, "fills": 0, "late": False}

    def filled(text):
        return MB.Filled(True, None, text, len(text))

    async def fill(_settings, _pid, text, mode="replace", wait=0):
        if mode == "insert":
            seen = filled(env.pane.draft)
            if state["late"] and env.pane.enters:
                env.pane.draft, state["late"], state["misses"] = "", False, 1
            return seen
        if not text:
            if not state["clear_answers"]:
                return None
            env.pane.draft = ""
            return filled("")
        state["fills"] += 1
        if state["misses"]:
            state["misses"] -= 1
            return None
        env.pane.draft = text
        return filled(text)

    async def draft(_settings, _pid, wait=0):
        return env.pane.draft

    env.monkeypatch.setattr(MB, "fill", fill)
    env.monkeypatch.setattr(MB, "draft", draft)
    env.monkeypatch.setattr("sala_web.sendcore.MOD_ENTER_POLL", 0)
    env.monkeypatch.setattr("sala_web.sendcore.MOD_ENTER_WAIT", 0)
    return state


@pytest.mark.parametrize("clear_answers", [True, False])
def test_a_message_the_box_did_not_take_is_typed_again_and_goes_in_once(env, mod, clear_answers):
    mod["misses"], mod["clear_answers"] = 1, clear_answers
    env.post("please look")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["queued"]), env.msgs()
    settled(env)
    assert env.pane.submitted == ["please look"] and env.pane.enters == 1
    assert env.msgs()[0]["error"] == ""


def test_a_box_that_never_takes_it_ends_as_not_sent_and_can_be_dismissed(env, mod):
    mod["misses"] = 1000
    mid = env.post("please look").json()["message"]["id"]
    assert until(lambda: env.msgs()[0]["state"] == "failed"), env.msgs()
    tries = mod["fills"]
    settled(env)
    (m,) = env.msgs()
    assert mod["fills"] == tries == 5
    assert env.pane.enters == 0 and env.pane.submitted == []
    assert m["why"] == "notTaken" and m["error"] == "the pane's input box did not take the message; not sent"
    assert cancel(env, mid).status_code == 200
    assert [x["state"] for x in env.msgs()] == ["withdrawn"]


def unsure(env, text="please look") -> None:
    """One message whose Enter did not take it: the box is empty afterwards and nothing says whether it went in."""
    env.pane.swallow = True
    env.post(text)
    assert until(lambda: [m["state"] for m in env.msgs()][-1:] == ["failed"]), env.msgs()
    env.pane.swallow = False
    m = env.msgs()[-1]
    assert m["why"] == "unsure" and "check the terminal" not in m["error"], m


def test_an_unknown_outcome_settles_when_the_transcript_shows_the_message(env, mod):
    unsure(env)
    append(transcript(env), [user_line("please look", int(time.time() * 1000), "u1")])
    assert until(lambda: [m["state"] for m in env.msgs()] == ["delivered"]), env.msgs()
    assert env.msgs()[0]["error"] == ""


def test_the_line_of_a_later_message_with_the_same_words_does_not_settle_the_failed_one(env, mod):
    unsure(env)
    env.post("please look")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["failed", "queued"]), env.msgs()
    append(transcript(env), [user_line("please look", int(time.time() * 1000), "u1")])
    assert until(lambda: [m["state"] for m in env.msgs()] == ["failed", "delivered"]), env.msgs()
    settled(env)
    assert [m["state"] for m in env.msgs()] == ["failed", "delivered"]


def test_an_earlier_message_s_line_that_ends_with_its_words_does_not_settle_the_failed_one(env, mod):
    env.post("please go")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["queued"]), env.msgs()
    unsure(env, "go")
    append(transcript(env), [user_line("please go", int(time.time() * 1000), "u1")])
    assert until(lambda: env.msgs()[0]["state"] == "delivered"), env.msgs()
    settled(env)
    assert [m["state"] for m in env.msgs()] == ["delivered", "failed"]


def test_a_later_message_s_line_that_starts_with_its_letters_does_not_settle_the_failed_one(env, mod):
    unsure(env, "go")
    env.post("good morning")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["failed", "queued"]), env.msgs()
    append(transcript(env), [user_line("good morning", int(time.time() * 1000), "u1")])
    assert until(lambda: env.msgs()[1]["state"] == "delivered"), env.msgs()
    settled(env)
    assert [m["state"] for m in env.msgs()] == ["failed", "delivered"]


def test_a_line_of_no_message_that_starts_with_its_letters_does_not_settle_the_failed_one(env, mod):
    unsure(env, "go")
    append(transcript(env), [user_line("gonna check the logs", int(time.time() * 1000), "u1")])
    settled(env)
    assert [m["state"] for m in env.msgs()] == ["failed"]
    append(transcript(env), [user_line("go", int(time.time() * 1000), "u2")])
    assert until(lambda: [m["state"] for m in env.msgs()] == ["delivered"]), env.msgs()


def test_a_lost_message_with_a_file_is_the_line_of_its_path_and_its_whole_text():
    e = {"id": "a", "state": "failed", "why": "unsure", "text": "go", "sentAt": 10_000, "uploads": ["d/clip.mp4"]}
    assert OB.delivered_ids([e], [(10_000, "/tmp/u/d/clip.mp4 go", 0)]) == ["a"]
    assert OB.delivered_ids([e], [(10_000, "/tmp/u/d/clip.mp4 please go", 0)]) == []


@pytest.mark.parametrize("first_is_delivered", [False, True])
def test_an_earlier_message_s_line_with_the_same_words_does_not_settle_the_failed_one(env, mod, first_is_delivered):
    env.post("please look")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["queued"]), env.msgs()
    if first_is_delivered:
        append(transcript(env), [user_line("please look", int(time.time() * 1000), "u1")])
        assert until(lambda: [m["state"] for m in env.msgs()] == ["delivered"]), env.msgs()
    env.pane.swallow = True
    env.post("please look")
    assert until(lambda: [m["state"] for m in env.msgs()][1:] == ["failed"]), env.msgs()
    if not first_is_delivered:
        append(transcript(env), [user_line("please look", int(time.time() * 1000), "u1")])
        assert until(lambda: env.msgs()[0]["state"] == "delivered"), env.msgs()
    settled(env)
    assert [m["state"] for m in env.msgs()] == ["delivered", "failed"]


def test_a_retry_whose_box_emptied_late_is_not_typed_again(env, mod):
    """An Enter was pressed and the clear after it got no answer; the text goes in while the Retry is on its way."""
    env.pane.swallow, mod["clear_answers"], mod["late"] = True, False, True
    env.post("please look")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["failed"]), env.msgs()
    settled(env)
    assert env.pane.enters == 1 and env.msgs()[0]["why"] == "unsure", env.msgs()
