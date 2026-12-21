"""The rows of the "In progress" panel and its header number come from ONE list (panelrows.compute): the server sends the rows and `count`, the length of that
list, and the page draws both and counts nothing itself. A finished row (a done board item, an answered line, a drawn reply) is no row, with no clock to
wait for. The cap is one sort and one slice over the final list. All names are invented."""

import pytest
import time

from sala_web import panelrows as PR
from sala_web import requestitems as RI

NOW = int(time.time())


def line(text, ago=60, state="working", **more):
    return {"text": text, "state": state, "why": "", "sent": NOW - ago, "at": NOW - ago, **more}


def board_item(n, state="open", message_id=None, ago=300):
    return {"id": f"demo#{n}", "title": f"Item {n}", "state": state, "message_id": message_id or f"m-{n:08d}", "asked_at": NOW - ago, "progress_at": None,
            "mover": "build-agent", "url": f"https://tracker.example.test/{n}", "progress": ""}


def test_the_count_is_the_length_of_the_list_with_and_without_the_board():
    rows = [line(f"line {n}", ago=n * 10) for n in range(5)]
    assert [r["n"] for r in PR.compute(rows, [], None)] == [5]      # five open prompts with no item are one row that says how many
    items = [board_item(1), board_item(2)]
    both = PR.compute(rows + own(items)[0], [((), False)] * 5 + own(items)[1], items)
    assert len(both) == 3 and sum(r.get("n", 1) for r in both) == 7


def test_the_input_lines_are_not_changed():
    rows = [line("a"), line("b", 5)]
    before = [dict(r) for r in rows]
    PR.compute(rows, [((), False)] * 2, [board_item(1)])
    assert rows == before


def test_a_done_item_is_no_row_and_takes_its_line_with_it():
    lines = [line("hand-off line", 600)]
    links = [(("m-00000001",), True)]
    items = [board_item(1, "done", "m-00000001")]
    assert PR.compute(lines, links, items) == []
    assert PR.compute([], [], items) == []
    still = [board_item(1, "open", "m-00000001")]
    assert [r["item"]["id"] for r in PR.compute(lines, links, still)] == ["demo#1"]       # the item's row stands in for the line


def test_a_row_is_never_in_a_closed_state():
    got = PR.compute([line("x")], [((), False)], [board_item(1, "done"), board_item(2)])
    assert {r["state"] for r in got} == {"working"} and "closed" not in {r["state"] for r in got}


def test_no_cap_every_row_stays_newest_first_and_the_count_is_the_true_total():
    lines = [line(f"line {n}", ago=1000 + n) for n in range(6)]
    items = [board_item(n, ago=10 * n + 1) for n in range(1, 8)]
    got = PR.compute(lines + own(items)[0], [((), False)] * 6 + own(items)[1], items)
    assert len(got) == 8 and sum(r.get("n", 1) for r in got) == 13      # the six item-less prompts are one row, counted six
    assert [r["sent"] for r in got] == sorted((r["sent"] for r in got), reverse=True)
    assert [r["item"]["id"] for r in got[:7]] == [f"demo#{n}" for n in range(1, 8)] and got[7]["text"] == "line 0" and got[7]["n"] == 6


def test_thirty_rows_are_thirty_rows_newest_first():
    lines = [line(f"line {n}", ago=100 + n, state="answer-ready", mid=f"u{n}", answer=f"r{n}") for n in range(30)]      # rows that wait on a reply each stay a row
    got = PR.compute(lines, [((), False)] * 30, [])
    assert [r["text"] for r in got] == [f"line {n}" for n in range(30)]
    assert len(PR.newest(got + [dict(r, text="more") for r in got])) == 60


def test_answer_ready_rows_keep_the_newest_first_order_the_press_reads():
    ready = [line("old ready", 900, "answer-ready", answer="u-old"), line("new ready", 100, "answer-ready", answer="u-new"),
             line("working", 500)]
    got = PR.compute(ready, [((), False)] * 3, None)
    assert [r["text"] for r in got] == ["new ready", "working", "old ready"]
    assert [r["answer"] for r in got if r["state"] == "answer-ready"] == ["u-new", "u-old"]      # the server marks the one pressable by the delivery queue's head, not by this order


def test_replay_five_rows_four_of_them_finished_is_a_header_of_one_and_one_row():
    """The real failure: the header said 1 over five rows, four of them finished (done items and answered lines kept for a day). Now the list is what the ledger
    holds open: a closed request is no row, a done item is none."""
    lines = [line("answered one", 7200, mid="u1"), line("answered two", 6000, mid="u2"), line("still going", 120, mid="u3")]
    links = [(("m-00000001",), True), (("m-00000002",), True), ((), False)]
    items = [board_item(1, "done", "m-00000003"), board_item(2, "done", "m-00000004")]
    open_ = [{"id": "p:u3", "aliases": [], "pts": (NOW - 120) * 1000, "t": "still going", "item": ""}]
    got = PR.compute(lines, links, items, open_)
    assert [r["text"] for r in got] == ["still going"] and len(got) == 1
    assert RI.parse({"items": []}, "demo") == []


# ---- every row carries a time: a request's row `sent`, an item's row `at` (its last progress) ----

def own(items, **more):
    """The lines and links of the owner's own prompts: one prompt per item that has a message id, whose hand-off message made the item."""
    ids = [it["message_id"] for it in items if it.get("message_id")]
    return [line("his prompt", mid=f"u{i}", **more) for i in range(len(ids))], [((k,), True) for k in ids]


def timed(rows):
    return [r for r in rows if r.get("at") or r.get("sent")]


def made_item(n, **more):
    """An item the session made itself (requestitems `create:` key): the board filed no request for it, so it has no `asked_at` and no `progress_at`."""
    return {"id": f"demo#{n}", "title": f"Made {n}", "state": "open", "message_id": f"create:demo#{n}", "asked_at": None, "progress_at": None,
            "mover": "build-agent", "url": "", "progress": "", "phase": "agents", **more}


def test_a_request_row_has_the_time_its_message_was_sent():
    got = PR.compute([line("a request", 90)], [((), False)], [])
    assert len(got) == 1 and got[0]["sent"] == NOW - 90 and timed(got) == got


def test_an_item_row_from_a_hand_off_message_has_its_last_progress_as_at_and_the_asked_time_as_sent():
    it = {**board_item(1, message_id="m-00000001", ago=3000), "progress_at": NOW - 120, "progress": "step two"}
    got = PR.compute(*own([it]), [it], [])
    assert got[0]["sent"] == NOW - 3000 and got[0]["at"] == NOW - 120 and timed(got) == got
    q = [board_item(2, message_id="m-00000002", ago=3000)]
    quiet = PR.compute(*own(q), q, [])
    assert quiet[0]["sent"] == NOW - 3000 and "at" not in quiet[0]      # no progress yet: only the time it was asked, which is not a progress time


def test_a_ledger_rows_item_row_carries_both_the_asked_time_and_the_last_progress_time():
    it = {**board_item(5, message_id="m-00000005", ago=7200), "progress_at": NOW - 120, "progress": "step"}
    opened = [{"id": "p:m-00000005", "aliases": [], "pts": (NOW - 7000) * 1000, "t": "x", "item": "demo#5"}]
    got = PR.compute([], [], [it], opened=opened)
    assert len(got) == 1 and got[0]["sent"] == NOW - 7200 and got[0]["at"] == NOW - 120 and got[0]["sent"] < got[0]["at"]


def test_an_item_with_no_asked_time_but_a_progress_time_has_that_time_and_sorts_by_it():
    made = [made_item(1, progress_at=NOW - 60)]
    got = PR.compute([line("old request", 5000), *own(made)[0]], [((), False), *own(made)[1]], made)
    assert [r["text"] for r in got] == ["Made 1", "old request"]
    assert got[0]["at"] == NOW - 60 and timed(got) == got


def test_an_item_with_neither_time_takes_the_sent_time_of_the_line_that_made_it_then_the_boards_last_write():
    lines = [line("created the item", 400, mid="u9")]
    links = [(("create:demo#3",), True)]
    got = PR.compute(lines, links, [made_item(3)], [])      # the ledger holds no open row: the item stands alone
    assert [r["item"]["id"] for r in got] == ["demo#3"] and got[0]["sent"] == NOW - 400 and "at" not in got[0]      # the creating line's time is no progress
    m4 = [made_item(4, updated=NOW - 900.0)]
    last = PR.compute(*own(m4), m4, [])
    assert last[0]["at"] == NOW - 900


def test_the_1166_shape_a_made_item_beside_a_request_row_both_rows_have_a_time():
    """The real screen: a request row (working, just now) and an item row of an item the session made, with no `asked_at`, no `progress_at`, no ledger link."""
    lines = [line("request text", 30, mid="u1"), line("made it", 9000, mid="u2")]
    links = [((), False), (("create:demo#1166",), True)]
    open_ = [{"id": "p:u1", "aliases": [], "pts": (NOW - 30) * 1000, "t": "request text", "item": ""}]
    got = PR.compute(lines, links, [made_item(1166)], open_)
    assert [r["text"] for r in got] == ["request text", "Made 1166"] and timed(got) == got
    assert got[1]["sent"] == NOW - 9000 and "at" not in got[1]


def test_no_row_compute_returns_is_without_a_time_when_the_board_gives_one_anywhere():
    items = [board_item(1, message_id="m-1"), made_item(2, progress_at=NOW - 5), made_item(3, updated=NOW - 7), made_item(4)]
    rows = PR.compute([line("r1"), line("r2", 700)] + own(items, sent=0, at=0)[0], [((), False)] * 2 + own(items)[1], items)
    untimed = [r["item"]["id"] for r in rows if "item" in r and not (r.get("at") or r.get("sent"))]
    assert untimed == ["demo#4"]      # nothing to date it by anywhere: the page then draws no time rather than a made-up one
    assert all(r.get("at") or r.get("sent") for r in rows if "item" not in r)


# ---- an item row's `at` is its last progress, the newest of progress_at and the board's `updated`; a creation or ledger time is never one ----

T0 = NOW - 15 * 3600


def test_an_item_made_at_t0_and_updated_at_t0_plus_14h_has_that_update_as_its_last_progress_and_sorts_by_it():
    lines = [line("made it", 15 * 3600, mid="u1"), line("a request", 7200, mid="u2")]
    links = [(("create:demo#5",), True), ((), False)]
    got = PR.compute(lines, links, [made_item(5, updated=float(T0 + 14 * 3600))])
    row = next(r for r in got if "item" in r)
    assert row["sent"] == T0 and row["at"] == T0 + 14 * 3600
    assert [r["text"] for r in got] == ["Made 5", "a request"]      # the update sorts it first, though it was made before the request


def test_the_newest_of_progress_at_and_updated_is_the_last_progress_either_way_round():
    ia, ib = [made_item(1, progress_at=NOW - 500, updated=float(NOW - 20))], [made_item(2, progress_at=NOW - 20, updated=float(NOW - 500))]
    a = PR.compute(*own(ia), ia, [])
    b = PR.compute(*own(ib), ib, [])
    assert a[0]["at"] == NOW - 20 and b[0]["at"] == NOW - 20


def test_an_item_with_no_progress_and_no_update_carries_only_its_creation_time_and_no_at():
    lines = [line("made it", 15 * 3600, mid="u1")]
    got = PR.compute(lines, [(("create:demo#6",), True)], [made_item(6)], [])
    assert got[0]["sent"] == T0 and "at" not in got[0]
    ledger = PR.compute([], [], [made_item(7)], [{"id": "p:x", "aliases": [], "pts": T0 * 1000, "t": "", "item": "demo#7"}])
    assert ledger[0]["sent"] == T0 and "at" not in ledger[0]


def test_an_item_row_sorts_by_the_time_it_shows_not_by_its_creation_time():
    old = made_item(1, updated=float(NOW - 30))      # made long ago, progressed just now
    lines = [line("made it", 20000, mid="u1"), line("request", 200, mid="u2")]
    got = PR.compute(lines, [(("create:demo#1",), True), ((), False)], [old])
    assert [r["text"] for r in got] == ["Made 1", "request"]


def ledger_row(item="", n=1):
    return {"id": f"p:u{n}", "aliases": [], "pts": (NOW - 600) * 1000, "t": "asked in the chat", "item": item}


def test_an_item_whose_request_was_answered_in_the_chat_is_no_row_whatever_state_it_is_in():
    open_item = board_item(1, "open", "m-00000001")
    assert PR.compute([], [], [open_item], [], None, {"demo#1"}) == []
    assert [r["item"]["id"] for r in PR.compute(*own([open_item]), [open_item], [], None, set())] == ["demo#1"]       # with no answered request it is his prompt's item: drawn


def test_a_request_row_and_its_open_item_are_one_row_and_it_is_the_item_row_until_the_answer():
    got = PR.compute([], [], [board_item(1)], [ledger_row("demo#1")], None, set())
    assert [(r["state"], r["item"]["id"]) for r in got] == [("working", "demo#1")]


def test_an_item_he_asked_for_in_the_chat_is_still_a_row_beside_an_answered_one():
    items = [board_item(1), board_item(2)]
    got = PR.compute(*own(items), items, [], None, {"demo#1"})
    assert [r["item"]["id"] for r in got] == ["demo#2"]


def test_an_item_made_from_a_session_to_session_message_draws_no_row():
    items = [board_item(1, message_id="m-handoff1"), board_item(2, message_id="create:demo#2")]
    assert PR.compute([], [], items, []) == []
    assert PR.compute([line("something else he asked", mid="u1")], [(("m-other",), True)], items, []) == []


def test_his_own_prompt_row_stays_beside_a_session_message_item_and_the_item_draws_no_row():
    mine, theirs = board_item(1, message_id="m-mine"), board_item(2, message_id="m-handoff2")
    working = line("his prompt", 120, mid="u1")
    waiting_result = line("his prompt answered by a promised result", 100, state="answer-ready", mid="u2", answer="r2")
    lines, links = [working, waiting_result, line("his prompt for an item", 90, mid="u3")], [((), False), ((), False), (("m-mine",), True)]
    opened = [{"id": "p:u1", "aliases": [], "pts": (NOW - 120) * 1000, "t": "", "item": ""}, {"id": "p:u2", "aliases": [], "pts": (NOW - 100) * 1000, "t": "", "item": ""},
              {"id": "p:u3", "aliases": [], "pts": (NOW - 90) * 1000, "t": "", "item": "demo#1"}]
    got = PR.compute(lines, links, [mine, theirs], opened)
    assert sorted((r["text"], r["state"]) for r in got) == sorted([("his prompt", "working"), ("his prompt answered by a promised result", "answer-ready"), ("Item 1", "working")])
    assert "demo#2" not in [r.get("item", {}).get("id") for r in got]


def test_a_prompt_whose_item_is_answered_in_the_chat_hides_no_other_row_of_his():
    items = [board_item(1, message_id="m-a"), board_item(2, message_id="m-b")]
    got = PR.compute(*own(items), items, [], None, {"demo#1"})
    assert [r["item"]["id"] for r in got] == ["demo#2"]


def test_a_held_answer_row_stays_drawn_with_its_line():
    held = line("asked and answered, held", 120, state="answer-ready", mid="u3", answer="r3")
    got = PR.compute([held], [((), False)], None, [ledger_row(n=3) | {"id": "p:u3"}], None, set())
    assert [(r["text"], r["state"]) for r in got] == [("asked and answered, held", "answer-ready")]


def parked_item(n=1, phase="waiting", state="open"):
    return {**board_item(n, state), "phase": phase}


@pytest.mark.parametrize("phase", PR.PARKED)
def test_a_parked_item_with_a_request_row_is_never_drawn_as_working_and_is_drawn_again_when_it_is_worked(phase):
    row = [ledger_row("demo#1")]
    assert PR.compute([], [], [parked_item(1, phase)], row, None, set()) == []      # the request stays open in the ledger; no stale "working" is drawn for it
    got = PR.compute([], [], [parked_item(1, "agents")], row, None, set())
    assert [(r["state"], r["item"]["id"]) for r in got] == [("working", "demo#1")]


@pytest.mark.parametrize("phase", PR.PARKED)
def test_a_working_line_whose_item_is_parked_is_not_drawn_but_a_held_answer_is(phase):
    ids = (("m-00000001",), False)
    items = [parked_item(1, phase) | {"message_id": "m-00000001"}]
    working = line("asked about demo", state="working", mid="u1")
    assert PR.compute([working], [ids], items, [ledger_row("demo#1")], None, set()) == []
    held = line("asked about demo", state="answer-ready", mid="u1", answer="r1")
    assert [r["state"] for r in PR.compute([held], [ids], items, [ledger_row("demo#1")], None, set())] == ["answer-ready"]


def test_an_item_on_the_owners_move_with_a_request_row_is_not_drawn_and_is_drawn_again_when_the_phase_changes():
    row = [ledger_row("demo#1")]
    assert PR.compute([], [], [parked_item(1, "your-move")], row, None, set()) == []
    got = PR.compute([], [], [parked_item(1, "agents")], row, None, set())
    assert [(r["state"], r["item"]["id"]) for r in got] == [("working", "demo#1")]


def test_three_requests_of_a_day_draw_only_the_one_being_worked():
    items = [parked_item(1, "your-move"), parked_item(2, "agents"), parked_item(3, "agents", "done")]
    rows = [ledger_row(f"demo#{n}", n) for n in (1, 2, 3)]
    got = PR.compute([], [], items, rows, None, set())
    assert [(r["state"], r["item"]["id"]) for r in got] == [("working", "demo#2")]


def test_a_working_line_whose_item_is_on_the_owners_move_is_not_drawn_but_an_answered_one_is():
    ids = (("m-00000001",), False)
    items = [parked_item(1, "your-move") | {"message_id": "m-00000001"}]
    working = line("asked about demo", state="working", mid="u1")
    assert PR.compute([working], [ids], items, [ledger_row("demo#1")], None, set()) == []
    held = line("asked about demo", state="answer-ready", mid="u1", answer="r1")
    assert [r["state"] for r in PR.compute([held], [ids], items, [ledger_row("demo#1")], None, set())] == ["answer-ready"]


@pytest.mark.parametrize("phase", PR.PARKED)
def test_the_same_parked_item_after_a_result_reply_is_no_row(phase):
    assert PR.compute([], [], [parked_item(1, phase)], [], None, {"demo#1"}) == []


def test_a_parked_item_with_a_request_row_ends_when_the_item_is_done():
    assert PR.compute([], [], [parked_item(1, "waiting", "done")], [ledger_row("demo#1")], None, set()) == []


@pytest.mark.parametrize("phase", PR.PARKED)
def test_a_parked_item_with_no_request_row_is_no_row(phase):
    assert PR.compute([], [], [parked_item(1, phase)], [], None, set()) == []


def stored_item(n=7, phase="your-move"):
    """An item as the cache stores a followed one (the real stored shape): `create:` key as its message id."""
    return {"id": f"demo-a#{n}", "state": "open", "phase": phase, "message_id": f"create:demo-a#{n}", "title": f"Made item {n}", "mover": "build-agent",
            "asked_at": None, "progress_at": None, "progress": "", "url": ""}


def test_an_open_row_whose_item_the_read_has_no_entry_for_is_not_drawn_as_working_from_the_ledger():
    row = [ledger_row("demo-a#7")]
    assert PR.compute([], [], [stored_item(8)], row, None, set()) == []      # the board was read, and the item is not in it: its state is unknown
    assert PR.compute([], [], [], row, None, set()) == []
    got = PR.compute([], [], [stored_item(7, "agents")], row, None, set())      # once it is read, it is the item's row
    assert [(r["state"], r["item"]["id"]) for r in got] == [("working", "demo-a#7")]


def test_the_real_stored_shape_of_an_item_on_the_owners_move_hides_its_row():
    assert PR.compute([], [], [stored_item(7)], [ledger_row("demo-a#7")], None, set()) == []
    assert PR.compute([], [], [stored_item(7) | {"state": "done"}], [ledger_row("demo-a#7")], None, set()) == []


def test_a_row_with_no_item_and_a_row_with_the_board_unread_draw_as_before():
    assert [r["text"] for r in PR.compute([], [], [stored_item(8)], [ledger_row("")], None, set())] == ["asked in the chat"]
    assert [r["text"] for r in PR.compute([], [], None, [ledger_row("demo-a#7")], None, set())] == ["asked in the chat"]
