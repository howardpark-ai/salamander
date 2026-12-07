"""The answer gate of readyauto.pick: a ready row is sent by sala only while answers are not piling up in the chat.

The rule (the owner's pick): the gate is OPEN when the chat's last message is his, or is a pre-answer, or the row is urgent. Otherwise it is closed and
the row stays a ready row for his own tap. A last message of unknown class (no record) leaves it open: an answer is never lost. Held here:

  - the table of the rule: his message last, a pre-answer last, an answer last (closed), an answer last with no record (open), urgent by the line's mark,
    urgent by the item's ask-by within the hour (and not: a later one, another kind of wait, a mark with no reason);
  - the class of a reply is the record of ITS turn: the first record at or after the reply, never the one before, and never one of a later turn;
  - `chatturns.last_message` finds the newest message the chat shows (a hidden turn and a background notice show nothing, sala's own tap is not his);
  - `pick` sends the oldest row the gate lets through, leaves a closed row unmarked (it goes when the gate opens), and is as before with no gate;
  - the writer's label (`label_of`) is a seam that overrides the facts when it answers.

All names are invented."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sala_web import chatturns as CT
from sala_web import readyauto as RA
from sala_web import replyclass as RC

OWNER = "Rowan"
SID = "11111111-2222-3333-4444-555555555555"
T0 = 1_792_000_000          # epoch seconds of the first message


def iso(sec: int) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(sec, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


_n = [0]


def _id() -> str:
    _n[0] += 1
    return f"u-{_n[0]}"


def human(text, sec):
    return {"type": "user", "uuid": _id(), "timestamp": iso(sec), "origin": {"kind": "human"}, "promptSource": "typed", "message": {"role": "user", "content": text}}


def peer(text, sec):
    return {"type": "user", "uuid": _id(), "timestamp": iso(sec), "isMeta": True, "origin": {"kind": "peer"},
            "message": {"role": "user", "content": [{"type": "text", "text": "Another Claude session sent a message:\nfrom: other-session\n" + text}]}}


def task(sec):
    return {"type": "user", "uuid": _id(), "timestamp": iso(sec), "origin": {"kind": "task-notification"},
            "message": {"role": "user", "content": "<task-notification>done</task-notification>"}}


def reply(text, sec):
    return {"type": "assistant", "uuid": _id(), "timestamp": iso(sec),
            "message": {"role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}


def last_of(lines, ignore=None):
    return CT.last_message(CT.build_turns(lines), OWNER, ignore)


def record(sec, cls, folder: Path, session=SID):
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{session}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"v": 1, "session": session, "at": sec, "open_lines": 1 if cls == "pre-answer" else 0, "background": 0, "class": cls}) + "\n")


def item_doc(item_id, wait, expected_by):
    return {"sessions": {"chat": {"items": [{"id": item_id, "wait": wait, **({"expected_by": expected_by} if expected_by is not None else {})}]}}}


ROW = {"text": "why the login fails", "at": T0 - 100, "ready": T0 - 50}
NOW = T0 + 100


def gate(lines, folder, row=ROW, board=None):
    return RA.gate_open(last_of(lines), SID, row, board or {}, NOW, OWNER, folder)


# ── the table of the rule ──────────────────────────────────────────────────────────────────────

def test_his_message_last_opens(tmp_path):
    record(T0 + 5, "answer", tmp_path)   # an older answer's record changes nothing: the last message is his
    assert gate([human("a question", T0), reply("an answer", T0 + 4), human("and another", T0 + 50)], tmp_path) is True


def test_pre_answer_last_opens(tmp_path):
    record(T0 + 5, "pre-answer", tmp_path)
    assert gate([human("a question", T0), reply("I will look into it", T0 + 4)], tmp_path) is True


def test_answer_last_closes(tmp_path):
    record(T0 + 5, "answer", tmp_path)
    assert gate([human("a question", T0), reply("the answer", T0 + 4)], tmp_path) is False


def test_no_record_is_unknown_and_open(tmp_path):
    assert gate([human("a question", T0), reply("the answer", T0 + 4)], tmp_path) is True
    record(T0 - 30, "answer", tmp_path)   # a record from before the reply is another turn's
    assert gate([human("a question", T0), reply("the answer", T0 + 4)], tmp_path) is True
    assert gate([human("a question", T0), reply("the answer", T0 + 4)], tmp_path / "nowhere") is True


def test_the_record_is_of_the_replys_own_turn(tmp_path):
    record(T0 + 5, "answer", tmp_path)
    record(T0 + 65, "pre-answer", tmp_path)   # the next turn's record, written after that turn began: not this reply's
    lines = [human("q1", T0), reply("a1", T0 + 4), peer("hidden work", T0 + 30), reply("quiet note", T0 + 60)]
    assert last_of(lines)["until"] == (T0 + 30) * 1000 and gate(lines, tmp_path) is False
    folder2 = tmp_path / "two"
    record(T0 + 400, "answer", folder2)       # minutes beyond the window: not this reply's, so its class is unknown (open)
    assert gate([human("q", T0), reply("a", T0 + 4)], folder2) is True


def test_urgent_mark_opens(tmp_path):
    record(T0 + 5, "answer", tmp_path)
    lines = [human("q", T0), reply("a", T0 + 4)]
    for text in ("[for Rowan] urgent: the payment is due at 15:00", "\n[for Rowan] URGENT: sala stopped answering\nmore"):
        assert gate(lines, tmp_path, {**ROW, "text": text}) is True
    for text in ("[for Rowan] urgent:", "[for Rowan] urgent: ab", "urgent: no mark", "[for Nobody] urgent: xyz", "[for ] urgent: xyz", "[for Rowan, Nobody] urgent: xyz", "[for Rowan] not urgent: reason here", "a line, [for Rowan] urgent: later"):
        assert gate(lines, tmp_path, {**ROW, "text": text}) is False


@pytest.mark.parametrize("wait,by_offset,open_", [
    ("needs", 1800, True),         # a decision wanted within the half hour
    ("needs", 3600, True),         # at the hour
    ("needs", -600, True),         # already past
    ("due", 600, True),            # a due date
    ("needs", 3601, False),        # a minute and a second too far
    ("needs", 86400, False),
    ("after", 600, False),         # not a decision wait
    ("hold", -100, False),
    ("needs", None, False),        # no date: none invented
])
def test_ask_by_within_the_hour_opens(tmp_path, wait, by_offset, open_):
    record(T0 + 5, "answer", tmp_path)
    row = {**ROW, "item": {"id": "demo#7", "url": "/items/7"}}
    board = item_doc("demo#7", wait, None if by_offset is None else NOW + by_offset)
    assert gate([human("q", T0), reply("a", T0 + 4)], tmp_path, row, board) is open_


def test_ask_by_is_the_rows_own_item(tmp_path):
    record(T0 + 5, "answer", tmp_path)
    lines = [human("q", T0), reply("a", T0 + 4)]
    board = item_doc("demo#7", "needs", NOW + 60)
    assert gate(lines, tmp_path, {**ROW, "item": {"id": "demo#8"}}, board) is False
    assert gate(lines, tmp_path, ROW, board) is False   # a row that names no item
    assert gate(lines, tmp_path, {**ROW, "item": {"id": "demo#7"}}, "not a doc") is False


def test_the_writers_label_overrides_the_facts(tmp_path, monkeypatch):
    record(T0 + 5, "pre-answer", tmp_path)
    lines = [human("q", T0), reply("a", T0 + 4)]
    assert RA.label_of(object()) is None   # no writer's label yet: the facts decide
    assert gate(lines, tmp_path) is True
    monkeypatch.setattr(RA, "label_of", lambda turn: "answer")
    assert gate(lines, tmp_path) is False
    monkeypatch.setattr(RA, "label_of", lambda turn: "pre-answer")
    record(T0 + 5, "answer", tmp_path / "x")
    assert gate(lines, tmp_path / "x") is True
    monkeypatch.setattr(RA, "label_of", lambda turn: "nonsense")   # not a class: the facts decide
    assert gate(lines, tmp_path / "x") is False


def test_nothing_in_the_chat_is_unknown_and_open(tmp_path):
    assert RA.gate_open(None, SID, ROW, {}, NOW, OWNER, tmp_path) is True


# ── the newest message the chat shows ───────────────────────────────────────────────────────────

def test_last_message_cases():
    assert last_of([]) is None
    got = last_of([human("typed", T0)])
    assert got["by"] == "human" and got["ts"] == T0 * 1000
    got = last_of([human("q", T0), reply("a", T0 + 4)])
    assert got["by"] == "reply" and got["ts"] == (T0 + 4) * 1000 and got["until"] is None
    got = last_of([human("q", T0), reply("a", T0 + 4), human("again", T0 + 9)])
    assert got["by"] == "human" and got["ts"] == (T0 + 9) * 1000
    # something else's turn, final reply not marked for him: hidden, so the answer before it is still last
    got = last_of([human("q", T0), reply("a", T0 + 4), peer("work", T0 + 8), reply("quiet", T0 + 9)])
    assert got["by"] == "reply" and got["ts"] == (T0 + 4) * 1000 and got["until"] == (T0 + 8) * 1000
    # marked for him: it shows
    got = last_of([human("q", T0), reply("a", T0 + 4), peer("work", T0 + 8), reply("[for Rowan] the result", T0 + 9)])
    assert got["ts"] == (T0 + 9) * 1000 and got["by"] == "reply"
    # a mark with nothing after it shows nothing
    assert last_of([peer("work", T0), reply("[for Rowan]", T0 + 1)]) is None
    # a background task's notice shows nothing
    got = last_of([human("q", T0), reply("a", T0 + 4), task(T0 + 8), reply("[for Rowan] noted", T0 + 9)])
    assert got["ts"] == (T0 + 4) * 1000
    # he speaks into a turn something else started: it is his
    got = last_of([peer("work", T0), human("and this", T0 + 2), reply("done", T0 + 5)])
    assert got["by"] == "reply" and got["ts"] == (T0 + 5) * 1000


def test_sala_own_tap_is_not_his_message():
    tap = "[ready-tap] 10:00 ready · the line\nSala sent this ready row itself; the owner did not tap it."
    own = "[ready-tap] 10:00 ready · the line\nThe owner tapped this ready row."
    ignore = lambda text: text.startswith("[ready-tap]") and "Sala sent this ready row itself" in text
    lines = [human("q", T0), reply("a", T0 + 4), human(tap, T0 + 10)]
    got = last_of(lines, ignore)
    assert got["by"] == "reply" and got["ts"] == (T0 + 4) * 1000     # passed over: the answer before it is last
    assert last_of(lines)["by"] == "human"                           # without the rule it would be taken as his
    assert last_of([human("q", T0), reply("a", T0 + 4), human(own, T0 + 10)], ignore)["by"] == "human"   # his own tap is his
    assert last_of(lines + [reply("the tap's answer", T0 + 14)], ignore)["ts"] == (T0 + 14) * 1000


def test_last_message_of_reads_the_end_of_a_transcript(tmp_path):
    p = tmp_path / "t.jsonl"
    filler = [human("old " * 50, T0 - 5000 + i) for i in range(5)]
    p.write_text("\n".join(json.dumps(d) for d in filler + [human("q", T0), reply("a", T0 + 4)]) + "\n", encoding="utf-8")
    got = CT.last_message_of(p, OWNER)
    assert got["by"] == "reply" and got["ts"] == (T0 + 4) * 1000
    assert CT.last_message_of(tmp_path / "missing.jsonl", OWNER) is None
    p.write_text("not json\n", encoding="utf-8")
    assert CT.last_message_of(p, OWNER) is None


# ── pick ───────────────────────────────────────────────────────────────────────────────────────

def marker(tmp_path):
    m = RA.Marker(tmp_path / "m.json", clock=lambda: 1000)
    m.since()
    return m


def rows():
    return [{"text": "older row", "at": 1, "ready": 1500}, {"text": "[for Rowan] urgent: money due at noon", "at": 2, "ready": 1600}]


def test_pick_without_a_gate_is_as_before(tmp_path):
    row, done = RA.pick(rows(), marker(tmp_path), set(), False)
    assert row["text"] == "older row" and done == []


def test_pick_closed_gate_sends_nothing_and_marks_nothing(tmp_path):
    m = marker(tmp_path)
    row, done = RA.pick(rows()[:1], m, set(), False, lambda r: False)
    assert row is None and done == [] and not m.has(RA.row_key(rows()[0]))
    row, _ = RA.pick(rows()[:1], m, set(), False, lambda r: True)    # the gate opens: the same row goes
    assert row["text"] == "older row"


def test_pick_sends_the_oldest_row_the_gate_lets_through(tmp_path):
    row, _ = RA.pick(rows(), marker(tmp_path), set(), False, lambda r: RA.urgent_mark(r["text"], OWNER))
    assert row["text"].startswith("[for Rowan] urgent")
    row, _ = RA.pick(rows(), marker(tmp_path), set(), False, lambda r: True)
    assert row["text"] == "older row"


def test_pick_closed_gate_still_marks_rows_the_owner_tapped(tmp_path):
    r = rows()[0]
    row, done = RA.pick([r], marker(tmp_path), {(r["text"], r["at"])}, False, lambda x: False)
    assert row is None and done == [RA.row_key(r)]


def test_pick_waiting_turn_blocks_even_an_open_gate(tmp_path):
    row, _ = RA.pick(rows(), marker(tmp_path), set(), True, lambda r: True)
    assert row is None


# ── the record reader's new lookup ────────────────────────────────────────────────────────────────

def test_first_at_or_after(tmp_path):
    for sec, cls in ((100, "answer"), (200, "pre-answer"), (300, "answer")):
        record(sec, cls, tmp_path, "s1")
    assert RC.first_at_or_after("s1", 100, 0, tmp_path)["at"] == 100        # at the time counts
    assert RC.first_at_or_after("s1", 101, 99, tmp_path)["at"] == 200
    assert RC.first_at_or_after("s1", 101, 98, tmp_path) is None            # the window ends before it
    assert RC.first_at_or_after("s1", 301, 1000, tmp_path) is None
    assert RC.first_at_or_after("nope", 0, 1000, tmp_path) is None
