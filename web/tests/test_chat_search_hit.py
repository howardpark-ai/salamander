"""A Search result opens in the chat session's own thread, without a browser: the thread's reads and the one-message read the page falls back on.

What Search finds is every text of every transcript; the chat session's thread (chatthread.py) keeps back what is no part of it (a reply to a turn something
else started, text on the way to a tool call). Held here, against the real route and the real search over made-up transcripts:
  - a message BEFORE a compaction boundary: found by Search, and the thread opens around it (`around=` its pos holds it) and scrolling back from the newest
    page (`before=`, a few messages at a time) reaches it, so the compaction line in the file is no wall;
  - a message the thread keeps back, before and after the boundary: found by Search, not in any page of the thread, and `entry=<pos>` answers its text;
  - a message in an EARLIER transcript of the session (a /clear started the newer file): found by Search under its own session id, and
    `entry=<pos>&session=<id>` answers its text, while an id that is no file of the session's folder, or not an id at all, answers none;
  - the route: `entry` alone (400 with another cursor), a bad cursor is a 400, a line that shows nothing answers none.
Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import os
import shutil

import pytest

from conftest import NAME, SID, transcript_file
from sala_web import search as SR
from test_chat_thread import OWNER, get, said, write
from test_chatturns import assistant, human, peer

EARLIER = "bbbbbbbb-0000-4000-8000-000000000002"
PEER = "Another Claude session sent a message:\nfrom: demo-other\n\n"
BOUNDARY = {"type": "system", "subtype": "compact_boundary", "uuid": "boundary-1", "timestamp": "2026-10-14T10:20:00.000Z", "content": "Conversation compacted",
            "compactMetadata": {"trigger": "auto", "preTokens": 150000}}
SUMMARY = {"type": "user", "uuid": "summary-1", "isCompactSummary": True, "timestamp": "2026-10-14T10:21:00.000Z",
           "message": {"role": "user", "content": [{"type": "text", "text": "This session is being continued from a previous conversation."}]}}


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def lines() -> list[dict]:
    """Before the boundary: a question and its answer about wallets, a delivered message and the reply to it (kept back). The boundary and its summary.
    After: a question, a delivered message and a reply to it that says something about charging records (kept back), and a last question and answer."""
    return [human("Which wallet holds the old cards?", 1), assistant("The blue wallet holds the old cards.", 2),
            peer(PEER + "ping", 3), assistant("Noted: the wallet ping.", 4),
            BOUNDARY, SUMMARY,
            human("What next?", 25), assistant("Here is the plan.", 26),
            peer(PEER + "ping two", 27), assistant("Keep charging records in one sheet.", 28), human("Thanks.", 29), assistant("You're welcome.", 30)]


def search(served, word: str) -> list[dict]:
    p = SR.Params(words=SR.parse_words(word), since=0.0, until=4e9)
    return SR.run(p, served["settings"].claude_dir / "projects", served["settings"].claude_dir / "no-registry.json", {})["results"]


def only(served, word: str) -> dict:
    hits = search(served, word)
    assert len(hits) == 1, [h["snippet"] for h in hits]
    return hits[0]


def base(served) -> str:
    return served["url"] + "/api/chat/thread"


def walk_back(served, n: int) -> list[str]:
    """Every uuid the thread reaches by the newest page and then older pages of n messages, as the page's scroll-back does."""
    d = get(f"{base(served)}?n={n}&replies=1")[2]
    seen, before = [m["uuid"] for m in d["messages"]], d["before"]
    for _ in range(50):
        if d.get("start") or before == 0:
            break
        d = get(f"{base(served)}?before={before}&n={n}&replies=1")[2]
        seen = [m["uuid"] for m in d["messages"]] + seen
        before = d["before"]
    assert before == 0 or d.get("start")
    return seen


def test_a_message_before_a_compaction_boundary_is_found_and_opens_in_place(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    ls = lines()
    write(transcript_file(served), ls)
    hit = only(served, "blue wallet")
    assert hit["session"] == SID and isinstance(hit["pos"], int) and hit["uuid"] == ls[1]["uuid"]
    around = get(f"{base(served)}?around={hit['pos']}&replies=1")[2]
    assert hit["uuid"] in [m["uuid"] for m in around["messages"]], "the page around it holds it"
    assert hit["uuid"] in walk_back(served, 2), "scrolling back from the newest page reaches it across the boundary"
    assert ls[0]["uuid"] in walk_back(served, 2)


def test_a_message_the_thread_keeps_back_is_found_and_answered_on_its_own(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    ls = lines()
    write(transcript_file(served), ls)
    after, before = only(served, "charging records"), only(served, "wallet ping")     # after and before the boundary
    for hit, want in ((after, ls[9]), (before, ls[3])):
        assert hit["uuid"] == want["uuid"] and isinstance(hit["pos"], int)
        assert hit["uuid"] not in walk_back(served, 3), "kept back: no page of the thread holds it"
        assert hit["uuid"] not in [m["uuid"] for m in get(f"{base(served)}?around={hit['pos']}&replies=1")[2]["messages"]]
        status, headers, d = get(f"{base(served)}?entry={hit['pos']}&replies=1")
        assert status == 200 and d["entry"] is True and d["session"] == NAME and "no-store" in headers["cache-control"]
        assert [m["uuid"] for m in d["messages"]] == [hit["uuid"]]
        assert said(d["messages"]) == [("assistant", want["message"]["content"][0]["text"])]


def test_a_message_of_an_earlier_transcript_is_found_and_answered_by_its_session(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    current = transcript_file(served)
    write(current, lines())
    old = [human("An older question.", 1), assistant("The older answer: the charger is in bay 4.", 2)]
    other = current.parent / f"{EARLIER}.jsonl"
    write(other, old)
    hit = only(served, "bay 4")
    assert hit["session"] == EARLIER and hit["uuid"] == old[1]["uuid"] and isinstance(hit["pos"], int)
    assert hit["uuid"] not in walk_back(served, 50), "the thread is the current transcript's"
    d = get(f"{base(served)}?entry={hit['pos']}&session={EARLIER}")[2]
    assert said(d["messages"]) == [("assistant", "The older answer: the charger is in bay 4.")]
    for session in ("cccccccc-0000-4000-8000-000000000003", "../x", "%2e%2e%2fx", "a" * 80):
        status, _, d = get(f"{base(served)}?entry={hit['pos']}&session={session}")
        assert status == 200 and d["messages"] == [], session


def test_the_entry_route_takes_no_other_cursor_and_refuses_a_bad_one(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    ls = lines()
    p = transcript_file(served)
    write(p, ls)
    for query in ("entry=0&around=0", "entry=0&before=0", "entry=0&after=0", "entry=x", "entry=-1", "entry=3", f"entry={p.stat().st_size + 5}", "entry="):
        status, _, d = get(f"{base(served)}?{query}")
        assert status == 400 and d["error"], query
    boundary_at = p.read_bytes().index(b'"compact_boundary"')
    start = p.read_bytes().rfind(b"\n", 0, boundary_at) + 1
    status, _, d = get(f"{base(served)}?entry={start}")
    assert status == 200 and d["messages"] == [], "a line that shows nothing answers none"
    assert os.path.exists(p)
