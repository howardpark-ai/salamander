"""Live capture into the chat record (chatcapture.py): what each kind of line becomes, a transcript that grows in steps, a half-written line, a file
that is replaced or written over, a restart, the zone, and the loop (a failing tick does not end it). All texts and names are made up."""

from __future__ import annotations

import asyncio
import datetime
import json
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatcapture as CC
from sala_web import chatrecord as RC
from sala_web import chatturns as CT
from sala_web import transcript as TR

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
DAY = 86_400_000


def iso(ms: int) -> str:
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def human(uuid, text, ms):
    return {"type": "user", "uuid": uuid, "timestamp": iso(ms), "origin": {"kind": "human"}, "promptSource": "typed",
            "message": {"role": "user", "content": text}}


def peer(uuid, text, ms):
    return {"type": "user", "uuid": uuid, "timestamp": iso(ms), "isMeta": True, "origin": {"kind": "peer"},
            "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def hook_turn(uuid, text, ms):
    return {"type": "user", "uuid": uuid, "timestamp": iso(ms), "isMeta": True, "origin": {"kind": "system"},
            "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def reply(uuid, text, ms):
    return {"type": "assistant", "uuid": uuid, "timestamp": iso(ms),
            "message": {"role": "assistant", "model": "claude-x", "content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}}


def queued(uuid, text, sent_ms, delivery_id):
    return {"type": "attachment", "uuid": uuid, "timestamp": iso(sent_ms),
            "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": "peer"}, "isMeta": True, "delivery_id": delivery_id}}


def took(delivery_id, ms):
    return {"type": "queue-operation", "operation": "remove", "reason": "absorbed_mid_turn", "deliveryId": delivery_id, "timestamp": iso(ms)}


def put(path: Path, lines: list[dict], mode: str = "a") -> None:
    with open(path, mode) as f:
        f.write("".join(json.dumps(d) + "\n" for d in lines))


def watcher(root: Path) -> CC.Watcher:
    return CC.Watcher(root, now=lambda: NOW / 1000 + MIN / 1000)


def record(root: Path) -> list[dict]:
    return RC.events_between(root, "2000-01-01", "2100-01-01")


def ids(root: Path) -> list[str]:
    return [e["id"] for e in record(root)]


def test_each_kind_of_line_becomes_its_event():
    lines = [human("h1", "please look at the build", NOW),
             peer("p1", "Another Claude session sent a message:\nfrom: peer-one\nthe build is red", NOW + MIN),
             hook_turn("s1", "a hook wrote this", NOW + 2 * MIN),
             reply("r1", "on it", NOW + 3 * MIN),
             human("h2", "thanks", NOW + 4 * MIN)]
    got = CC.events_of(lines)
    assert [(e["kind"], e["id"], e["ts"]) for e in got] == [("prompt", "p:h1", NOW), ("inbox_in", "i:p1", NOW + MIN), ("delivery", "d:r1", NOW + 3 * MIN),
                                                            ("prompt", "p:h2", NOW + 4 * MIN)]
    assert (got[1]["src"], got[1]["frm"]) == ("session", "peer-one")       # where it came from is kept
    assert "the build is red" in got[1]["text"]


def test_a_queued_message_keeps_the_time_it_reached_the_session_and_the_time_it_was_sent(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    put(t, [took("dlv1", NOW + 5 * MIN), queued("q1", "a note from a peer", NOW + MIN, "dlv1")])     # a live arrival (a catch-up has no sent time)
    assert w.tick(t, ZONE) == 1
    (e,) = record(tmp_path)
    assert (e["id"], e["ts"], e["sent"]) == ("i:q1", NOW + 5 * MIN, NOW + MIN)


def test_a_line_with_no_distinct_sent_time_has_no_sent_field(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    put(t, [peer("p1", "hello", NOW)])
    assert w.tick(t, ZONE) == 1
    assert "sent" not in record(tmp_path)[0]


def test_a_transcript_that_grows_in_steps(tmp_path, monkeypatch):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [human("h0", "old prompt", NOW - 2 * DAY), peer("p0", "old note", NOW - DAY)])
    w = watcher(state)
    assert w.tick(t, ZONE) == 2                                   # the start: a catch-up over what is there
    assert w.tick(t, ZONE) == 0                                   # unchanged

    opened: list = []
    real_open = Path.open
    monkeypatch.setattr(Path, "open", lambda self, *a, **k: (opened.append(self), real_open(self, *a, **k))[1])
    assert w.tick(t, ZONE) == 0
    assert opened == []                                           # an unchanged file costs a stat and no open
    monkeypatch.undo()

    put(t, [peer("p1", "first news", NOW), reply("r1", "ok", NOW + MIN)])
    assert w.tick(t, ZONE) == 2                                   # the news and the reply to it
    put(t, [human("h1", "a question", NOW + 2 * MIN)])
    put(t, [peer("p2", "second news", NOW + 3 * MIN), peer("p3", "third news", NOW + 4 * MIN)])
    assert w.tick(t, ZONE) == 3
    assert sorted(ids(state)) == sorted(["i:p0", "p:h0", "i:p1", "d:r1", "p:h1", "i:p2", "i:p3"])
    assert w.tick(t, ZONE) == 0


def test_what_the_steps_wrote_equals_one_catch_up_over_the_whole_file(tmp_path):
    lines = [human("h1", "a", NOW), peer("p1", "b", NOW + MIN), reply("r1", "c", NOW + 2 * MIN), human("h2", "d", NOW + 3 * MIN),
             peer("p2", "e", NOW + 4 * MIN), hook_turn("s1", "f", NOW + 5 * MIN)]
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path / "steps")
    w.tick(t, ZONE)
    for d in lines:
        put(t, [d])
        w.tick(t, ZONE)
    watcher(tmp_path / "whole").tick(t, ZONE)
    strip = lambda evs: [(e["id"], e["kind"], e["ts"], e["text"]) for e in sorted(evs, key=lambda e: e["id"])]
    assert strip(record(tmp_path / "steps")) == strip(record(tmp_path / "whole")) != []


def test_a_half_written_line_waits_for_its_end(tmp_path):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [human("h1", "one", NOW)])
    w = watcher(state)
    w.tick(t, ZONE)
    whole = json.dumps(peer("p1", "two", NOW + MIN))
    with open(t, "a") as f:
        f.write(whole[:40])
    assert w.tick(t, ZONE) == 0
    with open(t, "a") as f:
        f.write(whole[40:])
    assert w.tick(t, ZONE) == 0                                   # complete as JSON but no newline yet: not read
    with open(t, "a") as f:
        f.write("\n")
    assert w.tick(t, ZONE) == 1
    assert "i:p1" in ids(state)


def test_a_restart_adds_nothing_and_loses_nothing(tmp_path):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [human("h1", "a", NOW), peer("p1", "b", NOW + MIN)])
    w = watcher(state)
    w.tick(t, ZONE)
    put(t, [peer("p2", "c", NOW + 2 * MIN)])                      # arrives while sala-web is down
    again = watcher(state)
    assert again.tick(t, ZONE) == 1
    assert sorted(ids(state)) == ["i:p1", "i:p2", "p:h1"]
    assert watcher(state).tick(t, ZONE) == 0


def test_a_file_that_is_replaced_or_cut_is_caught_up_not_double_written(tmp_path):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [human("h1", "a", NOW), peer("p1", "b", NOW + MIN), peer("p2", "c", NOW + 2 * MIN)])
    w = watcher(state)
    w.tick(t, ZONE)
    put(t, [peer("p9", "z", NOW + 9 * MIN)], "w")                 # written over with less
    assert w.tick(t, ZONE) == 1
    t.unlink()
    put(t, [peer("p8", "y", NOW + 8 * MIN), peer("p7", "x", NOW + 7 * MIN), human("h2", "w", NOW + 6 * MIN), peer("p6", "v", NOW + 5 * MIN)])   # a new inode, longer
    assert w.tick(t, ZONE) == 4
    assert sorted(ids(state)) == sorted(["p:h1", "i:p1", "i:p2", "i:p9", "i:p8", "i:p7", "p:h2", "i:p6"])


def test_a_file_written_over_in_place_at_the_same_size_or_more_is_caught_up(tmp_path):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [peer("p1", "aaaa", NOW), peer("p2", "bbbb", NOW + MIN)])
    w = watcher(state)
    w.tick(t, ZONE)
    with open(t, "r+") as f:                                      # same inode: the old bytes change and more come
        f.write("".join(json.dumps(d) + "\n" for d in [peer("q1", "cccc", NOW), peer("q2", "dddd", NOW + MIN), peer("q3", "eeee", NOW + 2 * MIN)]))
    assert w.tick(t, ZONE) == 3
    assert {"i:q1", "i:q2", "i:q3"} <= set(ids(state))


def test_more_new_bytes_than_the_read_cap_are_a_catch_up(tmp_path, monkeypatch):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [peer("p1", "a", NOW)])
    w = watcher(state)
    w.tick(t, ZONE)
    monkeypatch.setattr(CC, "READ_MAX", 10)
    put(t, [peer(f"n{i}", "x" * 20, NOW + (i + 1) * MIN) for i in range(5)])
    assert w.tick(t, ZONE) == 5


def test_a_missing_transcript_and_a_gone_session_do_nothing(tmp_path):
    w = watcher(tmp_path)
    assert w.tick(None, ZONE) == 0
    assert w.tick(tmp_path / "none.jsonl", ZONE) == 0
    assert RC.days(tmp_path) == []


def test_the_day_file_is_the_day_in_the_zone_given(tmp_path):
    late = int(datetime.datetime(2026, 10, 14, 23, 30, tzinfo=datetime.timezone.utc).timestamp() * 1000)    # 01:30 the next day in Berlin
    t = tmp_path / "t.jsonl"
    put(t, [peer("p1", "late", late)])
    CC.Watcher(tmp_path / "a", now=lambda: late / 1000 + 60).tick(t, ZONE)
    CC.Watcher(tmp_path / "b", now=lambda: late / 1000 + 60).tick(t, datetime.timezone.utc)
    assert RC.days(tmp_path / "a") == ["2026-10-15"]
    assert RC.days(tmp_path / "b") == ["2026-10-14"]


def test_a_cut_record_line_does_not_lose_the_next_capture(tmp_path):
    t = tmp_path / "t.jsonl"
    state = tmp_path / "state"
    put(t, [peer("p1", "a", NOW)])
    w = watcher(state)
    w.tick(t, ZONE)
    day = RC.day_of(NOW, ZONE)
    with open(state / RC.DIR_NAME / f"{day}.jsonl", "a") as f:
        f.write('{"id":"i:cut","kind":"inb')
    put(t, [peer("p2", "b", NOW + MIN)])
    assert w.tick(t, ZONE) == 1
    assert ids(state) == ["i:p1", "i:p2"]


class St:
    def __init__(self):
        self.shutting_down = threading.Event()


def test_the_loop_survives_a_failing_tick_and_writes_what_arrives(tmp_path, monkeypatch):
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "a", int(time.time() * 1000) - MIN)])
    calls = {"n": 0}

    def resolve(settings):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the registry could not be read")
        return t

    class Settings:
        sala_state_dir = tmp_path / "state"

    async def run():
        st = St()
        task = asyncio.create_task(CC.capture_loop(st, Settings, resolve, 0.02))
        for _ in range(200):
            await asyncio.sleep(0.02)
            if "p:h1" in ids(Settings.sala_state_dir):
                break
        put(t, [peer("p1", "news", int(time.time() * 1000))])
        for _ in range(200):
            await asyncio.sleep(0.02)
            if "i:p1" in ids(Settings.sala_state_dir):
                break
        st.shutting_down.set()
        await asyncio.wait_for(task, 2)

    asyncio.run(run())
    assert calls["n"] >= 2
    assert {"p:h1", "i:p1"} <= set(ids(tmp_path / "state"))


def test_no_read_route_imports_the_capture():
    src = Path(CC.__file__).parent
    users = sorted(p.name for p in src.glob("*.py") if p.name != "chatcapture.py" and ("import chatcapture" in p.read_text() or "chatcapture import" in p.read_text()))
    assert users == ["app.py"]


# ── a delivery for every reply ───────────────────────────────────────────────
def mark(*ids):
    return "<!-- addressed: " + ",".join(ids) + " -->"


def deliveries(root):
    return [e for e in record(root) if e["kind"] == "delivery"]


def test_a_marked_reply_is_a_delivery_of_the_known_ids_only(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    put(t, [peer("p1", "the build is red", NOW), peer("p2", "the deck is late", NOW + MIN),
            reply("r1", "Both looked at.\n\n" + mark("i:p1", "i:ghost", "i:p2"), NOW + 2 * MIN)])
    w.tick(t, ZONE)
    (d,) = deliveries(tmp_path)
    assert (d["id"], d["ts"], d["addresses"], d["text"]) == ("d:r1", NOW + 2 * MIN, ["i:p1", "i:p2"], "Both looked at.")
    assert [e["id"] for e in RC.unaddressed_inbox(record(tmp_path))] == []


def test_a_marker_naming_no_known_id_or_not_at_the_end_addresses_nothing(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    put(t, [peer("p1", "note", NOW), reply("r1", "Done " + mark("i:ghost"), NOW + MIN), reply("r2", mark("i:p1") + " and more", NOW + 2 * MIN),
            reply("r3", "no marker", NOW + 3 * MIN)])
    w.tick(t, ZONE)
    assert [(d["id"], d["to"], d["addresses"]) for d in deliveries(tmp_path)] == [("d:r1", "peer", []), ("d:r2", "peer", []), ("d:r3", "peer", [])]
    assert [e["id"] for e in RC.unaddressed_inbox(record(tmp_path))] == ["i:p1"]


def test_a_reply_that_is_not_final_writes_no_delivery(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    mid = reply("r1", "working\n" + mark("i:p1"), NOW + MIN)
    mid["message"]["stop_reason"] = "tool_use"
    put(t, [peer("p1", "note", NOW), mid])
    w.tick(t, ZONE)
    assert deliveries(tmp_path) == []


def test_a_known_id_from_an_earlier_tick_counts(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    put(t, [peer("p1", "note", NOW)])
    w.tick(t, ZONE)
    put(t, [reply("r1", "ok " + "\n" + mark("i:p1"), NOW + MIN)])
    w.tick(t, ZONE)
    assert [d["addresses"] for d in deliveries(tmp_path)] == [["i:p1"]]


def test_a_catch_up_after_the_steps_does_not_double_write_a_delivery(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path)
    w.tick(t, ZONE)
    put(t, [peer("p1", "note", NOW), reply("r1", "ok\n" + mark("i:p1"), NOW + MIN)])
    w.tick(t, ZONE)
    before = record(tmp_path)
    again = watcher(tmp_path)                       # a restart: its first tick is a catch-up over the whole file
    assert again.tick(t, ZONE) == 0
    assert record(tmp_path) == before and len(deliveries(tmp_path)) == 1


def test_the_catch_up_alone_writes_the_delivery(tmp_path):
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "hello", NOW), peer("p1", "note", NOW + MIN), reply("r1", "ok\n" + mark("i:p1", "i:ghost"), NOW + 2 * MIN)], "w")
    watcher(tmp_path).tick(t, ZONE)
    (d,) = deliveries(tmp_path)
    assert (d["id"], d["addresses"]) == ("d:r1", ["i:p1"])


def test_a_long_reply_keeps_its_marker_at_the_end(tmp_path):
    long = "word " * (CT.TEXT_MAX // 5 + 100)
    (d,) = [e for e in CC.events_of([human("h1", "hi", NOW - MIN), reply("r1", long + mark("i:p1"), NOW)]) if e["kind"] == "delivery"]
    assert d["addresses"] == ["i:p1"]


def run(tmp_path, lines):
    t = tmp_path / "t.jsonl"
    put(t, lines, "w")
    watcher(tmp_path).tick(t, ZONE)
    return t


def test_a_reply_to_a_peer_with_a_marker_does_not_clear_an_open_prompt(tmp_path):
    run(tmp_path, [human("h1", "first", NOW), reply("r1", "done", NOW + MIN), peer("p1", "note", NOW + 2 * MIN),
                   reply("r2", "noted\n" + mark("i:p1"), NOW + 3 * MIN), human("h2", "second", NOW + 4 * MIN)])
    got = {d["id"]: d for d in deliveries(tmp_path)}
    assert (got["d:r1"]["to"], got["d:r2"]["to"], got["d:r2"]["addresses"]) == ("human", "peer", ["i:p1"])
    assert [e["id"] for e in RC.unfulfilled_prompts(record(tmp_path))] == ["p:h2"]


def test_a_reply_to_a_person_clears_the_prompt_with_no_marker(tmp_path):
    run(tmp_path, [human("h1", "first", NOW), reply("r1", "plain answer", NOW + MIN)])
    (d,) = deliveries(tmp_path)
    assert (d["to"], d["addresses"]) == ("human", [])
    assert RC.unfulfilled_prompts(record(tmp_path)) == []


def test_a_reply_to_a_person_with_a_marker_clears_the_prompt_and_records_the_ids(tmp_path):
    run(tmp_path, [human("h1", "first", NOW), peer("p1", "note", NOW + MIN), reply("r1", "both\n" + mark("i:p1"), NOW + 2 * MIN)])
    (d,) = deliveries(tmp_path)
    assert (d["to"], d["addresses"]) == ("human", ["i:p1"])
    assert RC.unfulfilled_prompts(record(tmp_path)) == [] and RC.unaddressed_inbox(record(tmp_path)) == []


def test_the_backfill_and_the_live_capture_write_the_same_events(tmp_path):
    lines = [human("h1", "first", NOW), reply("r1", "plain", NOW + MIN), peer("p1", "note", NOW + 2 * MIN), peer("p2", "other note", NOW + 3 * MIN),
             reply("r2", "noted\n" + mark("i:p1", "i:ghost"), NOW + 4 * MIN), human("h2", "second", NOW + 5 * MIN), peer("p3", "late", NOW + 6 * MIN),
             reply("r3", "all\n" + mark("i:p2", "i:p3"), NOW + 7 * MIN)]
    t = tmp_path / "t.jsonl"
    put(t, lines, "w")
    (tmp_path / "live").mkdir()
    (tmp_path / "late").mkdir()
    w = watcher(tmp_path / "live")
    w.tick(t, ZONE)
    live = [e for e in record(tmp_path / "live") if e["kind"] == "delivery"]
    assert len(live) == 3
    back = [e for e in RC.backfill(t, [], NOW + MIN) if e["kind"] == "delivery"]
    assert sorted(back, key=lambda e: e["id"]) == sorted(live, key=lambda e: e["id"])
    # either writer first: the second one adds none
    RC.append(tmp_path / "late", RC.backfill(t, [], NOW + MIN), ZONE)
    watcher(tmp_path / "late").tick(t, ZONE)
    byid = lambda evs: sorted((e for e in evs if e["kind"] == "delivery"), key=lambda e: e["id"])      # noqa: E731
    assert byid(record(tmp_path / "late")) == byid(live)


def test_the_steps_and_the_catch_up_agree_on_who_a_reply_answers(tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(tmp_path / "steps")
    (tmp_path / "steps").mkdir()
    w.tick(t, ZONE)
    for batch in ([human("h1", "first", NOW)], [reply("r1", "plain", NOW + MIN), peer("p1", "note", NOW + 2 * MIN)], [reply("r2", "noted\n" + mark("i:p1"), NOW + 3 * MIN)]):
        put(t, batch)
        w.tick(t, ZONE)
    assert [(d["id"], d["to"]) for d in deliveries(tmp_path / "steps")] == [("d:r1", "human"), ("d:r2", "peer")]
