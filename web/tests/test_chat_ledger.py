"""The request ledger (chatledger.py): a row for each request the person makes, opened when sala first learns of it and closed only by what sala sees itself
(a reply addressed to the person drawn in the chat, a click, the linked board item done). The panel does not read the ledger yet; these tests hold the store and
its writers. Inputs have the shape of the real chat record and transcript; every text and name is made up. Each test writes under its own tmp_path."""

from __future__ import annotations

import datetime
import os
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatcapture as CC
from sala_web import chatledger as LG
from sala_web import chatrecord as RC
from sala_web import chatrendered as CR
from sala_web import outbox as OB
from test_chat_capture import human, peer, put, reply

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
SESSION = "chat-x"


@pytest.fixture(autouse=True)
def _session(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)


def rec(root: Path, *events: dict) -> None:
    RC.append(root, list(events), ZONE)


def prompt(uuid: str, ms: int, text: str = "a made up request") -> dict:
    return RC.event("prompt", "p:" + uuid, ms, text)


def inbox(uuid: str, ms: int, src: str = "session", text: str = "a made up note") -> dict:
    return RC.event("inbox_in", "i:" + uuid, ms, text, src=src, frm="peer-one")


def delivery(uuid: str, ms: int, to: str = "human", addresses: tuple = ()) -> dict:
    return RC.event("delivery", "d:" + uuid, ms, "a made up reply", to=to, addresses=list(addresses))


def drawn(root: Path, uuid: str, ms: int) -> None:
    CR.record(root, SESSION, [{"id": uuid, "kind": "assistant", "text": "a made up reply"}], ZONE, now=ms / 1000)


def state(root: Path, at: int = NOW + 60 * MIN) -> dict:
    return {r["id"]: (r["state"], r["why"]) for r in LG.rows(root, at, zone=ZONE)}


def opened(root: Path, *prompts: dict, at: int | None = None) -> int:
    return LG.open_from_record(root, list(prompts), SESSION, ZONE, at or max(p["ts"] for p in prompts))


def watcher(root: Path) -> CC.Watcher:
    return CC.Watcher(root, now=lambda: NOW / 1000 + 30 * 60)


# ── opening ──────────────────────────────────────────────────────────────────────────────────────────────

def test_a_message_typed_in_the_web_chat_opens_a_row_at_once(tmp_path):
    assert LG.open_web(tmp_path, "ab12", "a made up request", NOW, SESSION, ZONE) == 1
    (row,) = LG.rows(tmp_path, NOW, zone=ZONE)
    assert (row["id"], row["src"], row["state"], row["ts"]) == ("o:ab12", "web", "open", NOW)


def test_a_click_turn_and_a_shell_command_open_nothing(tmp_path):
    assert LG.open_web(tmp_path, "ab12", "! ls", NOW, SESSION, ZONE) == 0
    assert opened(tmp_path, prompt("u1", NOW, "! ls")) == 0
    assert LG.rows(tmp_path, NOW, zone=ZONE) == []


def test_a_tap_on_a_ready_row_opens_no_row_and_a_normal_prompt_still_does(tmp_path):
    tap = OB.READY_TAP + " 09:05 KST ready \u00b7 research on the cache\nThe owner tapped this ready row."
    assert LG.open_web(tmp_path, "ab12", tap, NOW, SESSION, ZONE) == 0
    assert opened(tmp_path, prompt("u1", NOW, tap)) == 0
    assert LG.rows(tmp_path, NOW, zone=ZONE) == []
    assert opened(tmp_path, prompt("u2", NOW + MIN, "a made up request")) == 1


def test_a_prompt_met_by_capture_opens_a_row_at_the_time_it_reached_the_session(tmp_path):
    assert opened(tmp_path, prompt("u1", NOW + MIN)) == 1
    (row,) = LG.rows(tmp_path, NOW + MIN, zone=ZONE)
    assert (row["id"], row["src"], row["ts"]) == ("p:u1", "terminal", NOW + MIN)


def test_one_request_is_one_row_when_capture_meets_what_the_outbox_opened(tmp_path):
    LG.open_web(tmp_path, "ab12", "a made up request", NOW, SESSION, ZONE)
    opened(tmp_path, prompt("u1", NOW + 20_000))
    (row,) = LG.rows(tmp_path, NOW + MIN, zone=ZONE)
    assert row["id"] == "p:u1" and row["aliases"] == ["o:ab12"] and row["ts"] == NOW and row["src"] == "web"      # the earlier time stays


def test_two_web_messages_with_the_same_words_take_one_line_each(tmp_path):
    LG.open_web(tmp_path, "aa", "same words", NOW, SESSION, ZONE)
    LG.open_web(tmp_path, "bb", "same words", NOW + MIN, SESSION, ZONE)
    opened(tmp_path, prompt("u1", NOW + 10_000, "same words"), prompt("u2", NOW + MIN + 10_000, "same words"))
    assert [(r["id"], r["aliases"]) for r in LG.rows(tmp_path, NOW + 2 * MIN, zone=ZONE)] == [("p:u1", ["o:aa"]), ("p:u2", ["o:bb"])]


def test_a_peer_message_opens_no_row_the_way_the_panel_makes_none(tmp_path):
    assert opened(tmp_path, inbox("i1", NOW), inbox("i2", NOW, src="board")) == 0
    assert LG.rows(tmp_path, NOW, zone=ZONE) == []


def test_an_inbox_kind_listed_for_rows_opens_one_and_a_reply_that_addresses_it_closes_it(tmp_path, monkeypatch):
    monkeypatch.setattr(LG, "OPEN_INBOX_SRC", ("session",))
    rec(tmp_path, inbox("i1", NOW), delivery("r1", NOW + MIN, addresses=("i:i1",)))
    opened(tmp_path, inbox("i1", NOW))
    assert state(tmp_path) == {"i:i1": ("open", "")}
    drawn(tmp_path, "r1", NOW + 2 * MIN)
    assert LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE) == 1
    assert state(tmp_path) == {"i:i1": ("closed", "rendered")}


def test_a_repeated_append_writes_nothing(tmp_path):
    e = LG.event("open", "p:u1", NOW, src="terminal", session=SESSION)
    assert LG.append(tmp_path, [e, e], ZONE) == 1
    assert LG.append(tmp_path, [e], ZONE) == 0
    c = LG.event("close", "p:u1", NOW + MIN, why="click")
    assert LG.append(tmp_path, [c], ZONE) == 1 and LG.append(tmp_path, [c], ZONE) == 0
    assert opened(tmp_path, prompt("u1", NOW)) == 0
    assert len(LG.events(tmp_path, NOW + MIN, zone=ZONE)) == 2


def test_two_writers_at_once_lose_and_double_nothing(tmp_path):
    def work(tag: str):
        for i in range(40):
            LG.append(tmp_path, [LG.event("open", f"p:{tag}{i}", NOW + i, src="terminal", session=SESSION), LG.event("open", f"p:shared{i}", NOW + i)], ZONE)
    ts = [threading.Thread(target=work, args=(t,)) for t in "ab"]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(LG.rows(tmp_path, NOW + MIN, zone=ZONE)) == 120


def test_a_restart_that_meets_the_same_lines_again_still_has_one_row_each(tmp_path):
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "first made up request", NOW), reply("r1", "done", NOW + MIN), human("h2", "second made up request", NOW + 2 * MIN)], "w")
    root = tmp_path / "state"
    watcher(root).tick(t, ZONE)
    first = LG.rows(root, NOW + 5 * MIN, zone=ZONE)
    watcher(root).tick(t, ZONE)           # a new process: the catch-up writes the same events again
    CC.Watcher(root, now=lambda: NOW / 1000 + 31 * 60).tick(t, ZONE)
    again = LG.rows(root, NOW + 5 * MIN, zone=ZONE)
    assert [r["id"] for r in again] == ["p:h1", "p:h2"] == [r["id"] for r in first]
    assert len(LG.events(root, NOW + 5 * MIN, zone=ZONE)) == 3       # two opens, and the close of the first (its reply never drawn, a later request typed)


def test_capture_opens_a_web_row_once_when_the_line_is_met_in_a_later_tick(tmp_path):
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    t.write_text("")
    w = watcher(root)
    w.tick(t, ZONE)
    LG.open_web(root, "ab12", "a made up request", NOW - 5_000, SESSION, ZONE)
    put(t, [human("h1", "a made up request", NOW)])
    w.tick(t, ZONE)
    (row,) = LG.rows(root, NOW + MIN, zone=ZONE)
    assert row["id"] == "p:h1" and row["aliases"] == ["o:ab12"] and row["ts"] == NOW - 5_000


# ── closing ──────────────────────────────────────────────────────────────────────────────────────────────

def test_a_reply_to_the_person_that_is_drawn_closes_the_row_and_a_reply_not_drawn_does_not(tmp_path):
    rec(tmp_path, prompt("u1", NOW), delivery("r1", NOW + MIN))
    opened(tmp_path, prompt("u1", NOW))
    assert LG.on_rendered(tmp_path, ["other"], NOW + 2 * MIN, ZONE) == 0
    assert state(tmp_path) == {"p:u1": ("open", "")}
    assert LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE) == 1
    assert state(tmp_path) == {"p:u1": ("closed", "rendered")}
    assert LG.on_rendered(tmp_path, ["r1"], NOW + 3 * MIN, ZONE) == 0


def test_a_reply_drawn_closes_both_prompts_of_a_turn_with_two_prompts(tmp_path):
    p1, p2 = prompt("u1", NOW), prompt("u2", NOW + MIN)
    rec(tmp_path, p1, p2, delivery("r1", NOW + 2 * MIN))
    opened(tmp_path, p1, p2)
    LG.on_rendered(tmp_path, ["r1"], NOW + 3 * MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("closed", "rendered"), "p:u2": ("closed", "rendered")}


def test_a_reply_drawn_closes_only_the_prompts_since_the_reply_before_it(tmp_path):
    p1, p2 = prompt("u1", NOW), prompt("u2", NOW + 10 * MIN)
    rec(tmp_path, p1, delivery("r1", NOW + MIN), p2, delivery("r2", NOW + 11 * MIN))
    opened(tmp_path, p1, p2)
    LG.on_rendered(tmp_path, ["r2"], NOW + 12 * MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("open", ""), "p:u2": ("closed", "rendered")}      # the first reply was never drawn: his first request is still owed


def test_a_reply_to_a_peer_closes_nothing_even_when_it_is_drawn(tmp_path):
    rec(tmp_path, prompt("u1", NOW), inbox("i1", NOW + MIN), delivery("r1", NOW + 2 * MIN, to="peer"))
    opened(tmp_path, prompt("u1", NOW))
    drawn(tmp_path, "r1", NOW + 3 * MIN)
    assert LG.on_rendered(tmp_path, ["r1"], NOW + 3 * MIN, ZONE) == 0
    assert LG.settle(tmp_path, NOW + 4 * MIN, ZONE) == 0
    assert state(tmp_path) == {"p:u1": ("open", "")}


def test_a_reply_drawn_before_capture_wrote_it_closes_the_row_once_capture_has_(tmp_path):
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "a made up request", NOW)], "w")
    w = watcher(root)
    w.tick(t, ZONE)
    drawn(root, "r1", NOW + 2 * MIN)                 # the page drew the reply from the transcript first
    assert LG.on_rendered(root, ["r1"], NOW + 2 * MIN, ZONE) == 0
    put(t, [reply("r1", "the answer", NOW + MIN)])
    w.tick(t, ZONE)                                   # capture writes the delivery, then settles against the delivered log
    assert state(root, NOW + 5 * MIN) == {"p:h1": ("closed", "rendered")}


def test_a_click_on_the_row_closes_what_the_clicked_reply_answered(tmp_path):
    rec(tmp_path, prompt("u1", NOW), delivery("r1", NOW + MIN))
    opened(tmp_path, prompt("u1", NOW))
    assert LG.close_for_delivery(tmp_path, "d:r1", "click", NOW + 5 * MIN, ZONE) == 1
    assert state(tmp_path) == {"p:u1": ("closed", "click")}


def test_a_web_row_joined_later_closes_through_either_id(tmp_path):
    LG.open_web(tmp_path, "ab12", "a made up request", NOW, SESSION, ZONE)
    rec(tmp_path, prompt("u1", NOW + 5_000), delivery("r1", NOW + MIN))
    opened(tmp_path, prompt("u1", NOW + 5_000))
    LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("closed", "rendered")}


def lines_and_links(prompt_ms: int, text: str, ids: tuple):
    return [{"mid": "u1", "text": text, "state": "working", "why": "", "sent": prompt_ms // 1000}], [(ids, True)]


def item(ident: str, mid: str, st: str = "open") -> dict:
    return {"id": ident, "state": st, "message_id": mid, "title": "a made up item", "phase": ""}


def test_a_row_whose_linked_item_is_done_closes_and_one_whose_item_is_open_stays(tmp_path):
    opened(tmp_path, prompt("u1", NOW, "request one"), prompt("u2", NOW + MIN, "request two"))
    lines = [{"mid": "u1", "text": "request one", "sent": NOW // 1000}, {"mid": "u2", "text": "request two", "sent": (NOW + MIN) // 1000}]
    links = [(("m-1f2e3d4c",), True), (("m-5a6b7c8d",), True)]
    reqs = [item("demo#1", "m-1f2e3d4c", "done"), item("demo#2", "m-5a6b7c8d")]
    assert LG.sync_items(tmp_path, lines, links, reqs, NOW + 5 * MIN, ZONE) == 3       # two links and one close
    assert state(tmp_path) == {"p:u1": ("closed", "item_done"), "p:u2": ("open", "")}
    assert [r["item"] for r in LG.rows(tmp_path, NOW + 6 * MIN, zone=ZONE)] == ["demo#1", "demo#2"]
    assert LG.sync_items(tmp_path, lines, links, reqs, NOW + 6 * MIN, ZONE) == 0       # again: nothing new


# ── the shapes of the real cases (made-up words, the record's own shape) ─────────────────────────────────

def test_shape_five_requests_in_a_few_minutes_each_get_a_row_from_its_arrival(tmp_path):
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    put(t, [human(f"h{i}", f"made up request number {i}", NOW + i * MIN) for i in range(5)], "w")
    watcher(root).tick(t, ZONE)
    rows = LG.rows(root, NOW + 6 * MIN, zone=ZONE)
    assert [(r["id"], r["ts"], r["state"]) for r in rows] == [(f"p:h{i}", NOW + i * MIN, "open") for i in range(5)]


def test_shape_a_request_with_a_peer_reply_and_no_reply_to_the_person_stays_open(tmp_path):
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "a made up request", NOW),
            peer("p1", "Another Claude session sent a message:\nfrom: peer-one\nplain words with no reply header", NOW + 2 * MIN),
            reply("r1", "noted, thanks", NOW + 3 * MIN)], "w")
    w = watcher(root)
    w.tick(t, ZONE)
    deliveries = [e for e in RC.events_between(root, "2000-01-01", "2100-01-01") if e["kind"] == "delivery"]
    assert [e["to"] for e in deliveries] == ["human"]       # the turn was his: this reply is to him, and the drawing is what closes
    drawn(root, "r1", NOW + 4 * MIN)
    # the same shape with the reply written to the peer after the turn ended: nothing is owed to him by it, and nothing of it closes his row
    put(t, [peer("p2", "Another Claude session sent a message:\nfrom: peer-one\nmore words", NOW + 10 * MIN), reply("r2", "ack", NOW + 11 * MIN)])
    w.tick(t, ZONE)
    drawn(root, "r2", NOW + 12 * MIN)
    LG.settle(root, NOW + 13 * MIN, ZONE)
    assert state(root, NOW + 14 * MIN) == {"p:h1": ("closed", "rendered")}
    assert [e["to"] for e in RC.events_between(root, "2000-01-01", "2100-01-01") if e["kind"] == "delivery"] == ["human", "peer"]


def test_shape_a_request_whose_peer_replied_but_nothing_was_drawn_for_him_stays_open(tmp_path):
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "a made up request", NOW), peer("p1", "Another Claude session sent a message:\nfrom: peer-one\nplain words", NOW + 2 * MIN)], "w")
    watcher(root).tick(t, ZONE)
    LG.settle(root, NOW + 5 * MIN, ZONE)
    assert state(root, NOW + 6 * MIN) == {"p:h1": ("open", "")}


def test_shape_an_item_still_open_after_a_session_to_session_reply_keeps_the_row_until_the_item_is_done(tmp_path):
    rec(tmp_path, prompt("u1", NOW, "hand this to the board"), inbox("i1", NOW + MIN), delivery("r1", NOW + 2 * MIN, to="peer"))
    opened(tmp_path, prompt("u1", NOW, "hand this to the board"))
    drawn(tmp_path, "r1", NOW + 3 * MIN)
    LG.settle(tmp_path, NOW + 3 * MIN, ZONE)
    lines, links = lines_and_links(NOW, "hand this to the board", ("m-9e8f7a6b",))
    LG.sync_items(tmp_path, lines, links, [item("demo#7", "m-9e8f7a6b")], NOW + 4 * MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("open", "")}
    LG.sync_items(tmp_path, [], [], [item("demo#7", "m-9e8f7a6b", "done")], NOW + 30 * MIN, ZONE)      # the line is gone from the transcript's view: the link is kept
    assert state(tmp_path, NOW + 31 * MIN) == {"p:u1": ("closed", "item_done")}


def test_shape_a_row_the_router_made_for_an_item_the_session_created_closes_when_that_item_is_done(tmp_path):
    opened(tmp_path, prompt("u1", NOW, "set this up for me"))
    lines, links = lines_and_links(NOW, "set this up for me", ("create:demo#9",))
    reqs = [{"id": "demo#9", "state": "open", "message_id": "create:demo#9", "title": "a made up item", "phase": "agents"}]
    LG.sync_items(tmp_path, lines, links, reqs, NOW + MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("open", "")}
    reqs[0]["state"] = "done"
    LG.sync_items(tmp_path, lines, links, reqs, NOW + 60 * MIN, ZONE)
    assert state(tmp_path, NOW + 61 * MIN) == {"p:u1": ("closed", "item_done")}


def test_shape_a_request_answered_in_place_with_no_work_launched_still_has_its_row(tmp_path):
    root = tmp_path / "state"
    t = tmp_path / "t.jsonl"
    put(t, [human("h1", "a made up question", NOW), reply("r1", "a short answer", NOW + MIN)], "w")
    watcher(root).tick(t, ZONE)
    assert state(root, NOW + 2 * MIN) == {"p:h1": ("open", "")}       # no work, no peer: the row was there from the arrival and waits for the drawing
    drawn(root, "r1", NOW + 2 * MIN)
    LG.on_rendered(root, ["r1"], NOW + 2 * MIN, ZONE)
    assert state(root, NOW + 3 * MIN) == {"p:h1": ("closed", "rendered")}


def test_four_messages_about_one_topic_are_four_rows(tmp_path):
    opened(tmp_path, *[prompt(f"u{i}", NOW + i * MIN, "the same topic again") for i in range(4)])
    assert len(LG.rows(tmp_path, NOW + 5 * MIN, zone=ZONE)) == 4      # a row for each request is the rule; how the panel groups them is its own stage


# ── cost ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_thousand_appends_are_cheap_on_both_sides(tmp_path):
    t0 = time.perf_counter()
    for i in range(1000):
        LG.open_web(tmp_path / "a", f"x{i}", f"message {i}", NOW + i, SESSION, ZONE)      # the enqueue side
    web_ms = (time.perf_counter() - t0) * 1000
    t0 = time.perf_counter()
    for i in range(1000):
        opened(tmp_path / "b", prompt(f"u{i}", NOW + i, f"message {i}"))                  # the capture side: one prompt a tick
    capture_ms = (time.perf_counter() - t0) * 1000
    print(f"1000 appends: enqueue side {web_ms:.0f} ms, capture side {capture_ms:.0f} ms")
    assert web_ms < 60_000 and capture_ms < 60_000
    assert len(LG.rows(tmp_path / "a", NOW + 2000, zone=ZONE)) == len(LG.rows(tmp_path / "b", NOW + 2000, zone=ZONE)) == 1000


# ---------- a request that turned into a board item ----------

def said(uuid: str, ms: int, text: str, to: str = "human") -> dict:
    return RC.event("delivery", "d:" + uuid, ms, text, to=to, addresses=[])


def linked(root: Path, row: str, item: str) -> None:
    LG.append(root, [LG.event("link", row, NOW + 5_000, item=item)], ZONE)


def test_a_pre_answer_drawn_does_not_close_a_row_whose_request_turned_into_an_open_item(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] This became demo#7."))
    opened(tmp_path, prompt("u1", NOW))
    linked(tmp_path, "p:u1", "demo#7")
    assert LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE) == 0
    assert state(tmp_path) == {"p:u1": ("open", "")}


def test_the_result_drawn_later_closes_that_row_though_it_answers_a_peer_turn(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] This became demo#7."))
    opened(tmp_path, prompt("u1", NOW))
    linked(tmp_path, "p:u1", "demo#7")
    LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE)
    rec(tmp_path, said("r2", NOW + 30 * MIN, "[for Rowan] demo#7 is finished, the cause was a slow fixture.", to="peer"))
    assert LG.on_rendered(tmp_path, ["r2"], NOW + 31 * MIN, ZONE) == 1
    assert state(tmp_path) == {"p:u1": ("closed", "rendered")}
    assert LG.answered_items(tmp_path, NOW + 32 * MIN, ZONE) == {"demo#7"}


def test_a_reply_that_names_another_item_or_none_leaves_the_linked_row_open(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] This became demo#7."))
    opened(tmp_path, prompt("u1", NOW))
    linked(tmp_path, "p:u1", "demo#7")
    LG.on_rendered(tmp_path, ["r1"], NOW + 2 * MIN, ZONE)
    rec(tmp_path, said("r2", NOW + 10 * MIN, "[for Rowan] demo#8 is finished.", to="peer"), said("r3", NOW + 11 * MIN, "[for Rowan] an unrelated note.", to="peer"))
    assert LG.on_rendered(tmp_path, ["r2", "r3"], NOW + 12 * MIN, ZONE) == 0
    assert state(tmp_path) == {"p:u1": ("open", "")}


def test_a_pre_answer_closes_no_row_with_or_without_an_item_and_a_plain_reply_closes_the_one_it_answers(tmp_path):
    rec(tmp_path, prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] looking."), prompt("u2", NOW + 5 * MIN), said("r2", NOW + 6 * MIN, "Here is the answer."))
    opened(tmp_path, prompt("u1", NOW), prompt("u2", NOW + 5 * MIN))
    linked(tmp_path, "p:u2", "demo#9")
    LG.on_rendered(tmp_path, ["r1", "r2"], NOW + 7 * MIN, ZONE)
    assert state(tmp_path) == {"p:u1": ("open", ""), "p:u2": ("closed", "rendered")}


def test_answers_pins_the_windows_and_the_item_results_on_a_mixed_ledger():
    r = [prompt("u1", NOW), said("r1", NOW + MIN, "[pre-answer] This became demo#7."), prompt("u2", NOW + 2 * MIN), said("r2", NOW + 3 * MIN, "Plain answer, no item."),
         said("r3", NOW + 4 * MIN, "[for Rowan] demo#7 is finished.", to="peer"), said("r4", NOW + 5 * MIN, "[pre-answer] demo#7 again, still looking.", to="peer"),
         said("r5", NOW + 6 * MIN, "[for Rowan] demo#8 is finished.", to="peer"), said("r6", NOW - MIN, "[for Rowan] demo#7 before the row opened.", to="peer"),
         said("r7", NOW + 7 * MIN, "demo#7 and demo#9 are both done.")]
    open_ = [{"id": "p:u1", "ts": NOW, "item": "demo#7"}, {"id": "p:u2", "ts": NOW + 2 * MIN, "item": ""}, {"id": "p:u3", "ts": NOW + 3 * MIN, "item": "Demo#9"}]
    assert LG.answers(r, open_) == {"d:r1": ["p:u1"], "d:r2": ["p:u2"], "d:r3": ["p:u1"], "d:r4": [], "d:r5": [], "d:r6": [], "d:r7": ["p:u2", "p:u1", "p:u3"]}
    assert LG.answers(r, []) == LG.windows(r) == LG.answers(r, [open_[1]])


# ── `sala chat log --check` prints the open rows (lib/chatlog.py) ─────────────────────────────────────────────

def _zone():
    """The zone `sala chat log` reads the ledger days in (SALA_TZ), which is not the process's own zone: the check tests write the day file in it."""
    return ZoneInfo(os.environ["SALA_TZ"])


def _check_cli():
    import importlib.util
    spec = importlib.util.spec_from_file_location("chatlog_check_cli", Path(__file__).resolve().parents[2] / "lib" / "chatlog.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_check(root: Path, session: str = SESSION) -> tuple[int, str]:
    import io
    out = io.StringIO()
    rc = _check_cli().main(["log", "--session", session, "--check", "never drawn"], str(root), out=out, err=io.StringIO())
    return rc, out.getvalue()


def test_check_says_found_for_an_open_row_with_an_item_and_not_found_for_one_without(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - 2 * MIN, src="terminal", session=SESSION),
                         LG.event("link", "p:demo-a", now - MIN, item="demo#7"),
                         LG.event("open", "p:demo-b", now - MIN, src="terminal", session=SESSION)], _zone())
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["found p:demo-a item demo#7 state open", "not found p:demo-b", "check not found"]
    assert rc == 1      # nothing matched "never drawn": the last line says so


def test_check_lists_no_closed_row_and_no_row_of_another_session(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - 2 * MIN, src="terminal", session=SESSION),
                         LG.event("close", "p:demo-a", now - MIN, why="click"),
                         LG.event("open", "p:demo-b", now - MIN, src="terminal", session="chat-other")], _zone())
    assert _run_check(tmp_path) == (1, "check not found\n")


def test_check_with_no_ledger_prints_only_the_check_line(tmp_path):
    assert _run_check(tmp_path) == (1, "check not found\n")


def _day_file(root: Path) -> Path:
    return next((root / "chat-record" / "ledger").glob("*.jsonl"))


def _append_raw(path: Path, *lines: str) -> None:
    with open(path, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")


def test_check_prints_an_error_line_for_a_corrupt_line_of_an_open_row_of_this_session(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - MIN, src="terminal", session=SESSION)], _zone())
    _append_raw(_day_file(tmp_path), '{"kind":"open","id":"p:demo-a","ts":"not a number"}')
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["not found p:demo-a", "error p:demo-a unreadable ledger line", "check error p:demo-a unreadable ledger line"]
    assert rc == 2


def test_check_ignores_a_corrupt_line_of_another_session_or_with_no_readable_id(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - 2 * MIN, src="terminal", session=SESSION),
                         LG.event("close", "p:demo-a", now - MIN, why="click"),
                         LG.event("open", "p:demo-b", now - MIN, src="terminal", session="chat-other")], _zone())
    _append_raw(_day_file(tmp_path), '{"kind":"open","id":"p:demo-b","ts":"x"}', '{"kind":"open","id":"p:demo-a","ts":"x"}', '{"kind":"open","ts":', "not json at all")
    assert _run_check(tmp_path) == (1, "check not found\n")
    LG.append(tmp_path, [LG.event("open", "p:demo-c", now, src="terminal", session=SESSION)], _zone())
    _append_raw(_day_file(tmp_path), '{"kind":"open","id":"p:demo-b","ts":"x"}', "not json at all")
    assert _run_check(tmp_path) == (1, "not found p:demo-c\ncheck not found\n")


def test_check_scans_only_the_day_files_the_reader_reads(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - MIN, src="terminal", session=SESSION)], _zone())
    d = tmp_path / "chat-record" / "ledger"
    today = _day_file(tmp_path).name
    bad = '{"kind":"open","id":"p:demo-a","ts":"x"}\n'
    tomorrow = datetime.datetime.fromtimestamp(now / 1000 + 2 * 86400, _zone()).strftime("%Y-%m-%d")
    for name in ("notes.jsonl", "backup-2026-01-01.jsonl", tomorrow + ".jsonl", "2000-01-01.jsonl"):
        (d / name).write_text(bad)
    assert LG.day_files(tmp_path, now, zone=_zone()) == [today]
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["not found p:demo-a", "check not found"]
    assert rc == 1


def test_check_treats_a_boolean_ts_as_the_reader_does(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - MIN, src="terminal", session=SESSION)], _zone())
    _append_raw(_day_file(tmp_path), '{"kind":"open","id":"p:demo-b","ts":true,"session":"%s"}' % SESSION, '{"kind":"close","id":"p:demo-a","ts":true}')
    assert not LG.valid({"kind": "open", "id": "p:demo-b", "ts": True})
    assert LG.valid({"kind": "open", "id": "p:demo-b", "ts": 5})
    assert [e["id"] for e in LG.events(tmp_path, now, zone=_zone())] == ["p:demo-a"]      # the reader dropped both lines
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["not found p:demo-a", "error p:demo-a unreadable ledger line", "check error p:demo-a unreadable ledger line"]      # the scan counts the line the reader dropped
    assert rc == 2


def test_check_exits_2_on_an_error_even_when_the_message_was_drawn(tmp_path):
    now = int(time.time() * 1000)
    LG.append(tmp_path, [LG.event("open", "p:demo-a", now - MIN, src="terminal", session=SESSION, item=7)], _zone())
    (tmp_path / "chat-rendered.log").write_text("2026-12-04T18:00:00+09:00\t%s\tmsg-demo\tassistant\tabc123abc123\tnever drawn\n" % SESSION)
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["error p:demo-a item unreadable", "check error p:demo-a item unreadable"]
    assert rc == 2


# ── the item id a row is opened with (chatledger.item_in) ─────────────────────────────────────────────────

def _items(root: Path) -> dict[str, str]:
    return {r["id"]: r["item"] for r in LG.fold(LG.events(root, NOW, zone=ZONE))}


def test_a_short_name_with_digits_is_no_item_but_a_board_name_and_the_dev_form_are(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_WEB_BOARDS", str(tmp_path / "none.toml"))
    LG.open_web(tmp_path, "ab12", "ask acct q17 about the invoice", NOW, SESSION, ZONE)
    LG.open_web(tmp_path, "cd34", "see demo#12 and q17", NOW + MIN, SESSION, ZONE)
    LG.open_web(tmp_path, "ef56", "what about s9 and q17?", NOW + 2 * MIN, SESSION, ZONE)
    LG.open_web(tmp_path, "gh78", "compare demo#s3 with x5", NOW + 3 * MIN, SESSION, ZONE)
    assert _items(tmp_path) == {"o:ab12": "", "o:cd34": "demo#12", "o:ef56": "s9", "o:gh78": "demo#s3"}
    assert LG.item_in("q17") == "" and LG.item_in("s9 demo#12") == ""


def test_a_row_opened_from_text_carries_the_one_item_the_text_names(tmp_path):
    LG.open_web(tmp_path, "ab12", "please look at demo#42 today", NOW, SESSION, ZONE)
    LG.open_web(tmp_path, "cd34", "what is the state of s9?", NOW + MIN, SESSION, ZONE)
    LG.open_from_record(tmp_path, [prompt("u1", NOW + 2 * MIN, "check (demo#7) and tell me")], SESSION, ZONE, NOW + 2 * MIN)
    assert _items(tmp_path) == {"o:ab12": "demo#42", "o:cd34": "s9", "p:u1": "demo#7"}


def test_a_row_opened_from_text_stays_unlinked_for_no_item_or_two_and_a_link_still_fills_it(tmp_path):
    LG.open_web(tmp_path, "ab12", "no reference here, only 3 files", NOW, SESSION, ZONE)
    LG.open_web(tmp_path, "cd34", "compare demo#1 with demo#2", NOW + MIN, SESSION, ZONE)
    LG.open_web(tmp_path, "ef56", "demo#5 and again demo#5", NOW + 2 * MIN, SESSION, ZONE)
    assert _items(tmp_path) == {"o:ab12": "", "o:cd34": "", "o:ef56": "demo#5"}
    LG.append(tmp_path, [LG.event("link", "o:ab12", NOW + 3 * MIN, item="demo#8")])
    assert _items(tmp_path)["o:ab12"] == "demo#8"


def test_a_prompt_that_takes_over_a_web_row_keeps_the_item_of_its_text(tmp_path):
    LG.open_web(tmp_path, "ab12", "look at demo#3", NOW, SESSION, ZONE)
    LG.open_from_record(tmp_path, [prompt("u1", NOW + 1000, "look at demo#3")], SESSION, ZONE, NOW + 1000)
    assert _items(tmp_path) == {"p:u1": "demo#3"}


# ── `sala chat log --check` and a relay the front session answered only in its own pane ────────────────────

def _store(root: Path):
    from sala_web import chatstore as CS
    return CS


def _relay(root: Path, ms: int) -> None:
    _store(root).append(root, SESSION, frm="other", to=SESSION, body="[stackshot message] from demo-back: it is ready", src="hook-prompt", ts_ms=ms)


def test_check_flags_a_relay_whose_turn_ended_with_no_line_to_the_owner(tmp_path):
    now = int(time.time() * 1000)
    _relay(tmp_path, now - 3 * MIN)
    _store(tmp_path).write_turn_end(tmp_path, SESSION, ts_ms=now - 2 * MIN)
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["row r:%s:1 relay-unanswered" % SESSION, "check not found"]
    assert rc == 1


def test_check_does_not_flag_a_relay_the_front_agent_answered_to_the_owner(tmp_path):
    now = int(time.time() * 1000)
    _relay(tmp_path, now - 4 * MIN)
    _store(tmp_path).write_reply(tmp_path, SESSION, "[for demo-owner] [answer] demo-back says it is ready", ts_ms=now - 3 * MIN)
    _store(tmp_path).write_turn_end(tmp_path, SESSION, ts_ms=now - 2 * MIN)
    assert _run_check(tmp_path) == (1, "check not found\n")


def test_check_flags_a_relay_the_front_agent_answered_with_no_mark_for_the_owner(tmp_path):
    """The relay is a peer's message, so the Stop hook stores an unmarked reply to it for sessions only: the owner was not told, which is what the check looks for."""
    now = int(time.time() * 1000)
    _relay(tmp_path, now - 4 * MIN)
    _store(tmp_path).write_reply(tmp_path, SESSION, "Noted, demo-back is ready.", ts_ms=now - 3 * MIN)
    _store(tmp_path).write_turn_end(tmp_path, SESSION, ts_ms=now - 2 * MIN)
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["row r:%s:1 relay-unanswered" % SESSION, "check not found"]
    assert rc == 1


def test_check_does_not_flag_a_relay_whose_turn_has_not_ended(tmp_path):
    now = int(time.time() * 1000)
    _relay(tmp_path, now - 3 * MIN)
    assert _run_check(tmp_path) == (1, "check not found\n")


def test_check_says_found_and_exits_0_for_a_drawn_message_with_nothing_wrong(tmp_path):
    (tmp_path / "chat-rendered.log").write_text("2026-12-04T18:00:00+09:00\t%s\tmsg-demo\tassistant\tabc123abc123\tnever drawn\n" % SESSION)
    assert _run_check(tmp_path) == (0, "check found\n")


def test_check_says_not_found_for_a_drawn_message_when_a_relay_is_unanswered(tmp_path):
    now = int(time.time() * 1000)
    (tmp_path / "chat-rendered.log").write_text("2026-12-04T18:00:00+09:00\t%s\tmsg-demo\tassistant\tabc123abc123\tnever drawn\n" % SESSION)
    _relay(tmp_path, now - 3 * MIN)
    _store(tmp_path).write_turn_end(tmp_path, SESSION, ts_ms=now - 2 * MIN)
    rc, out = _run_check(tmp_path)
    assert out.splitlines()[-1] == "check not found" and rc == 1


def test_check_exits_2_when_the_store_cannot_be_read(tmp_path):
    (tmp_path / "chat-record").mkdir()
    (tmp_path / "chat-record" / "store").write_text("a file where the store folder should be")
    rc, out = _run_check(tmp_path)
    assert out.splitlines() == ["error store NotADirectoryError", "check error store NotADirectoryError"]
    assert rc == 2


@pytest.mark.parametrize("tz", ["UTC", "Asia/Seoul", "America/Los_Angeles"])
@pytest.mark.parametrize("hour_utc", [10, 15, 20])
def test_check_reads_the_day_file_in_the_sala_zone_whatever_the_process_zone_and_hour(tmp_path, monkeypatch, tz, hour_utc):
    monkeypatch.setenv("TZ", tz)
    time.tzset()
    try:
        now = int(datetime.datetime(2026, 10, 14, hour_utc, 30, tzinfo=datetime.timezone.utc).timestamp() * 1000)
        LG.append(tmp_path, [LG.event("open", "p:demo-a", now - MIN, src="terminal", session=SESSION, item="demo#7")], _zone())
        lines, bad = _check_cli().ledger_lines(str(tmp_path), SESSION, _zone(), now_ms=now)
        assert lines == ["found p:demo-a item demo#7 state open"]
        assert not bad
    finally:
        monkeypatch.undo()
        time.tzset()


# ── a request whose hand-off item is recorded after its row was closed by a plain reply ──────────────────

def two_prompts_one_plain_answer(root: Path) -> tuple[list, list]:
    """Owner Rowan asks twice about one topic; one plain reply that names no item of theirs is drawn; the hand-off item for the first prompt shows up later."""
    t1, t2, ta = NOW + 6 * MIN + 37_000, NOW + 6 * MIN + 56_000, NOW + 7 * MIN + 24_000
    rec(root, prompt("u1", t1, "rowan asks about demo-a"), prompt("u2", t2, "rowan asks again about demo-a"), delivery("r1", ta))
    opened(root, prompt("u1", t1, "rowan asks about demo-a"), prompt("u2", t2, "rowan asks again about demo-a"))
    drawn(root, "r1", ta + 5_000)
    LG.settle(root, ta + 5_000, ZONE)
    return [{"mid": "u1", "text": "rowan asks about demo-a", "sent": t1 // 1000}], [(("m-1f2e3d4c",), True)]


def test_a_hand_off_item_recorded_after_the_plain_reply_gives_the_row_back_until_the_item_is_done(tmp_path):
    lines, links = two_prompts_one_plain_answer(tmp_path)
    assert state(tmp_path, NOW + 8 * MIN) == {"p:u1": ("closed", "rendered"), "p:u2": ("closed", "rendered")}
    LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c")], NOW + 12 * MIN, ZONE)
    assert state(tmp_path, NOW + 13 * MIN) == {"p:u1": ("open", ""), "p:u2": ("closed", "rendered")}
    assert [r["item"] for r in LG.rows(tmp_path, NOW + 13 * MIN, zone=ZONE)] == ["demo-a#7", ""]
    assert [r["id"] for r in LG.open_rows(tmp_path, NOW + 13 * MIN, ZONE)] == ["p:u1"]
    LG.settle(tmp_path, NOW + 14 * MIN, ZONE)      # the reply that closed it is met again: it does not close the row a second time
    assert state(tmp_path, NOW + 15 * MIN) == {"p:u1": ("open", ""), "p:u2": ("closed", "rendered")}
    LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c", "done")], NOW + 40 * MIN, ZONE)
    assert state(tmp_path, NOW + 41 * MIN) == {"p:u1": ("closed", "item_done"), "p:u2": ("closed", "rendered")}


def test_the_row_is_given_back_only_within_the_late_link_window_and_only_for_an_open_item(tmp_path):
    lines, links = two_prompts_one_plain_answer(tmp_path)
    late = NOW + 7 * MIN + LG.LATE_LINK_MS + 5 * MIN
    assert LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c")], late, ZONE) == 0
    assert state(tmp_path, late + MIN) == {"p:u1": ("closed", "rendered"), "p:u2": ("closed", "rendered")}
    assert LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c", "done")], NOW + 12 * MIN, ZONE) == 0      # a done item brings nothing back
    assert state(tmp_path, NOW + 13 * MIN) == {"p:u1": ("closed", "rendered"), "p:u2": ("closed", "rendered")}


def test_a_row_with_no_hand_off_item_stays_closed_by_the_plain_reply(tmp_path):
    lines, links = two_prompts_one_plain_answer(tmp_path)
    assert LG.sync_items(tmp_path, lines, [((), True)], [item("demo-a#7", "m-1f2e3d4c")], NOW + 12 * MIN, ZONE) == 0
    assert state(tmp_path, NOW + 13 * MIN) == {"p:u1": ("closed", "rendered"), "p:u2": ("closed", "rendered")}


def test_a_result_written_between_the_hand_off_and_the_late_link_closes_the_given_back_row(tmp_path):
    lines, links = two_prompts_one_plain_answer(tmp_path)
    result = RC.event("delivery", "d:r2", NOW + 10 * MIN, "demo-a#7 is done, here is the result", to="human", addresses=[])
    rec(tmp_path, result)
    LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c")], NOW + 12 * MIN, ZONE)
    drawn(tmp_path, "r2", NOW + 13 * MIN)
    LG.settle(tmp_path, NOW + 13 * MIN, ZONE)
    assert state(tmp_path, NOW + 14 * MIN)["p:u1"] == ("closed", "rendered")


def test_the_reply_that_closed_the_row_first_does_not_close_it_again_on_the_single_delivery_path(tmp_path):
    lines, links = two_prompts_one_plain_answer(tmp_path)
    LG.sync_items(tmp_path, lines, links, [item("demo-a#7", "m-1f2e3d4c")], NOW + 12 * MIN, ZONE)
    next_day = NOW + 20 * 60 * MIN      # another day's file: the first close is not in it, so only the row itself can refuse
    assert LG.close_for_delivery(tmp_path, "d:r1", "rendered", next_day, ZONE) == 0
    assert state(tmp_path, next_day + MIN)["p:u1"] == ("open", "")


def test_a_row_the_owner_purged_is_closed_with_its_why_stays_closed_and_is_not_answered(tmp_path):
    opened(tmp_path, prompt("u1", NOW, "request one"))
    lines, links = lines_and_links(NOW, "request one", ("m-1f2e3d4c",))
    reqs = [item("demo#1", "m-1f2e3d4c")]
    LG.sync_items(tmp_path, lines, links, reqs, NOW + MIN, ZONE)                       # the row is open and linked to an item
    assert LG.append(tmp_path, [LG.event("close", "p:u1", NOW + 2 * MIN, why="purged_on_request", by="owner")], ZONE) == 1
    assert state(tmp_path) == {"p:u1": ("closed", "purged_on_request")}
    assert [r["by"] for r in LG.rows(tmp_path, NOW + 60 * MIN, zone=ZONE)] == ["owner"]
    LG.append(tmp_path, [LG.event("link", "p:u1", NOW + 3 * MIN, item="demo#2")], ZONE)    # a late link does not give it back
    assert state(tmp_path) == {"p:u1": ("closed", "purged_on_request")}
    assert LG.answered_items(tmp_path, NOW + 60 * MIN, ZONE) == set()                  # a purge is no answer: the item still shows


def test_a_close_with_an_unknown_why_still_raises():
    with pytest.raises(ValueError):
        LG.event("close", "p:u1", NOW, why="purged_by_nobody", by="owner")
