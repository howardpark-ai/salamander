"""The chat screen drawn from the chat store (chatview.py, GET /api/chat/thread by default; chatthread.py behind SALA_CHAT_FROM=transcript), without a browser.

Held here: a reply to a turn another session started (a relayed answer, which the transcript path leaves out unless it carries the owner's mark) is held inside the
causal rule's day (tests/test_chat_view_hold.py has the rule) and drawn past it; a line the
reconcile job filled in is drawn marked `recovered`, whether or not the transcript holds a copy; for an ordinary turn, whose store lines the hooks wrote, the new thread
equals the old transcript thread message for message; a reply to sessions only is not drawn even where the transcript would draw it; the words a turn writes on
the way to a tool call still come from the transcript and have their board ids linked (the rules of link_ids); pages by store number give every message once, in order;
the flag and the route (the default, and SALA_CHAT_FROM=transcript). Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import shutil
import urllib.request
from datetime import datetime, timezone

import pytest

import test_chatturns as TT
from conftest import NAME as SERVED_NAME, transcript_file
from sala_web import chatstore as CS
from sala_web import chatthread as T
from sala_web import chatview as CV
from sala_web import sessions as S
from sala_web import transcript as TR
from test_chat_thread import queued_peer, said, write
from test_chatturns import OWNER, assistant, human, peer

SID = "11111111-2222-3333-4444-555555555555"
NAME = "alpha"
CWD = "/w/demo"
RELAY = "Another Claude session sent a message:\nfrom: beta-dev\n\n"


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_age_roll(monkeypatch):
    monkeypatch.setattr(CS, "ROLL_DAYS", 10 ** 6)
    monkeypatch.setattr(CS, "SIDE_DAYS", 10 ** 6)


def ms(minute: int, second: int = 0) -> int:
    """The epoch milliseconds of the minute test_chatturns.ts(minute) writes."""
    return int(datetime(2026, 10, 14, 10, minute, second, tzinfo=timezone.utc).timestamp() * 1000)


def home(tmp_path, lines):
    """(state dir, projects dir) with the transcript `lines` written."""
    root = tmp_path / "state"
    root.mkdir()
    p = tmp_path / "projects" / TR.project_slug(CWD) / f"{SID}.jsonl"
    p.parent.mkdir(parents=True)
    write(p, lines)
    return root, tmp_path / "projects"


def sess(status: str = "idle"):
    return S.Session(pid=1, session_id=SID, name=NAME, cwd=CWD, status=status, tmux="")


def ask(root, projects, old: bool = False, n: int = 100, **page):
    kw = dict(name=NAME, sess=sess(), projects_dir=projects, owner=OWNER, n=n, before=None, after=None, host="", cache={}, state_dir=root)
    if old:
        return T.answer(rest=False, **{**kw, "around": None, **page})
    return CV.answer(**{**kw, **page})


def asked(root, projects, **page) -> list[tuple[str, str]]:
    return said(ask(root, projects, **page)["messages"])


# ── the case that started it: a relayed answer ─────────────────────────────────────────────────────────────
RELAYED = "Option two is ready: the migration needs two steps."


def relay_lines():
    return [human("hello", 1), assistant("Hi.", 2), peer(RELAY + "which option?", 5), assistant(RELAYED, 6)]


def relay_store(root):
    CS.write_input(root, NAME, "hello", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Hi.", ts_ms=ms(2, 3))
    CS.write_reply(root, NAME, RELAYED, ts_ms=ms(6, 3))


def test_a_reply_in_a_turn_another_session_started_waits_inside_the_rules_window(tmp_path):
    """The owner's rule: a non-urgent reply to a turn he did not start is held (tests/test_chat_view_hold.py). It is not drawn."""
    root, projects = home(tmp_path, relay_lines())
    CS.write_input(root, NAME, "hello", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Hi.", ts_ms=ms(2, 3))
    CS.write_input(root, NAME, RELAY + "which option?", "hook-prompt", ts_ms=ms(5))
    CS.write_reply(root, NAME, RELAYED, ts_ms=ms(6, 3))
    assert asked(root, projects, now=ms(7) / 1000) == [("user", "hello"), ("assistant", "Hi.")]


def test_a_reply_in_a_turn_another_session_started_is_drawn_past_the_rules_window(tmp_path):
    root, projects = home(tmp_path, relay_lines())
    relay_store(root)
    assert ("assistant", RELAYED) not in said(ask(root, projects, old=True)["messages"]), "the old path hides it"
    page = ask(root, projects)
    assert said(page["messages"]) == [("user", "hello"), ("assistant", "Hi."), ("assistant", RELAYED)]
    assert page["messages"][-1]["uuid"] == f"r:{NAME}:3", "built from the store line alone"
    assert page["messages"][-1]["ts"].startswith("2026-10-14T10:06:03")
    assert page["start"] is True and page["offset"] == 3 and page["busy"] is False


def test_the_owners_mark_is_taken_off_a_reply_the_store_holds_alone(tmp_path):
    root, projects = home(tmp_path, [peer(RELAY + "ping", 5)])
    CS.write_reply(root, NAME, f"[for {OWNER}] [answer] Shipped.", ts_ms=ms(6))
    assert asked(root, projects) == [("assistant", "Shipped.")]


def test_a_reply_to_sessions_only_and_a_refused_one_are_not_drawn_even_where_the_transcript_draws_them(tmp_path):
    lines = [human("go", 1), assistant("ack, done.", 2), human("again", 3), assistant("Second.", 4)]
    root, projects = home(tmp_path, lines)
    CS.write_input(root, NAME, "go", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "[sessions only] ack, done.", ts_ms=ms(2, 2))
    CS.write_input(root, NAME, "again", "hook-prompt", ts_ms=ms(3))
    CS.write_reply(root, NAME, "Second.", ts_ms=ms(4, 2), status="refused")
    assert ("assistant", "ack, done.") in said(ask(root, projects, old=True)["messages"])
    assert asked(root, projects) == [("user", "go"), ("user", "again")]


def test_a_message_delivered_to_the_session_is_not_drawn(tmp_path):
    root, projects = home(tmp_path, relay_lines())
    CS.write_input(root, NAME, RELAY + "which option?", "hook-prompt", ts_ms=ms(5))
    CS.write_reply(root, NAME, RELAYED, ts_ms=ms(6, 3))
    assert asked(root, projects, now=ms(7) / 1000) == [], "the message is not drawn and its reply waits"
    assert asked(root, projects, now=ms(7) / 1000 + 3 * 86400) == [], "days later the reply still waits"


# ── the stub: a reply that needs no answer ────────────────────────────────────────────────────────────────
NO_REPLY = "No response requested."


def stub_store(root, delivered: bool, text: str = NO_REPLY):
    if delivered:
        CS.write_input(root, NAME, RELAY + "FYI, the slides are drawn.", "hook-prompt", ts_ms=ms(5))
    else:
        CS.write_input(root, NAME, "Anything new?", "hook-prompt", ts_ms=ms(5))
    if delivered:      # a line already on disk (write_reply writes none for a delivered message's turn now): the screen still hides it
        CS.append(root, NAME, frm=NAME, to="user", body=text, src="hook-stop", ts_ms=ms(6, 3))
    else:
        CS.write_reply(root, NAME, text, ts_ms=ms(6, 3))


def stub_lines(delivered: bool, text: str = NO_REPLY):
    first = peer(RELAY + "FYI, the slides are drawn.", 5) if delivered else human("Anything new?", 5)
    return [first, assistant(text, 6)]


def test_the_stub_reply_of_a_delivered_message_is_not_drawn(tmp_path):
    root, projects = home(tmp_path, stub_lines(True))
    stub_store(root, True)
    assert asked(root, projects) == []


def test_the_stub_reply_with_spaces_around_it_is_not_drawn_and_a_later_reply_is(tmp_path):
    root, projects = home(tmp_path, stub_lines(True, "  " + NO_REPLY + "\n") + [human("Status?", 7), assistant("Drawn.", 8)])
    stub_store(root, True, "  " + NO_REPLY + "\n")
    CS.write_input(root, NAME, "Status?", "hook-prompt", ts_ms=ms(7))
    CS.write_reply(root, NAME, "Drawn.", ts_ms=ms(8, 3))
    assert asked(root, projects) == [("user", "Status?"), ("assistant", "Drawn.")]


def test_the_stub_reply_to_the_owners_own_message_is_drawn(tmp_path):
    root, projects = home(tmp_path, stub_lines(False))
    stub_store(root, False)
    assert asked(root, projects) == [("user", "Anything new?"), ("assistant", NO_REPLY)]


@pytest.mark.parametrize("text", [NO_REPLY + " Thanks", "Thanks. " + NO_REPLY, NO_REPLY + "\n\nSee item 7."])
def test_a_reply_that_only_contains_the_stub_is_drawn(tmp_path, text):
    root, projects = home(tmp_path, stub_lines(True, text))
    stub_store(root, True, f"[for {OWNER}] {text}")
    assert asked(root, projects) == [("assistant", text)]


def test_a_hidden_stub_takes_no_copy_of_a_later_reply_that_quotes_it(tmp_path):
    """The transcript draws no copy of the stub, so the words of the stub inside a later reply must not make that reply's copy the stub's."""
    quoting = f"The worker replied {NO_REPLY} to the ping, so the slides stand."
    reply = assistant(f"[pre-answer] {quoting}", 8)
    root, projects = home(tmp_path, [peer(RELAY + "FYI, the slides are drawn.", 5), peer(RELAY + "what did the worker say?", 7), reply])
    (root / "chat-rendered.log").write_text(f"2026-01-01T00:00:00+00:00\t{NAME}\t{reply['uuid']}\tassistant\t000000000000\ttext\n")      # the page drew it: it stays
    stub_store(root, True)
    CS.write_input(root, NAME, RELAY + "what did the worker say?", "hook-prompt", ts_ms=ms(7))
    CS.append(root, NAME, frm=NAME, to="user", label="pre-answer", body=quoting, src="hook-stop", ts_ms=ms(8, 3))
    assert asked(root, projects) == [("assistant", quoting)]


@pytest.mark.parametrize("status", ["ok", "refused"])
def test_a_stub_with_no_copy_takes_none_from_a_later_reply_whether_or_not_it_is_drawn(tmp_path, status):
    """A stub of a turn the owner started is drawn, and a refused one is not: neither is a reply that may take another reply's copy for its own."""
    quoting = f"The worker replied {NO_REPLY} to the ping, so the slides stand."
    root, projects = home(tmp_path, [human("Anything new?", 5), human("And the worker?", 7), assistant(quoting, 8)])
    CS.write_input(root, NAME, "Anything new?", "hook-prompt", ts_ms=ms(5))
    CS.append(root, NAME, frm=NAME, to="user", body=NO_REPLY, status=status, src="hook-stop", ts_ms=ms(6, 3))
    CS.write_input(root, NAME, "And the worker?", "hook-prompt", ts_ms=ms(7))
    CS.write_reply(root, NAME, quoting, ts_ms=ms(8, 3))
    drawn = [text for who, text in asked(root, projects) if who == "assistant"]
    assert drawn == ([NO_REPLY] if status == "ok" else []) + [quoting]


def test_a_hidden_stub_stays_in_the_store_and_is_not_a_page_line(tmp_path):
    root, projects = home(tmp_path, stub_lines(True))
    stub_store(root, True)
    assert any(r["body"] == NO_REPLY for r in CS.lines(root, NAME))
    page = ask(root, projects)
    assert page["messages"] == [] and page["offset"] == 0


# ── a recovered line ───────────────────────────────────────────────────────────────────────────────────────
def test_a_recovered_line_is_drawn_with_the_mark_when_the_transcript_has_no_copy(tmp_path):
    root, projects = home(tmp_path, [human("go", 1), peer(RELAY + "status?", 5)])
    CS.write_input(root, NAME, "go", "hook-prompt", ts_ms=ms(1))
    CS.append_recovered(root, NAME, "The session stopped; the last step was the export.", ms(7))
    msgs = ask(root, projects)["messages"]
    assert said(msgs) == [("user", "go"), ("assistant", "The session stopped; the last step was the export.")]
    assert [m.get("recovered") for m in msgs] == [None, True]


def test_a_recovered_line_keeps_the_mark_when_the_transcript_draws_the_same_reply(tmp_path):
    root, projects = home(tmp_path, [human("go", 1), assistant("Half done.", 2)])
    CS.write_input(root, NAME, "go", "hook-prompt", ts_ms=ms(1))
    CS.append_recovered(root, NAME, "Half done.", ms(2))
    msgs = ask(root, projects)["messages"]
    assert said(msgs) == [("user", "go"), ("assistant", "Half done.")]
    assert msgs[1].get("recovered") is True and msgs[1]["uuid"] != f"r:{NAME}:2", "the transcript's own message, marked"
    assert "recovered" not in msgs[0]


# ── the same thread as the transcript's, for an ordinary turn ────────────────────────────────────────────────
def ordinary_lines():
    return [human("What is open?", 1), assistant("Looking.", 2, stop="tool_use", tool=True), TT.tool_result(3), assistant("Two things.", 4),
            human("And the second one?", 5), assistant("It waits for review.", 6),
            human("[for x] noted", 7), assistant(f"[for {OWNER}] [answer] Thanks, closing.", 8)]


def ordinary_store(root):
    CS.write_input(root, NAME, "What is open?", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Two things.", ts_ms=ms(4, 2))
    CS.write_input(root, NAME, "And the second one?", "web", ts_ms=ms(5))
    CS.write_input(root, NAME, "And the second one?", "hook-prompt", ts_ms=ms(5, 1))     # the terminal's copy: a claim, not a line
    CS.write_reply(root, NAME, "It waits for review.", ts_ms=ms(6, 2))
    CS.write_input(root, NAME, "[for x] noted", "hook-prompt", ts_ms=ms(7))
    CS.write_reply(root, NAME, f"[for {OWNER}] [answer] Thanks, closing.", ts_ms=ms(8, 2))


def test_for_an_ordinary_turn_the_new_thread_equals_the_old_one(tmp_path):
    root, projects = home(tmp_path, ordinary_lines())
    ordinary_store(root)
    old, new = ask(root, projects, old=True), ask(root, projects)
    assert new["messages"] == old["messages"] and len(new["messages"]) == 7, "narration included: it comes from the transcript"
    assert said(new["messages"])[1] == ("assistant", "Looking.")
    assert set(new) == set(old) - {"later"}
    assert new["busy"] == old["busy"] and new["cards"] == old["cards"] and new["start"] is True


def test_a_page_of_the_old_thread_with_the_replies_the_old_path_hid_is_the_old_thread_plus_them(tmp_path):
    lines = ordinary_lines() + [peer(RELAY + "which option?", 9), assistant(RELAYED, 10)]
    root, projects = home(tmp_path, lines)
    ordinary_store(root)
    CS.write_reply(root, NAME, RELAYED, ts_ms=ms(10, 2))
    old, new = ask(root, projects, old=True)["messages"], ask(root, projects)["messages"]
    assert new[:-1] == old and said(new)[-1] == ("assistant", RELAYED)


def test_with_no_store_line_the_transcript_is_drawn_as_the_old_path_draws_it_and_with_no_transcript_the_store_alone_draws(tmp_path):
    root, projects = home(tmp_path, ordinary_lines())
    assert ask(root, projects)["messages"] == ask(root, projects, old=True)["messages"] != []
    assert ask(root, projects, n=3)["before"] == ask(root, projects, n=3, old=True)["before"]
    ordinary_store(root)
    page = CV.answer(name=NAME, sess=None, projects_dir=projects, owner=OWNER, n=100, before=None, after=None, host="", cache={}, state_dir=root)
    assert said(page["messages"]) == [("user", "What is open?"), ("assistant", "Two things."), ("user", "And the second one?"),
                                      ("assistant", "It waits for review."), ("user", "[for x] noted"), ("assistant", "Thanks, closing.")]
    assert page["start"] is True


# ── mid-turn lines: from the transcript, ids linked ──────────────────────────────────────────────────────────
WEBS = {"alpha-board": "https://board.example.test/alpha-board", "beta-board": "https://board.example.test/dev", "gamma-board": "https://board.example.test/founder"}


def test_link_ids_links_the_three_boards_by_shape_and_leaves_the_rest():
    link = lambda t: CV.link_ids(t, WEBS)       # noqa: E731
    assert link("see alpha-board\x2312.") == "see [alpha-board\x2312](https://board.example.test/alpha-board/items/12)."
    assert link("beta-board\x23s457 and gamma-board\x2359") == \
        "[beta-board\x23s457](https://board.example.test/dev/items/457) and [gamma-board\x2359](https://board.example.test/founder/items/59)"
    assert link("alpha-board\x237, #8 and #9") == ("[alpha-board\x237](https://board.example.test/alpha-board/items/7), [#8](https://board.example.test/alpha-board/items/8) and "
                                           "[#9](https://board.example.test/alpha-board/items/9)")
    for plain in ("`alpha-board\x2312`", "```\nalpha-board\x2312\n```", "[alpha-board\x2312](https://x.example/1)", "https://x.example/alpha-board\x2312", "myalpha-board\x2312", "alpha-board\x23012",
                  "alpha-board\x2312abc", "other#12", "alpha-board\x23"):
        assert link(plain) == plain, plain
    assert CV.link_ids("alpha-board\x2312", {}) == "alpha-board\x2312" and CV.link_ids("alpha-board\x2312", {"alpha-board": ""}) == "alpha-board\x2312", "a board with no address is left as written"
    assert link("alpha-board\x2312" + chr(0xACFC)).startswith("[alpha-board\x2312](https://board.example.test/alpha-board/items/12)" + chr(0xACFC))


def test_the_words_written_on_the_way_to_a_tool_call_come_from_the_transcript_with_their_ids_linked(tmp_path):
    lines = [human("go", 1), assistant("Checking alpha-board\x2312, #13 and `alpha-board\x239` now.", 2, stop="tool_use", tool=True), TT.tool_result(3),
             assistant("Done: alpha-board\x2312 is closed.", 4)]
    root, projects = home(tmp_path, lines)
    CS.write_input(root, NAME, "go", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Done: alpha-board\x2312 is closed.", ts_ms=ms(4, 2))
    msgs = ask(root, projects, webs=WEBS)["messages"]
    assert said(msgs) == [("user", "go"),
                          ("assistant", "Checking [alpha-board\x2312](https://board.example.test/alpha-board/items/12), [#13](https://board.example.test/alpha-board/items/13) "
                                        "and `alpha-board\x239` now."),
                          ("assistant", "Done: alpha-board\x2312 is closed.")], "a final reply is the reply-links mod's, drawn as the transcript has it"
    assert said(ask(root, projects)["messages"])[1][1].startswith("Checking alpha-board\x2312, #13"), "no address known: as written"
    assert said(ask(root, projects, old=True)["messages"])[1][1].startswith("Checking alpha-board\x2312,")


def test_real_thinking_stays_out_of_the_thread_as_on_the_old_path(tmp_path):
    narr = assistant("x", 2, stop="tool_use", tool=True)
    narr["message"]["content"][0] = {"type": "thinking", "thinking": "Reading alpha-board\x235 first.", "signature": ""}
    root, projects = home(tmp_path, [human("go", 1), narr, TT.tool_result(3), assistant("Done.", 4)])
    CS.write_input(root, NAME, "go", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Done.", ts_ms=ms(4, 2))
    got = asked(root, projects, webs=WEBS)
    assert got == asked(root, projects, old=True) and got == [("user", "go"), ("assistant", "Done.")]


# ── pages ─────────────────────────────────────────────────────────────────────────────────────────────────────
def many(root, tmp_path, turns: int = 6):
    lines, base = [], 1
    for i in range(turns):
        t = base + i * 3
        lines += [human(f"q{i}", t), assistant(f"working {i}", t + 1, stop="tool_use", tool=True), TT.tool_result(t + 1), assistant(f"a{i}", t + 2)]
    return lines


def test_pages_by_store_number_give_every_message_once_in_order(tmp_path):
    lines = many(None, tmp_path)
    root, projects = home(tmp_path, lines)
    for i in range(6):
        t = 1 + i * 3
        CS.write_input(root, NAME, f"q{i}", "hook-prompt", ts_ms=ms(t))
        CS.write_reply(root, NAME, f"a{i}", ts_ms=ms(t + 2, 2))
    whole = ask(root, projects)["messages"]
    assert len(whole) == 18
    got, page = [], ask(root, projects, n=4)
    got = page["messages"]
    assert page["start"] is False and page["before"] > 0
    while not page["start"]:
        page = ask(root, projects, n=4, before=str(page["before"]))
        got = page["messages"] + got
    assert [m["uuid"] for m in got] == [m["uuid"] for m in whole] and got == whole
    fwd, cur = [], ask(root, projects, n=4, after="0")
    while True:
        fwd += cur["messages"]
        if cur["end"]:
            break
        cur = ask(root, projects, n=4, after=str(cur["after"]))
    assert fwd == whole
    for bad in ("x", "-1", "1.5", ""):
        with pytest.raises(TR.BadCursor):
            ask(root, projects, before=bad)


# ── transcript history older than the store's first line ─────────────────────────────────────────────────────
def on_day(d, day: int, hour: int, minute: int):
    d["timestamp"] = f"2026-10-{day:02d}T{hour:02d}:{minute:02d}:00.000Z"
    return d


def history_lines(days: int = 3):
    """`days` turns on Oct 13, one a day apart in the same hours, which the store never held, then the turns of Oct 14 that it does."""
    lines = []
    for i in range(days):
        lines += [on_day(human(f"old question {i}", 0), 13, 8 + i, 0), on_day(assistant(f"old answer {i}", 0), 13, 8 + i, 1)]
    for i in range(3):
        t = 1 + i * 3
        lines += [human(f"q{i}", t), assistant(f"working {i}", t + 1, stop="tool_use", tool=True), TT.tool_result(t + 1), assistant(f"a{i}", t + 2)]
    return lines


def history_store(root, first_second: int = 0):
    for i in range(3):
        t = 1 + i * 3
        CS.write_input(root, NAME, f"q{i}", "hook-prompt", ts_ms=ms(t, first_second if i == 0 else 0))
        CS.write_reply(root, NAME, f"a{i}", ts_ms=ms(t + 2, 2))


def back_to_start(root, projects, n: int, **first):
    """Every page from the newest back to `start`: (all messages in order, the number of pages)."""
    page = ask(root, projects, n=n, **first)
    got, pages = page["messages"], 1
    while not page["start"]:
        assert pages < 60, "paging does not end"
        page = ask(root, projects, n=n, before=str(page["before"]))
        got = page["messages"] + got
        pages += 1
    return got, pages


@pytest.mark.parametrize("n", [1, 2, 3, 5, 7, 100])
def test_history_older_than_the_stores_first_line_is_paged_back_into(tmp_path, n):
    root, projects = home(tmp_path, history_lines())
    history_store(root)
    old = ask(root, projects, old=True, n=1000)
    assert len(old["messages"]) == 6 + 3 * 3 and old["start"] is True
    got, pages = back_to_start(root, projects, n)
    assert [m["uuid"] for m in got] == [m["uuid"] for m in old["messages"]], "every message once, in order"
    assert said(got) == said(old["messages"])
    assert pages > 1 and said(got)[0] == ("user", "old question 0")


def test_the_page_that_reaches_the_stores_start_is_not_the_start_while_the_transcript_goes_back_further(tmp_path):
    root, projects = home(tmp_path, history_lines())
    history_store(root)
    page = ask(root, projects, n=100)
    assert page["start"] is False and page["before"] >= CV.TBASE and said(page["messages"])[0] == ("user", "q0")
    older = ask(root, projects, n=100, before=str(page["before"]))
    assert older["start"] is True and older["before"] == 0
    assert said(older["messages"])[0] == ("user", "old question 0") and said(older["messages"])[-1] == ("assistant", "old answer 2")
    for bad in ("x", "-1", "1.5", "", str(CV.TBASE + 3)):
        with pytest.raises(TR.BadCursor):
            ask(root, projects, before=bad)


def test_with_no_history_before_the_store_the_first_page_is_the_start(tmp_path):
    root, projects = home(tmp_path, history_lines(0))
    history_store(root)
    page = ask(root, projects, n=100)
    assert page["start"] is True and page["before"] == 0 and len(page["messages"]) == 9


def test_no_message_is_drawn_twice_or_lost_where_the_stores_first_line_meets_the_transcript(tmp_path):
    # the store's first line is two seconds after the transcript's copy of it: the copy is older than the store, and still one message
    root, projects = home(tmp_path, history_lines())
    history_store(root, first_second=2)
    old = ask(root, projects, old=True, n=1000)
    for n in (1, 2, 4, 100):
        got, _ = back_to_start(root, projects, n)
        ids = [m["uuid"] for m in got]
        assert len(ids) == len(set(ids)), n
        assert ids == [m["uuid"] for m in old["messages"]], n


def test_a_reply_a_turn_another_session_started_is_drawn_past_the_rules_window_with_the_history_before_the_store(tmp_path):
    lines = [on_day(human("old question", 0), 13, 9, 0), on_day(assistant("old answer", 0), 13, 9, 1)] + relay_lines()
    root, projects = home(tmp_path, lines)
    relay_store(root)
    got, pages = back_to_start(root, projects, 100)
    assert said(got) == [("user", "old question"), ("assistant", "old answer"), ("user", "hello"), ("assistant", "Hi."), ("assistant", RELAYED)] and pages == 2
    assert ask(root, projects)["messages"][-1]["uuid"] == f"r:{NAME}:3"


# ── the flag and the route ──────────────────────────────────────────────────────────────────────────────────────
def test_the_flag_names_the_old_path(monkeypatch):
    monkeypatch.delenv(CV.FLAG, raising=False)
    assert CV.from_transcript() is False
    for v in ("transcript", " Transcript "):
        monkeypatch.setenv(CV.FLAG, v)
        assert CV.from_transcript() is True
    for v in ("", "store", "off"):
        monkeypatch.setenv(CV.FLAG, v)
        assert CV.from_transcript() is False


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def test_the_route_draws_from_the_store_by_default_and_from_the_transcript_with_the_flag(served, monkeypatch, before_the_switch):
    monkeypatch.setenv("SALA_CHAT_SESSION", SERVED_NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    write(transcript_file(served), relay_lines())
    root = served["settings"].sala_state_dir
    root.mkdir(parents=True, exist_ok=True)
    CS.write_input(root, SERVED_NAME, "hello", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, SERVED_NAME, "Hi.", ts_ms=ms(2, 3))
    CS.write_reply(root, SERVED_NAME, RELAYED, ts_ms=ms(6, 3))
    url = served["url"] + "/api/chat/thread"
    monkeypatch.delenv(CV.FLAG, raising=False)
    assert said(get(url)["messages"])[-1] == ("assistant", RELAYED)
    assert [t for r, t in said(get(url + "?before=999")["messages"])] == ["hello", "Hi.", RELAYED]
    monkeypatch.setenv(CV.FLAG, "transcript")
    old = said(get(url)["messages"])
    assert ("assistant", RELAYED) not in old and old[:2] == [("user", "hello"), ("assistant", "Hi.")]
    monkeypatch.delenv(CV.FLAG)
    assert said(get(url + "?around=0")["messages"]) == old, "`around` is a transcript position: the old path answers"


# ── a line with pasted content, and a message delivered long after its store line ────────────────────────────
PNG = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0K"}}
TAGGED = ('[Image #4]\n\n<pasted_content id="77">\n Rowan wrote the table again\nwhy is it broken?\n\n'
          '<system-reminder>sent from: PC web (Chrome, Windows), web build abc123</system-reminder>\n</pasted_content id="77">')


def no_tags(msgs):
    for m in msgs:
        for b in m["blocks"]:
            assert "<pasted_content" not in b.get("text", "") and "system-reminder" not in b.get("text", ""), b


def test_a_user_line_with_an_image_and_pasted_content_is_drawn_once_without_tags(tmp_path):
    lines = [human([{"type": "text", "text": TAGGED}, PNG], 1), assistant("Fixed the table.", 2)]
    root, projects = home(tmp_path, lines)
    CS.write_input(root, NAME, TAGGED, "hook-prompt", ts_ms=ms(1, 1))
    CS.write_reply(root, NAME, "Fixed the table.", ts_ms=ms(2, 2))
    msgs = ask(root, projects)["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"], "one copy of the user line"
    assert not msgs[0]["uuid"].startswith("r:"), "the transcript's copy is the one drawn"
    assert any(b["kind"] == "image" for b in msgs[0]["blocks"])
    no_tags(msgs)
    assert "Rowan wrote the table again" in said(msgs)[0][1]


def test_a_user_line_the_transcript_lacks_is_drawn_without_tags(tmp_path):
    root, projects = home(tmp_path, [assistant("Fixed.", 2)])
    CS.write_input(root, NAME, TAGGED, "web", ts_ms=ms(1))
    CS.write_input(root, NAME, "<system-reminder>sent from: PC web</system-reminder>", "web", ts_ms=ms(1, 5))
    msgs = ask(root, projects)["messages"]
    users = [m for m in msgs if m["role"] == "user"]
    assert len(users) == 1 and users[0]["uuid"].startswith("r:")
    no_tags(msgs)
    assert said(users)[0][1].startswith("[Image #4]") and "why is it broken?" in said(users)[0][1]


def queued_lines(turns: int):
    """A message the owner queued at minute 1 that the session took up at minute 50, after `turns` other turns (two a minute): (transcript lines, store writer)."""
    lines = []
    for i in range(turns):
        t = 2 + i // 2
        lines += [human(f"beta {i}", t), assistant(f"gamma {i}", t)]
    lines += [human("queued Rowan question", 50), assistant("queued answer", 51)]

    def store(root):
        CS.write_input(root, NAME, "queued Rowan question", "hook-prompt", ts_ms=ms(1))
        for i in range(turns):
            CS.write_input(root, NAME, f"beta {i}", "hook-prompt", ts_ms=ms(2 + i // 2, 20 * (i % 2)))
            CS.write_reply(root, NAME, f"gamma {i}", ts_ms=ms(2 + i // 2, 20 * (i % 2) + 2))
        CS.write_reply(root, NAME, "queued answer", ts_ms=ms(51, 2))
    return lines, store


@pytest.mark.parametrize("n", [1, 2, 3, 7])
def test_a_queued_line_far_before_its_delivery_is_drawn_once_at_any_page_size(tmp_path, n):
    lines, store = queued_lines(10)
    root, projects = home(tmp_path, lines)
    store(root)
    got, pages = back_to_start(root, projects, n)
    ids = [m["uuid"] for m in got]
    assert len(ids) == len(set(ids)), "a uuid repeats"
    assert sum(1 for r, t in said(got) if t == "queued Rowan question") == 1
    assert len(got) == 2 * 10 + 2


def test_a_burst_of_more_store_lines_than_a_page_between_a_queued_line_and_its_delivery_does_not_repeat_it(tmp_path):
    lines, store = queued_lines(60)
    root, projects = home(tmp_path, lines)
    store(root)
    got, pages = back_to_start(root, projects, 50)
    assert pages > 1
    ids = [m["uuid"] for m in got]
    assert len(ids) == len(set(ids))
    assert sum(1 for r, t in said(got) if t == "queued Rowan question") == 1


def test_walks_at_several_page_sizes_give_the_same_messages(tmp_path):
    lines, store = queued_lines(10)
    root, projects = home(tmp_path, lines)
    store(root)
    want = sorted(said(ask(root, projects, n=1000)["messages"]))
    for n in (1, 2, 3, 5, 7, 50, 100):
        got, _ = back_to_start(root, projects, n)
        assert sorted(said(got)) == want, n
        assert len({m["uuid"] for m in got}) == len(got), n


# ── one message the store wrote as two lines ─────────────────────────────────────────────────────────────────
WORDS = "Rowan wrote the table again\nwhy is it broken?"
WRAPPED = ('[Image #38]\n\n<pasted_content id="5">\n' + WORDS + '\n\n'
           '<system-reminder>sent from: PC web, web build abc123</system-reminder>\n</pasted_content id="5">')


def twin_store(root, first_ms: int, gap_ms: int = 150):
    """The words line, then the chip line with the same words `gap_ms` later."""
    CS.write_input(root, NAME, WORDS, "web", ts_ms=first_ms)
    CS.write_input(root, NAME, WRAPPED, "web", ts_ms=first_ms + gap_ms)


def users(msgs):
    return [m for m in msgs if m["role"] == "user"]


@pytest.mark.parametrize("n", [1, 2, 3, 7, 1000])
def test_a_user_message_stored_as_two_lines_is_drawn_once_at_any_page_size(tmp_path, n):
    lines = [human("hello", 1), assistant("Hi.", 2), human([{"type": "text", "text": WRAPPED}, PNG], 3), assistant("Fixed.", 4)]
    root, projects = home(tmp_path, lines)
    CS.write_input(root, NAME, "hello", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Hi.", ts_ms=ms(2, 3))
    twin_store(root, ms(3, 1))
    CS.write_reply(root, NAME, "Fixed.", ts_ms=ms(4, 3))
    want = sorted(said(ask(root, projects, n=1000)["messages"]))
    got, _ = back_to_start(root, projects, n)
    ids = [m["uuid"] for m in got]
    assert len(ids) == len(set(ids)) == 4, ids
    assert len(users(got)) == 2 and not any(i.startswith("r:") for i in ids), "the transcript's copy is the one drawn"
    assert sorted(said(got)) == want


def test_two_store_lines_of_one_message_the_transcript_lacks_draw_the_one_with_the_chip(tmp_path):
    root, projects = home(tmp_path, [assistant("Fixed.", 4)])
    twin_store(root, ms(3, 1))
    for n in (1, 2, 1000):
        got, _ = back_to_start(root, projects, n)
        found = users(got)
        assert len(found) == 1, (n, said(got))
        assert found[0]["uuid"].startswith("r:") and said(found)[0][1].startswith("[Image #38]")
        no_tags(found)


def test_identical_messages_minutes_apart_each_with_a_transcript_copy_are_both_drawn(tmp_path):
    root, projects = home(tmp_path, [human(WORDS, 3), assistant("a", 4), human(WORDS, 13), assistant("b", 14)])
    CS.write_input(root, NAME, WORDS, "web", ts_ms=ms(3, 1))
    CS.write_input(root, NAME, WORDS, "web", ts_ms=ms(13, 1))
    for n in (1, 2, 1000):
        got, _ = back_to_start(root, projects, n)
        assert len(users(got)) == 2 and len({m["uuid"] for m in got}) == len(got), (n, said(got))


@pytest.mark.parametrize("n", [1, 2, 1000])
def test_identical_messages_two_seconds_apart_each_with_a_transcript_copy_are_both_drawn(tmp_path, n):
    root, projects = home(tmp_path, [human(WORDS, 3), human(WORDS, 3), assistant("a", 4)])
    CS.write_input(root, NAME, WORDS, "web", ts_ms=ms(3, 1))
    CS.write_input(root, NAME, WORDS, "web", ts_ms=ms(3, 3))
    got, _ = back_to_start(root, projects, n)
    assert len(users(got)) == 2 and not any(m["uuid"].startswith("r:") for m in got), said(got)


def test_a_different_message_between_two_store_lines_leaves_them_drawn(tmp_path):
    root, projects = home(tmp_path, [human(WORDS, 3), human("something else", 3), human(WORDS, 4)])
    CS.write_input(root, NAME, WORDS, "web", ts_ms=ms(3, 1))
    CS.write_input(root, NAME, "something else", "web", ts_ms=ms(3, 2))
    CS.write_input(root, NAME, WORDS, "web", ts_ms=ms(3, 40))
    got, _ = back_to_start(root, projects, 1000)
    assert [t for _, t in said(got)].count(WORDS) == 2 and "something else" in [t for _, t in said(got)]


# ── a file that is no image, sent from the web: the terminal types its path as plain text ───────────────────────
HEX = "0123456789abcdef0123456789abcdef"
VIDEO = f"/srv/u/uploads/{HEX}/clip.mp4"
PDF = f"/srv/u/uploads/{HEX[::-1]}/report.pdf"


def file_thread(tmp_path, body: str, typed: str, uploads, transcript_extra=()):
    root, projects = home(tmp_path, [human(typed, 1), *transcript_extra, assistant("Seen.", 2)])
    CS.write_input(root, NAME, body, "web", ts_ms=ms(1), uploads=uploads)
    CS.write_reply(root, NAME, "Seen.", ts_ms=ms(2, 3))
    return ask(root, projects)["messages"]


def kinds(m) -> list[str]:
    return [b["kind"] for b in m["blocks"]]


def test_a_video_alone_is_one_message_with_a_player_block_and_its_path_is_never_the_message(tmp_path):
    msgs = file_thread(tmp_path, "", VIDEO, [(VIDEO, False)])
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    user = msgs[0]
    assert kinds(user) == ["upload"] and user["blocks"][0] == {"kind": "upload", "ref": f"{HEX}/clip.mp4", "name": "clip.mp4", "video": True}
    assert VIDEO not in json.dumps(msgs) and "/srv/u" not in json.dumps(msgs)


def test_a_video_with_words_keeps_the_words_and_drops_the_path(tmp_path):
    msgs = file_thread(tmp_path, "look at this", f"{VIDEO} look at this", [(VIDEO, False)])
    assert kinds(msgs[0]) == ["upload", "text"] and msgs[0]["blocks"][1]["text"] == "look at this"
    assert msgs[0]["blocks"][0]["video"] is True and VIDEO not in json.dumps(msgs)


def test_two_files_in_order_are_two_blocks_and_a_pdf_is_no_video(tmp_path):
    msgs = file_thread(tmp_path, "both", f"{VIDEO} {PDF} both", [(VIDEO, False), (PDF, False)])
    assert [(b["name"], b["video"]) for b in msgs[0]["blocks"] if b["kind"] == "upload"] == [("clip.mp4", True), ("report.pdf", False)]
    assert [b["text"] for b in msgs[0]["blocks"] if b["kind"] == "text"] == ["both"]


def test_a_path_the_owner_typed_that_no_web_line_sent_is_left_as_text(tmp_path):
    root, projects = home(tmp_path, [human(VIDEO, 1), assistant("Seen.", 2)])
    CS.write_input(root, NAME, "hello", "web", ts_ms=ms(1))
    msgs = ask(root, projects)["messages"]
    assert VIDEO in [b["text"] for m in msgs for b in m["blocks"] if b["kind"] == "text" and m["role"] == "user"]
    assert not any(b["kind"] == "upload" for m in msgs for b in m["blocks"])


def test_a_row_that_opens_with_the_path_but_has_other_words_than_the_line_is_left_alone(tmp_path):
    root, projects = home(tmp_path, [human(f"{VIDEO} something else", 1), assistant("Seen.", 2)])
    CS.write_input(root, NAME, "", "web", ts_ms=ms(1), uploads=[(VIDEO, False)])
    msgs = ask(root, projects)["messages"]
    assert not any(b["kind"] == "upload" for m in msgs for b in m["blocks"])


def test_an_image_message_is_unchanged_by_the_fold(tmp_path):
    img = "/srv/u/uploads/" + HEX + ".png"
    root, projects = home(tmp_path, [human("[Image #1] see", 1), assistant("Seen.", 2)])
    CS.write_input(root, NAME, "see", "web", ts_ms=ms(1), uploads=[(img, True)])
    msgs = ask(root, projects)["messages"]
    assert [b["text"] for b in msgs[0]["blocks"] if b["kind"] == "text"] == ["[Image #1] see"]
    assert not any(b["kind"] == "upload" for b in msgs[0]["blocks"])


# ── after the switch: a turn's own words are drawn by no read of the chat ───────────────────────────────────
CLOSING = "No response requested."
NOTE = RELAY + "FYI, the build is green."


def closing_turn(tmp_path, monkeypatch, path: str):
    """A first Stop (the switch), then a turn that sends one line and closes with `CLOSING`; `answer_then_peer`: another session's message arrives in between."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    mid = [queued_peer(NOTE, 5)] if path == "answer_then_peer" else []
    root, projects = home(tmp_path, [human("hello", 1), assistant("Hi.", 2), human("Anything new?", 5), *mid, assistant(CLOSING, 6)])
    CS.write_input(root, NAME, "hello", "hook-prompt", ts_ms=ms(1))
    CS.write_reply(root, NAME, "Hi.", ts_ms=ms(2, 3))
    CS.write_input(root, NAME, "Anything new?", "hook-prompt", ts_ms=ms(5))
    CS.write_send(root, NAME, "Looking now.", send="answer", owner=OWNER, interim=path == "interim", ts_ms=ms(5, 2))
    if mid:
        CS.write_input(root, NAME, NOTE, "hook-prompt", ts_ms=ms(5, 3))
    CS.write_reply(root, NAME, CLOSING, ts_ms=ms(6, 3))
    return root, projects


def position(projects, text: str) -> int:
    """The offset of the transcript line that holds `text`: a Search result's `pos`."""
    raw = (projects / TR.project_slug(CWD) / f"{SID}.jsonl").read_bytes()
    return raw.rfind(b"\n", 0, raw.index(json.dumps(text).encode())) + 1


def entry(root, projects, text: str) -> list[dict]:
    return T.entry_answer(name=NAME, sess=sess(), projects_dir=projects, at=position(projects, text), session=None, host="", state_dir=root)["messages"]


@pytest.mark.parametrize("path", ["interim", "answer_then_peer"])
def test_the_closing_line_of_a_turn_that_sent_is_drawn_by_no_read(tmp_path, monkeypatch, path):
    root, projects = closing_turn(tmp_path, monkeypatch, path)
    pos = position(projects, CLOSING)
    for read in ({}, {"old": True}, {"old": True, "around": pos}):
        texts = [t for _, t in asked(root, projects, **read)]
        assert "Anything new?" in texts and CLOSING not in texts, (read, texts)
    assert "Looking now." in [t for _, t in asked(root, projects)]
    assert entry(root, projects, CLOSING) == [], "one line read on its own (a Search result's) keeps the same rule"


def test_history_older_than_the_store_keeps_back_a_turns_own_words(tmp_path, monkeypatch):
    """After a roll the store starts past the switch, and what is older is read from the transcript."""
    root, projects = closing_turn(tmp_path, monkeypatch, "interim")
    CS.write_input(root, NAME, "And now?", "hook-prompt", ts_ms=ms(9))
    monkeypatch.setattr(CS, "ROLL_BYTES", 1)
    monkeypatch.setattr(CS, "KEEP_BYTES", 1)
    assert CS.roll(root, NAME, now_ms=ms(10))
    assert [r["body"] for r in CS.lines(root, NAME)] == ["And now?"]
    newest = ask(root, projects)
    older = ask(root, projects, before=newest["before"])
    texts = [t for _, t in said(older["messages"])]
    assert "Anything new?" in texts and CLOSING not in texts, texts


def test_an_api_error_line_read_on_its_own_stays(tmp_path, monkeypatch):
    broke = assistant("API Error: the request failed.", 6)
    broke["isApiErrorMessage"] = True
    broke["message"]["model"] = "<synthetic>"
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    root, projects = home(tmp_path, [human("go", 5), broke])
    CS.write_reply(root, NAME, "Hi.", ts_ms=ms(2))
    assert CS.sends_only_since(root, NAME) == ms(2)
    assert said(entry(root, projects, "API Error: the request failed.")) == [("assistant", "API Error: the request failed.")]


# ── a reply built from its store line gets what a transcript reply gets ────────────────────────────────────
def test_a_sent_line_has_its_item_ids_linked_and_its_cards(tmp_path):
    root, projects = home(tmp_path, [peer(RELAY + "ping", 5)])
    words = "Filed demo#12 and #13, not `demo#14`. See [the mock](https://site.test/mockup/3)."
    CS.write_send(root, NAME, words, send="answer", owner=OWNER, soon=True, ts_ms=ms(6))
    page = ask(root, projects, webs={"demo": "https://board.example.test/demo"}, host="site.test")
    (m,) = [m for m in page["messages"] if m["role"] == "assistant"]
    items = "https://board.example.test/demo/items"
    assert m["blocks"][0]["text"] == (f"Filed [demo#12]({items}/12) and [#13]({items}/13), "
                                      "not `demo#14`. See [the mock](https://site.test/mockup/3).")
    assert [c["url"] for c in page["cards"][m["uuid"]]] == ["/mockup/3"]
