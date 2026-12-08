"""The reply that follows `sala motion ready` stays out of the chat thread while the line is open (chatpage.held_by_ready, GET /api/chat/thread), without a browser.

The rule: the first final reply at or after an open ready line's time is the stub the session wrote in the turn that finished the work (the answer comes on the owner's
tap, as a reply to the turn the tap sends; test_chat_ready_tap.py). That stub is held whoever started its turn (the owner's own turn too), on the server, so a reload
hides it as well; nothing the page does reveals it (no press, no release route). Held here:
  - the stub after a ready line is hidden, also in a turn the owner started, on every read; it shows only where the line is gone (the session read the tap's turn, or
    marked the line done, dropped it or cleared it), at its place in the thread;
  - a reply printed before the line was marked ready is not held (it is in the chat already);
  - a line the session marks done, drops or clears holds nothing: the reply shows at once;
  - two ready lines hold two replies, and the removal of one line lets in only its own reply;
  - a tap cancelled before the session read it leaves the stub held and the row ready and plain;
  - the old release route is gone, and a ready row has no `jump` and no `released` time;
  - a reply a Stop hook refused, or one with no stop reason yet, is not the held one: the hold is on the reply the thread would show;
  - the `?entry=` read of a held reply answers no message.
What a wrong answer costs: a one-line stub shown in the chat while the line is open, or an answer hidden for good. Names and texts are invented."""

from __future__ import annotations

import calendar
import json
import urllib.error
import urllib.request

import pytest

from conftest import NAME, transcript_file
from sala_web import chatpage as CP
from test_chat_motion_done import write_motion
from test_chat_thread import refusal, said, write
from test_chatturns import OWNER, assistant, human

JSON = {"Content-Type": "application/json"}


def epoch(minute: int) -> int:
    return calendar.timegm((2026, 10, 14, 10, minute, 0))


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())


def post_old_route(url: str, uuid: str) -> int:
    req = urllib.request.Request(url + "/api/chat/released", data=json.dumps({"session": NAME, "uuid": uuid, "undo": False}).encode(), method="POST", headers=JSON)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def texts(app) -> list[str]:
    return [t for _r, t in said(get(app["url"] + "/api/chat/thread")["messages"])]


def stage(app, monkeypatch, lines, rows):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    write(transcript_file(app), lines)
    write_motion(app["settings"].motion_dir, NAME, rows)


def test_the_stub_after_a_ready_line_is_held_while_the_line_is_open_and_shows_where_the_line_is_gone(served, monkeypatch):
    lines = [human("do it", 1), assistant("Stub.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"], "held in the owner's own turn"
    assert texts(served) == ["do it"], "and again on a second read: not page state"
    row = get(served["url"] + "/api/chat")["motion"][0]
    assert row["ready"] == epoch(3) and "jump" not in row and "released" not in row, "nothing on the row reveals the stub"
    assert post_old_route(served["url"], lines[-1]["uuid"]) in (404, 405), "there is no route that reveals it"
    assert texts(served) == ["do it"]
    write_motion(served["settings"].motion_dir, NAME, [])      # the session read the tap's turn: the line left the list
    assert texts(served)[-1] == "Stub."


def test_a_reply_printed_before_the_line_was_ready_is_in_the_chat_already(served, monkeypatch):
    lines = [human("do it", 1), assistant("The answer.", 2)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(3), "ready": epoch(3)}])
    assert texts(served) == ["do it", "The answer."]


@pytest.mark.parametrize("after", ["done", "dropped"])
def test_a_line_done_or_dropped_holds_nothing(served, monkeypatch, after):
    lines = [human("do it", 1), assistant("The answer.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"]
    rows = [{"text": "Row A", "at": epoch(1), "done": epoch(6)}] if after == "done" else []
    write_motion(served["settings"].motion_dir, NAME, rows)
    assert texts(served) == ["do it", "The answer."]


def test_two_ready_lines_hold_two_replies_and_the_removal_of_one_lets_in_its_own(served, monkeypatch):
    lines = [human("one", 1), assistant("Stub one.", 4), human("two", 5), assistant("Stub two.", 8)]
    a, b = {"text": "Row A", "at": epoch(1), "ready": epoch(2)}, {"text": "Row B", "at": epoch(5), "ready": epoch(6)}
    stage(served, monkeypatch, lines, [a, b])
    assert texts(served) == ["one", "two"]
    write_motion(served["settings"].motion_dir, NAME, [a])         # B's tap was read
    assert texts(served) == ["one", "two", "Stub two."]
    write_motion(served["settings"].motion_dir, NAME, [])
    assert texts(served) == ["one", "Stub one.", "two", "Stub two."]


def test_a_tap_cancelled_before_it_was_read_leaves_the_stub_held_and_the_row_ready_and_plain(served, monkeypatch):
    lines = [human("do it", 1), assistant("Stub.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"]
    row = get(served["url"] + "/api/chat")["motion"][0]
    assert row["ready"] == epoch(3) and "tapped" not in row and "released" not in row and "jump" not in row
    assert texts(served) == ["do it"]


def test_a_reply_a_stop_hook_refused_is_not_the_held_one_and_the_reply_the_thread_shows_is(served, monkeypatch):
    draft, final = assistant("Draft", 4), assistant("Final", 6)
    lines = [human("do it", 1), draft, *refusal(5), final]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"], "the stub is not printed while the line is open"
    assert "jump" not in get(served["url"] + "/api/chat")["motion"][0]
    write_motion(served["settings"].motion_dir, NAME, [])
    assert texts(served)[-1].startswith("Final") and not any(t.startswith("Draft") for t in texts(served))


def test_a_reply_with_no_stop_reason_is_not_the_held_one(served, monkeypatch):
    half, final = assistant("Half", 4, stop=None), assistant("Final", 5)
    lines = [human("do it", 1), half, final]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"], "the thread needs a stop reason, so Final is the reply the thread would show, and it is held"
    write_motion(served["settings"].motion_dir, NAME, [])
    assert texts(served)[-1].startswith("Final")


def test_the_entry_read_of_a_held_reply_answers_no_message_while_the_line_is_open(served, monkeypatch):
    lines = [human("do it", 1), assistant("The answer.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    pos, uuid = CP.ready_hit(transcript_file(served), epoch(3), OWNER, {})
    assert uuid == lines[-1]["uuid"]
    entry = served["url"] + f"/api/chat/thread?entry={pos}&replies=1"
    assert get(entry)["messages"] == [], "not readable through a search result while the line is open"
    write_motion(served["settings"].motion_dir, NAME, [])
    assert [t for _r, t in said(get(entry)["messages"])] == ["The answer."]


# ---------- the strip source switch: the hold is for stored rows only ----------

def facts_mode(monkeypatch, tmp_path, value="facts"):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    monkeypatch.setenv("SALA_WEB_STRIP_SOURCE", value)


def test_in_facts_mode_an_open_ready_line_holds_nothing_and_the_reply_shows(served, monkeypatch, tmp_path):
    facts_mode(monkeypatch, tmp_path)
    stage(served, monkeypatch, [human("do it", 1), assistant("Stub.", 5)], [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it", "Stub."]
    assert [t for _r, t in said(get(served["url"] + "/api/chat/thread?replies=1")["messages"])][-1] == "Stub."


def test_in_stored_mode_the_same_data_still_holds_the_reply(served, monkeypatch, tmp_path):
    facts_mode(monkeypatch, tmp_path, "stored")
    stage(served, monkeypatch, [human("do it", 1), assistant("Stub.", 5)], [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"]


@pytest.mark.parametrize("after", ["done", "dropped"])
def test_in_facts_mode_a_done_or_dropped_line_shows_the_reply_as_before(served, monkeypatch, tmp_path, after):
    facts_mode(monkeypatch, tmp_path)
    rows = [{"text": "Row A", "at": epoch(1), "done": epoch(6)}] if after == "done" else []
    stage(served, monkeypatch, [human("do it", 1), assistant("Stub.", 5)], rows)
    assert texts(served) == ["do it", "Stub."]


def test_held_by_ready_is_empty_in_facts_mode_and_unchanged_in_stored_mode(served, monkeypatch, tmp_path):
    path = transcript_file(served)
    write(path, [human("do it", 1), assistant("Stub.", 5)])
    lines = [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}]
    facts_mode(monkeypatch, tmp_path)
    assert CP.held_by_ready(lines, path, False, {}, OWNER) == frozenset()
    facts_mode(monkeypatch, tmp_path, "stored")
    assert len(CP.held_by_ready(lines, path, False, {}, OWNER)) == 1
