"""The chat record (chatrecord.py): append, idempotent ids, one lock for two writers, a file for each day, what is still owed computed from the
events, the backfill from a transcript and the delivered log, and the replay text. All texts and names are made up."""

from __future__ import annotations

import datetime
import json
import shutil
import threading
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatrecord as RC

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
DAY = 86_400_000


def at(minutes: int) -> int:
    return NOW + minutes * MIN


def ev(kind: str, ident: str, minutes: int, text: str = "", **extra) -> dict:
    return RC.event(kind, ident, at(minutes), text, **extra)


def iso(ms: int) -> str:
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def test_append_reads_back_in_order(tmp_path):
    got = [ev("prompt", "p:a", 0, "first"), ev("delivery", "d:a", 1, "answer", to="p:a")]
    assert RC.append(tmp_path, got, ZONE) == 2
    day = RC.day_of(at(0), ZONE)
    assert [e["id"] for e in RC.events(tmp_path, day)] == ["p:a", "d:a"]
    assert RC.events(tmp_path, day)[1]["to"] == "p:a"
    assert (tmp_path / RC.DIR_NAME / f"{day}.jsonl").stat().st_mode & 0o777 == 0o600


def test_same_id_is_a_no_op(tmp_path):
    e = ev("prompt", "p:a", 0, "first")
    assert RC.append(tmp_path, [e], ZONE) == 1
    assert RC.append(tmp_path, [e, dict(e, text="changed")], ZONE) == 0
    assert RC.append(tmp_path, [ev("prompt", "p:b", 1), ev("prompt", "p:b", 1)], ZONE) == 1
    assert [x["id"] for x in RC.events(tmp_path, RC.day_of(at(0), ZONE))] == ["p:a", "p:b"]
    assert RC.events(tmp_path, RC.day_of(at(0), ZONE))[0]["text"] == "first"


def test_bad_events_are_refused_before_anything_is_written(tmp_path):
    with pytest.raises(ValueError):
        RC.append(tmp_path, [ev("prompt", "p:a", 0), {"kind": "nope", "id": "x", "ts": at(0)}], ZONE)
    with pytest.raises(ValueError):
        RC.event("prompt", "has space", at(0))
    with pytest.raises(ValueError):
        RC.event("prompt", "p:a", 0)
    assert RC.days(tmp_path) == []


def test_two_writers_lose_and_double_nothing(tmp_path):
    def writer(start: int) -> None:
        for i in range(start, start + 40):
            RC.append(tmp_path, [ev("inbox_in", f"i:{i}", i % 5)], ZONE)

    threads = [threading.Thread(target=writer, args=(s,)) for s in (0, 20)]   # ids 20..39 are written by both
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    ids = [e["id"] for e in RC.events(tmp_path, RC.day_of(at(0), ZONE))]
    assert sorted(ids) == sorted(f"i:{i}" for i in range(60))


def test_a_day_is_a_file_and_rollover_starts_the_next(tmp_path):
    last = datetime.datetime(2026, 10, 14, 23, 59, 30, tzinfo=ZONE)
    ms = int(last.timestamp() * 1000)
    RC.append(tmp_path, [RC.event("prompt", "p:a", ms), RC.event("prompt", "p:b", ms + 60_000)], ZONE)
    assert RC.days(tmp_path) == ["2026-10-14", "2026-10-15"]
    assert [e["id"] for e in RC.events(tmp_path, "2026-10-14")] == ["p:a"]
    assert [e["id"] for e in RC.events(tmp_path, "2026-10-15")] == ["p:b"]
    assert [e["id"] for e in RC.events_between(tmp_path, "2026-10-14", "2026-10-15")] == ["p:a", "p:b"]
    assert [e["id"] for e in RC.events_between(tmp_path, "2026-10-15", "2026-10-20")] == ["p:b"]
    assert RC.events(tmp_path, "2026-10-16") == []
    with pytest.raises(ValueError):
        RC.events(tmp_path, "../x")


def test_a_cut_line_is_skipped(tmp_path):
    RC.append(tmp_path, [ev("prompt", "p:a", 0)], ZONE)
    path = tmp_path / RC.DIR_NAME / f"{RC.day_of(at(0), ZONE)}.jsonl"
    with open(path, "a") as f:
        f.write('{"id":"p:b","kind":"pro')
    assert [e["id"] for e in RC.events(tmp_path, RC.day_of(at(0), ZONE))] == ["p:a"]


def test_the_append_after_a_cut_line_is_not_lost(tmp_path):
    RC.append(tmp_path, [ev("prompt", "p:a", 0)], ZONE)
    day = RC.day_of(at(0), ZONE)
    path = tmp_path / RC.DIR_NAME / f"{day}.jsonl"
    with open(path, "a") as f:
        f.write('{"id":"p:cut","kind":"pro')          # a write cut short: no newline at the end
    assert RC.append(tmp_path, [ev("inbox_in", "i:b", 1), ev("prompt", "p:c", 2)], ZONE) == 2
    assert [e["id"] for e in RC.events(tmp_path, day)] == ["p:a", "i:b", "p:c"]
    assert RC.append(tmp_path, [ev("prompt", "p:d", 3)], ZONE) == 1          # a whole last line gets no extra blank line
    assert path.read_text().count("\n\n") == 0


def test_unfulfilled_prompts_are_those_after_the_last_delivery():
    log = [ev("prompt", "p:1", 0), ev("delivery", "d:1", 5), ev("prompt", "p:2", 6), ev("prompt", "p:3", 7), ev("seen", "s:d:1", 8, ref="d:1")]
    assert [e["id"] for e in RC.unfulfilled_prompts(log)] == ["p:2", "p:3"]
    assert [e["id"] for e in RC.unfulfilled_prompts(log + [ev("delivery", "d:2", 9)])] == []
    assert RC.unfulfilled_prompts([]) == []
    # a seen event is no delivery, and the order of the list does not matter
    assert [e["id"] for e in RC.unfulfilled_prompts([ev("seen", "s:x", 3), ev("prompt", "p:1", 0)])] == ["p:1"]
    assert [e["id"] for e in RC.unfulfilled_prompts(list(reversed(log)))] == ["p:2", "p:3"]
    # at one instant the prompt comes before the delivery
    assert RC.unfulfilled_prompts([ev("delivery", "d:1", 0), ev("prompt", "p:1", 0)]) == []


def test_unaddressed_inbox_is_what_no_delivery_lists():
    log = [ev("inbox_in", "i:1", 0), ev("inbox_in", "i:2", 1), ev("inbox_in", "i:3", 2),
           ev("delivery", "d:1", 5, addresses=["i:1", "i:3"]), ev("delivery", "d:2", 6)]
    assert [e["id"] for e in RC.unaddressed_inbox(log)] == ["i:2"]
    assert RC.unaddressed_inbox([]) == []


def human(uuid, text, ms):
    return {"type": "user", "uuid": uuid, "timestamp": iso(ms), "origin": {"kind": "human"}, "promptSource": "typed",
            "message": {"role": "user", "content": text}}


def peer(uuid, text, ms):
    return {"type": "user", "uuid": uuid, "timestamp": iso(ms), "isMeta": True, "origin": {"kind": "peer"},
            "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def reply(uuid, text, ms):
    return {"type": "assistant", "uuid": uuid, "timestamp": iso(ms),
            "message": {"role": "assistant", "model": "model-x", "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}}


def rendered_line(uuid, kind, ms):
    when = datetime.datetime.fromtimestamp(ms / 1000, ZONE).isoformat(timespec="seconds")
    return "\t".join((when, "chat-test", uuid, kind, "0" * 12, "text")) + "\n"


@pytest.fixture
def sources(tmp_path):
    """A transcript with: an old prompt (eight days back), a prompt answered, a peer message answered (with a marker) and drawn, a peer message not
    answered, a peer message answered with no marker (never drawn), a prompt not yet answered. And a delivered log that drew some of them."""
    lines = [
        human("u-old", "an old prompt", at(-8 * 24 * 60)), reply("a-old", "old answer", at(-8 * 24 * 60 + 1)),
        human("u-1", "first prompt", at(0)), reply("a-1", "first answer", at(1)),
        peer("n-1", "[from: pal] sample note", at(10)), reply("a-n1", "note answer\n<!-- addressed: i:n-1 -->", at(11)),
        peer("n-2", "[from: pal] second note", at(20)),
        peer("n-3", "[from: pal] third note", at(30)), reply("a-n3", "held answer", at(31)),
        human("u-2", "second prompt", at(40)),
    ]
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("".join(json.dumps(d) + "\n" for d in lines))
    log = tmp_path / "chat-rendered.log"
    log.write_text("".join([rendered_line("u-1", "user", at(0) + 1000), rendered_line("a-1", "assistant", at(1) + 2000),
                            rendered_line("a-n1", "assistant", at(11) + 3000), rendered_line("zz-unknown", "assistant", at(12)),
                            "row:1:abcd\tbroken line\n"]))
    return transcript, [tmp_path / "chat-rendered.log.1", log]


def test_backfill_drops_the_empty_body_reply_of_a_peer_turn_and_keeps_the_others(tmp_path):
    """A reply of a turn the person did not start that is only the label and the footer notes has no delivery event (chatkeep.is_void); one with words, one
    of a turn he started, and one that answers an inbox item keep theirs."""
    foot = "Write-up: Wrote the plan.\nBoard:\n- ops#4: no change, reason"
    lines = [
        human("u-1", "first prompt", at(0)), reply("a-1", "[answer]\n\n" + foot, at(1)),
        peer("n-1", "[from: pal] sample note", at(10)), reply("a-n1", "[answer]\n\n" + foot, at(11)),
        peer("n-2", "[from: pal] second note", at(20)), reply("a-n2", "[answer]\nDone.\n\n" + foot, at(21)),
        peer("n-3", "[from: pal] third note", at(30)), reply("a-n3", "[answer]\n\n" + foot + "\n<!-- addressed: i:n-3 -->", at(31)),
    ]
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("".join(json.dumps(d) + "\n" for d in lines))
    got = {e["id"]: e for e in RC.backfill(transcript, [], NOW + DAY) if e["kind"] == "delivery"}
    assert sorted(got) == ["d:a-1", "d:a-n2", "d:a-n3"]
    assert got["d:a-1"]["to"] == "human" and got["d:a-n3"]["addresses"] == ["i:n-3"]


def test_backfill_builds_events_from_the_sources_and_writes_nothing(tmp_path, sources):
    transcript, logs = sources
    got = RC.backfill(transcript, logs, NOW + DAY)
    ids = {e["id"]: e for e in got}
    assert "p:u-old" not in ids and "d:a-old" not in ids                      # outside the seven days
    assert {k for k in ids if k.startswith("p:")} == {"p:u-1", "p:u-2"}
    assert {k for k in ids if k.startswith("i:")} == {"i:n-1", "i:n-2", "i:n-3"}
    assert (ids["d:a-1"]["to"], ids["d:a-1"]["addresses"]) == ("human", [])
    assert (ids["d:a-n1"]["to"], ids["d:a-n1"]["addresses"], ids["d:a-n1"]["text"]) == ("peer", ["i:n-1"], "note answer")
    assert (ids["d:a-n3"]["to"], ids["d:a-n3"]["addresses"]) == ("peer", [])  # every reply is a delivery, drawn or not
    assert ids["s:p:u-1"]["ref"] == "p:u-1" and ids["s:d:a-1"]["ref"] == "d:a-1" and "s:d:a-n1" in ids
    assert not any(k.startswith("s:") and "unknown" in k for k in ids)
    assert [e["ts"] for e in got] == sorted(e["ts"] for e in got)
    assert RC.days(tmp_path) == []                                              # nothing was written
    assert [e["id"] for e in RC.unfulfilled_prompts(got)] == ["p:u-2"]
    assert [e["id"] for e in RC.unaddressed_inbox(got)] == ["i:n-2", "i:n-3"]
    assert "d:a-n1" in ids and "d:a-n3" in ids


def test_backfill_written_twice_adds_nothing(tmp_path, sources):
    transcript, logs = sources
    got = RC.backfill(transcript, logs, NOW + DAY)
    assert RC.append(tmp_path, got, ZONE) == len(got) > 0
    assert RC.append(tmp_path, RC.backfill(transcript, logs, NOW + DAY), ZONE) == 0
    stored = RC.events_between(tmp_path, "0000-00-00", "9999-99-99")
    assert sorted(e["id"] for e in stored) == sorted(e["id"] for e in got)


def test_backfill_with_no_transcript_or_log_is_empty(tmp_path):
    assert RC.backfill(tmp_path / "none.jsonl", [tmp_path / "none.log"], NOW) == []
    (tmp_path / "empty.jsonl").write_text("")
    assert RC.backfill(tmp_path / "empty.jsonl", [], NOW) == []


def test_replay_text_lists_the_day_and_what_is_owed(tmp_path):
    got = [ev("prompt", "p:a", 0, "a question\nover two lines"), ev("inbox_in", "i:a", 1, "a note"), ev("delivery", "d:a", 2, "x" * 100, to="p:a")]
    RC.append(tmp_path, got, ZONE)
    out = RC.replay(RC.events(tmp_path, RC.day_of(at(0), ZONE)), ZONE)
    lines = out.split("\n")
    assert lines[0].endswith("a question over two lines") and "prompt" in lines[0] and "p:a" in lines[0]
    assert lines[2].endswith("x" * 60) and not lines[2].endswith("x" * 61)
    assert lines[-1] == "3 events; 0 unfulfilled prompts; 1 unaddressed inbox items"


def test_the_command_replays_a_day_and_backfills_dry_by_default(tmp_path, sources, capsys, monkeypatch):
    transcript, logs = sources
    monkeypatch.setenv("TZ", "Europe/Berlin")
    monkeypatch.setenv("SALA_TZ", "Europe/Berlin")
    root = tmp_path / "state"
    assert RC.main(["--root", str(root), "replay", "2026-10-14"]) == 0
    assert capsys.readouterr().out.strip() == "0 events; 0 unfulfilled prompts; 0 unaddressed inbox items"
    assert RC.main(["--root", str(root), "replay", "bad"]) == 2
    root.mkdir(exist_ok=True)
    shutil.copy(logs[1], root / "chat-rendered.log")
    assert RC.main(["--root", str(root), "backfill", "--transcript", str(transcript)], now_ms=NOW + DAY) == 0
    assert "second prompt" in capsys.readouterr().out
    assert RC.days(root) == []                                                  # dry by default
    assert RC.main(["--root", str(root), "backfill", "--transcript", str(transcript), "--write"], now_ms=NOW + DAY) == 0
    assert "wrote " in capsys.readouterr().out and RC.days(root)
    assert RC.main(["--root", str(root), "replay", RC.day_of(at(0), ZONE)]) == 0
    assert "second prompt" in capsys.readouterr().out


# ── pending ──────────────────────────────────────────────────────────────────
def test_pending_lists_the_unaddressed_items_oldest_first_with_the_text_capped(tmp_path):
    long = "x" * (RC.PENDING_TEXT_MAX + 5)
    RC.append(tmp_path, [ev("inbox_in", "i:b", 5, "second", src="session", frm="pal"), ev("inbox_in", "i:a", 1, "first", src="board", frm="desk"),
                         ev("inbox_in", "i:c", 9, long, src="task", frm=""), ev("inbox_in", "i:done", 2, "answered"),
                         ev("delivery", "d:1", 10, addresses=["i:done"])], ZONE)
    got = RC.pending(tmp_path, at(20), zone=ZONE)
    assert [i["id"] for i in got] == ["i:a", "i:b", "i:c"]
    assert got[0] == {"id": "i:a", "ts": at(1), "age_s": 19 * 60, "src": "board", "frm": "desk", "text": "first", "truncated": False}
    assert got[2]["text"] == "x" * RC.PENDING_TEXT_MAX and got[2]["truncated"] is True
    assert got[1]["truncated"] is False


def test_pending_keeps_to_the_days_asked_for(tmp_path):
    RC.append(tmp_path, [RC.event("inbox_in", "i:old", NOW - 8 * DAY, "old"), RC.event("inbox_in", "i:new", NOW - DAY, "new")], ZONE)
    assert [i["id"] for i in RC.pending(tmp_path, NOW, zone=ZONE)] == ["i:new"]
    assert [i["id"] for i in RC.pending(tmp_path, NOW, days=10, zone=ZONE)] == ["i:old", "i:new"]
    assert RC.pending(tmp_path / "none", NOW) == []


def test_the_pending_verb_prints_json(tmp_path, capsys):
    RC.append(tmp_path, [ev("inbox_in", "i:a", 1, "first", src="board", frm="desk")], ZONE)
    assert RC.main(["--root", str(tmp_path), "pending", "--now", str(at(2))]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["now_ms"] == at(2) and [i["id"] for i in out["items"]] == ["i:a"] and out["items"][0]["age_s"] == 60


@pytest.mark.parametrize("args", [["--days", "0"], ["--days", "-3"], ["--days", "3651"], ["--now", "-1"]])
def test_the_pending_verb_refuses_a_range_it_cannot_use_in_one_line_and_exit_2(tmp_path, capsys, args):
    assert RC.main(["--root", str(tmp_path), "pending", *args]) == 2
    cap = capsys.readouterr()
    assert cap.out == "" and len(cap.err.strip().splitlines()) == 1 and cap.err.startswith("pending: ")


def test_the_pending_verb_takes_now_zero_and_the_edges_of_days_as_given(tmp_path, capsys):
    assert RC.main(["--root", str(tmp_path), "pending", "--now", "0", "--days", "3650"], now_ms=at(2)) == 0
    assert json.loads(capsys.readouterr().out)["now_ms"] == 0
    assert RC.main(["--root", str(tmp_path), "pending", "--days", "1"], now_ms=at(2)) == 0
    assert json.loads(capsys.readouterr().out)["now_ms"] == at(2)


def test_the_transcript_id_of_an_event_id_does_not_assume_a_prefix_length():
    assert RC.uuid_of("p:abc") == "abc" and RC.uuid_of("abc") == "abc" and RC.uuid_of("i:a:b") == "a:b"


# ── parse_addressed ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, want", [
    ("Done.\n<!-- addressed: i:u1 -->", ["i:u1"]),
    ("Done.\n<!-- addressed: i:u1,i:u2 -->  \n\n", ["i:u1", "i:u2"]),
    ("Done. <!--addressed:i:a-1 , i:b.2-->", ["i:a-1", "i:b.2"]),
    ("<!-- addressed: i:u1,i:u1 -->", ["i:u1"]),
    ("<!-- addressed: i:u1 --> and then more words", []),
    ("<!-- addressed: i:u1 -->\nmore", []),
    ("<!-- addressed: i:u1 --> <!-- note -->", []),
    ("Done.\n<!-- addressed: -->", []),
    ("Done.\n<!-- addressed: u1 -->", []),
    ("Done.\n<!-- addressed: i:u1,u2 -->", []),
    ("Done.\n<!-- addressed: i:u1", []),
    ("Done.", []),
    ("", []),
])
def test_parse_addressed_reads_only_a_well_formed_marker_at_the_end(text, want):
    assert RC.parse_addressed(text) == want


# ── backfill keeps sent as the live capture does ─────────────────────────────
def test_backfill_keeps_a_distinct_sent_time(tmp_path):
    q = {"type": "attachment", "uuid": "q1", "timestamp": iso(at(1)),
         "attachment": {"type": "queued_command", "prompt": "a note", "origin": {"kind": "peer"}, "isMeta": True, "delivery_id": "dlv"}}
    took = {"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "deliveryId": "dlv", "timestamp": iso(at(5))}
    t = tmp_path / "t.jsonl"
    t.write_text("".join(json.dumps(d) + "\n" for d in [took, q, peer("n-1", "[from: pal] plain note", at(6))]))
    got = {e["id"]: e for e in RC.backfill(t, [], NOW + DAY)}
    assert (got["i:q1"]["ts"], got["i:q1"]["sent"]) == (at(5), at(1))
    assert "sent" not in got["i:n-1"]


# ── what answers a prompt does not depend on the inbox ───────────────────────
def test_a_reply_to_a_peer_does_not_clear_an_open_prompt_whatever_its_marker():
    log = [ev("prompt", "p:1", 0), ev("delivery", "d:1", 5, to="peer", addresses=["i:1"]), ev("delivery", "d:2", 6, to="peer", addresses=[])]
    assert [e["id"] for e in RC.unfulfilled_prompts(log)] == ["p:1"]


def test_a_reply_to_the_person_clears_the_prompt_with_or_without_a_marker():
    assert RC.unfulfilled_prompts([ev("prompt", "p:1", 0), ev("delivery", "d:1", 5, to="human", addresses=[])]) == []
    assert RC.unfulfilled_prompts([ev("prompt", "p:1", 0), ev("delivery", "d:1", 5, to="human", addresses=["i:1"])]) == []


def test_a_delivery_with_no_to_still_clears_as_the_earlier_writer_meant_it():
    assert RC.unfulfilled_prompts([ev("prompt", "p:1", 0), ev("delivery", "d:1", 5)]) == []
    assert RC.unfulfilled_prompts([ev("prompt", "p:1", 0), ev("delivery", "d:1", 5, to="p:1")]) == []


def test_the_reply_event_is_one_shape_with_or_without_a_marker():
    plain = RC.delivery_event(reply("a1", "Done.", at(1)), "human")
    marked = RC.delivery_event(reply("a2", "Done.\n<!-- addressed: i:x,i:y -->", at(2)), "peer", {"i:x"})
    assert (plain["to"], plain["addresses"], plain["text"]) == ("human", [], "Done.")
    assert (marked["to"], marked["addresses"], marked["text"]) == ("peer", ["i:x"], "Done.")
    assert RC.delivery_event(reply("a3", "x", at(3)), "peer")["id"] == "d:a3"


def test_a_sent_time_is_found_for_the_events_of_a_line_whatever_its_id_looks_like(tmp_path):
    q = {"type": "attachment", "uuid": "xy", "timestamp": iso(at(1)),
         "attachment": {"type": "queued_command", "prompt": "a note", "origin": {"kind": "peer"}, "isMeta": True, "delivery_id": "dlv"}}
    took = {"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "deliveryId": "dlv", "timestamp": iso(at(5))}
    t = tmp_path / "t.jsonl"
    t.write_text("".join(json.dumps(d) + "\n" for d in [took, q]))
    got = {e["id"]: e for e in RC.backfill(t, [], NOW + DAY)}
    assert got["i:xy"]["sent"] == at(1)
