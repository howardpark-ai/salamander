"""A message the pane's input box did not take through the mod: no Enter was pressed, so it is typed again, a few times, and never
reported as "can not tell". One whose outcome is unknown is delivered once the transcript shows it.

The pane is the made-up screen of helpers_outbox_send.py; the mod is a stand-in for modbox.fill and modbox.draft.
"""
from __future__ import annotations

import time

import pytest
from sala_web import modbox as MB
from helpers_outbox_send import append, cancel, env, settled, transcript, until, user_line


@pytest.fixture
def mod(env):
    """The pane's mod over the made-up pane. `misses` fills of a text get no answer; `clear_answers` says whether the clear after one does."""
    state = {"misses": 0, "clear_answers": True, "fills": 0}

    def filled(text):
        return MB.Filled(True, None, text, len(text))

    async def fill(_settings, _pid, text, mode="replace", wait=0):
        if mode == "insert":
            return filled(env.pane.draft)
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


def unsure(env) -> None:
    """One message whose Enter did not take it: the box is empty afterwards and nothing says whether it went in."""
    env.pane.swallow = True
    env.post("please look")
    assert until(lambda: [m["state"] for m in env.msgs()] == ["failed"]), env.msgs()
    env.pane.swallow = False
    (m,) = env.msgs()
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
