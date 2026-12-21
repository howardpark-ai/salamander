"""Rows of the "In progress" panel that must close: a hand-off whose peer answered in a native cross-session message or whose item the board closed, an item the
board parks, and work the session took as an item with a mover. Synthetic transcripts and fixtures only; all names are invented.

Held here:
  - A: a message launch ends when a native cross-session message from the peer it went to lands later (not from another peer, not before it);
  - B: a launch whose text names `name#N` ends on a later "was completed" notice, or when the board's done items hold it;
  - C: a create with a mover is a work launch that ends with its item; one without a mover stays no launch; the wrapped result shape `{"create": "created [..."}` counts;
  - D: a parked item (waiting, your-move) is no row, a worked one is; the cache reads the phase and follows the items the page names;
  - E: an unanswered message and a running item still show."""

from __future__ import annotations

import asyncio
import time

from sala_web import panelrows as PR
from sala_web import requestitems as RI
from sala_web import stripfacts as SF
from sala_web import stripproject as SP
from sala_web import stripsource as SS
from test_request_items import Stand, item, make as make_cache, run, settled
from test_strip_facts import T0, assistant, iso, say, sent, use, user, write

CODE = "async () => codemode.stackshot_message({to: 'peer-a', text: 'please look at the log'})"
CODE_ITEM = "async () => codemode.stackshot_message({to: 'peer-a', text: 'please take demo#77 on'})"
PORTAL = "mcp__portal__portal_codemode_execute"


def native(uuid, sec, who="peer-a", body="done on my side"):
    return user(uuid, sec, f'<cross-session-message from-name="{who}">\n{body}\n</cross-session-message>', origin="peer", isMeta=True)


def handoff(code=CODE):
    return [user("h", 0, "ask the peer"), assistant("a1", 1, use("toolu_M", PORTAL, code=code), "tool_use"), sent("toolu_M", 2, "m-0a1b2c3d")]


def facts(tmp_path, *lines):
    return SF.read_facts(write(tmp_path / "t.jsonl", list(lines)), [], T0 + 3600, None, None)


def states(f):
    return [r.state for r in SP.project(f, T0 + 3600)]


def test_a_native_message_from_the_same_peer_ends_the_launch(tmp_path):
    f = facts(tmp_path, *handoff(), native("p", 9), assistant("a2", 10, say("they answered")))
    assert [e["id"] for e in f["ends"]] == ["toolu_M"]


def test_a_native_message_from_another_peer_or_from_before_ends_nothing(tmp_path):
    f = facts(tmp_path, native("early", 0.5), *handoff(), native("p", 9, who="peer-b"))
    assert f["ends"] == []
    assert states(f) != []


def test_a_completed_notice_for_the_named_item_ends_the_launch(tmp_path):
    f = facts(tmp_path, *handoff(CODE_ITEM), native("p", 9, who="board-relay", body="demo#77 was completed"))
    assert [e["id"] for e in f["ends"]] == ["toolu_M"]
    other = facts(tmp_path, *handoff(CODE_ITEM), native("p", 9, who="board-relay", body="demo#78 was completed"))
    assert other["ends"] == []


def test_the_boards_done_items_end_a_launch_that_names_them(tmp_path):
    f = facts(tmp_path, *handoff(CODE_ITEM))
    assert SS.closed_ends(f, {}, T0 + 3600) == []
    assert [e["id"] for e in SS.closed_ends(f, {"demo#77": T0 + 30}, T0 + 3600)] == ["toolu_M"]
    assert SS.closed_ends(f, {"demo#77": T0 - 30}, T0 + 3600) == []           # closed before the launch: not its end
    assert SS.watch_refs(f) == ["demo#77"]


def made(result, mover="build-agent", sec=3):
    code = f'async () => codemode.stackshot_create({{board: "demo", subject: "x", mover: "{mover}"}})' if mover else 'async () => codemode.stackshot_create({board: "demo", subject: "x"})'
    return [assistant("a1", 1, use("toolu_C", PORTAL, code=code), "tool_use"),
            {"type": "user", "uuid": "rc", "timestamp": iso(sec), "isSidechain": False,
             "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_C", "content": [{"type": "text", "text": result}]}]}}]


def test_a_create_with_a_mover_is_a_work_launch_and_a_notice_ends_it(tmp_path):
    for result in ("created [demo#90](https://x.example.test/?item=demo/90) queued", '{"create": "created [demo#90](https://x.example.test) queued"}'):
        f = facts(tmp_path, user("h", 0, "why can't I sign in to the app"), *made(result))
        assert [(w["kind"], w["ref"]) for w in f["launched"]] == [("create", "demo#90")]
        assert SS.watch_refs(f) == ["create:demo#90"]
        assert states(f)
    ended = facts(tmp_path, user("h", 0, "why can't I sign in to the app"), *made("created [demo#90](u)"), native("p", 9, who="board-relay", body="demo#90 was completed"))
    assert [e["id"] for e in ended["ends"]] == ["toolu_C"]


def test_a_create_without_a_mover_is_no_launch(tmp_path):
    f = facts(tmp_path, user("h", 0, "note it"), *made("created [demo#90](u)", mover=""))
    assert f["launched"] == []


def board_item(n, **kw):
    return {"id": f"demo#{n}", "title": f"Item {n}", "state": "open", "message_id": f"m-{n:08x}", "asked_at": time.time() - 300, "progress_at": None,
            "mover": "build-agent", "url": "", "progress": "", **kw}


def own(items):
    """The lines and links of the owner's own prompts: one prompt per item that has a message id, whose hand-off message made the item."""
    ids = [it["message_id"] for it in items if it.get("message_id")]
    lines = [{"mid": f"u{i}", "text": "his prompt", "state": "working", "why": "", "sent": int(time.time()) - 600, "at": int(time.time()) - 600} for i in range(len(ids))]
    return lines, [((k,), True) for k in ids]


def test_a_parked_item_is_no_row_and_a_worked_one_is():
    for phase in ("waiting", "your-move"):
        assert PR.compute([], [], [board_item(1, phase=phase)]) == []
    for phase in ("agents", None):
        its = [board_item(1, **({"phase": phase} if phase else {}))]
        got = PR.compute(*own(its), its, [])
        assert [r["item"]["id"] for r in got] == ["demo#1"]


def test_an_unanswered_message_still_shows(tmp_path):
    f = facts(tmp_path, *handoff(), assistant("a2", 10, say("sent")))
    assert f["ends"] == [] and states(f)


def reading(states_by_n):
    def read(url, token, n):
        if n not in states_by_n:
            raise OSError("no such item")
        return {"state": states_by_n[n], "title": f"Made item {n}", "mover": "build-agent", "updated": time.time()}
    return read


def test_the_cache_reads_the_phase_of_open_items_and_follows_the_named_ones(tmp_path):
    stand = Stand([item(1), item(2)])
    cache = make_cache(tmp_path, stand)
    cache.read_item = reading({1: "waiting", 2: "agents", 90: "closed", 91: "agents", 92: "waiting"})
    cache.watch(["create:demo#90", "create:demo#91", "demo#92", "create:bad ref"])
    got = {r["id"]: r for r in run(settled(cache))}
    assert got["demo#1"]["phase"] == "waiting" and got["demo#2"]["phase"] == "agents"
    assert got["demo#90"]["state"] == "done" and got["demo#91"]["state"] == "open" and got["demo#91"]["message_id"] == "create:demo#91"
    assert got["demo#92"].get("quiet") and got["demo#92"]["message_id"] == ""
    rows = PR.compute(*own(list(got.values())), list(got.values()), [])
    assert sorted(r["item"]["id"] for r in rows) == ["demo#2", "demo#91"]


def test_every_item_the_cache_serves_carries_its_page_address_a_followed_one_included(tmp_path):
    cache = make_cache(tmp_path, Stand([item(1, url="")]))
    cache.home_web = "https://tracker.example.test/"
    cache.read_item = reading({1: "agents", 90: "agents"})
    cache.watch(["create:demo#90"])
    got = {r["id"]: r["url"] for r in run(settled(cache))}
    page = lambda n: "/".join(("https://tracker.example.test", "items", str(n)))
    assert got == {"demo#1": page(1), "demo#90": page(90)}
    served = run(settled(cache))
    rows = PR.compute(*own(served), served, [])
    assert all(r["item"]["url"] for r in rows) and len(rows) == 2


def test_an_item_with_its_own_address_keeps_it(tmp_path):
    cache = make_cache(tmp_path, Stand([item(1, url="https://other.example.test/x/1")]))
    cache.home_web = "https://tracker.example.test"
    cache.read_item = reading({1: "agents"})
    assert [r["url"] for r in run(settled(cache))] == ["https://other.example.test/x/1"]


def test_a_failing_read_leaves_the_item_worked(tmp_path):
    cache = make_cache(tmp_path, Stand([item(1)]))
    cache.read_item = reading({})
    got = run(settled(cache))
    assert [r["id"] for r in got] == ["demo#1"] and "phase" not in got[0]


def refresh(cache):
    cache._swr._next = 0.0      # the next read of the board is due now
    return run(settled(cache))


def test_a_followed_item_whose_read_fails_keeps_its_last_good_entry(tmp_path):
    cache = make_cache(tmp_path, Stand([]))
    answers = {90: {"state": "your-move", "title": "Made item 90", "mover": "build-agent", "updated": time.time()}}

    def read(url, token, n):
        if isinstance(answers[n], BaseException):
            raise answers[n]
        return answers[n]
    cache.read_item = read
    cache.watch(["create:demo#90"])
    assert [(r["id"], r["phase"]) for r in refresh(cache)] == [("demo#90", "your-move")]
    answers[90] = OSError("timed out")
    got = refresh(cache)
    assert [(r["id"], r["phase"], r["message_id"]) for r in got] == [("demo#90", "your-move", "create:demo#90")]
    assert PR.compute([], [], got, [{"id": "p:u1", "aliases": [], "pts": 1000, "t": "asked", "item": "demo#90"}]) == []      # still the owner's move: no row
    answers[90] = {"state": "closed", "title": "Made item 90", "mover": "", "updated": time.time()}
    assert [(r["id"], r["state"]) for r in refresh(cache)] == [("demo#90", "done")]      # a read that says it is over ends it


def test_a_followed_entry_older_than_stale_max_is_not_kept_and_one_never_read_is_not_made_up(tmp_path):
    cache = make_cache(tmp_path, Stand([]))
    cache.watch(["create:demo#90", "create:demo#91"])
    src = cache._sources()[0]
    old = {"id": "demo#90", "state": "open", "phase": "your-move", "title": "t", "message_id": "create:demo#90", "seen_at": time.time() - RI.STALE_MAX - 5}
    fresh = {**old, "id": "demo#91", "message_id": "create:demo#91", "seen_at": time.time() - 60}
    cache.read_item = reading({})
    got = run(cache._states(src, "t", "u", [], False, "en", [old, fresh]))
    assert [r["id"] for r in got] == ["demo#91"]
