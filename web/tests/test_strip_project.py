"""The strip's rows as a pure calculation (`stripproject.project`): a table of made-up facts and the rows they give.

Held here (all names and times are invented, board forms aside; the clock is a number the test passes in):
  - the 11:25 case: a message launches background work, the notice lands and the answer is written, but it is drawn only 49 minutes later; the row is open, then
    working, then "arrived" from the write on, and closes the moment it is drawn, and a minute-count later it is gone;
  - the 13:43 case: a notice lands in another message's turn and that turn answers in place: the other message has no work, so no row, and the first row closes;
  - a send nobody tapped (sala's own tap or auto send), the tab closed (an undrawn answer waits), the same notice twice, two asks in one turn;
  - a message that names a board item (name#N, a lowercase name of 3 letters or more) makes no row, and one that names a PR (PR#12) or C#5 does;
  - a failed task, a stopped task, a dead or asleep session: stuck (and an answer already written beats stuck);
  - an answer drawn within the same poll: closed with no arrived step; a row older than the keep time closes;
  - the fixes of stage G4a-3a: a reply written in place before the notice does not digest it, an end with no turn pairs with no reply, an arrived row ages,
    the text cut by grapheme and NFC, an end before its launch, an end of no launch and a "waiting" end are ignored, white space alone makes no row;
  - the same facts give the same rows (idempotence), a fact dated after `now` is not known yet, and the G1 record is only a cross-check."""

from __future__ import annotations

import copy

import pytest

from sala_web import stripproject as SP

T0 = 1_792_000_000.0
MIN = 60.0


def at(minutes: float) -> float:
    return T0 + minutes * MIN


def msg(id_, minute, text="look into the build", **kw):
    return {"id": id_, "ts": at(minute), "text": text, **kw}


def work(id_, minute, turn, kind="agent", **kw):
    return {"id": id_, "ts": at(minute), "turn": turn, "kind": kind, **kw}


def end(id_, minute, turn, status="done"):
    return {"id": id_, "ts": at(minute), "turn": turn, "status": status}


def reply(uuid, minute, turn):
    return {"uuid": uuid, "ts": at(minute), "turn": turn}


def drawn(uuid, minute):
    return {"uuid": uuid, "ts": at(minute)}


def facts(**kw):
    base = {"messages": [], "launched": [], "ends": [], "replies": [], "drawn": [], "session": {"state": "alive"}}
    base.update(kw)
    return base


def shape(rows):
    return [(r.message, r.state, r.why) for r in rows]


# The 11:25 case, in minutes from 11:25: asks at 0, notice and answer at 4 (11:29), drawn at 49 (12:14).
CASE_1125 = facts(
    messages=[msg("m1", 0, "check why the nightly build is slow")],
    launched=[work("tu1", 0.5, "m1", "bash")],
    ends=[end("tu1", 4, "n1")],
    replies=[reply("a-n1", 4.2, "n1")],
    drawn=[drawn("a-n1", 49)],
)


@pytest.mark.parametrize("minute,state,why", [
    (0.2, None, ""),            # asked, nothing launched yet: no row
    (1, "open", ""),            # work launched, not ended
    (4.1, "working", ""),       # the notice landed, the digesting turn has not replied
    (4.5, "arrived", ""),       # 11:29: the answer is written and not drawn
    (30, "arrived", ""),        # still not drawn at 11:55
    (48.9, "arrived", ""),      # one step before it is drawn
    (49, "closed", "drawn"),    # 12:14: drawn, the row closes
    (49.9, "closed", "drawn"),  # the answered line is kept for a minute
    (50.1, None, ""),           # a minute after the draw it is gone
])
def test_the_1125_case(minute, state, why):
    rows = SP.project(CASE_1125, at(minute))
    assert shape(rows) == ([] if state is None else [("m1", state, why)])


def test_the_1125_row_carries_its_text_and_answer():
    row = SP.project(CASE_1125, at(30))[0]
    assert row.text == "check why the nightly build is slow"
    assert row.answer == "a-n1"
    assert row.since == at(4.2)


def test_the_1343_case_a_notice_in_another_turn_and_an_in_place_answer():
    # m1 launched work; its notice lands in m2's turn; m2 had nothing launched and was answered in place.
    f = facts(
        messages=[msg("m1", 0, "dig into the slow query"), msg("m2", 10, "what time is it in Seoul", turn="t2")],
        launched=[work("tu1", 0.5, "m1")],
        ends=[end("tu1", 12, "t2")],
        replies=[reply("a-t2", 12.5, "t2")],
    )
    assert shape(SP.project(f, at(11))) == [("m1", "open", "")]
    assert shape(SP.project(f, at(13))) == [("m1", "arrived", "")]        # m2 has no row at any time
    f["drawn"] = [drawn("a-t2", 13)]
    assert shape(SP.project(f, at(13.5))) == [("m1", "closed", "drawn")]


def test_an_answer_in_place_makes_no_row():
    f = facts(messages=[msg("m1", 0)], replies=[reply("a1", 0.1, "m1")])
    assert SP.project(f, at(0.2)) == []


def test_a_send_nobody_tapped_makes_no_row():
    # sala's own ready tap or auto send reads like a message in the transcript; it is not his.
    f = facts(
        messages=[msg("auto1", 0, "[ready-tap] answer waiting", sala=True)],
        launched=[work("tu1", 0.5, "auto1")],
    )
    assert SP.project(f, at(1)) == []


def test_the_tab_closed_the_answer_waits_until_drawn():
    f = copy.deepcopy(CASE_1125)
    f["drawn"] = []
    for minute in (5, 60, 120):
        assert shape(SP.project(f, at(minute))) == [("m1", "arrived", "")]


def test_the_same_notice_twice_counts_once():
    f = copy.deepcopy(CASE_1125)
    f["ends"] = [end("tu1", 4, "n1"), end("tu1", 20, "n9")]     # a repeat, later and in another turn
    f["drawn"] = []
    row = SP.project(f, at(30))[0]
    assert (row.state, row.answer) == ("arrived", "a-n1")
    f["ends"] = [end("tu1", 20, "n9"), end("tu1", 4, "n1")]
    assert SP.project(f, at(30)) == [row]


def test_two_asks_in_one_turn_give_a_row_each():
    f = facts(
        messages=[msg("m1", 0, "ask one", turn="t"), msg("m2", 1, "ask two", turn="t")],
        launched=[work("tu1", 1.5, "t")],
        ends=[end("tu1", 5, "n1")],
        replies=[reply("a-n1", 5.5, "n1")],
    )
    assert shape(SP.project(f, at(3))) == [("m1", "open", ""), ("m2", "open", "")]
    assert shape(SP.project(f, at(6))) == [("m1", "arrived", ""), ("m2", "arrived", "")]
    f["drawn"] = [drawn("a-n1", 7)]
    assert shape(SP.project(f, at(7.5))) == [("m1", "closed", "drawn"), ("m2", "closed", "drawn")]


def test_several_works_in_one_turn_wait_for_the_last():
    f = facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1"), work("tu2", 1, "m1", "bash")],
        ends=[end("tu1", 3, "n1")],
        replies=[reply("a-n1", 3.5, "n1")],        # a partial answer: the other work is still out
    )
    assert shape(SP.project(f, at(4))) == [("m1", "working", "")]
    f["ends"].append(end("tu2", 6, "n2"))
    assert shape(SP.project(f, at(6.5))) == [("m1", "working", "")]      # the last notice's turn has not replied
    f["replies"].append(reply("a-n2", 7, "n2"))
    assert shape(SP.project(f, at(8))) == [("m1", "arrived", "")]


@pytest.mark.parametrize("launched", [
    {"id": "tu1", "ts": at(1), "turn": "m1", "kind": "message", "item": "demo#12"},
    {"id": "tu1", "ts": at(1), "turn": "m1", "kind": "message", "text": "please take demo#12 and report"},
])
def test_a_message_naming_a_board_item_makes_no_row(launched):
    f = facts(messages=[msg("m1", 0)], launched=[launched])
    assert SP.project(f, at(2)) == []


def test_a_message_without_an_item_is_work_and_a_mixed_turn_keeps_its_row():
    f = facts(
        messages=[msg("m1", 0)],
        launched=[
            {"id": "tu1", "ts": at(1), "turn": "m1", "kind": "message", "text": "ask the peer about the log"},
            {"id": "tu2", "ts": at(1), "turn": "m1", "kind": "message", "item": "demo#9"},
        ],
    )
    assert shape(SP.project(f, at(2))) == [("m1", "open", "")]


def _quote_facts(owner, sent):
    return facts(messages=[msg("m1", 0, owner)], launched=[{"id": "tu1", "ts": at(1), "turn": "m1", "kind": "message", "text": sent}],
                 ends=[end("tu1", 3, "n1")], replies=[reply("a1", 4, "n1")])


def _agree(f, is_work):
    """`project`, `digests` and `open_at` give the same answer on whether the launch is work."""
    assert bool(SP.project(f, at(2))) is is_work
    assert bool(SP.digests(f, at(5))) is is_work
    assert SP.open_at(f)(at(2)) is is_work


KOREAN = "".join(map(chr, [0xC774, 32, 0xD56D, 0xBAA9, 0xC744, 32, 0xB2E4, 0xC2DC, 32, 0xD655, 0xC778, 0xD574, 32, 0xC8FC, 0xC138, 0xC694]))   # 16 characters with spaces


@pytest.mark.parametrize("owner, sent, is_work", [
    ("please fix the nightly build", "take demo#12: please fix the nightly build today", True),         # names an item and quotes him
    ("please fix the nightly build", "take demo#12 and report back", False),                          # names an item, quotes nothing
    ("Please  FIX\nthe nightly", "take demo#12: please fix the nightly", True),                        # lower case and white space folded
    ("abcdefghijk xyz", "take demo#12 abcdefghijk", False),                                           # a shared run of 11
    ("abcdefghijkl xyz", "take demo#12 abcdefghijkl", True),                                          # a shared run of 12
    ("abcdefghijkl", "take demo#12 abcdefghijkl", True),                                              # his whole message is 12
    ("abcdefghijk", "take demo#12 abcdefghijk", False),                                               # his whole message is 11
    (KOREAN, "demo#12 " + KOREAN + " fin", True),                                                     # Korean
    (KOREAN, "demo#12 " + KOREAN[:11], False),                                                         # Korean, 11 of them
    (KOREAN, "demo#12 " + KOREAN[:12], True),                                                          # Korean, 12 of them
    ("ask the peer", "ask the peer about the log", True),                                              # no item named: work as before
])
def test_a_message_naming_an_item_is_work_only_when_it_quotes_him(owner, sent, is_work):
    _agree(_quote_facts(owner, sent), is_work)


def test_a_quote_is_of_his_message_of_the_same_turn_and_a_sala_line_is_not_his():
    f = _quote_facts("a quite different request", "take demo#12: please fix the nightly build")
    f["messages"].append(msg("m2", 0, "please fix the nightly build", turn="other"))
    f["messages"].append(msg("m3", 0, "please fix the nightly build", sala=True, turn="m1"))
    _agree(f, False)
    f["messages"].append(msg("m4", 0, "please fix the nightly build", turn="m1"))
    assert SP.project(f, at(2)) != [] and SP.open_at(f)(at(2)) is True


def test_a_launch_with_an_item_set_stays_no_work_even_when_it_quotes_him():
    f = _quote_facts("please fix the nightly build", "please fix the nightly build")
    f["launched"][0]["item"] = "demo#12"
    _agree(f, False)


@pytest.mark.parametrize("status", ["failed", "stopped"])
def test_a_failed_or_stopped_task_is_stuck(status):
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], ends=[end("tu1", 5, "n1", status)])
    assert shape(SP.project(f, at(6))) == [("m1", "stuck", status)]


def test_a_failure_with_other_work_still_out_is_stuck_too():
    f = facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1"), work("tu2", 1, "m1")],
        ends=[end("tu1", 5, "n1", "failed")],
    )
    assert shape(SP.project(f, at(6))) == [("m1", "stuck", "failed")]


def test_a_failure_that_was_answered_is_arrived_then_closed_not_stuck():
    f = facts(
        messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], ends=[end("tu1", 5, "n1", "failed")],
        replies=[reply("a-n1", 5.5, "n1")],
    )
    assert shape(SP.project(f, at(6))) == [("m1", "arrived", "")]
    f["drawn"] = [drawn("a-n1", 7)]
    assert shape(SP.project(f, at(7.5))) == [("m1", "closed", "drawn")]


@pytest.mark.parametrize("session_state", ["dead", "asleep"])
def test_a_dead_or_asleep_session_with_work_out_is_stuck(session_state):
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], session={"state": session_state})
    assert shape(SP.project(f, at(5))) == [("m1", "stuck", session_state)]


def test_a_dead_session_does_not_unstick_a_written_answer():
    f = copy.deepcopy(CASE_1125)
    f["drawn"] = []
    f["session"] = {"state": "dead"}
    assert shape(SP.project(f, at(30))) == [("m1", "arrived", "")]


def test_an_answer_drawn_within_the_same_poll_closes_without_an_arrived_step():
    f = copy.deepcopy(CASE_1125)
    f["drawn"] = [drawn("a-n1", 4.3)]       # the poll that first sees the answer also sees it drawn
    assert shape(SP.project(f, at(4.5))) == [("m1", "closed", "drawn")]


def test_a_row_older_than_the_keep_time_closes():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")])
    just_in = SP.KEEP_OPEN / MIN - 1
    assert shape(SP.project(f, at(just_in))) == [("m1", "open", "")]
    old = SP.KEEP_OPEN / MIN
    assert shape(SP.project(f, at(old + 0.5))) == [("m1", "closed", "aged")]
    assert SP.project(f, at(old + SP.ANSWERED_KEEP / MIN + 1)) == []


def test_the_text_is_the_first_80_characters_of_his_message():
    long = "word " * 40
    f = facts(messages=[msg("m1", 0, long + "\n")], launched=[work("tu1", 1, "m1")])
    assert SP.project(f, at(2))[0].text == " ".join(long.split())[:80]
    assert len(SP.project(f, at(2))[0].text) == 80


def test_a_fact_dated_after_now_is_not_known_yet():
    assert SP.project(CASE_1125, at(-5)) == []


def test_the_record_is_only_a_cross_check():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], session={"state": "alive", "background": True})
    assert SP.project(f, at(2))[0].cross == "agree"
    f["session"]["background"] = False
    row = SP.project(f, at(2))[0]
    assert (row.state, row.cross) == ("open", "differs")      # the state does not change
    f["session"]["background"] = None
    assert SP.project(f, at(2))[0].cross == ""


def test_rows_are_in_the_order_he_asked():
    f = facts(
        messages=[msg("m2", 5, "second"), msg("m1", 0, "first")],
        launched=[work("tu1", 1, "m1"), work("tu2", 6, "m2")],
    )
    assert [r.message for r in SP.project(f, at(7))] == ["m1", "m2"]


def test_idempotent_and_the_facts_are_not_touched():
    f = copy.deepcopy(CASE_1125)
    before = copy.deepcopy(f)
    for minute in (1, 4.5, 49, 58):
        first = SP.project(f, at(minute))
        assert SP.project(f, at(minute)) == first
        assert SP.project(copy.deepcopy(f), at(minute)) == first      # a restart: the same facts, fresh
    assert f == before


def test_the_order_of_the_facts_does_not_matter():
    f = copy.deepcopy(CASE_1125)
    g = {k: (list(reversed(v)) if isinstance(v, list) else v) for k, v in f.items()}
    for minute in (1, 4.5, 49):
        assert SP.project(g, at(minute)) == SP.project(f, at(minute))


# --- stage G4a-3a fixes -------------------------------------------------------------------------------------------------------------------------------------

def test_a_reply_written_in_place_before_the_notice_does_not_digest_it():
    # The notice lands in the very turn that already answered his message in place: that first reply is not the answer to the notice.
    f = facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1")],
        ends=[end("tu1", 5, "m1")],
        replies=[reply("a-early", 1.5, "m1")],
        drawn=[drawn("a-early", 2)],
    )
    assert shape(SP.project(f, at(6))) == [("m1", "working", "")]
    f["replies"].append(reply("a-late", 5.5, "m1"))
    assert shape(SP.project(f, at(6))) == [("m1", "arrived", "")]
    assert SP.project(f, at(6))[0].answer == "a-late"
    f["drawn"].append(drawn("a-late", 7))
    assert shape(SP.project(f, at(7.5))) == [("m1", "closed", "drawn")]


def test_an_end_with_no_turn_pairs_with_no_reply():
    f = facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1")],
        ends=[{"id": "tu1", "ts": at(5), "status": "done"}],
        replies=[{"uuid": "a-x", "ts": at(6), "turn": None}, {"uuid": "a-y", "ts": at(6.5)}],
    )
    assert shape(SP.project(f, at(7))) == [("m1", "working", "")]


def test_an_arrived_row_leaves_two_hours_after_its_answer_was_written():
    assert SP.ARRIVED_KEEP == 2 * 3600
    f = copy.deepcopy(CASE_1125)
    f["drawn"] = []
    wrote = 4.2 + SP.ARRIVED_KEEP / MIN         # the answer was written at minute 4.2
    assert shape(SP.project(f, at(wrote - 0.1))) == [("m1", "arrived", "")]
    assert SP.project(f, at(wrote)) == []
    assert SP.project(f, at(SP.KEEP_OPEN / MIN - 1)) == []
    f["drawn"] = [drawn("a-n1", 90)]            # drawn inside the two hours: the Answered line, as before
    assert shape(SP.project(f, at(90.5))) == [("m1", "closed", "drawn")]


def test_a_row_whose_message_is_older_than_the_keep_time_closes_as_aged_even_with_a_fresh_answer():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], ends=[end("tu1", SP.KEEP_OPEN / MIN + 0.1, "n1")],
              replies=[reply("a-n1", SP.KEEP_OPEN / MIN + 0.2, "n1")])
    row = SP.project(f, at(SP.KEEP_OPEN / MIN + 0.5))[0]
    assert (row.state, row.why, row.answer, row.since) == ("closed", "aged", "a-n1", at(SP.KEEP_OPEN / MIN))
    assert SP.project(f, at(SP.KEEP_OPEN / MIN + SP.ANSWERED_KEEP / MIN + 1)) == []


# The live defect: replies that draw nothing (the stub "nothing to say") left an Arrived row for a day.
def void_reply(uuid, minute, turn):
    return {**reply(uuid, minute, turn), "void": True}


@pytest.mark.parametrize("replies, state", [
    ([void_reply("s1", 4.2, "n1")], None),                                              # only a stub after the end: no row at all
    ([void_reply("s1", 4.2, "n1"), void_reply("s2", 4.4, "n1")], None),                 # two stubs
    ([void_reply("s1", 4.2, "n1"), reply("a1", 4.4, "n1")], "arrived"),                 # a stub, then words: the words are the answer
    ([reply("a1", 4.2, "n1"), void_reply("s1", 4.4, "n1")], "arrived"),                 # words, then a stub
    ([void_reply("s0", 3.0, "n1")], "working"),                                         # a stub written before the end is no reply to it: still waiting
    ([], "working"),                                                                    # no reply yet
])
def test_a_reply_with_no_words_is_no_answer(replies, state):
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 0.5, "m1", "bash")], ends=[end("tu1", 4, "n1")], replies=replies)
    rows = SP.project(f, at(30))
    assert shape(rows) == ([] if state is None else [("m1", state, "")])
    if state == "arrived":
        assert rows[0].answer == "a1"


def test_a_stub_only_turn_stays_out_for_every_age():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 0.5, "m1", "bash")], ends=[end("tu1", 4, "n1")], replies=[void_reply("s1", 4.2, "n1")])
    for minute in (4.5, 60, 600, SP.KEEP_OPEN / MIN - 1):
        assert SP.project(f, at(minute)) == []


@pytest.mark.parametrize("text", ["see PR#12 please", "C#5 is a language", "PR#1 and C#3", "SomeThing#7"])
def test_a_message_naming_a_pr_or_a_name_with_a_hash_still_makes_a_row(text):
    f = facts(messages=[msg("m1", 0)], launched=[{"id": "tu1", "ts": at(1), "turn": "m1", "kind": "message", "text": text}])
    assert shape(SP.project(f, at(2))) == [("m1", "open", "")]
    assert not SP.names_item(text)


@pytest.mark.parametrize("text", ["take demo#12 now", "demo-x#12", "see demo#5."])
def test_the_board_forms_name_an_item(text):
    assert SP.names_item(text)


def test_the_cut_never_splits_a_grapheme():
    family = "\U0001F468\u200d\U0001F469\u200d\U0001F467"          # man, woman, girl joined
    flag = "\U0001F1F0\U0001F1F7"
    for tail, whole in [(family, family), ("e\u0301", "\u00e9"), (flag, flag), ("\U0001F44D\U0001F3FD", "\U0001F44D\U0001F3FD")]:
        f = facts(messages=[msg("m1", 0, "a" * 79 + tail + "zz")], launched=[work("tu1", 1, "m1")])
        assert SP.project(f, at(2))[0].text == "a" * 79 + whole


def test_the_text_is_nfc_before_the_cut():
    decomposed = "e\u0301" * 90
    f = facts(messages=[msg("m1", 0, decomposed)], launched=[work("tu1", 1, "m1")])
    assert SP.project(f, at(2))[0].text == "\u00e9" * 80


def test_a_message_of_white_space_alone_makes_no_row():
    f = facts(messages=[msg("m1", 0, " \n\t ")], launched=[work("tu1", 1, "m1")])
    assert SP.project(f, at(2)) == []


def test_an_end_dated_before_its_launch_is_ignored():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 3, "m1")], ends=[end("tu1", 2, "n1")], replies=[reply("a-n1", 2.5, "n1")])
    assert shape(SP.project(f, at(4))) == [("m1", "open", "")]
    f["ends"].append(end("tu1", 5, "n2"))          # the real one, later, still counts
    f["replies"].append(reply("a-n2", 5.5, "n2"))
    assert shape(SP.project(f, at(6))) == [("m1", "arrived", "")]


def test_an_end_of_no_launched_work_is_ignored():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], ends=[end("other", 3, "n1", "failed")])
    assert shape(SP.project(f, at(4))) == [("m1", "open", "")]


def test_a_waiting_end_is_ignored():
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 1, "m1")], ends=[{**end("tu1", 3, "n1"), "waiting": True}])
    assert shape(SP.project(f, at(4))) == [("m1", "open", "")]


# --- stage G4a-3b-i fixes ------------------------------------------------------------------------------------------------------------------------------------
def _message_launch(text):
    return facts(messages=[msg("m1", 0)], launched=[{"id": "tu1", "ts": at(1), "turn": "m1", "kind": "message", "text": text}])


@pytest.mark.parametrize("text", ["Demo#12 is ready", "Take Demo#12 now", "demo#12"])
def test_a_board_name_at_a_sentence_start_names_an_item(text):
    assert SP.names_item(text)
    assert SP.project(_message_launch(text), at(2)) == []          # an item's result travels with the item: no stray row


@pytest.mark.parametrize("text", ["issue#4", "Issue#4 is open", "see pull#7", "Pull#7", "bug#9 again", "BUG#9", "fix issue#4 and bug#2"])
def test_a_word_for_a_thing_before_a_number_is_no_item(text):
    assert not SP.names_item(text)
    assert shape(SP.project(_message_launch(text), at(2))) == [("m1", "open", "")]


def test_a_stoplist_word_does_not_hide_a_real_item_in_the_same_text():
    assert SP.names_item("issue#4 is about demo#12")


# --- a row closes when any reply of its digesting turn is drawn -----------------------------------------------------------------------------------------------
def _two_replies(**kw):
    return facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1")],
        ends=[end("tu1", 5, "n1")],
        replies=[reply("a-first", 5.1, "n1"), reply("a-second", 5.2, "n1")],
        **kw,
    )


def test_only_the_second_reply_of_the_turn_is_drawn_and_the_row_closes():
    f = _two_replies(drawn=[drawn("a-second", 9)])
    assert shape(SP.project(f, at(8))) == [("m1", "arrived", "")]
    row = SP.project(f, at(9.5))[0]
    assert (row.state, row.why, row.answer, row.since) == ("closed", "drawn", "a-second", at(9))
    assert SP.project(f, at(9 + SP.ANSWERED_KEEP / MIN + 1)) == []


def test_the_first_reply_never_drawn_and_a_later_reply_drawn_closes_the_row():
    # A notice starts the turn; its first reply is never drawn, a later in-place answer to the same message is.
    f = facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1")],
        ends=[end("tu1", 5, "m1")],
        replies=[reply("a-notice", 5.1, "m1"), reply("a-place", 8, "m1")],
        drawn=[drawn("a-place", 8.5)],
    )
    assert shape(SP.project(f, at(8.2))) == [("m1", "arrived", "")]
    assert shape(SP.project(f, at(9))) == [("m1", "closed", "drawn")]


def test_no_reply_of_the_turn_drawn_leaves_the_row_arrived():
    f = _two_replies(drawn=[drawn("other-turn", 9)])
    for minute in (6, 60, 120):
        row = SP.project(f, at(minute))[0]
        assert (row.state, row.answer) == ("arrived", "a-first")


def test_a_reply_drawn_before_the_end_does_not_close_the_row():
    f = facts(
        messages=[msg("m1", 0)],
        launched=[work("tu1", 1, "m1")],
        ends=[end("tu1", 5, "m1")],
        replies=[reply("a-early", 2, "m1"), reply("a-late", 5.5, "m1")],
        drawn=[drawn("a-early", 3)],
    )
    row = SP.project(f, at(8))[0]
    assert (row.state, row.answer) == ("arrived", "a-late")


def test_when_several_replies_are_drawn_the_earliest_draw_names_the_answer():
    f = _two_replies(drawn=[drawn("a-first", 12), drawn("a-second", 9)])
    row = SP.project(f, at(9.5))[0]
    assert (row.state, row.answer, row.since) == ("closed", "a-second", at(9))


def test_row_text_is_built_only_for_the_rows_that_are_drawn(monkeypatch):
    f = facts(
        messages=[msg("gone", 0, "answered long ago"), msg("blank", 100, "  \n "), msg("live", 101, "still on it")],
        launched=[work("tu1", 1, "gone"), work("tu2", 100.5, "blank"), work("tu3", 101.5, "live")],
        ends=[end("tu1", 5, "gone")],
        replies=[reply("a1", 6, "gone")],
        drawn=[drawn("a1", 7)],
    )
    cuts = []
    real = SP._cut
    monkeypatch.setattr(SP, "_cut", lambda t: cuts.append(t) or real(t))
    rows = SP.project(f, at(120))
    assert [(r.message, r.text, r.state) for r in rows] == [("live", "still on it", "open")]
    assert "answered long ago" not in cuts                      # closed and past the answered line: no text built
    assert sorted(cuts) == ["  \n ", "still on it"]               # a blank message is judged by its text, as before: no row


def test_a_reply_with_no_uuid_is_not_drawn_and_does_not_raise():
    nameless = {"ts": at(4.2), "turn": "n1"}
    f = facts(messages=[msg("m1", 0)], launched=[work("tu1", 0.5, "m1", "bash")], ends=[end("tu1", 4, "n1")],
              replies=[nameless], drawn=[{"ts": at(10)}])        # a drawn line with no uuid too: None must not match
    assert [(r.state, r.answer) for r in SP.project(f, at(30))] == [("arrived", "")]
    assert [(r.state, r.answer) for r in SP.project(f, at(0) + SP.KEEP_OPEN + 1)] == [("closed", "")]


def test_a_row_carries_the_time_his_message_was_sent_whatever_state_it_is_in():
    """`since` is when the row entered its state (it moves with the work and the reply); `sent` is when he sent the message and never moves."""
    working = SP.project(CASE_1125, at(4.1))[0]
    assert (working.state, working.since, working.sent) == ("working", at(4), at(0))
    closed = SP.project(CASE_1125, at(49.5))[0]
    assert (closed.state, closed.since, closed.sent) == ("closed", at(49), at(0))
