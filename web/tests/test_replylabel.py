"""The reply-class label (chatturns.split_label, label_of; stage G3a of the answer-delivery plan), without a browser.

A reply's writer may open it with `[pre-answer]` or `[answer]`, the same carrier as the owner's mark `[for <owner>]`. What is held:
  - the label is read (label_of(turn) is "pre-answer", "answer" or None) and is never drawn: not in a turn the owner started, not in a hidden turn's reply
    for the owner, not in a kept line's "did";
  - no label, no change; a label in the middle of the text, or on a later line of an unmarked reply, is plain text;
  - with the owner's mark the two go in either order and on one line or two;
  - a reply that is only the label shows nothing (a bare label is never shown to the owner) and a hidden turn that ends so stays a kept line.
Names are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import shutil

import pytest

from sala_web import chatkeep as CK
from sala_web import chatturns as CT
from test_chatkeep import texts, whole
from test_chatturns import OWNER, assistant, human, peer


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def label_and_shown(tmp_path, reply, hidden=False):
    """(label_of of the turn, the texts of the assistant messages the chat view draws) for one turn ending in `reply`."""
    start = peer("Another Claude session sent a message:\nfrom: chat-other\n\nItem 7 changed.", 1) if hidden else human("Status?", 1)
    lines = [start, assistant(reply, 2)]
    turn = CT.build_turns(lines)[0]
    _, msgs = whole(tmp_path, lines)
    return CT.label_of(turn), [texts(m) for m in msgs if m["role"] == "assistant"]


@pytest.mark.parametrize("reply,label,shown", [
    ("[answer]\nIt is due at noon.", "answer", "It is due at noon."),
    ("[pre-answer]\nLooking at the deck now.", "pre-answer", "Looking at the deck now."),
    ("[Answer] It is due at noon.", "answer", "It is due at noon."),
    ("[PRE-ANSWER]: Looking now.", "pre-answer", "Looking now."),
    ("  [answer]  \n\nTwo paragraphs.\n\nSecond.", "answer", "\nTwo paragraphs.\n\nSecond."),
])
def test_a_label_is_read_and_taken_off(tmp_path, reply, label, shown):
    got, msgs = label_and_shown(tmp_path, reply)
    assert got == label == CT.split_label(reply)[0]
    assert [m.strip() for m in msgs] == [shown.strip()]
    assert "[answer]" not in "".join(msgs).lower() and "[pre-answer]" not in "".join(msgs).lower()


def test_a_reply_with_no_label_is_unchanged(tmp_path):
    got, msgs = label_and_shown(tmp_path, "It is due at noon.")
    assert got is None and msgs == ["It is due at noon."]
    assert CT.split_label("It is due at noon.") == (None, "It is due at noon.")


@pytest.mark.parametrize("reply", [
    "The result is [answer] in the middle.",
    "First line.\n[answer]\nSecond.",
    "[answers] are plural",
    "[pre-answered]",
    "[answer",
])
def test_a_label_that_is_not_on_the_first_line_is_plain_text(tmp_path, reply):
    got, msgs = label_and_shown(tmp_path, reply)
    assert got is None and msgs == [reply]


@pytest.mark.parametrize("reply", [
    "[for Rowan] [answer] Item 7 needs you.",
    "[for Rowan]\n[answer]\nItem 7 needs you.",
    "[for Rowan]: [answer]\nItem 7 needs you.",
    "[answer]\n[for Rowan] Item 7 needs you.",
])
def test_the_label_goes_with_the_owners_mark_in_either_order(tmp_path, reply):
    got, msgs = label_and_shown(tmp_path, reply, hidden=True)
    assert got == "answer"
    assert msgs == ["Item 7 needs you."], "a hidden turn that opens with the mark shows its reply alone, mark and label both off"
    turns = CT.build_turns([peer("Another Claude session sent a message:\nfrom: chat-other\n\nx", 1), assistant(reply, 2)])
    assert CT.kept_today(turns, OWNER, 0) == 0, "the reply is for the owner: no kept line, so nothing counted"


def test_the_mark_with_a_label_is_off_in_a_turn_the_owner_started(tmp_path):
    got, msgs = label_and_shown(tmp_path, "[for Rowan] [pre-answer] Checking.")
    assert got == "pre-answer" and msgs == ["Checking."]


def test_a_reply_that_is_only_the_label_shows_nothing_and_a_hidden_turn_stays_a_kept_line(tmp_path):
    for reply in ("[answer]", "[pre-answer]\n", "[for Rowan] [answer]"):
        got, msgs = label_and_shown(tmp_path, reply)
        assert got is not None and not any("answer" in m.lower() for m in msgs), reply
    got, msgs = label_and_shown(tmp_path, "[answer]", hidden=True)
    assert got == "answer" and msgs == []
    lines = [peer("Another Claude session sent a message:\nfrom: chat-other\n\nItem 7 changed.", 1), assistant("[answer]", 2)]
    _, shown = whole(tmp_path, lines)
    kept = [m for m in shown if m["role"] == CK.KEPT]
    assert len(kept) == 1 and kept[0]["kept"]["did"] == "" and not kept[0].get("gone")
    assert CT.kept_today(CT.build_turns(lines), OWNER, 0) == 1


def test_a_kept_lines_did_has_no_label(tmp_path):
    lines = [peer("Another Claude session sent a message:\nfrom: chat-other\n\nItem 7 changed.", 1), assistant("[answer]\nFiled it.", 2)]
    _, shown = whole(tmp_path, lines)
    kept = [m for m in shown if m["role"] == CK.KEPT]
    assert kept[-1]["kept"]["did"] == "Filed it."


def test_label_of_reads_the_last_reply_of_the_turn():
    t = CT.build_turns([human("Status?", 1), assistant("[pre-answer] Looking.", 2), human("and?", 3), assistant("[answer] Done.", 4)])
    assert [x.reply_label for x in t] == ["pre-answer", "answer"] and [CT.label_of(x) for x in t] == ["pre-answer", "answer"]
    assert CT.label_of(CT.build_turns([human("Status?", 1)])[0]) is None


BLANK_MARKED = [
    ("[for Rowan]\n\n[answer]\nIt is due at noon.", "answer"),
    ("[for Rowan]\n\n\n[answer] It is due at noon.", "answer"),
    ("[for Rowan]\n \n\t[pre-answer]\nIt is due at noon.", "pre-answer"),
    ("[for Rowan]: \n\n[pre-answer]: It is due at noon.", "pre-answer"),
    ("[for Rowan] urgent: Item 7\n\n[answer]\nIt is due at noon.", "answer"),
]


@pytest.mark.parametrize("reply,label", BLANK_MARKED)
def test_blank_lines_between_the_mark_and_the_label_still_take_the_label_off(tmp_path, reply, label):
    got, rest = CT.split_label(reply)
    assert got == label
    assert "[answer]" not in rest.lower() and "[pre-answer]" not in rest.lower()
    got, msgs = label_and_shown(tmp_path, reply, hidden=True)
    assert got == label
    assert not any("[answer]" in m.lower() or "[pre-answer]" in m.lower() or "[for" in m.lower() for m in msgs), msgs
    assert any("It is due at noon." in m for m in msgs) or "urgent" in reply


def test_a_label_that_is_the_whole_reply_after_blank_lines_shows_nothing(tmp_path):
    assert CT.split_label("[for Rowan]\n\n[answer]") == ("answer", "[for Rowan]")
    got, msgs = label_and_shown(tmp_path, "[for Rowan]\n\n[pre-answer]")
    assert got == "pre-answer" and not any("answer" in m.lower() for m in msgs)


def test_a_blank_line_reply_shows_and_rings_without_the_mark_or_the_label(tmp_path):
    from sala_web import notify as N
    reply = "[for Rowan]\n\n[answer]\nIt is due at noon."
    _, msgs = label_and_shown(tmp_path, reply, hidden=True)
    assert msgs == ["It is due at noon."]
    assert N.first_line(reply, OWNER, "peer") == "It is due at noon."
    _, msgs = label_and_shown(tmp_path, reply)
    assert msgs == ["It is due at noon."]
    assert N.first_line(reply, OWNER) == "It is due at noon."


@pytest.mark.parametrize("reply", [
    "Item 7 is done.\n\n[answer]\nIt is due at noon.",
    "[for Rowan] Item 7 is done.\n\n[answer]\nIt is due at noon.",
    "[for Rowan]\n\nItem 7 is done. [answer] later",
])
def test_a_label_after_other_text_stays_plain_text_with_a_mark_too(reply):
    assert CT.split_label(reply) == (None, reply)
