"""The strip's "In progress" panel is built from the items stackshot files for hand-off messages (`requestitems.py` reads them, `panelrows.py` makes the rows,
`chatpage.assemble` puts them beside the rows computed from the chat's transcript), not only from lines the transcript gives.

The read is `GET /client/requests?done_hours=24` of each board: {"items": [{board, number, shown, url, title, requested_by, asked_at, mover, state ("open" or
"done"), done_at, outcome, progress, progress_at, message_id, from_request}]}. A server that does not know the call answers 404, which reads as no items.
The server's own list is empty until a sender is set on its side, so everything here runs against a fake list of the real shape. All names are invented.

Held here:
  - parse: the fields a row needs, an item that is not from a request left out, an id once, an empty list an answer;
  - the read: against a stand-in on a real socket (the bearer token, the path and done_hours, a 404 as empty, a 401, no token in an error);
  - the cache: the first answer None, then the list; one read per TTL however many pages ask, and the TTL is no longer than an hour; the progress line the
    server changed shows after the next read; the items of two boards each asked at its own address with its own token; a board that fails keeps its last good
    items for a while; nothing but plain text in the state file;
  - the rows: an open item is a working row with its subject, who holds it and the progress line; an item done inside the window is no row (a finished one leaves at once, it only tells that a
    line of the transcript has its item); a line from the transcript and an item for the same message id show once;
  - the whole answer of GET /api/chat with the items.
"""

from __future__ import annotations

import asyncio
import json
import os
import time

import pytest
from starlette.testclient import TestClient

from fake_stackshot import FakeStackshot
from sala_web import board as B
from sala_web import chatcapture as CAP
from sala_web import chatledger as LG
from sala_web import chatpage as CP
from sala_web import itemref as IR
from sala_web import panelrows as PR
from sala_web import requestitems as RI
from sala_web import sessions as S
from sala_web.app import create_app
from sala_web.config import Settings
from test_strip_facts import T0, assistant, peer, say, sent, use, user
from test_strip_source import CODE, NAME, SID, World, message_turn, w  # noqa: F401  (w: the fixture)

TOKEN = "[masked home token]"
DEV_TOKEN = "[masked dev token]"
HOME_URL = "http://127.0.0.1:1"
DEV_URL = "http://127.0.0.1:2"
NOW = 1792800000.0
MID = "m-0a1b2c3d"


def item(n, board="demo", **kw):
    d = {"board": board, "number": n, "shown": f"{board}#{n}", "url": f"https://tracker.example.test/?item={board}/{n}", "title": f"Check the nightly build {n}",
         "requested_by": "Rowan", "asked_at": NOW - 3600, "mover": "build-agent", "state": "open", "done_at": None, "outcome": "",
         "progress": "running the slow test", "progress_at": NOW - 600, "message_id": f"m-{n:08x}", "from_request": True}
    d.update(kw)
    return d


def done(n, **kw):
    return item(n, **{"state": "done", "done_at": NOW - 1200, "outcome": "the cause is a slow fixture", "progress": "", "progress_at": None, **kw})


class Stand:
    """The client API of two boards: answers by address, remembers who asked with which token and how many hours."""

    def __init__(self, home, dev=None):
        self.answers = {HOME_URL: home, DEV_URL: dev if dev is not None else []}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, url, token, hours=24):
        self.calls.append((url, token))
        got = self.answers[url]
        if isinstance(got, BaseException):
            raise got
        return {"items": got}


def make(tmp_path, stand, boards=False, state=False):
    cfg = tmp_path / "cfg"
    cfg.mkdir(exist_ok=True)
    (cfg / "client.token").write_text(TOKEN + "\n")
    (cfg / "client.url").write_text(HOME_URL + "\n")
    (cfg / "dev.token").write_text(DEV_TOKEN + "\n")
    listed = {"pier": IR.Board("pier", url=DEV_URL, token_file=cfg / "dev.token")} if boards else {}
    return RI.RequestItemsCache(cfg / "client.token", cfg / "client.url", (tmp_path / "state" / "request-items.json") if state else None,
                                fetch=stand, boards=lambda: listed, home_name="demo")


async def settled(cache):
    got = cache.items()
    task = cache._swr._task
    if task is not None:
        await task
        got = cache.items()
    return got


def run(coro):
    return asyncio.run(coro)


# ---------- the parse ----------

def test_parse_gives_a_row_what_it_needs():
    [got] = RI.parse({"items": [item(7)]}, "demo")
    assert got == {"id": "demo#7", "board": "demo", "url": "https://tracker.example.test/?item=demo/7", "title": "Check the nightly build 7", "mover": "build-agent",
                   "state": "open", "asked_at": NOW - 3600, "done_at": None, "outcome": "", "progress": "running the slow test", "progress_at": NOW - 600,
                   "message_id": "m-00000007"}


def test_parse_keeps_what_is_done_and_leaves_out_what_is_no_request_item():
    rows = RI.parse({"items": [item(1), done(2), item(3, from_request=False), "junk", None, {"title": "no id"}, item(1, title="again")]}, "demo")
    assert [r["id"] for r in rows] == ["demo#1", "demo#2"]
    assert rows[0]["title"] == "Check the nightly build 1" and rows[1]["state"] == "done" and rows[1]["outcome"] == "the cause is a slow fixture"


def test_parse_writes_an_id_that_names_its_board_when_there_are_two():
    [one] = RI.parse({"items": [item(5, board="pier", shown="5")]}, "pier", multi=True)
    assert one["id"] == "pier#5" and one["board"] == "pier"


def test_parse_reads_a_non_finite_time_as_no_time_and_the_row_still_draws():
    body = json.loads('{"items": [{"board": "demo", "number": 1, "title": "Check", "state": "done", "asked_at": NaN, "done_at": Infinity, "progress_at": -Infinity}]}')
    [got] = RI.parse(body, "demo")
    assert got["asked_at"] is None and got["done_at"] is None and got["progress_at"] is None
    one = [{**got, "state": "open", "message_id": "m-00000001"}]
    [row] = PR.compute([{"mid": "u1", "text": "his prompt", "state": "working", "why": ""}], [(("m-00000001",), True)], one, [])
    assert row["text"] == "Check" and "at" not in row and "sent" not in row


def test_parse_of_an_empty_list_is_an_empty_list_and_of_anything_else_an_error():
    assert RI.parse({"items": []}, "demo") == []
    for bad in (None, [], {}, {"items": "x"}, "text"):
        with pytest.raises(RuntimeError):
            RI.parse(bad, "demo")


def test_parse_cuts_the_long_words_and_folds_the_white_space():
    [got] = RI.parse({"items": [item(1, title="  two\n  words ", progress="p" * 900, outcome="o" * 900, mover="m" * 300)]}, "demo")
    assert got["title"] == "two words" and len(got["progress"]) <= RI.TEXT_MAX and len(got["outcome"]) <= RI.TEXT_MAX and len(got["mover"]) <= 80


# ---------- the read, against a stand-in on a real socket ----------

def test_the_read_asks_the_path_with_done_hours_and_the_token(fake_stack):
    fake_stack.request_items = [item(1)]
    got = RI.fetch_requests(fake_stack.url, fake_stack.token)
    assert [i["shown"] for i in got["items"]] == ["demo#1"]
    [call] = [r for r in fake_stack.requests if r["path"] == "/client/requests"]
    assert call["query"] == {"done_hours": "24"}


def test_a_404_reads_as_no_items_an_older_server_has_no_such_call(fake_stack):
    fake_stack.request_items_reply = (404, "no such read")
    assert RI.fetch_requests(fake_stack.url, fake_stack.token) == {"items": []}


def test_the_read_maps_a_401_and_other_errors_without_the_token(fake_stack):
    with pytest.raises(B.Unauthorized):
        RI.fetch_requests(fake_stack.url, "wrong")
    fake_stack.request_items_reply = (503, "busy")
    with pytest.raises(RuntimeError) as e:
        RI.fetch_requests(fake_stack.url, fake_stack.token)
    assert "503" in str(e.value) and fake_stack.token not in str(e.value) and fake_stack.url not in str(e.value)
    fake_stack.request_items_reply = (200, "not json")
    with pytest.raises(RuntimeError):
        RI.fetch_requests(fake_stack.url, fake_stack.token)


# ---------- the cache ----------

def test_the_first_answer_is_none_then_the_list_lands(tmp_path):
    stand = Stand([item(2), done(1)])
    cache = make(tmp_path, stand)

    async def go():
        assert cache.items() is None                       # asked at once, never waited for
        return await settled(cache)
    got = run(go())
    assert [r["id"] for r in got] == ["demo#2", "demo#1"] and stand.calls == [(HOME_URL, TOKEN)]


def test_an_empty_list_is_an_answer(tmp_path):
    got = run(settled(make(tmp_path, Stand([]))))
    assert got == []


def test_a_404_on_a_board_reads_as_empty_and_the_other_boards_items_stay(tmp_path):
    def fetch(url, token, hours=24):
        return {"items": []} if url == HOME_URL else {"items": [item(3, board="pier", shown="3")]}      # the home board answered 404 (fetch_requests turns that into this)
    got = run(settled(make(tmp_path, fetch, boards=True)))
    assert [r["id"] for r in got] == ["pier#3"]


def test_the_list_is_read_at_most_once_per_ttl_however_many_pages_ask_and_the_ttl_is_an_hour_at_most(tmp_path):
    assert 0 < RI.TTL <= 3600
    stand = Stand([item(1)])
    cache = make(tmp_path, stand)

    async def go():
        await settled(cache)
        for _ in range(20):
            cache.items()
        await asyncio.sleep(0)
    run(go())
    assert len(stand.calls) == 1


def test_the_progress_line_the_server_changed_shows_after_the_next_read(tmp_path):
    stand = Stand([item(1, progress="reading the log")])
    cache = make(tmp_path, stand)

    async def go():
        first = await settled(cache)
        stand.answers[HOME_URL] = [item(1, progress="fixing the fixture", progress_at=NOW)]
        again = await settled(cache)                       # not due yet: the last answer
        cache._swr.expire()                                # the hour is over
        later = await settled(cache)
        return first, again, later
    first, again, later = run(go())
    assert first[0]["progress"] == "reading the log" and again[0]["progress"] == "reading the log"
    assert later[0]["progress"] == "fixing the fixture" and len(stand.calls) == 2


def test_two_boards_are_read_at_their_own_address_with_their_own_token_and_both_have_rows(tmp_path):
    stand = Stand([item(1)], [item(2, board="pier", shown="2")])
    got = run(settled(make(tmp_path, stand, boards=True)))
    assert [r["id"] for r in got] == ["demo#1", "pier#2"]
    assert sorted(stand.calls) == sorted([(HOME_URL, TOKEN), (DEV_URL, DEV_TOKEN)])


def test_a_board_that_fails_keeps_its_last_good_items_for_stale_max_and_no_longer(tmp_path, monkeypatch):
    # The documented bound (module text: "keeps its last good items for STALE_MAX"): an item that finished meanwhile stays as it was until then.
    clock = [time.time()]
    start = clock[0]
    monkeypatch.setattr(RI.time, "time", lambda: clock[0])
    stand = Stand([item(1)], [item(2, board="pier", shown="2")])
    cache = make(tmp_path, stand, boards=True)

    async def at(offset):
        clock[0] = start + offset
        cache._swr.expire()
        return await settled(cache)

    async def go():
        await settled(cache)
        stand.answers[DEV_URL] = RuntimeError("stackshot unreachable (refused)")
        return await at(RI.STALE_MAX - 60), await at(RI.STALE_MAX + 60)
    before, after = run(go())
    assert RI.STALE_MAX == 3 * 3600.0
    assert [r["id"] for r in before] == ["demo#1", "pier#2"]
    assert [r["id"] for r in after] == ["demo#1"]


def test_a_board_that_fails_keeps_its_last_good_items_and_is_said_not_reached(tmp_path):
    stand = Stand([item(1)], [item(2, board="pier", shown="2")])
    cache = make(tmp_path, stand, boards=True)

    async def go():
        await settled(cache)
        stand.answers[DEV_URL] = RuntimeError("stackshot unreachable (refused)")
        cache._swr.expire()
        return await settled(cache)
    got = run(go())
    assert [r["id"] for r in got] == ["demo#1", "pier#2"]
    assert B.not_reached({"boards": cache.statuses()}) == [{"board": "pier", "reason": "no answer"}]


def test_with_nothing_cached_and_every_read_failing_the_answer_is_none_and_no_token_leaks(tmp_path):
    cache = make(tmp_path, Stand(RuntimeError("stackshot answered HTTP 502"), RuntimeError("x")), boards=True, state=True)
    assert run(settled(cache)) is None
    assert TOKEN not in json.dumps(cache._swr.state)


def test_the_state_file_holds_no_token(tmp_path):
    cache = make(tmp_path, Stand([item(1)]), state=True)
    run(settled(cache))
    text = (tmp_path / "state" / "request-items.json").read_text()
    assert "demo#1" in text and TOKEN not in text and "Bearer" not in text


# ---------- the rows ----------

def his(items, links=()):
    """One prompt of the owner per item message id no given link holds: the hand-off that made the item (an item no prompt of his made is no row)."""
    held = {k for ids, _ in links for k in ids}
    ids = [it["message_id"] for it in items if it.get("message_id") and it["message_id"] not in held]
    return [{"mid": "u-" + k, "text": "his prompt", "state": "working", "why": "", "sent": int(NOW - 3600)} for k in ids], [((k,), True) for k in ids]


def rows_of(items, computed=(), links=()):
    parsed = RI.parse({"items": items}, "demo")
    lines, more = his(parsed, links)
    return PR.compute(list(computed) + lines, list(links) + more, parsed)


def test_an_open_item_is_a_working_row_with_its_subject_its_holder_and_its_progress():
    [row] = rows_of([item(4)])
    assert row["text"] == "Check the nightly build 4" and row["state"] == "working" and row["why"] == ""
    assert row["mover"] == "build-agent" and row["progress"] == "running the slow test"
    assert row["sent"] == int(NOW - 3600) and row["at"] == int(NOW - 600)
    assert row["item"] == {"id": "demo#4", "url": "https://tracker.example.test/?item=demo/4"}


def test_one_message_filed_on_two_boards_is_one_row():
    both = (RI.parse({"items": [item(1, board="demo", shown="1")]}, "demo", multi=True)
            + RI.parse({"items": [item(9, board="pier", shown="9", message_id="m-00000001")]}, "pier", multi=True))
    assert [i["id"] for i in both] == ["demo#1", "pier#9"] and both[0]["message_id"] == both[1]["message_id"]
    assert [r["item"]["id"] for r in PR.compute(*his(both)[:1], [(("m-00000001",), True)], both, [])] == ["demo#1"]


def test_the_row_of_an_item_of_another_board_carries_its_reference_and_a_home_row_none(tmp_path, monkeypatch):
    boards = tmp_path / "boards.toml"
    boards.write_text('[boards.pier]\nweb = "https://pier.example.test"\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    both = (RI.parse({"items": [item(1132, board="demo", shown="1132")]}, "demo", multi=True)
            + RI.parse({"items": [item(1132, board="pier", shown="1132", message_id="m-00000002")]}, "pier", multi=True))
    rows = {r["item"]["id"]: r["item"] for r in PR.compute(*his(both), both, [])}
    assert set(rows) == {"demo#1132", "pier#1132"}
    assert rows["pier#1132"]["ref"] == "pier#1132"         # the page reads it on the pier board, never as the home board's 1132
    assert "ref" not in rows["demo#1132"]                  # the home board's own row reads by its number


def test_an_item_of_another_board_that_is_done_is_no_row_either(tmp_path, monkeypatch):
    boards = tmp_path / "boards.toml"
    boards.write_text('[boards.pier]\nweb = "https://pier.example.test"\n')
    monkeypatch.setenv("SALA_WEB_BOARDS", str(boards))
    [closed] = RI.parse({"items": [done(5, board="pier", shown="5")]}, "pier", multi=True)
    assert PR.compute([], [], [closed]) == []


def test_an_open_item_with_no_progress_line_is_a_row_with_no_progress():
    [row] = rows_of([item(4, progress="", progress_at=None)])
    assert row["state"] == "working" and "progress" not in row and row["sent"] == int(NOW - 3600) and "at" not in row


def test_an_item_that_is_done_is_no_row_at_once_whatever_the_chat_drew():
    assert rows_of([done(5)]) == []
    assert rows_of([done(5), item(4)])[0]["text"] == "Check the nightly build 4" and len(rows_of([done(5), item(4)])) == 1


def test_a_line_of_the_transcript_and_an_item_for_the_same_message_show_once():
    line = {"text": "ask the peer about the log", "state": "open", "why": "", "sent": int(NOW - 3600)}
    got = rows_of([item(1, message_id=MID)], [line], [((MID,), True)])
    assert [r["text"] for r in got] == ["Check the nightly build 1"]


def test_a_line_that_holds_other_work_too_stays_and_the_item_is_not_drawn_beside_it():
    line = {"text": "ask the peer and fix the test", "state": "open", "why": "", "sent": int(NOW - 3600)}
    got = rows_of([item(1, message_id=MID)], [line], [((MID,), False)])
    assert [r["text"] for r in got] == ["ask the peer and fix the test"]


def test_a_line_of_another_message_and_an_item_both_show_newest_first():
    line = {"text": "ask the peer about the log", "state": "open", "why": "", "sent": int(NOW - 60)}
    got = rows_of([item(1)], [line], [(("m-ffffffff",), True)])
    assert [r["text"] for r in got] == ["ask the peer about the log", "Check the nightly build 1"]


def test_a_line_with_no_message_id_is_never_taken_for_an_item():
    line = {"text": "look at the build", "state": "open", "why": "", "sent": int(NOW - 60)}
    got = rows_of([item(1, message_id="")], [line], [((), False)])
    assert [r["text"] for r in got] == ["look at the build"]      # the item has no message id: no prompt of his made it, so it is no row


def test_the_rows_are_all_there_newest_first_and_a_done_item_takes_no_place():
    items = [done(n) for n in range(10, 20)] + [item(1, asked_at=NOW - 99999, progress_at=None)] + [item(n, asked_at=NOW - 100 * n, progress_at=None) for n in range(30, 40)]
    got = rows_of(items)
    assert [r["text"] for r in got] == [f"Check the nightly build {n}" for n in range(30, 40)] + ["Check the nightly build 1"]


def test_no_internal_field_reaches_the_page():
    line = {"text": "x", "state": "open", "why": "", "sent": 1}
    [row] = PR.compute([line], [(("m-ffffffff",), True)], [])
    assert row == line


# ---------- a line whose request the ledger has closed, with nothing open behind it ----------

HOUR = 3600


def line(text, hours, ids, *, only=True):
    """A computed line of the transcript sent `hours` before NOW, as (row, links); its `mid` is the message the ledger's `p:` id names."""
    row = {"mid": "u-" + ids[0], "text": text, "state": "working", "why": "", "sent": int(NOW - hours * HOUR), "at": int(NOW - hours * HOUR)}
    return row, (tuple(ids), only)


def opened(lines, *shown):
    """The ledger's open rows for the lines of `shown` (their indexes): one request each, no item linked."""
    return [{"id": "p:" + lines[i][0]["mid"], "aliases": [], "pts": lines[i][0]["sent"] * 1000, "t": lines[i][0]["text"], "item": ""} for i in shown]


def panel(lines, items, open_idx):
    return PR.compute([r for r, _ in lines], [k for _, k in lines], RI.parse({"items": items}, "demo"), opened(lines, *open_idx))


def test_a_line_the_ledger_holds_no_open_row_for_is_no_row_whatever_it_says():
    lines = [line("overnight fixes, did they land", 3.2, ["m-000000a1", "m-000000a2"]), line("picker shows the wrong choices", 1.2, ["m-000000b1"]),
             line("still waiting on the peer", 9, ["m-000000f1"]), line("ask the peer and fix the test", 9, ["m-000000g1"], only=False)]
    lines.append(line("a prompt that made an item", 1, ["m-000000b9"]))
    got = panel(lines, [item(2, message_id="m-000000b9", asked_at=NOW - 600)], [2, 3])      # the ledger closed the first two and the last one's item stands alone
    assert sorted(r["text"] for r in got)[0] == "Check the nightly build 2" and len(got) == 2      # the two item-less prompts are one row
    assert sorted(r.get("n", 1) for r in got) == [1, 2] and all(r["state"] == "working" for r in got)


def test_an_open_row_with_a_line_and_an_open_item_for_a_message_it_sent_is_one_row():
    held = line("two messages", 9, ["m-000000a1", "m-000000a2"])         # one of its messages has an open item: the board holds it
    got = panel([held], [item(1, message_id="m-000000a2", asked_at=NOW - 9 * HOUR)], [0])
    assert [r["text"] for r in got] == ["two messages"]


def test_a_young_line_with_no_open_row_is_no_row_either_there_is_no_clock_in_it():
    assert panel([line("young one", 0.01, ["m-000000a1"])], [], []) == []


def test_an_open_row_with_no_line_is_a_working_row_of_the_words_the_ledger_kept():
    got = PR.compute([], [], [], [{"id": "p:u9", "aliases": [], "pts": (NOW - 60) * 1000, "t": "typed and not read yet", "item": ""}])
    assert [(r["text"], r["state"], r["sent"]) for r in got] == [("typed and not read yet", "working", NOW - 60)]


# ---------- the whole answer, from a transcript ----------

def doc(w, now_s, items, **kw):
    at = int((T0 + now_s) * 1000)
    CAP.Watcher(w.state, now=lambda: at / 1000).tick(w.transcript, None)      # the ledger is fed as the app feeds it
    LG.settle(w.state, at)
    return CP.assemble(name=NAME, display="A", owner="Rowan", sess=w.sess, projects_dir=w.projects, zone=None, now_ms=int((T0 + now_s) * 1000),
                       board_doc={"sessions": {}}, cache=w.cache, rendered_dir=w.state, requests=items, **kw)


def test_an_item_the_chat_has_no_line_for_is_no_row_of_the_strip(w):
    w.lines(user("h1", 0, "nothing handed off"), assistant("a1", 1, say("Done.")))
    w.draw("a1", 5)      # the reply was drawn: the ledger closed his request
    d = doc(w, 60, RI.parse({"items": [item(1, asked_at=T0 - 60, progress_at=T0 - 30)]}, "demo"))
    assert d["motion"] == [] and d["count"] == 0      # a hand-off between sessions is not a prompt of his


def test_the_chats_own_line_for_a_hand_off_and_its_item_show_once(w):
    w.lines(*message_turn(sent("toolu_M", 2, MID)))
    assert [r["text"] for r in w.motion_at(60)] == ["ask the peer about the log"]                  # before the items: his line, as it was
    d = doc(w, 60, RI.parse({"items": [item(1, message_id=MID, asked_at=T0)]}, "demo"))
    assert [(r["text"], r["state"]) for r in d["motion"]] == [("Check the nightly build 1", "working")]


def test_an_item_that_is_done_has_no_row_drawn_or_not_and_its_line_does_not_come_back(w):
    turn = message_turn(sent("toolu_M", 2, MID))
    reply = [peer("p", 20, f" · id m-99887766 · re {MID}"), assistant("a3", 21, say("They looked at it."))]
    w.lines(*turn, *reply)
    finished = RI.parse({"items": [done(1, message_id=MID, asked_at=T0, done_at=T0 + 19)]}, "demo")
    for d in (doc(w, 30, finished), doc(w, 40, finished)):                                            # the reply written, not drawn yet; then drawn
        assert d["motion"] == [] and d["count"] == 0
        w.draw("a3", 25)


def test_a_request_handed_to_an_item_keeps_one_row_through_its_pre_answer_and_leaves_when_the_result_is_drawn(w):
    asked = [user("h1", 0, "ask the peer about the log"), assistant("a1", 1, use("toolu_M", "mcp__portal__portal_codemode_execute", code=CODE), "tool_use"),
             sent("toolu_M", 2, MID), assistant("a2", 4, say("[pre-answer] This became demo#1."))]
    items = RI.parse({"items": [item(1, message_id=MID, asked_at=T0)]}, "demo")
    w.lines(*asked)
    assert [r["item"]["id"] for r in doc(w, 3, items)["motion"]] == ["demo#1"]                       # asked, the item stands in for the line: one row
    w.draw("a2", 5)
    d = doc(w, 30, items)                                                                              # the pre-answer is drawn: the item is open, no result yet
    assert [r["item"]["id"] for r in d["motion"]] == ["demo#1"] and d["count"] == 1
    w.lines(*asked, peer("p", 20, " · id m-99887766 · re " + MID), assistant("a3", 21, say("[for Rowan] demo#1 is finished, the cause was a slow fixture.")))
    assert [r["item"]["id"] for r in doc(w, 40, items)["motion"]] == ["demo#1"]                       # written, not drawn yet: still owed
    w.draw("a3", 45)
    d = doc(w, 60, items)                                                                              # the result reached the chat: no row, the item is still open on the board
    assert d["motion"] == [] and d["count"] == 0


def test_without_items_the_answer_is_what_it_was(w):
    w.lines(*message_turn(sent("toolu_M", 2, MID)))
    assert doc(w, 60, None)["motion"] == w.motion_at(60) and doc(w, 60, [])["motion"] == w.motion_at(60)


# ---------- GET /api/chat end to end ----------

SESSION = "chat-test-ada"


@pytest.fixture
def fake_stack(tmp_path):
    f = FakeStackshot(tmp_path / "stackshot-cfg")
    yield f
    f.close()


@pytest.fixture
def chat_app(tmp_path, monkeypatch, fake_stack):
    monkeypatch.setenv("SALA_CHAT_SESSION", SESSION)
    claude = tmp_path / "claude"
    (claude / "sessions").mkdir(parents=True)
    pid = os.getpid()
    (claude / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": "bbbbbbbb-0000-4000-8000-000000000002", "name": SESSION, "cwd": "/x", "status": "idle", "tmux": "x:@0.%0",
         "procStart": S.proc_start(pid)}))
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    settings = Settings(claude_dir=claude, state_dir=tmp_path / "state", stackshot_token=fake_stack.token_file, stackshot_url=fake_stack.url_file,
                        stackshot_web="https://tracker.example.test", admin_key=tmp_path / "none-key", roles_cmd=["false"], sala_models=tmp_path / "none.tsv")
    app = create_app(settings)
    app.state.board.fetch = lambda url, token, key: {"items": []}
    return app, fake_stack


def chat(client, expect):
    app = client.app
    for _ in range(300):
        r = client.get("/api/chat")
        assert r.status_code == 200 and "Bearer" not in r.text
        quiet = not app.state.board._swr.running and not app.state.request_items._swr.running
        if quiet and [m["text"] for m in r.json()["motion"]] == expect:
            return r.json()
        time.sleep(0.02)
    raise AssertionError("the strip never showed " + json.dumps(expect) + ": " + json.dumps(r.json()["motion"]))


def test_the_strip_shows_the_items_the_server_lists_and_none_when_it_lists_none(chat_app):
    app, stack = chat_app
    stack.request_items = [item(2, asked_at=time.time() - 60), done(1, done_at=time.time() - 30, asked_at=time.time() - 120)]
    with TestClient(app) as c:
        for _ in range(300):
            if any(r["path"] == "/client/requests" for r in stack.requests):
                break
            c.get("/api/chat")
            time.sleep(0.02)
        d = chat(c, [])      # the server lists an item, but no prompt of his made it: no row
        assert d["count"] == 0
        assert [r["query"] for r in stack.requests if r["path"] == "/client/requests"][0] == {"done_hours": "24"}


def test_an_older_server_with_no_such_call_leaves_the_strip_as_it_was(chat_app):
    app, stack = chat_app
    stack.request_items_reply = (404, "no such read")
    with TestClient(app) as c:
        chat(c, [])
