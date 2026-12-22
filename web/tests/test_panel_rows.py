"""The rows of the "Waiting for an answer" panel and its header number come from ONE list (panelrows.compute): the server sends the rows and `count`, and the page draws
both and counts nothing itself. THE RULE: a row is something owed to the owner IN THE CHAT. Work a board item tracks is no row. All names are invented."""

import time

from sala_web import panelrows as PR
from sala_web import stripproject as SP

NOW = int(time.time())


def line(text, ago=60, state="working", **more):
    return {"text": text, "state": state, "why": "", "sent": NOW - ago, "at": NOW - ago, **more}


def req(n, ago=60, item="", t=""):
    """An open ledger row (chatledger.fold shape) for the prompt with transcript id u<n>."""
    return {"id": f"p:u{n}", "aliases": [], "pts": (NOW - ago) * 1000, "t": t, "item": item}


def board_item(n, state="open", phase="agents"):
    return {"id": f"demo#{n}", "title": f"Item {n}", "state": state, "message_id": f"m-{n:08d}", "asked_at": NOW - 300, "progress_at": None, "phase": phase,
            "mover": "build-agent", "url": f"https://tracker.example.test/{n}", "progress": ""}


# ---- the rule: only what is owed in the chat is a row ----

def test_an_open_chat_request_with_no_item_is_a_row():
    got = PR.compute([line("what is the cause", 90, mid="u1")], [((), False)], [], [req(1, 90)])
    assert [(r["text"], r["state"], r["sent"]) for r in got] == [("what is the cause", "working", NOW - 90)]


def test_a_request_tracked_by_a_board_item_is_no_row_while_it_is_worked():
    lines = [line("fix the thing", 90, mid="u1")]
    assert PR.compute(lines, [((), False)], [], [req(1, 90, item="demo#1")]) == []
    assert PR.compute([], [], [], [req(1, 90, item="demo#1")]) == []      # with no line either


def test_a_board_item_alone_is_never_a_row():
    items = [board_item(1), board_item(2, phase="your-move"), board_item(3, "done")]
    assert PR.compute([], [], items, []) == []
    assert PR.compute([], [], items, None) == []


def test_a_request_with_an_item_is_drawn_again_only_for_what_the_chat_is_owed():
    held = line("asked, reply held", 120, state="answer-ready", mid="u1", answer="r1")
    got = PR.compute([held], [((), False)], [board_item(1)], [req(1, 120, item="demo#1")])
    assert [(r["text"], r["state"]) for r in got] == [("asked, reply held", "answer-ready")]


def test_the_input_lines_are_not_changed():
    rows = [line("a", mid="u1"), line("b", 5, mid="u2")]
    before = [dict(r) for r in rows]
    PR.compute(rows, [((), False)] * 2, [], [req(1), req(2, 5)])
    assert rows == before


def test_the_count_is_the_sum_of_the_rows_counts():
    rows = [line(f"line {n}", ago=n * 10 + 10, mid=f"u{n}") for n in range(5)]
    got = PR.compute(rows, [((), False)] * 5, [], [req(n, n * 10 + 10) for n in range(5)])
    assert [r["n"] for r in got] == [5]      # five open prompts with no item are one row that says how many


def test_the_ledger_says_which_requests_are_rows():
    lines = [line("answered one", 7200, mid="u1"), line("answered two", 6000, mid="u2"), line("still going", 120, mid="u3")]
    got = PR.compute(lines, [((), False)] * 3, [], [req(3, 120)])
    assert [r["text"] for r in got] == ["still going"]


def test_answer_ready_rows_keep_the_newest_first_order():
    ready = [line("old ready", 900, "answer-ready", mid="u1", answer="u-old"), line("new ready", 100, "answer-ready", mid="u2", answer="u-new"),
             line("working", 500, mid="u3")]
    got = PR.compute(ready, [((), False)] * 3, None, [req(1, 900), req(2, 100), req(3, 500)])
    assert [r["text"] for r in got] == ["new ready", "working", "old ready"]


def test_thirty_rows_are_thirty_rows_newest_first():
    lines = [line(f"line {n}", ago=100 + n, state="answer-ready", mid=f"u{n}", answer=f"r{n}") for n in range(30)]
    got = PR.compute(lines, [((), False)] * 30, [], [req(n, 100 + n) for n in range(30)])
    assert [r["text"] for r in got] == [f"line {n}" for n in range(30)]


def test_a_request_the_transcript_does_not_show_is_a_row_of_the_ledgers_words():
    got = PR.compute([], [], [], [req(9, 40, t="asked, not read yet")])
    assert [(r["text"], r["state"], r["mid"]) for r in got] == [("asked, not read yet", "working", "u9")]
    assert PR.compute([], [], [], [req(9, 40, t="")]) == []      # no words and no reply: nothing to name it by


# ---- one row for the session's open prompts, which opens into the requests ----

def test_three_open_prompts_are_one_row_that_lists_three_requests_newest_first_and_dates_the_oldest():
    lines = [line("first ask", 3000, mid="u1"), line("second ask", 2000, mid="u2"), line("third ask", 100, mid="u3")]
    got = PR.compute(lines, [((), False)] * 3, [], [req(1, 3000), req(2, 2000), req(3, 100)])
    assert len(got) == 1 and got[0]["n"] == 3 and got[0]["text"] == "third ask"
    assert got[0]["sent"] == NOW - 3000      # the oldest request's time
    assert [(q["mid"], q["text"], q["sent"]) for q in got[0]["reqs"]] == [("u3", "third ask", NOW - 100), ("u2", "second ask", NOW - 2000), ("u1", "first ask", NOW - 3000)]


def test_a_single_prompt_row_has_no_requests_list():
    got = PR.compute([line("only ask", 50, mid="u1")], [((), False)], [], [req(1, 50)])
    assert "n" not in got[0] and "reqs" not in got[0]


# ---- the title is the owner's own words ----

def test_own_words_skip_quoted_lines():
    assert SP.own_words("> quoted reply line\n> and more\nwhat I really ask") == "what I really ask"
    assert SP.title_of("> a quote\n\nmy words\n> another quote") == "my words"
    assert SP.title_of("> only a quote") == ""
    assert SP.title_of("   > indented quote\nmine") == "mine"


def test_a_row_titled_by_a_quote_only_message_takes_the_next_newest_prompts_words():
    lines = [line("older own words", 500, mid="u1"), line("", 50, mid="u2")]
    got = PR.compute(lines, [((), False)] * 2, [], [req(1, 500), req(2, 50)])
    assert got[0]["n"] == 2 and got[0]["text"] == "older own words" and got[0]["text"].startswith(">") is False


def test_the_ledgers_own_words_name_a_row_before_a_quote_does():
    got = PR.compute([line("", 50, mid="u1")], [((), False)], [], [req(1, 50)], texts={"p:u1": "my own line"})
    assert [r["text"] for r in got] == ["my own line"]
