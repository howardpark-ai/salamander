"""The computed panel's states (`stripproject.project`, `stripsource.shape`, made-up facts, times in seconds): received (open), working, deliver-now, answer-ready,
delivered (the row is gone), and the two fields a ready row carries (`reply_head`, `due_handoff`).

Held here:
  - every transition of the row in order, and the same facts asked at each moment;
  - deliver-now vs answer-ready: the chat's last message is a drawn answer (held) or his message, a pre-answer or none (free); his next message frees a held reply;
  - delivered only when the chat-rendered log (`drawn`) says the reply was drawn: a reply written, a notice landed, a day passed, a different uuid drawn, a draw
    dated after `now` and a void reply close nothing; the row has no ARRIVED_KEEP and an answer-ready row does not age by his message;
  - `reply_head`: ASCII and Korean text, 60 whole, 61 cut, a word boundary, a character boundary, NFC, one line, none before a reply;
  - `due_handoff` at 23 h 59 m 59 s and at 24 h 00 m 00 s of the reply's age, counted from the reply (not from the row's last change), never on deliver-now;
  - the shape the page gets, and the page's state map knows both new states.

Korean text is built from character codes. All names are invented."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pytest

from sala_web import stripproject as SP
from sala_web import stripsource as SSRC

T0 = 1_792_000_000.0
DAY = 24 * 3600.0
STATIC = Path(__file__).resolve().parent.parent / "src" / "sala_web" / "static"


def at(sec: float) -> float:
    return T0 + sec


def msg(id_, sec, text="row A", **kw):
    return {"id": id_, "ts": at(sec), "text": text, **kw}


def work(id_, sec, turn, kind="agent"):
    return {"id": id_, "ts": at(sec), "turn": turn, "kind": kind}


def end(id_, sec, turn, status="done"):
    return {"id": id_, "ts": at(sec), "turn": turn, "status": status}


def reply(uuid, sec, turn, text=None, **kw):
    return {"uuid": uuid, "ts": at(sec), "turn": turn, **({} if text is None else {"text": text}), **kw}


def drawn(uuid, sec):
    return {"uuid": uuid, "ts": at(sec)}


def facts(**kw):
    base = {"messages": [], "launched": [], "ends": [], "replies": [], "drawn": [], "session": {"state": "alive"}}
    base.update(kw)
    return base


def one(**kw):
    """His message at 0, an agent launched at 1, its notice at 5 (turn n1), the digesting reply written at 6, nothing drawn."""
    base = dict(messages=[msg("m1", 0)], launched=[work("ag1", 1, "m1")], ends=[end("ag1", 5, "n1")], replies=[reply("r1", 6, "n1", "Found the slow test.")])
    base.update(kw)
    return facts(**base)


def held(**kw):
    """`one`, with an answer to an older ask written at 5.5 and drawn at 5.6: the chat's last message is a drawn answer, so r1 is held."""
    base = dict(messages=[msg("m0", -10, "older ask"), msg("m1", 0)], replies=[reply("old", 5.5, "h0", "Older answer."), reply("r1", 6, "n1", "Found the slow test.")],
                drawn=[drawn("old", 5.6)])
    base.update(kw)
    return one(**base)


def states(f, sec):
    return [(r.state, r.why) for r in SP.project(f, at(sec))]


# ---------- the transitions ----------

def test_a_row_goes_received_working_deliver_now_and_is_gone_when_drawn():
    f = one(drawn=[drawn("r1", 40)])
    assert states(f, 0.5) == []                          # asked, nothing launched yet: no row
    assert states(f, 2) == [("open", "")]                # received
    assert states(f, 5.5) == [("working", "")]           # the notice landed, no reply yet
    assert states(f, 6) == [("deliver-now", "")]         # the reply is written and the chat is free to draw it
    assert states(f, 39.9) == [("deliver-now", "")]
    assert states(f, 40) == []                           # delivered: gone at once, no answered line
    assert states(f, 41) == [] and states(f, 100) == []


def test_a_held_reply_is_answer_ready_and_his_next_message_frees_it():
    f = held(messages=[msg("m0", -10, "older ask"), msg("m1", 0), msg("m2", 8, "and another thing")])
    assert states(f, 7) == [("answer-ready", "")]        # the last chat message is a drawn answer
    assert states(f, 8) == [("deliver-now", "")]         # his message opens the gate: the reply draws in its place
    f["drawn"].append(drawn("r1", 9))
    assert states(f, 9) == []


def test_the_chat_is_free_when_the_last_message_is_a_drawn_pre_answer_or_his_or_none():
    only_his = one()
    assert states(only_his, 7) == [("deliver-now", "")]
    pre = one(replies=[reply("hand", 3, "m1", "On it."), reply("r1", 6, "n1", "Found it.")], drawn=[drawn("hand", 3.1)])     # written while his row was open
    assert states(pre, 7) == [("deliver-now", "")]
    ans = held()
    assert states(ans, 7) == [("answer-ready", "")]
    sala_tap = held(messages=[msg("m0", -10, "older ask"), msg("m1", 0), msg("tap", 5.9, "tap text", sala=True)])
    assert states(sala_tap, 7) == [("answer-ready", "")]     # a line sala sent is not his message: it does not open the gate


def test_a_ready_row_carries_the_reply_and_the_time_it_was_written():
    [row] = SP.project(held(), at(7))
    assert (row.state, row.answer, row.since, row.reply_head) == ("answer-ready", "r1", at(6), "Found the slow test.")


def test_a_message_with_no_reply_has_no_reply_head():
    for sec in (2, 5.5):
        [row] = SP.project(one(), at(sec))
        assert row.reply_head == "" and row.due_handoff is False


# ---------- delivered follows the chat-rendered log only ----------

def test_a_reply_is_delivered_only_when_the_log_says_it_was_drawn():
    for sec in (6.5, 600, 7 * 3600):
        assert states(one(), sec) == [("deliver-now", "")]                                  # written, never drawn: no ARRIVED_KEEP, no closing
        assert states(held(), sec) == [("answer-ready", "")]
    assert states(one(drawn=[drawn("other", 7)]), 60) == [("deliver-now", "")]              # another uuid drawn
    assert states(one(drawn=[drawn("r1", 90)]), 60) == [("deliver-now", "")]                # drawn after `now`: not known yet
    assert states(one(drawn=[{"ts": at(7)}]), 60) == [("deliver-now", "")]                  # a log line with no uuid
    assert states(one(drawn=[drawn("r1", 90)]), 90) == []
    assert states(held(drawn=[drawn("old", 5.6), drawn("r1", 100)]), 100) == []
    assert states(held(), 6 * 3600) == [("answer-ready", "")]                               # a held reply stays, whatever the transcript says


def test_a_void_reply_or_one_of_another_turn_delivers_nothing():
    f = one(replies=[reply("r1", 6, "n1", "Found it."), reply("x", 6.5, "n1", "Also this.")], drawn=[drawn("x", 8)])
    assert states(f, 9) == []                   # a later reply of the digesting turn, drawn: the turn is answered
    f = one(replies=[reply("r1", 6, "n1", "Found it."), reply("z", 6.5, "n9", "Elsewhere.")], drawn=[drawn("z", 8)])
    assert states(f, 9) == [("answer-ready", "")]      # another turn's drawn answer is the chat's last message: r1 is held, and not delivered by it
    f = one(replies=[reply("r1", 6, "n1", "", void=True)])
    assert states(f, 9) == []                   # nothing to draw: no row, as before


def test_an_answer_ready_row_does_not_age_by_his_message_but_a_deliver_now_row_does():
    f = held()
    assert states(f, 3 * DAY) == [("answer-ready", "")]
    free = one()
    assert states(free, 7) == [("deliver-now", "")]
    assert states(free, DAY + 10) == [("closed", "aged")]
    assert states(free, DAY + SP.ANSWERED_KEEP + 10) == []


def test_the_gate_finds_an_open_row_exactly_as_open_at_does():
    f = facts(
        messages=[msg("m1", 0), msg("m2", 10, "second"), msg("m3", 20, "  "), msg("tap", 12, "sala line", sala=True), msg("m4", 30, "never ends")],
        launched=[work("a", 1, "m1"), work("b", 11, "m2"), work("c", 12, "m2", "bash"), work("d", 21, "m3"), work("e", 31, "m4")],
        ends=[end("a", 5, "n1"), end("b", 15, "n2"), end("c", 18, "n2"), end("d", 25, "n3"), end("zz", 3, "n9"), end("e", 20, "n5")],
    )
    messages = SP._earliest(f["messages"], "id")
    launched = SP._earliest(f["launched"], "id")
    ends = SP._earliest([e for e in f["ends"] if e["id"] in launched and e["ts"] >= launched[e["id"]]["ts"]], "id")
    owners = SP.owner_texts(messages.values())
    work_of: dict = {}
    for w in launched.values():
        if SP.counts_as_work(w, owners):
            work_of.setdefault(w["turn"], []).append(w)
    is_open = SP.open_at(f)
    grid = [x + d for x in (0, 1, 5, 10, 11, 12, 15, 18, 20, 21, 25, 30, 31, DAY, DAY + 10, DAY + 31) for d in (-0.001, 0, 0.001)]
    for t in grid:
        assert SP._open_before(messages, work_of, ends, at(t), "alive") == is_open(at(t)), t
    assert SP._open_before(messages, work_of, ends, at(2), "dead") is False and SP._open_before(messages, work_of, ends, at(2), "asleep") is False


# ---------- reply_head ----------

def head(text):
    [row] = SP.project(one(replies=[reply("r1", 6, "n1", text)]), at(7))
    return row.reply_head


def test_a_short_reply_is_whole_and_a_61_character_one_is_cut():
    ascii60 = "a" * 60
    assert head(ascii60) == ascii60
    cut = head("b" * 61)
    assert cut == "b" * 60 + SP.ELLIPSIS
    assert head("word " * 20).endswith(SP.ELLIPSIS) and len(head("word " * 20)) <= 61


def test_a_cut_at_a_word_leaves_whole_words_and_a_long_word_is_cut_at_the_character():
    text = " ".join(["alpha"] * 30)
    out = head(text)
    assert out == " ".join(["alpha"] * 10) + SP.ELLIPSIS             # the 60th character is mid-word: back to the last space
    assert head("x" * 20 + " " + "y" * 80) == "x" * 20 + " " + "y" * 39 + SP.ELLIPSIS      # the only space leaves fewer than 30: cut at the character
    assert head(("alpha " * 10).rstrip() + " " + "z" * 70).startswith("alpha alpha")


def test_korean_replies_are_cut_by_character():
    syl = [chr(0xAC00 + i * 7) for i in range(12)]
    short = "".join(syl)
    assert head(short) == short
    run = "".join(chr(0xAC00 + i) for i in range(70))
    assert head(run) == run[:60] + SP.ELLIPSIS
    words = " ".join("".join(chr(0xAC00 + (i * 5 + j)) for j in range(4)) for i in range(30))     # four-syllable words with spaces
    out = head(words)
    assert out.endswith(SP.ELLIPSIS) and len(out) <= 61 and out[:-1] == out[:-1].rstrip()
    assert out[:-1] in words and words[len(out) - 1] == " "              # whole words, cut at a space


def test_the_head_is_nfc_one_line_and_never_splits_a_combining_mark():
    decomposed = "e" + chr(0x301)
    assert head(decomposed + " ok") == chr(0xE9) + " ok"
    assert head("first line\n\n  second\tline") == "first line second line"
    mark = "a" * 59 + decomposed + "tail" * 5                      # the mark would sit at the 60th character
    out = head(mark)
    assert unicodedata.is_normalized("NFC", out) and out == "a" * 59 + chr(0xE9) + SP.ELLIPSIS
    pair = "a" * 59 + "q" + chr(0x301)                              # no precomposed form: the mark stays with its letter
    assert head(pair + "tail" * 5) == pair + SP.ELLIPSIS


def test_a_reply_with_no_text_fact_has_an_empty_head():
    [row] = SP.project(one(replies=[reply("r1", 6, "n1")]), at(7))
    assert (row.state, row.reply_head) == ("deliver-now", "")


# ---------- due_handoff ----------

def test_due_handoff_is_false_at_23h59m59s_and_true_at_24h():
    f = held()
    assert [r.due_handoff for r in SP.project(f, at(6 + DAY - 1))] == [False]
    assert [(r.state, r.due_handoff) for r in SP.project(f, at(6 + DAY))] == [("answer-ready", True)]
    assert [r.due_handoff for r in SP.project(f, at(6 + DAY + 3600))] == [True]
    assert [r.due_handoff for r in SP.project(f, at(7))] == [False]


def test_the_hold_age_counts_from_the_reply_not_from_the_rows_last_change():
    g = held()
    first = SP.project(g, at(6 + DAY - 1))[0]
    later = SP.project(g, at(6 + DAY))[0]
    assert first.since == later.since == at(6) and (first.due_handoff, later.due_handoff) == (False, True)       # the row's `since` is the reply's time


def test_a_deliver_now_row_is_never_due_a_handoff():
    assert [r.due_handoff for r in SP.project(one(), at(6 + DAY - 1))] == [False]
    assert [(r.state, r.due_handoff) for r in SP.project(one(), at(20 * 3600))] == [("deliver-now", False)]


# ---------- the shape the page gets ----------

def test_the_shape_carries_the_new_fields_only_when_set():
    [ready] = [SSRC.shape(r) for r in SP.project(held(), at(7))]
    assert ready == {"text": "row A", "state": "answer-ready", "why": "", "at": int(at(6)), "sent": int(at(0)), "reply_head": "Found the slow test.",
                     "answer": ready["answer"]}      # the held reply's uuid: what a press names (test_chat_press.py)
    assert ready["answer"]
    [due] = [SSRC.shape(r) for r in SP.project(held(), at(6 + DAY))]
    assert due["due_handoff"] is True and due["state"] == "answer-ready"
    [working] = [SSRC.shape(r) for r in SP.project(one(), at(5.5))]
    assert "reply_head" not in working and "due_handoff" not in working
    closed = [SP.Row(f"c{i}", "c", "closed", "", float(i)) for i in range(10)]
    live = [SP.Row("l1", "l", "answer-ready", "", 1.0), SP.Row("l2", "l", "deliver-now", "", 2.0)]
    assert {"l1", "l2"} <= {r.message for r in SSRC.cap(closed + live)}                      # both are live rows: kept before closed ones


def test_the_page_maps_both_new_states_to_their_look():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    line = next(x for x in js.splitlines() if x.startswith("const BACK_COMPUTED"))
    assert '"deliver-now": "arrived"' in line and '"answer-ready": "held"' in line      # held: the "Reply ready" pill, the reply's words, a press on the oldest
    assert 'BACK_COMPUTED[m.state] || "working"' in js                # an unknown state still draws, as Working


@pytest.mark.parametrize("sec", [0.5, 2, 5.5, 6, 7, 3600, 6 + DAY])
def test_project_is_the_same_twice(sec):
    f = held()
    assert SP.project(f, at(sec)) == SP.project(f, at(sec))
