"""The rows of the "In progress" panel and its header number come from ONE list (panelrows.compute): the server sends the rows and `count`, the length of that
list, and the page draws both and counts nothing itself. A finished row (a done board item, an answered line, a drawn reply) is no row, with no clock to
wait for. The cap is one sort and one slice over the final list. All names are invented."""

import time

from sala_web import panelrows as PR
from sala_web import requestitems as RI

NOW = int(time.time())


def line(text, ago=60, state="working", **more):
    return {"text": text, "state": state, "why": "", "sent": NOW - ago, "at": NOW - ago, **more}


def board_item(n, state="open", message_id=None, ago=300):
    return {"id": f"demo#{n}", "title": f"Item {n}", "state": state, "message_id": message_id, "asked_at": NOW - ago, "progress_at": None,
            "mover": "build-agent", "url": f"https://tracker.example.test/{n}", "progress": ""}


def test_the_count_is_the_length_of_the_list_with_and_without_the_board():
    rows = [line(f"line {n}", ago=n * 10) for n in range(5)]
    assert len(PR.compute(rows, [], None)) == 5
    both = PR.compute(rows, [((), False)] * 5, [board_item(1), board_item(2)])
    assert len(both) == 7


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


def test_the_cap_is_one_slice_newest_first_and_keeps_working_rows():
    lines = [line(f"line {n}", ago=1000 + n) for n in range(6)]
    items = [board_item(n, ago=10 * n + 1) for n in range(1, 8)]
    got = PR.compute(lines, [((), False)] * 6, items)
    assert len(got) == PR.ROWS_MAX == 8
    assert [r["sent"] for r in got] == sorted((r["sent"] for r in got), reverse=True)
    assert [r["item"]["id"] for r in got[:7]] == [f"demo#{n}" for n in range(1, 8)] and got[7]["text"] == "line 0"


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
