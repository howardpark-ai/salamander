"""The urgent mark of readyauto.py, and the chat's last message (chatturns.last_message), the input of the one hold decision (deliveryqueue.decide; its
rule table is in test_delivery_queue.py). Held here:

  - the urgent mark: `[for <owner>] urgent: <reason>` on the first line, a reason of 3 or more non-space characters, the owner's own name only;
  - `chatturns.last_message` finds the newest message the chat shows (a hidden turn and a background notice show nothing, sala's own tap is not his);
  - the record reader's `first_at_or_after`.

All names are invented."""

from __future__ import annotations

import json
from pathlib import Path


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


def test_urgent_mark():
    for text in ("[for Rowan] urgent: the payment is due at 15:00", "\n[for Rowan] URGENT: sala stopped answering\nmore"):
        assert RA.urgent_mark(text, OWNER) is True
    for text in ("[for Rowan] urgent:", "[for Rowan] urgent: ab", "urgent: no mark", "[for Nobody] urgent: xyz", "[for ] urgent: xyz", "[for Rowan, Nobody] urgent: xyz", "[for Rowan] not urgent: reason here", "a line, [for Rowan] urgent: later"):
        assert RA.urgent_mark(text, OWNER) is False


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


# ── the record reader's new lookup ────────────────────────────────────────────────────────────────

def test_first_at_or_after(tmp_path):
    for sec, cls in ((100, "answer"), (200, "pre-answer"), (300, "answer")):
        record(sec, cls, tmp_path, "s1")
    assert RC.first_at_or_after("s1", 100, 0, tmp_path)["at"] == 100        # at the time counts
    assert RC.first_at_or_after("s1", 101, 99, tmp_path)["at"] == 200
    assert RC.first_at_or_after("s1", 101, 98, tmp_path) is None            # the window ends before it
    assert RC.first_at_or_after("s1", 301, 1000, tmp_path) is None
    assert RC.first_at_or_after("nope", 0, 1000, tmp_path) is None
