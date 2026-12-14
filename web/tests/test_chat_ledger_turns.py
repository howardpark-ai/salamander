"""The request ledger against the shapes of real days (chatledger.py `windows`): what the person typed, in which order, and which replies were drawn.

Each test is a shape seen in the real record, with made-up words. The common one: a turn writes its reply twice a few seconds apart (a plain one, then one the
chat draws), and only the second is drawn, so the row has to close on the drawing of either. Inputs have the shape of the real transcript (test_chat_capture's
helpers) or of the chat record; each test writes under its own tmp_path."""

from __future__ import annotations

import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sala_web import chatcapture as CC
from sala_web import chatledger as LG
from sala_web import chatrecord as RC
from sala_web import chatrendered as CR
from test_chat_capture import human, peer, put, queued, reply, took

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
S = 1000
SESSION = "chat-x"


@pytest.fixture(autouse=True)
def _session(monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)


def drawn(root: Path, uuid: str, ms: int) -> None:
    CR.record(root, SESSION, [{"id": uuid, "kind": "assistant", "text": "a made up reply"}], ZONE, now=ms / 1000)


def drew(root: Path, uuid: str, ms: int) -> int:
    """The page draws line `uuid` and reports it (the route's work): the delivered log, then the ledger."""
    drawn(root, uuid, ms)
    return LG.on_rendered(root, [uuid], ms, ZONE)


def state(root: Path, at: int = NOW + 60 * MIN) -> dict:
    return {r["id"]: (r["state"], r["why"]) for r in LG.rows(root, at, zone=ZONE)}


def rec(root: Path, *events: dict) -> None:
    RC.append(root, list(events), ZONE)


def prompt(uuid: str, ms: int, text: str = "a made up request") -> dict:
    return RC.event("prompt", "p:" + uuid, ms, text)


def inbox(uuid: str, ms: int) -> dict:
    return RC.event("inbox_in", "i:" + uuid, ms, "a made up note", src="session", frm="peer-one")


def delivery(uuid: str, ms: int, to: str = "human") -> dict:
    return RC.event("delivery", "d:" + uuid, ms, "a made up reply", to=to, addresses=[])


def tick(root: Path, t: Path, at: int) -> None:
    CC.Watcher(root, now=lambda: at / 1000).tick(t, ZONE)


def transcript(tmp_path: Path, *lines: dict) -> tuple[Path, Path]:
    t = tmp_path / "t.jsonl"
    put(t, list(lines), "w")
    return tmp_path / "state", t


def deliveries(root: Path) -> list[tuple]:
    return [(e["id"][2:], e["to"]) for e in RC.events_between(root, "2000-01-01", "2100-01-01") if e["kind"] == "delivery"]


# ── a turn that wrote its reply twice ────────────────────────────────────────────────────────────────────

def test_a_reply_written_twice_closes_the_row_when_only_the_second_is_drawn(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up question", NOW), reply("r1", "the plain reply", NOW + 20 * S), reply("r2", "[answer]\nthe same reply, labelled", NOW + 29 * S))
    tick(root, t, NOW + MIN)
    assert deliveries(root) == [("r1", "human"), ("r2", "human")]
    assert state(root, NOW + 2 * MIN) == {"p:h1": ("open", "")}
    assert drew(root, "r2", NOW + 40 * S) == 1
    assert state(root, NOW + 2 * MIN) == {"p:h1": ("closed", "rendered")}


def test_the_reply_drawn_first_of_the_two_closes_it_just_the_same(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up question", NOW), reply("r1", "the plain reply", NOW + 20 * S), reply("r2", "the same reply, labelled", NOW + 29 * S))
    tick(root, t, NOW + MIN)
    assert drew(root, "r1", NOW + 25 * S) == 1
    assert state(root, NOW + 2 * MIN) == {"p:h1": ("closed", "rendered")}


def test_a_reply_drawn_long_after_it_was_written_still_closes_the_row(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up question", NOW), reply("r1", "the plain reply", NOW + 20 * S), reply("r2", "the same reply, labelled", NOW + 29 * S))
    tick(root, t, NOW + MIN)
    assert state(root, NOW + 30 * MIN) == {"p:h1": ("open", "")}      # the page was in a hidden tab: nothing was drawn for the better part of an hour
    drawn(root, "r2", NOW + 52 * MIN)
    LG.settle(root, NOW + 53 * MIN, ZONE)
    assert state(root, NOW + 54 * MIN) == {"p:h1": ("closed", "rendered")}


def test_two_prompts_in_one_turn_close_together_on_the_second_reply(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up question", NOW), human("h2", "> a pasted quote\nand a second made up question", NOW + 40 * S),
                         reply("r1", "the plain reply", NOW + 70 * S), reply("r2", "the same reply, labelled", NOW + 80 * S))
    tick(root, t, NOW + 2 * MIN)
    drew(root, "r2", NOW + 90 * S)
    assert state(root, NOW + 3 * MIN) == {"p:h1": ("closed", "rendered"), "p:h2": ("closed", "rendered")}


def test_a_prompt_typed_after_the_reply_waits_for_its_own_reply(tmp_path):
    root, t = transcript(tmp_path, human("h1", "first made up question", NOW), reply("r1", "plain", NOW + 20 * S), reply("r2", "labelled", NOW + 29 * S))
    clock = [NOW + MIN]
    watch = CC.Watcher(root, now=lambda: clock[0] / 1000)      # one watcher: its second tick reads only the new line, so no delivery is written with the prompt
    watch.tick(t, ZONE)
    drawn(root, "r2", NOW + 40 * S)       # the page drew r2; its report is not processed yet when capture meets the next prompt
    put(t, [human("h2", "second made up question", NOW + 5 * MIN)])
    clock[0] = NOW + 6 * MIN
    watch.tick(t, ZONE)
    assert state(root, NOW + 6 * MIN) == {"p:h1": ("open", ""), "p:h2": ("open", "")}       # a drawn reply is not superseded
    assert LG.on_rendered(root, ["r2"], NOW + 6 * MIN, ZONE) == 1
    assert state(root, NOW + 6 * MIN) == {"p:h1": ("closed", "rendered"), "p:h2": ("open", "")}
    assert [e["by"] for e in LG.events(root, NOW + 6 * MIN, zone=ZONE) if e["kind"] == "close"] == ["d:r2"]
    put(t, [reply("r3", "plain again", NOW + 5 * MIN + 20 * S), reply("r4", "labelled again", NOW + 5 * MIN + 29 * S)])
    clock[0] = NOW + 7 * MIN
    watch.tick(t, ZONE)
    drew(root, "r4", NOW + 5 * MIN + 40 * S)
    assert state(root, NOW + 7 * MIN) == {"p:h1": ("closed", "rendered"), "p:h2": ("closed", "rendered")}


def test_a_reply_that_was_never_drawn_still_leaves_its_turn_open_when_a_later_turn_is_drawn(tmp_path):
    root, t = transcript(tmp_path, human("h1", "first made up question", NOW), reply("r1", "never drawn", NOW + 20 * S),
                         human("h2", "second made up question", NOW + 5 * MIN), reply("r2", "drawn", NOW + 5 * MIN + 20 * S))
    tick(root, t, NOW + 6 * MIN)
    drew(root, "r2", NOW + 5 * MIN + 30 * S)
    assert state(root, NOW + 6 * MIN) == {"p:h1": ("closed", "superseded_by_later_turn"), "p:h2": ("closed", "rendered")}       # his first answer was never drawn, and a later request followed


# ── a reply recorded and never drawn, then a later request ──────────────────────────────────────────────

def test_two_fragments_whose_reply_was_never_drawn_close_at_the_next_prompt_of_the_session(tmp_path):
    """The real 13-hour case: two fragments typed in one turn, the turn's reply recorded a minute on, the page never reported it drawn (a hidden tab), and later
    requests followed in the same session. The shape is the ledger's (two opens, one reply), the words are made up."""
    hms = lambda h, m, s=0: NOW + h * 60 * MIN + m * MIN + s * S       # noqa: E731
    root, t = transcript(tmp_path, human("f8cb58a1", "a made up fragment", hms(0, 0, 10)), human("2f8e40bf", "> a made up quote\nand its fragment", hms(0, 0, 40)),
                         reply("67691644", "a made up reply", hms(0, 1, 24)))
    tick(root, t, hms(0, 2))
    assert state(root, hms(5, 0)) == {"p:f8cb58a1": ("open", ""), "p:2f8e40bf": ("open", "")}       # hours on, still open: no later request yet
    put(t, [human("c0ffee01", "a later made up request", hms(0, 33)), human("c0ffee02", "and another one", hms(1, 13))])
    tick(root, t, hms(1, 14))
    assert state(root, hms(13, 0)) == {"p:f8cb58a1": ("closed", "superseded_by_later_turn"), "p:2f8e40bf": ("closed", "superseded_by_later_turn"),
                                       "p:c0ffee01": ("open", ""), "p:c0ffee02": ("open", "")}       # the later ones have no reply yet: they stay
    closes = [e for e in LG.events(root, hms(13, 0), zone=ZONE) if e["kind"] == "close"]
    assert {(e["id"], e["by"]) for e in closes} == {("p:f8cb58a1", "d:67691644"), ("p:2f8e40bf", "d:67691644")}


def test_a_request_typed_before_the_reply_does_not_supersede_the_one_before_it(tmp_path):
    rec(tmp_path, prompt("a1", NOW), prompt("a2", NOW + 20 * S), delivery("r1", NOW + MIN))
    LG.open_from_record(tmp_path, [prompt("a1", NOW), prompt("a2", NOW + 20 * S)], SESSION, ZONE, NOW + 30 * S)
    assert LG.supersede(tmp_path, NOW + 2 * MIN, ZONE) == 0       # both are the turn of r1: neither is later than its reply
    assert state(tmp_path, NOW + 3 * MIN) == {"p:a1": ("open", ""), "p:a2": ("open", "")}


def test_a_later_request_of_another_session_does_not_supersede(tmp_path):
    rec(tmp_path, prompt("a1", NOW), delivery("r1", NOW + MIN), prompt("b1", NOW + 5 * MIN))
    LG.open_from_record(tmp_path, [prompt("a1", NOW)], SESSION, ZONE, NOW)
    LG.open_from_record(tmp_path, [prompt("b1", NOW + 5 * MIN)], "chat-other", ZONE, NOW + 5 * MIN)
    assert LG.supersede(tmp_path, NOW + 6 * MIN, ZONE) == 0
    assert state(tmp_path, NOW + 7 * MIN) == {"p:a1": ("open", ""), "p:b1": ("open", "")}


def test_a_reply_to_a_peer_is_no_reply_for_the_rule_and_a_reply_with_no_later_request_stays_open(tmp_path):
    rec(tmp_path, prompt("a1", NOW), delivery("rp", NOW + MIN, to="peer"), prompt("a2", NOW + 5 * MIN))
    LG.open_from_record(tmp_path, [prompt("a1", NOW), prompt("a2", NOW + 5 * MIN)], SESSION, ZONE, NOW + 5 * MIN)
    assert LG.supersede(tmp_path, NOW + 6 * MIN, ZONE) == 0       # nothing is owed to him by a reply to a peer: no reply, nothing superseded
    assert state(tmp_path, NOW + 7 * MIN) == {"p:a1": ("open", ""), "p:a2": ("open", "")}


# ── a reply to a peer in between ─────────────────────────────────────────────────────────────────────────

def test_a_reply_to_a_peer_between_the_prompt_and_the_reply_closes_nothing_and_does_not_split_the_turn(tmp_path):
    rec(tmp_path, prompt("u1", NOW), inbox("i1", NOW + 30 * S), delivery("rp", NOW + 40 * S, to="peer"), delivery("r1", NOW + 50 * S), delivery("r2", NOW + 59 * S))
    LG.open_from_record(tmp_path, [prompt("u1", NOW)], SESSION, ZONE, NOW)
    assert drew(tmp_path, "rp", NOW + 45 * S) == 0
    assert state(tmp_path, NOW + 2 * MIN) == {"p:u1": ("open", "")}
    assert drew(tmp_path, "r2", NOW + 70 * S) == 1
    assert state(tmp_path, NOW + 2 * MIN) == {"p:u1": ("closed", "rendered")}


def test_a_peer_turn_after_the_answer_is_not_the_persons_and_leaves_the_next_prompt_alone(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up question", NOW), reply("r1", "plain", NOW + 20 * S), reply("r2", "labelled", NOW + 29 * S),
                         peer("n1", "Another Claude session sent a message:\nfrom: peer-one\nmore words", NOW + 3 * MIN), reply("rp", "ack", NOW + 3 * MIN + 10 * S))
    tick(root, t, NOW + 4 * MIN)
    drew(root, "r2", NOW + 40 * S)
    assert drew(root, "rp", NOW + 3 * MIN + 20 * S) == 0
    assert state(root, NOW + 5 * MIN) == {"p:h1": ("closed", "rendered")}


# ── a message typed in the web chat ──────────────────────────────────────────────────────────────────────

def test_a_web_message_answered_by_a_reply_written_twice_closes_through_its_transcript_id(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up request", NOW + 5 * S), reply("r1", "plain", NOW + 25 * S), reply("r2", "labelled", NOW + 34 * S))
    LG.open_web(root, "ab12", "a made up request", NOW, SESSION, ZONE)
    tick(root, t, NOW + MIN)
    assert [(r["id"], r["aliases"], r["ts"]) for r in LG.rows(root, NOW + MIN, zone=ZONE)] == [("p:h1", ["o:ab12"], NOW)]
    drew(root, "r2", NOW + 45 * S)
    assert state(root, NOW + 2 * MIN) == {"p:h1": ("closed", "rendered")}


def test_a_web_message_the_transcript_has_not_met_yet_is_not_closed_by_a_reply_that_came_before_it(tmp_path):
    root, t = transcript(tmp_path, human("h0", "an earlier made up question", NOW - 5 * MIN), reply("r0", "plain", NOW - 4 * MIN), reply("r0b", "labelled", NOW - 4 * MIN + 9 * S))
    tick(root, t, NOW)
    LG.open_web(root, "ab12", "a later web request", NOW, SESSION, ZONE)
    drew(root, "r0b", NOW + S)
    assert state(root, NOW + MIN) == {"p:h0": ("closed", "rendered"), "o:ab12": ("open", "")}


# ── a request that turned into a board item ──────────────────────────────────────────────────────────────

def test_a_request_handed_to_the_board_stays_open_through_peer_replies_and_closes_when_the_item_is_done(tmp_path):
    rec(tmp_path, prompt("u1", NOW, "hand this to the board"), inbox("i1", NOW + MIN), delivery("rp", NOW + MIN + 10 * S, to="peer"), delivery("rq", NOW + MIN + 20 * S, to="peer"))
    LG.open_from_record(tmp_path, [prompt("u1", NOW, "hand this to the board")], SESSION, ZONE, NOW)
    drawn(tmp_path, "rp", NOW + 2 * MIN)
    drawn(tmp_path, "rq", NOW + 2 * MIN)
    LG.settle(tmp_path, NOW + 2 * MIN, ZONE)
    lines = [{"mid": "u1", "text": "hand this to the board", "sent": NOW // 1000}]
    reqs = [{"id": "demo#7", "state": "open", "message_id": "m-9e8f7a6b", "title": "a made up item", "phase": ""}]
    LG.sync_items(tmp_path, lines, [(("m-9e8f7a6b",), True)], reqs, NOW + 3 * MIN, ZONE)
    assert state(tmp_path, NOW + 4 * MIN) == {"p:u1": ("open", "")}
    reqs[0]["state"] = "done"
    LG.sync_items(tmp_path, lines, [(("m-9e8f7a6b",), True)], reqs, NOW + 30 * MIN, ZONE)
    assert state(tmp_path, NOW + 31 * MIN) == {"p:u1": ("closed", "item_done")}


def test_a_linked_request_closed_by_its_drawn_reply_is_not_closed_again_when_its_item_is_done(tmp_path):
    root, t = transcript(tmp_path, human("h1", "hand this to the board", NOW), reply("r1", "plain", NOW + 20 * S), reply("r2", "labelled", NOW + 29 * S))
    tick(root, t, NOW + MIN)
    lines = [{"mid": "u1", "text": "hand this to the board", "sent": NOW // 1000}]
    reqs = [{"id": "demo#7", "state": "open", "message_id": "m-9e8f7a6b", "title": "a made up item", "phase": ""}]
    LG.sync_items(root, lines, [(("m-9e8f7a6b",), True)], reqs, NOW + MIN, ZONE)
    drew(root, "r2", NOW + 40 * S)
    reqs[0]["state"] = "done"
    assert LG.sync_items(root, lines, [(("m-9e8f7a6b",), True)], reqs, NOW + 9 * MIN, ZONE) == 0
    assert state(root, NOW + 10 * MIN) == {"p:h1": ("closed", "rendered")}


# ── a prompt while the session is mid-turn ───────────────────────────────────────────────────────────────

def test_a_prompt_typed_while_the_session_is_working_is_answered_by_the_reply_that_ends_the_turn(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up question", NOW), queued("q2", "a second thought typed while it works", NOW + 30 * S, "dl-2"),
                         took("dl-2", NOW + 45 * S), human("h2", "a second thought typed while it works", NOW + 45 * S),
                         reply("r1", "the plain reply to both", NOW + 70 * S), reply("r2", "the labelled reply to both", NOW + 79 * S))
    tick(root, t, NOW + 2 * MIN)
    assert {r["id"] for r in LG.rows(root, NOW + 2 * MIN, zone=ZONE)} == {"p:h1", "p:h2"}
    drew(root, "r2", NOW + 90 * S)
    assert state(root, NOW + 3 * MIN) == {"p:h1": ("closed", "rendered"), "p:h2": ("closed", "rendered")}


# ── an inbox-delivered request ───────────────────────────────────────────────────────────────────────────

def test_an_inbox_message_opens_no_row_and_its_reply_closes_none(tmp_path):
    root, t = transcript(tmp_path, peer("n1", "Another Claude session sent a message:\nfrom: peer-one\nplain words", NOW), reply("r1", "plain", NOW + 20 * S),
                         reply("r2", "labelled", NOW + 29 * S))
    tick(root, t, NOW + MIN)
    drew(root, "r2", NOW + 40 * S)
    assert LG.rows(root, NOW + 2 * MIN, zone=ZONE) == []


# ── a prompt split by a quoted paste ─────────────────────────────────────────────────────────────────────

def test_three_fragments_of_one_quoted_paste_are_three_rows_that_one_drawn_reply_closes(tmp_path):
    root, t = transcript(tmp_path, human("h1", "a made up quote ends here, then his own words\nand a made up question", NOW),
                         human("h2", "> a made up quoted sentence\nwhy?", NOW + 30 * S), human("h3", "> another made up quoted sentence\nand that too", NOW + 55 * S),
                         reply("r1", "the plain reply", NOW + 80 * S), reply("r2", "the labelled reply", NOW + 89 * S))
    tick(root, t, NOW + 2 * MIN)
    assert [r["id"] for r in LG.rows(root, NOW + 2 * MIN, zone=ZONE)] == ["p:h1", "p:h2", "p:h3"]
    drew(root, "r2", NOW + 100 * S)
    assert state(root, NOW + 3 * MIN) == {"p:h1": ("closed", "rendered"), "p:h2": ("closed", "rendered"), "p:h3": ("closed", "rendered")}


def test_a_fragment_typed_after_the_reply_of_the_turn_is_the_next_turns(tmp_path):
    root, t = transcript(tmp_path, human("h1", "> a made up quoted sentence\nwhy?", NOW), reply("r1", "plain", NOW + 20 * S),
                         human("h2", "> another made up quoted sentence\nand that too", NOW + 40 * S), reply("r2", "the answer to the second", NOW + 70 * S))
    tick(root, t, NOW + 2 * MIN)
    drew(root, "r2", NOW + 80 * S)
    assert state(root, NOW + 3 * MIN) == {"p:h1": ("closed", "superseded_by_later_turn"), "p:h2": ("closed", "rendered")}


# ── the windows themselves ───────────────────────────────────────────────────────────────────────────────

def ev_p(u, ms):
    return RC.event("prompt", "p:" + u, ms, "a made up request")


def ev_d(u, ms, to="human", addresses=()):
    return RC.event("delivery", "d:" + u, ms, "a made up reply", to=to, addresses=list(addresses))


def test_windows_give_every_reply_of_a_turn_the_whole_turn():
    w = LG.windows([ev_p("a", 1), ev_p("b", 2), ev_d("r1", 3), ev_d("r2", 4), ev_p("c", 5), ev_d("r3", 6)])
    assert w == {"d:r1": ["p:a", "p:b"], "d:r2": ["p:a", "p:b"], "d:r3": ["p:c"]}


def test_windows_leave_a_peer_reply_empty_and_the_turn_whole():
    w = LG.windows([ev_p("a", 1), ev_d("rp", 2, to="peer"), ev_d("r1", 3), ev_d("r2", 4, addresses=("i:x",))])
    assert w == {"d:rp": [], "d:r1": ["p:a"], "d:r2": ["p:a", "i:x"]}
