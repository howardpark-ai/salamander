"""The replies the owner releases into the chat thread by clicking a "Reply ready" row (released.py, POST /api/chat/released), without a browser.

  - the stored set: a reply uuid and the time it was released, per session, in sala-web's own state folder; releasing and undoing are idempotent, a name or
    uuid that is none changes nothing, a file that is not the format reads as empty, the oldest go past the cap, and two writers at once lose nothing;
  - the thread selector (chatthread.py): a reply of a turn something else started stays hidden, shows once released (without the owner's mark, as a reply of
    the owner's own turn), is hidden again when the release is undone, still shows when the transcript grows after the release, and a quiet transcript's
    cached answer changes the moment the set does (the set is part of the cache key);
  - the route: the guards (cross-origin, not JSON, not the format, too large), the session that is not the chat session, a uuid no ready row points at, the
    release and the undo (idempotent, the answer says whether the reply is in the set now), a second page (a second client) reading the same state, and the
    ready row's `released` time in GET /api/chat, which the row keeps for RELEASED_ROW_S and then drops.

What a wrong answer costs: a click that does not stick (a reply gone after a refresh), a reply of another session's turn shown that nobody released, an undo that
leaves the reply in the chat, or a second page that disagrees with the first. Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import calendar
import json
import os
import shutil
import threading
import time
import urllib.error
import urllib.request

import pytest

from conftest import NAME, SID, transcript_file
from sala_web import chatpage as CP
from sala_web import chatthread as T
from sala_web import released as RL
from sala_web import transcript as TR
from test_chat_motion_done import write_motion
from test_chat_thread import said, write
from test_chatturns import OWNER, assistant, human, peer

HELD = "Held back until the owner lets it in."


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


# ── the stored set ───────────────────────────────────────────────────────────
def test_a_release_is_kept_per_session_and_an_undo_keeps_the_reply_in_the_set_with_a_negative_time(tmp_path):
    assert RL.read(tmp_path, "chat-a") == {}
    assert RL.set_released(tmp_path, "chat-a", "r-1", True, now=1000) is True
    assert RL.set_released(tmp_path, "chat-b", "r-2", True, now=2000) is True
    assert RL.read(tmp_path, "chat-a") == {"r-1": 1000}
    assert RL.read(tmp_path, "chat-b") == {"r-2": 2000}
    assert RL.set_released(tmp_path, "chat-a", "r-1", False) is True
    assert RL.read(tmp_path, "chat-a") == {"r-1": -1000} and RL.read(tmp_path, "chat-b") == {"r-2": 2000}
    assert RL.set_released(tmp_path, "chat-a", "r-1", True, now=9000) is True
    assert RL.read(tmp_path, "chat-a") == {"r-1": 1000}, "released again: the first time is back"


def test_releasing_or_undoing_twice_changes_nothing_the_second_time(tmp_path):
    assert RL.set_released(tmp_path, "chat-a", "r-1", True, now=1000) is True
    assert RL.set_released(tmp_path, "chat-a", "r-1", True, now=5000) is False
    assert RL.read(tmp_path, "chat-a") == {"r-1": 1000}, "the first time is kept"
    assert RL.set_released(tmp_path, "chat-a", "r-1", False) is True
    assert RL.set_released(tmp_path, "chat-a", "r-1", False) is False
    assert RL.set_released(tmp_path, "chat-a", "never", False) is False


@pytest.mark.parametrize("name, uuid", [("../x", "r-1"), ("", "r-1"), ("chat-a", ""), ("chat-a", "a b"), ("chat-a", "../r"), ("chat-a", "r" * 65)])
def test_a_name_or_uuid_that_is_none_changes_nothing(tmp_path, name, uuid):
    assert RL.set_released(tmp_path, name, uuid, True) is False
    assert not (tmp_path / RL.FILE_NAME).exists()


@pytest.mark.parametrize("raw", ["", "{not json", "[]", '{"sessions": 3}', '{"sessions": {"chat-a": [1]}}', '{"sessions": {"chat-a": {"r-1": "x", "r-2": true, "r-3": 0}}}'])
def test_a_file_that_is_not_the_format_reads_as_empty(tmp_path, raw):
    (tmp_path / RL.FILE_NAME).write_text(raw)
    assert RL.read(tmp_path, "chat-a") == {}
    assert RL.set_released(tmp_path, "chat-a", "r-9", True, now=7) is True      # and the next release writes a good file over it
    assert RL.read(tmp_path, "chat-a") == {"r-9": 7}


def test_the_oldest_release_goes_past_the_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(RL, "MAX_PER_SESSION", 3)
    for i in range(5):
        RL.set_released(tmp_path, "chat-a", f"r-{i}", True, now=100 + i)
    assert RL.read(tmp_path, "chat-a") == {"r-2": 102, "r-3": 103, "r-4": 104}


def test_the_cap_never_trims_an_undone_release(tmp_path, monkeypatch):
    monkeypatch.setattr(RL, "MAX_PER_SESSION", 3)
    RL.set_released(tmp_path, "chat-a", "r-0", True, now=100)
    RL.set_released(tmp_path, "chat-a", "r-0", False)      # undone: the reply stays shown, so it must stay in the set
    for i in range(1, 5):
        RL.set_released(tmp_path, "chat-a", f"r-{i}", True, now=100 + i)
    got = RL.read(tmp_path, "chat-a")
    assert got["r-0"] == -100 and sorted(got) == ["r-0", "r-3", "r-4"]


def test_two_writers_at_once_lose_nothing_and_leave_no_temporary_file(tmp_path):
    ids = [f"r-{i}" for i in range(24)]
    threads = [threading.Thread(target=RL.set_released, args=(tmp_path, "chat-a", u, True)) for u in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(RL.read(tmp_path, "chat-a")) == sorted(ids)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["released.json", "released.lock"]
    assert oct(os.stat(tmp_path / RL.FILE_NAME).st_mode & 0o777) == oct(0o600)


# ── the thread ───────────────────────────────────────────────────────────────
def delivered() -> list[dict]:
    """The owner's turn with its immediate answer, then a turn a peer started whose reply is held back (it is the last line's uuid)."""
    return [human("a quick question", 1), assistant("A quick answer.", 1), peer("Another Claude session sent a message:\nfrom: demo-other\n\nwork done", 2),
            assistant(HELD, 3)]


def thread_with(tmp_path, lines, released=frozenset()):
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    msgs, cursor, _end, _sel = T.read_tail_page(p, SID, OWNER, 10_000, False, frozenset(released))
    assert cursor == 0
    return msgs


def test_a_held_reply_is_hidden_a_released_one_shows_and_an_undone_one_is_hidden_again(tmp_path):
    lines = delivered()
    held = lines[-1]["uuid"]
    assert said(thread_with(tmp_path, lines)) == [("user", "a quick question"), ("assistant", "A quick answer.")]
    shown = thread_with(tmp_path, lines, {held})
    assert said(shown) == [("user", "a quick question"), ("assistant", "A quick answer."), ("assistant", HELD)]
    assert shown[-1]["uuid"] == held
    assert said(thread_with(tmp_path, lines, set())) == [("user", "a quick question"), ("assistant", "A quick answer.")]


def test_a_release_names_one_reply_and_no_other(tmp_path):
    lines = delivered() + [peer("Another Claude session sent a message:\nfrom: demo-other\n\nmore", 4), assistant("A second held reply.", 5)]
    got = said(thread_with(tmp_path, lines, {lines[3]["uuid"]}))
    assert got == [("user", "a quick question"), ("assistant", "A quick answer."), ("assistant", HELD)]
    assert said(thread_with(tmp_path, lines, {"no-such-uuid"})) == got[:2]


def test_a_released_reply_loses_the_mark_and_a_marked_one_needs_no_release(tmp_path):
    lines = delivered() + [peer("Another Claude session sent a message:\nfrom: demo-other\n\nagain", 4), assistant("[for Rowan] For you.", 5)]
    assert said(thread_with(tmp_path, lines))[-1] == ("assistant", "For you.")
    assert said(thread_with(tmp_path, lines, {lines[3]["uuid"]}))[-2:] == [("assistant", HELD), ("assistant", "For you.")]


def test_a_reply_released_and_then_the_transcript_growing_still_shows(tmp_path):
    lines = delivered()
    held = lines[-1]["uuid"]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    _msgs, _cursor, end, sel = T.read_tail_page(p, SID, OWNER, 10_000, False, frozenset({held}))
    more = [human("and another", 4), assistant("Another answer.", 4)]
    with p.open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(d) + "\n" for d in more))
    grown, _ = T.read_from(p, sel, end)
    assert said(grown) == [("user", "and another"), ("assistant", "Another answer.")]
    whole = thread_with(tmp_path, lines + more, {held})
    assert said(whole) == [("user", "a quick question"), ("assistant", "A quick answer."), ("assistant", HELD), ("user", "and another"), ("assistant", "Another answer.")]


def test_a_release_made_while_the_transcript_is_quiet_changes_the_cached_answer_at_once(tmp_path):
    lines = delivered()
    held = lines[-1]["uuid"]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    cache: dict = {}
    first = T.tail(p, SID, OWNER, 50, cache)[0]
    assert T.tail(p, SID, OWNER, 50, cache)[0] is first, "a quiet transcript is a cache hit"
    shown = T.tail(p, SID, OWNER, 50, cache, False, frozenset({held}))[0]
    assert said(shown)[-1] == ("assistant", HELD) and shown is not first
    assert said(T.tail(p, SID, OWNER, 50, cache, False, frozenset())[0]) == said(first)


def test_the_pages_before_and_after_and_around_honor_the_release_too(tmp_path):
    lines = delivered() + [human("later", 6), assistant("Later answer.", 6)]
    held = lines[3]["uuid"]
    p = tmp_path / f"{SID}.jsonl"
    write(p, lines)
    rel = frozenset({held})
    msgs, _cur, _end, _sel = T.read_tail_page(p, SID, OWNER, 10_000, False, rel)
    assert HELD in [t for _r, t in said(msgs)]
    page, _cur, _start = T.read_before(p, SID, OWNER, TR.complete_end(p), 10_000, False, rel)
    assert HELD in [t for _r, t in said(page)]
    after, _cur, _at_end = T.read_after(p, SID, OWNER, 0, 10_000, False, rel)
    assert HELD in [t for _r, t in said(after)]
    plain, _cur, _start = T.read_before(p, SID, OWNER, TR.complete_end(p), 10_000)
    assert HELD not in [t for _r, t in said(plain)]


# ── the route ────────────────────────────────────────────────────────────────
JSON = {"Content-Type": "application/json"}


def post(url: str, body: bytes, headers: dict) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())


def epoch(minute: int) -> int:
    """The test transcripts' own clock (test_chatturns.ts: 2026-10-14 10:<minute>Z), in epoch seconds."""
    return calendar.timegm((2026, 10, 14, 10, minute, 0))


@pytest.fixture
def chat(served, monkeypatch):
    """The served app with the chat session set, a ready line (ready at minute 2) whose reply is the held reply of a delivered turn, and a working line."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    lines = delivered()
    write(transcript_file(served), lines)
    write_motion(served["settings"].motion_dir, NAME, [{"text": "Ready line", "at": epoch(0), "ready": epoch(2)}, {"text": "Working line", "at": epoch(0)}])
    served["held"] = lines[-1]["uuid"]
    served["url_released"] = served["url"] + "/api/chat/released"
    return served


def body(chat, **kw) -> bytes:
    return json.dumps({"session": NAME, "uuid": chat["held"], "undo": False, **kw}).encode()


def thread_texts(chat) -> list[str]:
    return [t for _r, t in said(get(chat["url"] + "/api/chat/thread")["messages"])]


def test_the_release_route_refuses_what_is_not_a_clean_post(chat):
    url = chat["url_released"]
    assert post(url, body(chat), {**JSON, "Origin": "http://evil.example"})[0] == 403
    assert post(url, body(chat), {"Content-Type": "text/plain"})[0] == 415
    assert post(url, b"{not json", JSON)[0] == 400
    assert post(url, b"[]", JSON)[0] == 400
    assert post(url, body(chat, undo="yes"), JSON)[0] == 400
    assert post(url, body(chat, uuid=""), JSON)[0] == 400
    assert post(url, body(chat, uuid="a b"), JSON)[0] == 400
    assert post(url, json.dumps({"uuid": chat["held"]}).encode(), JSON)[0] == 400, "no session named"
    assert post(url, json.dumps({"session": NAME, "uuid": "x" * 5000}).encode(), JSON)[0] == 413
    assert not (chat["settings"].state_dir / RL.FILE_NAME).exists(), "nothing was written"


def test_a_session_that_is_not_the_chat_session_is_refused_and_so_is_no_chat_session(chat, monkeypatch):
    assert post(chat["url_released"], body(chat, session="some-other"), JSON)[0] == 409
    assert RL.read(chat["settings"].state_dir, "some-other") == {} and RL.read(chat["settings"].state_dir, NAME) == {}
    monkeypatch.delenv("SALA_CHAT_SESSION")
    assert post(chat["url_released"], body(chat), JSON)[0] == 404


def test_a_uuid_no_ready_row_points_at_is_unknown(chat):
    assert post(chat["url_released"], body(chat, uuid="no-such-reply"), JSON)[0] == 404
    assert post(chat["url_released"], body(chat, uuid=chat["held"].replace("u-", "x-")), JSON)[0] == 404
    assert RL.read(chat["settings"].state_dir, NAME) == {}


def test_a_line_that_is_not_ready_has_no_reply_to_release(chat):
    write_motion(chat["settings"].motion_dir, NAME, [{"text": "Working line", "at": epoch(0)}])
    assert post(chat["url_released"], body(chat), JSON)[0] == 404


def test_a_release_puts_the_reply_in_the_thread_and_an_undo_never_takes_it_out(chat):
    assert HELD not in thread_texts(chat)
    status, raw = post(chat["url_released"], body(chat), JSON)
    assert status == 200 and json.loads(raw) == {"ok": True, "released": True}
    assert thread_texts(chat)[-1] == HELD
    status, raw = post(chat["url_released"], body(chat, undo=True), JSON)
    assert status == 200 and json.loads(raw) == {"ok": True, "released": False}
    assert thread_texts(chat)[-1] == HELD, "shown text is never taken back"


def test_the_route_is_idempotent_and_two_pages_read_the_same_state(chat):
    first = RL.read(chat["settings"].state_dir, NAME)
    assert first == {}
    for _ in range(3):
        status, raw = post(chat["url_released"], body(chat), JSON)
        assert status == 200 and json.loads(raw)["released"] is True
    mine = RL.read(chat["settings"].state_dir, NAME)
    assert list(mine) == [chat["held"]]
    page_a, page_b = get(chat["url"] + "/api/chat"), get(chat["url"] + "/api/chat")
    assert page_a["motion"] == page_b["motion"]
    assert thread_texts(chat) == thread_texts(chat) and thread_texts(chat)[-1] == HELD
    for _ in range(2):
        status, raw = post(chat["url_released"], body(chat, undo=True), JSON)
        assert status == 200 and json.loads(raw)["released"] is False
    assert list(RL.read(chat["settings"].state_dir, NAME).values()) == [-v for v in mine.values()]
    assert "released" not in {k for row in get(chat["url"] + "/api/chat")["motion"] for k in row}


def test_an_undo_still_works_once_the_row_has_gone(chat):
    assert post(chat["url_released"], body(chat), JSON)[0] == 200
    write_motion(chat["settings"].motion_dir, NAME, [{"text": "Working line", "at": epoch(0)}])      # the session cleared its ready line
    status, raw = post(chat["url_released"], body(chat, undo=True), JSON)
    assert status == 200 and json.loads(raw)["released"] is False
    assert thread_texts(chat)[-1] == HELD


def test_the_ready_row_carries_the_time_it_was_released_and_is_dropped_after_a_while(chat, monkeypatch):
    rows = lambda: {r["text"]: r for r in get(chat["url"] + "/api/chat")["motion"]}   # noqa: E731
    assert "released" not in rows()["Ready line"] and rows()["Ready line"]["jump"]["uuid"] == chat["held"]
    t0 = int(time.time())
    assert post(chat["url_released"], body(chat), JSON)[0] == 200
    row = rows()["Ready line"]
    assert t0 <= row["released"] <= int(time.time()) and row["jump"]["uuid"] == chat["held"] and "released" not in rows()["Working line"]
    monkeypatch.setattr(CP, "RELEASED_ROW_S", -1)           # it was released longer ago than the row stays
    assert list(rows()) == ["Working line"]
    assert thread_texts(chat)[-1] == HELD, "the reply stays in the chat when its row has gone"


def test_a_ready_row_sala_derived_is_released_by_a_click_and_stays_gone_after_its_ten_minutes(served, monkeypatch):
    """A reply of a task's turn that no `sala motion ready` marked: its derived row can be clicked, goes gray, and is not made again."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    now = int(time.time())
    iso = lambda s: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now - s))   # noqa: E731
    lines = [{"type": "user", "uuid": "u-1", "timestamp": iso(300), "origin": {"kind": "human"}, "promptSource": "typed", "message": {"role": "user", "content": "Build it"}},
             {"type": "assistant", "uuid": "a-1", "timestamp": iso(290), "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": "On it."}]}},
             {"type": "user", "uuid": "n-1", "timestamp": iso(120), "origin": {"kind": "task-notification"}, "message": {"role": "user", "content": "<task-notification>done</task-notification>"}},
             {"type": "assistant", "uuid": "a-2", "timestamp": iso(100), "message": {"role": "assistant", "model": "m", "stop_reason": "end_turn", "content": [{"type": "text", "text": HELD}]}}]
    write(transcript_file(served), lines)
    write_motion(served["settings"].motion_dir, NAME, [])
    url, rel = served["url"], served["url"] + "/api/chat/released"
    pay = lambda **kw: json.dumps({"session": NAME, "uuid": "a-2", "undo": False, **kw}).encode()   # noqa: E731
    texts = lambda: [t for _r, t in said(get(url + "/api/chat/thread")["messages"])]   # noqa: E731
    rows = lambda: [r for r in get(url + "/api/chat")["motion"] if r.get("derived") == "ready"]   # noqa: E731
    assert [r["id"] for r in rows()] == ["a-2"] and rows()[0]["jump"]["uuid"] == "a-2" and HELD not in texts()
    assert post(rel, pay(uuid="a-1"), JSON)[0] == 404, "a reply that no row points at stays unknown"
    assert post(rel, pay(), JSON)[0] == 200 and texts()[-1] == HELD
    assert rows()[0]["released"] >= now and len(rows()) == 1
    monkeypatch.setattr(CP, "RELEASED_ROW_S", -1)
    assert rows() == [] and texts()[-1] == HELD, "gone after its ten minutes, the reply stays in the chat"
    assert json.loads(post(rel, pay(undo=True), JSON)[1])["released"] is False and texts()[-1] == HELD
