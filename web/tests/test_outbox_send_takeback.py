"""The outbox's routes and its sender, second part: taking a queued message back with one Up, folded and tall boxes, and the late queue lines.

The pane is a made-up screen (see helpers_outbox_send.py); no tmux, no browser.
"""
from __future__ import annotations
import threading
import time
import pytest
import sala_web.app as AP
from sala_web import outbox as OB
from sala_web import sendcore as SC
from sala_web import sessions as S
from sala_web import tmuxio as T
from helpers_outbox_send import NAME, VIDEO_REF, append, append_at_once, cancel, cleared, env, filler, other_line, queued_before, settled, transcript, until, user_line


@pytest.fixture(autouse=True)
def _pane_draws_at_once(monkeypatch):
    """The made-up pane draws a pasted text at once: the sender's wait for a real pane to draw it (0.3 s a message) only slows these tests down."""
    monkeypatch.setattr(SC, "PASTE_DRAW_WAIT", 0)


# ── a queued message (the CLI's queue, not yet read): take back, cancel, edit ─────────────────────────────────
def busy_queue(env, *texts: str) -> list[str]:
    """The session is mid-turn: each text is typed into the CLI's queue and stays queued there (an enqueue line each)."""
    env.pane.busy = True
    return [env.post(t).json()["message"]["id"] for t in texts]


def test_cancel_of_a_queued_message_pulls_the_queue_back_and_the_others_go_in_again_in_order(env):
    ids = busy_queue(env, "A", "B", "C")
    assert [x[1] for x in env.states()] == ["queued", "queued", "queued"] and env.pane.queue == ["A", "B", "C"]
    r = env.client.post(f"/api/outbox/{NAME}/{ids[1]}/cancel")
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn" and r.json()["message"]["text"] == "B", r.text
    assert env.pane.ups == 1 and env.pane.draft == ""                          # one Up, the box emptied again
    assert until(lambda: env.pane.queue == ["A", "C"])                          # A and C re-typed in order, not B
    assert until(lambda: env.states() == [("A", "queued", None), ("B", "withdrawn", None), ("C", "queued", None)])
    settled(env)
    assert env.pane.submitted == ["A", "B", "C", "A", "C"] and env.pane.ups == 1


def test_edit_of_a_queued_message_puts_the_new_text_at_the_end_behind_the_others(env):
    ids = busy_queue(env, "A", "B")
    r = env.client.post(f"/api/outbox/{NAME}/{ids[0]}/edit", json={"text": "A2"})
    assert r.status_code == 200 and r.json()["withdrawn"] == ids[0] and r.json()["message"]["text"] == "A2", r.text
    assert until(lambda: env.pane.queue == ["B", "A2"])
    assert env.pane.submitted == ["A", "B", "B", "A2"] and env.pane.ups == 1


def test_a_dialog_refuses_the_take_back_and_nothing_is_changed(env):
    (m,) = busy_queue(env, "A")
    env.pane.mode = "dialog"
    r = cancel(env, m)
    assert r.status_code == 409 and r.json()["busy"] is True and "dialog" in r.json()["error"] and "nothing was changed" in r.json()["error"]
    assert env.pane.ups == 0 and env.pane.keys == [] and env.pane.edits == [] and env.pane.queue == ["A"]
    assert env.states() == [("A", "queued", None)]
    r = env.client.post(f"/api/outbox/{NAME}/{m}/edit", json={"text": "A2"})
    assert r.status_code == 409 and env.pane.ups == 0 and env.states() == [("A", "queued", None)]


def test_text_in_the_input_line_is_cleared_and_kept_before_the_take_back(env):
    ids = busy_queue(env, "A", "B")
    env.pane.draft = "leftover text"
    r = cancel(env, ids[0])
    assert r.status_code == 200, r.text
    assert [x["text"] for x in cleared(env)] == ["leftover text"]              # not owner's text, but never lost
    assert env.pane.ups == 1 and env.pane.queue == ["B"] and env.pane.draft == ""
    assert env.pane.submitted == ["A", "B", "B"]


def test_a_line_that_cannot_be_cleared_refuses_the_take_back_and_presses_no_up(env):
    (m,) = busy_queue(env, "A")
    env.pane.draft = "stuck text"
    env.pane.stuck = True
    r = cancel(env, m)
    assert r.status_code == 409 and r.json()["busy"] is True and "input line" in r.json()["error"]
    assert env.pane.ups == 0 and env.pane.draft == "stuck text" and env.pane.queue == ["A"]
    assert env.states() == [("A", "queued", None)]


def test_a_queue_that_does_not_read_back_as_salas_is_refused_and_nothing_is_pressed(env):
    (m,) = busy_queue(env, "A")
    other_line(env, "enqueue", "typed by someone else")
    r = cancel(env, m)
    assert r.status_code == 409 and r.json()["busy"] is True and "can not take back" in r.json()["error"]
    assert env.pane.ups == 0 and env.pane.queue == ["A"] and env.states() == [("A", "queued", None)]


def test_the_clis_own_notice_in_the_queue_does_not_stand_in_the_way_and_is_not_typed(env):
    (m,) = busy_queue(env, "A")
    note = "<task-notification><task-id>x1</task-id></task-notification>"
    env.pane.queue.insert(0, note)
    other_line(env, "enqueue", note)
    r = cancel(env, m)
    assert r.status_code == 200, r.text
    assert env.pane.queue == [note] and env.pane.submitted == ["A"]


def test_a_queue_the_session_already_took_is_too_late_and_nothing_is_pressed(env):
    (m,) = busy_queue(env, "A")
    env.pane.queue = []                                                        # the CLI took it: a dequeue line, no Up needed
    other_line(env, "dequeue")
    r = cancel(env, m)
    assert r.status_code == 409 and r.json()["tooLate"] is True and "taken" in r.json()["error"] and r.json()["state"] == "queued"
    assert env.pane.ups == 0 and env.states() == [("A", "queued", None)] and env.pane.submitted == ["A"]


@pytest.mark.parametrize("which", [0, 1], ids=["cancel-the-taken-one", "cancel-a-pulled-one"])
def test_a_turn_that_ends_mid_take_back_loses_nothing_and_types_nothing_twice(env, which):
    ids = busy_queue(env, "A", "B", "C")
    env.pane.takes = 1                                                         # the session takes A as the Up is pressed
    r = cancel(env, ids[which])
    if which == 0:
        assert r.status_code == 409 and r.json()["tooLate"] is True, r.text
        assert env.pane.queue == ["B", "C"] and env.pane.submitted == ["A", "B", "C", "B", "C"]
        assert [x[1] for x in env.states()] == ["queued", "queued", "queued"]
    else:
        assert r.status_code == 200, r.text
        assert env.pane.queue == ["C"] and env.pane.submitted == ["A", "B", "C", "C"]
        assert [x[1] for x in env.states()] == ["queued", "withdrawn", "queued"]
    settled(env)
    assert env.pane.submitted.count("A") == 1 and env.pane.draft == "" and env.pane.ups == 1


def test_a_queue_taken_whole_before_the_up_is_too_late_and_the_recalled_prompt_is_cleared(env):
    ids = busy_queue(env, "A", "B")
    env.pane.takes = 2
    env.pane.recall = "B"                                                      # the Up brings the last prompt back from history
    r = cancel(env, ids[1])
    assert r.status_code == 409 and r.json()["tooLate"] is True, r.text
    assert env.pane.draft == "" and cleared(env) == []                          # it is the session's already: not "lost text"
    settled(env)
    assert env.pane.submitted == ["A", "B"] and [x[1] for x in env.states()] == ["queued", "queued"]


def test_a_text_that_reached_the_queue_just_before_the_up_is_typed_again_after_the_others(env):
    ids = busy_queue(env, "A", "B")
    env.pane.late = ["typed in the terminal"]
    r = cancel(env, ids[0])
    assert r.status_code == 200, r.text
    assert until(lambda: env.pane.queue == ["B", "typed in the terminal"])
    assert env.pane.submitted == ["A", "B", "B", "typed in the terminal"]


def test_an_up_that_takes_nothing_back_changes_nothing(env):
    ids = busy_queue(env, "A", "B")
    env.pane.up_mute = True
    r = cancel(env, ids[1])
    assert r.status_code == 409 and r.json()["busy"] is True and "nothing back" in r.json()["error"], r.text
    assert env.pane.ups == 1 and env.pane.queue == ["A", "B"] and env.pane.edits == []
    assert [x[1] for x in env.states()] == ["queued", "queued"]
    settled(env)
    assert env.pane.submitted == ["A", "B"]
    env.pane.up_mute = False                                                    # asked again, it works
    assert cancel(env, ids[1]).status_code == 200 and env.pane.queue == ["A"]


def test_an_up_that_cannot_be_confirmed_fails_the_queued_messages_with_their_text_kept_and_types_nothing(env):
    ids = busy_queue(env, "A", "B")
    env.pane.up_silent = True
    r = cancel(env, ids[1])
    assert r.status_code == 409 and r.json()["busy"] is True and "could not be confirmed" in r.json()["error"], r.text
    assert env.pane.ups == 1 and env.pane.draft == "" and [x["text"] for x in cleared(env)] == ["A\nB"]
    assert env.states() == [("A", "failed", None), ("B", "failed", None)]
    assert [m["text"] for m in env.msgs()] == ["A", "B"] and all(m["error"] for m in env.msgs())
    settled(env)
    assert env.pane.submitted == ["A", "B"]                                  # nothing typed again by the pump


def test_a_multi_line_queued_message_is_typed_again_as_it_was(env):
    two = "line one\n\n  line two, indented"
    korean = "\ud55c\uae00 \uba54\uc2dc\uc9c0"
    ids = busy_queue(env, two, "B", korean, "x" * 9000)
    r = cancel(env, ids[1])
    assert r.status_code == 200, r.text
    assert env.pane.queue == [two, korean, "x" * 9000]
    assert [x[1] for x in env.states()] == ["queued", "withdrawn", "queued", "queued"]


def paste_of(tag: str, count: int) -> str:
    return "\n".join(f"{tag} line {i}" for i in range(1, count + 1))


# queues with messages Claude Code draws folded, and which one is taken back
FOLDED = {
    "6-and-41-the-6": ([paste_of("a", 6), paste_of("b", 41)], 0),
    "6-and-41-the-41": ([paste_of("a", 6), paste_of("b", 41)], 1),
    "alone": ([paste_of("a", 6)], 0),
    "as-many-lines-each": ([paste_of("a", 6), paste_of("b", 6), paste_of("c", 6)], 1),
    "with-one-liners-a-one-liner": (["one", paste_of("a", 6), "two", "short\n  second line", paste_of("b", 41), "three"], 2),
    "with-one-liners-a-paste": (["one", paste_of("a", 6), "two", "short\n  second line", paste_of("b", 41), "three"], 4),
    "blank-lines-and-tabs": (["a\n\n\n\tb\n  c", "one", "x\ny\n\n\nz"], 1),
    "line-breaks-at-the-ends": (["a\nb\nc\nd\n", "one", "\n\nx\ny\n\n", "p\nq\nr\ns", "two\nlines\n"], 1),
    "a-long-line-alone": (["y" * 801], 0),
    "a-long-line-the-long-one": (["one", "y" * 801, "two"], 1),
    "long-lines-and-others-the-second-long": (["y" * 900, "z" * 800, paste_of("a", 6), "word " * 600, "two\nlines", "last"], 3),
    "long-lines-and-others-a-short-one": (["y" * 900, "one", paste_of("a", 6) + "w" * 900, "v\t" * 200, "last"], 1),
}


@pytest.mark.parametrize("act", ["cancel", "edit"])
@pytest.mark.parametrize("case", list(FOLDED))
def test_folded_pastes_are_taken_back_and_the_others_are_typed_again_as_they_were(env, case, act):
    texts, gone = FOLDED[case]
    ids = busy_queue(env, *texts)
    body = {"json": {"text": "the new words"}} if act == "edit" else {}
    r = env.client.post(f"/api/outbox/{NAME}/{ids[gone]}/{act}", **body)
    assert r.status_code == 200, r.text
    new = ["the new words"] if act == "edit" else []
    again = texts[:gone] + texts[gone + 1:] + new
    assert until(lambda: env.pane.queue == again), env.pane.queue           # each as it was typed, in order, the taken one not
    want = [(t, "withdrawn" if i == gone else "queued") for i, t in enumerate(texts)] + [(t, "queued") for t in new]
    assert until(lambda: [x[:2] for x in env.states()] == want), env.states()
    settled(env)
    assert env.pane.draft == "" and env.pane.ups == 1 and env.pane.submitted == texts + again


@pytest.mark.parametrize("how", ["typed-beside", "typed-onto", "second-paste", "second-long-paste", "other-count", "rows-below",
                                 "no-popall-line"])
def test_a_folded_box_that_does_not_pair_off_is_left_as_it_is_and_every_text_is_kept(env, how):
    env.monkeypatch.setattr(AP, "LINE_PATIENCE", 0.0, raising=False)
    texts = [paste_of("a", 6), paste_of("b", 6), "y" * 900 if how == "second-long-paste" else "one"]
    ids = busy_queue(env, *texts)
    if how in ("typed-beside", "typed-onto"):
        env.pane.after_up, env.pane.after_up_onto = "typed at the terminal", how == "typed-onto"
    elif how == "second-paste":                 # as many lines as a queued one, and no queue line of its own
        env.pane.after_up = "[Pasted text #9 +5 lines]"
    elif how == "second-long-paste":            # the same chip as a queued one's, once more
        env.pane.after_up = "[Pasted text #9]"
    elif how == "other-count":
        env.pane.fold_off = 1
    elif how == "rows-below":
        env.pane.unreadable = "below"
    elif how == "no-popall-line":
        env.pane.slow = True
        texts.append(paste_of("c", 6))
        ids += busy_queue(env, texts[-1])
        env.pane.slow = False
    r = cancel(env, ids[1])
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn", r.text
    left_there = env.pane.draft
    assert "[Pasted text #" in left_there and env.pane.edits == []              # not cleared
    others = [(t, "failed") for t in texts]
    others[1] = (texts[1], "withdrawn")
    assert [x[:2] for x in env.states()] == others + [(texts[1], "failed")], env.states()
    *kept, notice = [m for m in env.msgs() if m["state"] == "failed"]
    assert all("could not be read whole" in m["error"] and "may still be" not in m["error"] for m in kept)
    assert "may still be in the terminal's input line" in notice["error"] and "Enter there would send it" in notice["error"]
    assert {m["why"] for m in kept} == {"takeBackUnread"} and notice["why"] == "takeBackStillThere"
    assert cleared(env)[-1]["text"].count("[Pasted text #") == left_there.count("[Pasted text #")
    assert env.post("after").json()["message"]["state"] == "held"
    settled(env)
    assert env.pane.draft == left_there and env.pane.edits == [] and env.pane.submitted == texts


def test_a_taken_back_message_left_alone_in_the_box_is_told_with_its_text(env):
    env.pane.fold_off = 1                       # a chip that fits no message: the box is not read
    long = paste_of("a", 6)
    (m,) = busy_queue(env, long)
    r = cancel(env, m)
    assert r.status_code == 200 and env.pane.draft == "[Pasted text #1 +6 lines]" and env.pane.edits == [], r.text
    assert [x[:2] for x in env.states()] == [(long, "withdrawn"), (long, "failed")]
    assert "may still be in the terminal's input line" in env.msgs()[1]["error"]
    assert [x["id"] for x in r.json()["messages"] if x["state"] == "failed"] == [env.msgs()[1]["id"]]   # the cancel's answer has it


# queues taller than the input box: (the messages, the rows the box shows, characters a row holds, which one is taken back)
TALL = {
    "past-seven-rows-an-old-one": ([f"message {i}" for i in range(12)], 7, 0, 0),
    "past-seven-rows-the-newest": ([f"message {i}" for i in range(12)], 7, 0, 11),
    "past-seventeen-rows": ([f"message {i}" for i in range(25)], 17, 0, 12),
    "one-row-too-many": (["one", "two", "three"], 2, 0, 1),
    "the-view-begins-inside-a-wrapped-one": (["first", " ".join(f"w{i}" for i in range(90)), "three", "four"], 7, 40, 2),
    "the-view-begins-inside-a-multi-line-one": (["first", "a\nb\nc", "d\ne\nf", "last"], 3, 0, 3),
    "one-message-taller-than-the-box": ([" ".join(f"w{i}" for i in range(150))], 7, 40, 0),
    "with-folds-in-view-and-out-of-it": (["y" * 900, "one", paste_of("a", 6), "two", "z" * 801, "three", paste_of("b", 41), "four"], 3, 0, 1),
}


@pytest.mark.parametrize("act", ["cancel", "edit"])
@pytest.mark.parametrize("case", list(TALL))
def test_a_queue_taller_than_the_box_is_taken_back_and_what_it_showed_is_logged(env, case, act):
    texts, rows, width, gone = TALL[case]
    env.pane.width = width
    ids = busy_queue(env, *texts)
    env.pane.tall = rows
    shows = []
    send_edit_key = T.send_edit_key

    async def look_first(settings, pane, key):
        shows.append(T.shown_text(T.input_box(env.pane.screen())[1]))
        assert T.box_hidden(env.pane.screen()) == (len(shows) == 1, False)
        await send_edit_key(settings, pane, key)

    env.monkeypatch.setattr(T, "send_edit_key", look_first)
    body = {"json": {"text": "the new words"}} if act == "edit" else {}
    r = env.client.post(f"/api/outbox/{NAME}/{ids[gone]}/{act}", **body)
    assert r.status_code == 200, r.text
    new = ["the new words"] if act == "edit" else []
    again = texts[:gone] + texts[gone + 1:] + new
    env.pane.tall = 0
    assert until(lambda: env.pane.queue == again), env.pane.queue
    want = [(t, "withdrawn" if i == gone else "queued") for i, t in enumerate(texts)] + [(t, "queued") for t in new]
    assert until(lambda: [x[:2] for x in env.states()] == want), env.states()
    settled(env)
    assert env.pane.draft == "" and env.pane.ups == 1 and env.pane.submitted == texts + again
    assert [x["text"] for x in cleared(env)] == shows[:1]                       # what was in view, kept before it was cleared


@pytest.mark.parametrize("how", ["typed-below", "typed-onto", "rows-below-too", "oldest-has-no-line", "newest-has-no-line",
                                 "a-message-not-in-view-whole", "a-fold-pasted-after-folds-alike"])
def test_a_tall_box_that_does_not_match_is_left_as_it_is_and_every_text_is_kept(env, how):
    env.monkeypatch.setattr(AP, "LINE_PATIENCE", 0.0, raising=False)
    texts = [paste_of(f"p{i}", 6) if how == "a-fold-pasted-after-folds-alike" else f"message {i}" for i in range(11)]
    ids = busy_queue(env, *texts)
    if how == "newest-has-no-line":
        env.pane.slow = True
        texts.append("message 11")
        ids += busy_queue(env, texts[-1])
        env.pane.slow = False
    env.pane.tall = 7
    if how in ("typed-below", "typed-onto"):
        env.pane.after_up, env.pane.after_up_onto = "typed at the terminal", how == "typed-onto"
    elif how == "rows-below-too":
        env.pane.unreadable = "below"
    elif how == "a-fold-pasted-after-folds-alike":
        env.pane.after_up = "[Pasted text #99 +5 lines]"
    elif how == "oldest-has-no-line":          # out of view, and nothing says it came back
        env.pane.up_skip = 1
    elif how == "a-message-not-in-view-whole":  # a row of one in the middle of the view is gone
        draw = env.pane.drawn
        env.pane.drawn = lambda t: "message" if t == "message 7" else draw(t)
    r = cancel(env, ids[5])
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn", r.text
    left_there = env.pane.draft
    assert left_there and env.pane.edits == []                                  # not cleared
    want = [(t, "withdrawn" if i == 5 else "failed") for i, t in enumerate(texts)]
    assert [x[:2] for x in env.states()] == want + [(texts[5], "failed")], env.states()
    assert "may still be in the terminal's input line" in env.msgs()[-1]["error"]
    assert cleared(env)[-1]["text"].endswith(left_there.split("\n")[-1])        # what was in view is in the log
    assert env.post("after").json()["message"]["state"] == "held"
    settled(env)
    assert env.pane.draft == left_there and env.pane.edits == [] and env.pane.submitted == texts


# queues drawn as folds that look alike: nothing in view tells the queue's last fold from one pasted at the terminal since
ALIKE = {"long-one-line-messages": ([f"p{i} " + "y" * 900 for i in range(11)], "[Pasted text #99]"),
         "pastes-of-one-line-count": ([paste_of(f"p{i}", 6) for i in range(11)], "[Pasted text #99 +5 lines]")}


@pytest.mark.parametrize("pasted", [False, True], ids=["nothing-pasted", "a-fold-pasted-at-the-terminal"])
@pytest.mark.parametrize("kind", list(ALIKE))
def test_a_tall_box_of_folds_alike_is_not_cleared_whether_or_not_a_fold_was_pasted_into_it(env, kind, pasted):
    texts, fold = ALIKE[kind]
    ids = busy_queue(env, *texts)
    env.pane.tall = 7
    if pasted:
        env.pane.after_up = fold
    r = cancel(env, ids[5])
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn", r.text
    left_there = env.pane.draft
    assert len(left_there.split("\n")) == len(texts) + pasted and (fold in left_there) == pasted and env.pane.edits == []
    want = [(t, "withdrawn" if i == 5 else "failed") for i, t in enumerate(texts)]
    assert [x[:2] for x in env.states()] == want + [(texts[5], "failed")], env.states()
    assert env.post("after").json()["message"]["state"] == "held"
    settled(env)
    assert env.pane.draft == left_there and env.pane.edits == [] and env.pane.submitted == texts


def test_text_pasted_at_the_terminal_that_ends_a_folded_message_and_fills_the_view_is_not_cleared(env):
    tail = " ".join(f"t{i}" for i in range(60))                        # short enough to be drawn open
    texts = ["one", "two", "word " * 400 + tail]
    ids = busy_queue(env, *texts)
    env.pane.width, env.pane.tall, env.pane.after_up = 40, 3, tail     # only rows of the pasted text stay in view
    r = cancel(env, ids[0])
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn", r.text
    assert env.pane.draft.endswith("\n" + tail) and env.pane.edits == []         # not cleared
    assert [x[:2] for x in env.states()] == [("one", "withdrawn"), ("two", "failed"), (texts[2], "failed"), ("one", "failed")], env.states()
    assert env.post("after").json()["message"]["state"] == "held"
    settled(env)
    assert env.pane.draft.endswith("\n" + tail) and env.pane.edits == [] and env.pane.submitted == texts


def test_the_up_is_pressed_only_into_a_box_read_empty_just_before_it(env):
    busy = busy_queue(env, "A", "B")
    update = OB.Outbox.update

    def typed_at_the_last_moment(self, name, mid, **fields):
        if fields.get("state") == OB.TYPING:
            env.pane.draft = "typed just now"
        return update(self, name, mid, **fields)

    env.monkeypatch.setattr(OB.Outbox, "update", typed_at_the_last_moment)
    r = cancel(env, busy[0])
    assert r.status_code == 409 and r.json()["busy"] is True, r.text
    assert "not empty just before the take-back" in r.json()["error"] and "nothing was changed" in r.json()["error"]
    assert env.pane.ups == 0 and env.pane.edits == [] and env.pane.draft == "typed just now" and env.pane.queue == ["A", "B"]
    assert env.states() == [("A", "queued", None), ("B", "queued", None)]


def test_a_queued_message_with_an_upload_is_not_taken_back_and_nothing_is_pressed(env):
    up = env.client.post("/api/upload", content=b"\x89PNG fake", headers={"Content-Type": "image/png"}).json()["name"]
    env.pane.busy = True
    m = env.post("see this", uploads=[up]).json()["message"]
    assert m["state"] == "queued" and m["uploads"] == [up]
    r = cancel(env, m["id"])
    assert r.status_code == 409 and r.json()["busy"] is True and "upload" in r.json()["error"]
    assert env.pane.ups == 0 and env.states()[0][1] == "queued"
    other = env.post("plain one").json()["message"]                              # another one behind it: refused for the same reason
    r = cancel(env, other["id"])
    assert r.status_code == 409 and "upload" in r.json()["error"] and env.pane.ups == 0


def test_cancel_of_a_queued_video_the_transcript_shows_far_back_is_too_late_and_the_chip_clears(env):
    e = queued_before(env, "", env.pid, S.proc_start(env.pid), uploads=(VIDEO_REF,))
    append_at_once(transcript(env), [user_line(f"/srv/u/uploads/{VIDEO_REF}", e["sentAt"] + 400, "00000000-0000-4000-8000-0000000fffff")]
           + filler(300, e["sentAt"] + 1000))
    r = cancel(env, e["id"])
    assert r.status_code == 409 and r.json()["tooLate"] is True and r.json()["state"] == "delivered", r.text
    assert env.pane.ups == 0 and env.pane.keys == [] and [m["state"] for m in env.msgs()] == ["delivered"]


def test_cancel_of_a_queued_video_that_the_queue_does_not_hold_is_withdrawn_and_nothing_is_pressed(env):
    e = queued_before(env, "", env.pid, S.proc_start(env.pid), uploads=(VIDEO_REF,))
    env.app.state.outbox.update(NAME, e["id"], sentAt=int(time.time() * 1000) - 120_000)      # long past the pane's grace for its line
    append(transcript(env), filler(5, int(time.time() * 1000) - 60_000))
    r = cancel(env, e["id"])
    assert r.status_code == 200 and r.json()["message"]["state"] == "withdrawn", r.text
    assert env.pane.ups == 0 and env.pane.keys == [] and env.pane.submitted == [] and [m["state"] for m in env.msgs()] == ["withdrawn"]


def test_cancel_of_a_queued_video_the_queue_holds_is_refused_with_a_reason_and_nothing_is_pressed(env):
    up = env.client.post("/api/upload?name=clip.mp4", content=b"\x00\x00\x00\x18ftypmp42 fake", headers={"Content-Type": "video/mp4"}).json()["name"]
    env.pane.busy = True
    m = env.post("", uploads=[up]).json()["message"]
    assert m["state"] == "queued" and env.pane.queue, env.pane.queue
    r = cancel(env, m["id"])
    assert r.status_code == 409 and r.json()["busy"] is True and "can not be pulled back" in r.json()["error"], r.text
    assert "nothing was sent again" in r.json()["error"]
    assert env.pane.ups == 0 and env.pane.keys == [] and env.pane.edits == [] and len(env.pane.submitted) == 1
    assert [x["state"] for x in env.msgs()] == ["queued"]


# ── a queued message whose line the CLI has not written yet: an Up pulls it too ───────────────────────────────
def late_c(env) -> list[str]:
    """A and B are queued with their lines; C was just typed and has none yet."""
    ids = busy_queue(env, "A", "B")
    env.pane.slow = True
    ids += busy_queue(env, "C")
    env.pane.slow = False
    return ids


NOT_YET = "not in the transcript yet"


@pytest.mark.parametrize("act", ["cancel", "edit"])
def test_no_up_while_a_message_just_typed_has_no_line_and_nothing_is_changed(env, act):
    ids = late_c(env)
    body = {"json": {"text": "B2"}} if act == "edit" else {}
    r = env.client.post(f"/api/outbox/{NAME}/{ids[1]}/{act}", **body)
    assert r.status_code == 409 and r.json()["busy"] is True and NOT_YET in r.json()["error"] and "nothing was changed" in r.json()["error"], r.text
    assert env.pane.ups == 0 and env.pane.edits == [] and env.pane.queue == ["A", "B", "C"]
    assert env.states() == [("A", "queued", None), ("B", "queued", None), ("C", "queued", None)]
    env.write_lines()
    assert env.client.post(f"/api/outbox/{NAME}/{ids[1]}/{act}", **body).status_code == 200
    want = ["A", "C", "B2"] if act == "edit" else ["A", "C"]
    assert until(lambda: env.pane.queue == want)
    assert env.pane.submitted == ["A", "B", "C", *want] and env.pane.ups == 1


def test_a_take_back_waits_briefly_for_the_line_and_then_types_that_message_again_too(env):
    ids = late_c(env)
    env.monkeypatch.setattr(AP, "TAKE_BACK_LINE_WAIT", 10.0, raising=False)
    timer = threading.Timer(0.3, env.write_lines)
    timer.start()
    try:
        r = cancel(env, ids[1])
    finally:
        timer.join()
    assert r.status_code == 200, r.text
    assert env.pane.queue == ["A", "C"] and env.pane.submitted == ["A", "B", "C", "A", "C"]
    assert env.states() == [("A", "queued", None), ("B", "withdrawn", None), ("C", "queued", None)]


def test_a_second_cancel_before_the_retyped_messages_have_their_lines_presses_no_up(env):
    ids = busy_queue(env, "A", "B", "C")
    env.pane.slow = True                                                       # what is typed again gets its line later
    assert cancel(env, ids[1]).status_code == 200 and env.pane.queue == ["A", "C"]
    r = cancel(env, ids[2])
    assert r.status_code == 409 and r.json()["busy"] is True and NOT_YET in r.json()["error"], r.text
    assert env.pane.ups == 1 and env.pane.queue == ["A", "C"]
    assert env.states() == [("A", "queued", None), ("B", "withdrawn", None), ("C", "queued", None)]
    env.write_lines()
    env.pane.slow = False
    assert cancel(env, ids[2]).status_code == 200
    assert env.pane.queue == ["A"] and env.pane.ups == 2 and env.pane.submitted == ["A", "B", "C", "A", "C", "A"]


def direct(env, text: str):
    return env.client.post(f"/api/s/{env.pid}/send", json={"text": text})


def test_a_message_the_plain_send_typed_is_waited_for_too(env):
    ids = busy_queue(env, "A")
    env.pane.slow = True
    assert direct(env, "sent straight in").status_code == 200
    r = cancel(env, ids[0])
    assert r.status_code == 409 and NOT_YET in r.json()["error"] and env.pane.ups == 0, r.text
    assert env.pane.queue == ["A", "sent straight in"]


@pytest.mark.parametrize("sent,line", [("ran at once", "ran at once"), ("! ls", "<bash-input>ls</bash-input>"),
                                       ("/cost", "<command-name>/cost</command-name>")], ids=["prompt", "bang", "slash"])
def test_a_plain_send_the_session_ran_at_once_does_not_stand_in_the_way(env, sent, line):
    assert direct(env, sent).status_code == 200                                # idle: no queue line is ever written for it
    append(transcript(env), [user_line(line, int(time.time() * 1000), "00000000-0000-4000-8000-000000000011")])
    (m,) = busy_queue(env, "A")
    r = cancel(env, m)
    assert r.status_code == 200, r.text


def test_a_message_in_the_box_that_no_line_names_is_typed_again_not_cleared_away(env):
    env.monkeypatch.setattr(AP, "LINE_PATIENCE", 0.0, raising=False)           # its line never comes: nothing waits for it any more
    ids = late_c(env)
    r = cancel(env, ids[1])
    assert r.status_code == 200, r.text
    assert until(lambda: env.pane.queue == ["A", "C"])
    assert env.pane.submitted == ["A", "B", "C", "A", "C"] and env.pane.draft == "" and cleared(env) == []
    assert env.states() == [("A", "queued", None), ("B", "withdrawn", None), ("C", "queued", None)]


@pytest.mark.parametrize("alone", [False, True], ids=["with-a-queue", "the-queue-taken-first"])
def test_text_in_the_box_that_is_no_message_of_salas_is_kept_as_failed_and_logged(env, alone):
    ids = busy_queue(env, "A", "B")
    env.pane.queue.append("typed in the terminal")                             # not sala's, and its line is not written
    env.pane.unwritten.append("typed in the terminal")
    env.pane.takes = 2 if alone else 0
    r = cancel(env, ids[1])
    assert r.status_code == (409 if alone else 200), r.text
    assert env.pane.draft == "" and [x["text"] for x in cleared(env)] == ["typed in the terminal" if alone else "A\nB\ntyped in the terminal"]
    (kept,) = [m for m in env.msgs() if m["text"] == "typed in the terminal"]
    assert kept["state"] == "failed" and "was not sent" in kept["error"]
    settled(env)
    assert "typed in the terminal" not in env.pane.submitted


def test_an_old_prompt_the_up_recalls_is_cleared_and_logged_and_makes_no_message(env):
    append(transcript(env), [user_line("an old prompt", int(time.time() * 1000) - 60_000, "00000000-0000-4000-8000-000000000012")])
    ids = busy_queue(env, "A")
    env.pane.takes = 1
    env.pane.recall = "an old prompt"
    r = cancel(env, ids[0])
    assert r.status_code == 409 and r.json()["tooLate"] is True, r.text
    assert env.pane.draft == "" and [x["text"] for x in cleared(env)] == ["an old prompt"] and len(env.msgs()) == 1


@pytest.mark.parametrize("how", ["above", "below", "chip", "gone"])
def test_a_box_that_can_not_be_read_whole_is_left_as_it_is_and_every_text_is_kept(env, how):
    env.monkeypatch.setattr(AP, "LINE_PATIENCE", 0.0, raising=False)
    ids = late_c(env)
    env.pane.unreadable = how
    r = cancel(env, ids[1])
    assert r.status_code == 200 and r.json()["message"]["text"] == "B", r.text
    left_there = env.pane.draft
    assert left_there and env.pane.edits == []                                  # not cleared
    assert env.states()[:3] == [("A", "failed", None), ("B", "withdrawn", None), ("C", "failed", None)]
    assert env.states()[3:] == [("B", "failed", None)]                        # a notice: B may be in that line too
    assert "may still be in the terminal's input line" in env.msgs()[3]["error"]
    assert all("could not be read whole" in m["error"] for m in env.msgs() if m["state"] == "failed")
    env.pane.mode = "idle"
    d = env.post("D").json()["message"]
    settled(env)                                                              # several ticks of the sender
    assert env.pane.draft == left_there and env.pane.edits == [] and env.pane.submitted == ["A", "B", "C"]
    assert env.states()[-1][:2] == ("D", "held")
    r = cancel(env, d["id"])
    assert r.status_code == 200 and env.pane.draft == left_there
    env.post("E")
    env.pane.draft, env.pane.cut = "", ""                                        # the owner empties the line in the terminal
    assert until(lambda: env.pane.submitted == ["A", "B", "C", "E"])
    env.pane.draft = "later leftover"                                            # from here on a line with text is cleared as before
    env.post("F")
    assert until(lambda: env.pane.submitted[-1] == "F") and cleared(env)[-1]["text"] == "later leftover"


def test_a_take_back_does_not_clear_a_box_an_earlier_one_left(env):
    ids = busy_queue(env, "A", "B")
    env.pane.unreadable = "above"
    assert cancel(env, ids[1]).status_code == 200
    env.pane.unreadable = ""
    left_there = env.pane.draft
    env.pane.cut = ""
    env.app.state.outbox.update(NAME, ids[0], state=OB.QUEUED, sentAt=int(time.time() * 1000))
    other_line(env, "enqueue", "A")
    r = cancel(env, ids[0])
    assert r.status_code == 409 and r.json()["busy"] is True and "earlier take-back" in r.json()["error"], r.text
    assert env.pane.draft == left_there and env.pane.edits == [] and env.pane.ups == 1


def test_an_unmatched_older_message_does_not_keep_a_newer_one_from_being_delivered(env):
    old = queued_before(env, "never shown", env.pid, S.proc_start(env.pid))
    m = env.post("shown").json()["message"]
    append(transcript(env), [user_line("shown", m["sentAt"] + 400, "00000000-0000-4000-8000-000000000013")])
    assert until(lambda: env.states() == [("never shown", "queued", None), ("shown", "delivered", None)]), env.states()
    assert old["id"] != m["id"]


def test_an_up_that_was_not_sala_webs_fails_the_pulled_message_with_its_text(env):
    busy_queue(env, "A")
    other_line(env, "popAll", "A")                                             # someone pressed Up in the terminal
    env.pane.queue = []
    assert until(lambda: env.states() == [("A", "failed", None)])
    assert "pulled back" in env.msgs()[0]["error"] and env.msgs()[0]["why"] == "pulledBack"
    settled(env)
    assert env.pane.submitted == ["A"]


def test_a_message_older_than_the_give_up_is_not_failed_the_moment_its_session_is_not_listed(env):
    env.pane.mode = "dialog"
    m = env.post("slept long").json()["message"]
    box = env.app.state.outbox
    box.update(NAME, m["id"], created=int((time.time() - 2 * AP.OUTBOX_GIVE_UP) * 1000))
    env.row.unlink()
    assert until(lambda: env.states() == [("slept long", "held", "gone")])
    settled(env)
    assert env.states() == [("slept long", "held", "gone")]                      # the long while counts from when it went missing
    env.register()
    env.pane.mode = "idle"
    assert until(lambda: env.pane.submitted == ["slept long"])
