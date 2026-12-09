"""A row that is still running but whose own turn already answered in a drawn reply says so (`replied`), and nothing else about it changes (`stripproject.project`,
`stripsource`, made-up facts, times in seconds).

Held here:
  - message at 0, a background agent launched at 1, a hand-off reply written at 2 and drawn at 3: the row is open (and working once the notice lands) with
    `replied` from the draw on, never before; it closes only on the digesting reply, as before, and the row is gone at the draw of the digesting reply;
  - `replied` is not set by a reply that is not drawn, a void one, one written before the message, or one of another turn;
  - the states, the closing time and the gate's facts (`open_at`, `digests`) are the same with or without the flag's reply drawn;
  - a delivered row is gone at its draw (no answered line);
  - the row the strip source returns carries `replied: true` only when it is set.

All names are invented."""

from __future__ import annotations

import copy

from sala_web import stripproject as SP
from sala_web import stripsource as SSRC

T0 = 1_792_000_000.0


def at(sec: float) -> float:
    return T0 + sec


def msg(id_, sec, text="row A", **kw):
    return {"id": id_, "ts": at(sec), "text": text, **kw}


def work(id_, sec, turn, kind="agent"):
    return {"id": id_, "ts": at(sec), "turn": turn, "kind": kind}


def end(id_, sec, turn, status="done"):
    return {"id": id_, "ts": at(sec), "turn": turn, "status": status}


def reply(uuid, sec, turn, **kw):
    return {"uuid": uuid, "ts": at(sec), "turn": turn, **kw}


def drawn(uuid, sec):
    return {"uuid": uuid, "ts": at(sec)}


def facts(**kw):
    base = {"messages": [], "launched": [], "ends": [], "replies": [], "drawn": [], "session": {"state": "alive"}}
    base.update(kw)
    return base


def one(**kw):
    """One message, one agent, a hand-off reply written at 2 and drawn at 3, the end notice at 100 (turn n1), the digesting reply written at 120 and drawn at 125."""
    base = dict(
        messages=[msg("m1", 0)],
        launched=[work("ag1", 1, "m1")],
        ends=[end("ag1", 100, "n1")],
        replies=[reply("r1", 2, "m1"), reply("r2", 120, "n1")],
        drawn=[drawn("r1", 3), drawn("r2", 125)],
    )
    base.update(kw)
    return facts(**base)


def state_flag(f, sec):
    return [(r.state, r.why, r.replied) for r in SP.project(f, at(sec))]


def test_the_row_stays_open_and_then_working_and_says_replied_from_the_draw():
    f = one()
    assert state_flag(f, 2.5) == [("open", "", False)]         # written, not drawn yet
    assert state_flag(f, 3) == [("open", "", True)]            # drawn: the same state, with the flag
    assert state_flag(f, 99) == [("open", "", True)]
    assert state_flag(f, 110) == [("working", "", True)]       # the notice landed, the digesting turn has not replied
    assert state_flag(f, 122) == [("deliver-now", "", False)]      # written, not drawn: the flag is for open and working only
    assert state_flag(f, 125) == []                                # drawn: delivered, the row is gone at once


def test_the_flag_is_not_set_by_a_reply_not_drawn_void_early_or_of_another_turn():
    for replies, drawn_ in [
        ([reply("r1", 2, "m1")], []),                                       # not drawn
        ([reply("r1", 2, "m1", void=True)], [drawn("r1", 3)]),              # void
        ([reply("r1", -5, "m1")], [drawn("r1", 3)]),                        # written before his message
        ([reply("r1", 2, "t9")], [drawn("r1", 3)]),                         # another turn's
        ([{"uuid": "r1", "ts": at(2), "turn": "m1"}], [{"uuid": "x", "ts": at(3)}]),   # another uuid drawn
    ]:
        f = one(ends=[], replies=replies, drawn=drawn_)
        assert state_flag(f, 10) == [("open", "", False)], replies


def test_the_flag_changes_no_state_and_no_closing_time():
    on, off = one(), one(replies=[reply("r2", 120, "n1")], drawn=[drawn("r2", 125)])
    for sec in (1.5, 2.5, 3, 50, 99, 100, 110, 119, 121, 122, 124, 125, 140, 184, 186, 400):
        assert [(r.state, r.why, r.answer, r.since) for r in SP.project(on, at(sec))] == [(r.state, r.why, r.answer, r.since) for r in SP.project(off, at(sec))]
    for f in (on, off):
        assert SP.project(f, at(125)) == [] and SP.project(f, at(184)) == []


def test_the_gate_reads_the_same_facts_with_or_without_the_flag():
    on, off = one(), one(replies=[reply("r2", 120, "n1")], drawn=[drawn("r2", 125)])
    assert SP.digests(on, at(130)) == SP.digests(off, at(130)) == {"n1": at(100)}
    for sec in (1.5, 2.5, 3.5, 50, 99, 100, 125):
        assert SP.open_at(on)(at(sec)) == SP.open_at(off)(at(sec)) == (sec < 100)


def test_a_delivered_row_is_gone_at_the_draw_not_a_minute_later():
    f = one(ends=[end("ag1", 5, "n1")], replies=[reply("r2", 6, "n1")], drawn=[drawn("r2", 10)])
    assert [r.state for r in SP.project(f, at(9.9))] == ["deliver-now"]
    assert SP.project(f, at(10)) == [] and SP.project(f, at(10 + 59)) == []


def test_a_working_row_with_a_reply_still_waits_for_the_digesting_reply():
    f = one(ends=[end("ag1", 100, "n1")], replies=[reply("r1", 2, "m1")], drawn=[drawn("r1", 3)])
    for sec in (3, 100, 3600):
        assert [r.state for r in SP.project(f, at(sec))] == [("open" if sec < 100 else "working")]


def test_the_source_row_carries_replied_only_when_set():
    on = SSRC.shape(SP.project(one(), at(50))[0])
    off = SSRC.shape(SP.project(one(replies=[], drawn=[]), at(50))[0])
    assert on["replied"] is True and on["state"] == "open"
    assert "replied" not in off
    f = copy.deepcopy(one())
    assert SSRC.shape(SP.project(f, at(122))[0]).get("replied") is None          # the digesting reply is written: a ready row, no flag
    assert SP.project(f, at(125)) == []
