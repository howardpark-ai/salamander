"""The urgent marker line is not shown in the chat view (chatturns.shown_text, chatkeep._strip_mark), without a browser.

A front agent opens a reply with `[for <owner>] urgent: <reason>`. What is held:
  - the whole first line (mark, `urgent:`, reason) is not shown when text follows; the colon variant and the mark's other names read the same, in any case;
  - a reply that is only that line shows its reason, so it is never empty;
  - the reply-class label goes with it in either order;
  - the word urgent elsewhere, `urgent:` with no owner mark, another person's mark: the text is as before;
  - detection reads the raw text as before (the urgent mark, the marked-reply rules, the label, the answer gate).
Names are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import shutil

import pytest

from sala_web import chatanswer as CA
from sala_web import chatturns as CT
from sala_web import readyauto as RA
from test_chatkeep import texts, whole
from test_chatturns import OWNER, assistant, human, peer

REASON = "the deploy window closes at noon"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def shown(tmp_path, reply, hidden=False):
    """The texts of the assistant messages the chat view draws for one turn ending in `reply` (a hidden turn's marked reply stands alone)."""
    start = peer("Another Claude session sent a message:\nfrom: chat-other\n\nItem 7 changed.", 1) if hidden else human("Status?", 1)
    _, msgs = whole(tmp_path, [start, assistant(reply, 2)])
    return [texts(m) for m in msgs if m["role"] == "assistant"]


@pytest.mark.parametrize("hidden", [False, True])
@pytest.mark.parametrize("opening", [
    f"[for {OWNER}] urgent: {REASON}",
    f"[for {OWNER}]: urgent: {REASON}",
    f"[FOR {OWNER.upper()}] URGENT : {REASON}",
    f"  [for owner] urgent: {REASON}",
    f"[for the owner]   urgent:{REASON}",
])
def test_the_marker_line_is_not_shown_when_text_follows(tmp_path, opening, hidden):
    assert shown(tmp_path, f"{opening}\nThe build is red.\n\nSecond paragraph.", hidden) == ["The build is red.\n\nSecond paragraph."]


@pytest.mark.parametrize("opening", [
    f"[for {OWNER}] urgent: {REASON}",
    f"[for {OWNER}]: urgent: {REASON}",
    f"[for the owner] Urgent: {REASON}",
])
def test_a_reply_that_is_only_the_marker_line_shows_its_reason(tmp_path, opening):
    for reply in (opening, opening + "\n", opening + "\n\n  \n"):
        assert shown(tmp_path, reply, hidden=True) == [REASON]
        assert shown(tmp_path, reply) == [REASON]


@pytest.mark.parametrize("reply,body", [
    (f"[for {OWNER}] urgent: {REASON}\n[answer]\nIt is due at noon.", "It is due at noon."),
    (f"[for {OWNER}] urgent: {REASON}\n[pre-answer]\nLooking now.", "Looking now."),
    (f"[answer]\n[for {OWNER}] urgent: {REASON}\nIt is due at noon.", "It is due at noon."),
    (f"[for {OWNER}] [answer]\nIt is due at noon.", "It is due at noon."),
    (f"[answer] [for {OWNER}]\nIt is due at noon.", "It is due at noon."),
])
def test_the_label_goes_with_the_marker_line_in_every_order(tmp_path, reply, body):
    assert shown(tmp_path, reply, hidden=True) == [body]
    assert shown(tmp_path, reply) == [body]


def test_the_label_is_still_read_with_and_without_the_marker_line():
    for reply, label in [(f"[for {OWNER}] urgent: {REASON}\n[answer]\nBody.", "answer"),
                         (f"[for {OWNER}] urgent: {REASON}\n[PRE-ANSWER]: Body.", "pre-answer"),
                         (f"[for {OWNER}]\n[answer]\nBody.", "answer"),
                         (f"[for {OWNER}] urgent: {REASON}\nBody.", None)]:
        assert CT.split_label(reply)[0] == label
    # the mark and the urgent line stay in the text split_label hands on, so the mark rule still sees a marked reply
    assert CT.split_label(f"[for {OWNER}] urgent: {REASON}\n[answer]\nBody.")[1] == f"[for {OWNER}] urgent: {REASON}\nBody."
    # a label that sits in the reason's own line is not a label
    assert CT.split_label(f"[for {OWNER}] urgent: see [answer] below\nBody.") == (None, f"[for {OWNER}] urgent: see [answer] below\nBody.")


@pytest.mark.parametrize("reply,expected", [
    ("The deploy is urgent: it closes at noon.", "The deploy is urgent: it closes at noon."),
    ("Done.\nurgent: look at the build.", "Done.\nurgent: look at the build."),
    (f"urgent: {REASON}\nBody.", f"urgent: {REASON}\nBody."),
    (f"[for Someone] urgent: {REASON}\nBody.", f"[for Someone] urgent: {REASON}\nBody."),
    (f"[for {OWNER}]\nurgent: {REASON}\nBody.", f"urgent: {REASON}\nBody."),
    (f"[for {OWNER}] this is urgent: {REASON}", f"this is urgent: {REASON}"),
    ("It is urgent.", "It is urgent."),
])
def test_the_urgent_strip_leaves_other_replies_alone(tmp_path, reply, expected):
    assert CT.shown_text(reply, CT._mark_re(OWNER)) is None
    assert shown(tmp_path, reply) == [expected]


def test_a_reply_with_an_empty_reason_and_text_after_it_drops_the_line(tmp_path):
    assert shown(tmp_path, f"[for {OWNER}] urgent:\nThe build is red.", hidden=True) == ["The build is red."]


def test_a_multi_block_reply_drops_the_line_from_the_first_block_only(tmp_path):
    line = assistant("x", 2)
    line["message"]["content"] = [{"type": "text", "text": f"[for {OWNER}] urgent: {REASON}\nFirst."},
                                  {"type": "text", "text": "urgent: kept in the second block"}]
    _, msgs = whole(tmp_path, [human("Status?", 1), line])
    blocks = [b["text"] for m in msgs if m["role"] == "assistant" for b in m["blocks"] if b.get("kind") == "text"]
    assert blocks == ["First.", "urgent: kept in the second block"]
    line["message"]["content"][0]["text"] = f"[for {OWNER}] urgent: {REASON}"
    _, msgs = whole(tmp_path, [human("Status?", 1), line])
    blocks = [b["text"] for m in msgs if m["role"] == "assistant" for b in m["blocks"] if b.get("kind") == "text"]
    assert blocks == [REASON, "urgent: kept in the second block"]


def test_detection_reads_the_raw_text_as_before(tmp_path):
    only = f"[for {OWNER}] urgent: {REASON}"
    full = f"{only}\n[answer]\nThe build is red."
    # the urgent mark of the ready lines
    assert RA.urgent_mark(only, OWNER) and RA.urgent_mark(full, OWNER) and not RA.urgent_mark(f"[for Someone] urgent: {REASON}", OWNER)
    # a reply that is only the marker line is still a marked reply, one with text more so; the mark rule is the old one
    mark = CT._mark_re(OWNER)
    assert mark.match(only) and mark.sub("", only, count=1).strip() == f"urgent: {REASON}"
    assert mark.sub("", CT.unlabeled(full), count=1).strip() == f"urgent: {REASON}\nThe build is red."
    assert mark.match("[for owner]: text") and mark.match("[FOR The Owner] text") and not mark.match("[for Someone] text")
    assert mark.sub("", f"[for {OWNER}]: urgent: {REASON}", count=1) == f"urgent: {REASON}"      # the mark rule does not know the urgent word
    # the turn: last_message, the label, the answer gate (visible_reply) read the raw text
    for reply in (only, full):
        turns = CT.build_turns([peer("Another Claude session sent a message:\nfrom: chat-other\n\nItem 7 changed.", 1), assistant(reply, 2)])
        msg = CT.last_message(turns, OWNER)
        assert msg is not None and msg["by"] == "reply"
        assert CA.visible_reply(turns[0], mark) is not None
        assert CT.label_of(turns[0]) == ("answer" if reply == full else None)
        assert turns[0].replies[-1]["text"] == reply      # the turn keeps the raw text
