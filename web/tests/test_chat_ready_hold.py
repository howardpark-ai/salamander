"""A reply that follows `sala motion ready` stays out of the chat thread until its row is pressed (chatpage.held_by_ready, GET /api/chat/thread), without a browser.

The rule: the first final reply at or after an open ready line's time is held, whoever started its turn (the owner's own turn too), on the server, so a reload before
the press hides it as well. A press (POST /api/chat/released) lets it in. Held here:
  - the reply after a ready line is hidden, also in a turn the owner started, and shows once its row is pressed; a second read agrees (the hold is not page state);
  - a reply printed before the line was marked ready is not held (it is in the chat already);
  - a line the session marks done, drops or clears holds nothing: the reply shows at once;
  - two ready lines hold two replies, and a press lets in only its own;
  - an undone press leaves the shown reply in the chat, and the row is ready again;
  - a press on a reply that no ready row holds is refused (404), which the page answers with a visible line.
What a wrong answer costs: an answer hidden for good, or shown before the owner asked for it. Names and texts are invented."""

from __future__ import annotations

import calendar
import json
import urllib.error
import urllib.request

import pytest

from conftest import NAME, transcript_file
from test_chat_motion_done import write_motion
from test_chat_thread import refusal, said, write
from test_chatturns import assistant, human

JSON = {"Content-Type": "application/json"}


def epoch(minute: int) -> int:
    return calendar.timegm((2026, 10, 14, 10, minute, 0))


def get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read())


def post(url: str, uuid: str, undo: bool = False) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps({"session": NAME, "uuid": uuid, "undo": undo}).encode(), method="POST", headers=JSON)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


def texts(app) -> list[str]:
    return [t for _r, t in said(get(app["url"] + "/api/chat/thread")["messages"])]


def stage(app, monkeypatch, lines, rows):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    write(transcript_file(app), lines)
    write_motion(app["settings"].motion_dir, NAME, rows)
    app["released"] = app["url"] + "/api/chat/released"


def test_the_reply_after_a_ready_line_is_held_until_the_row_is_pressed(served, monkeypatch):
    lines = [human("do it", 1), assistant("The answer.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"], "held in the owner's own turn"
    assert texts(served) == ["do it"], "and again on a second read: not page state"
    assert post(served["released"], lines[-1]["uuid"])[0] == 200
    assert texts(served)[-1] == "The answer."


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


def test_two_ready_lines_hold_two_replies_and_a_press_lets_in_its_own(served, monkeypatch):
    lines = [human("one", 1), assistant("Answer one.", 4), human("two", 5), assistant("Answer two.", 8)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(2)}, {"text": "Row B", "at": epoch(5), "ready": epoch(6)}])
    assert texts(served) == ["one", "two"]
    assert post(served["released"], lines[3]["uuid"])[0] == 200
    assert texts(served) == ["one", "two", "Answer two."]
    assert post(served["released"], lines[1]["uuid"])[0] == 200
    assert texts(served) == ["one", "Answer one.", "two", "Answer two."]


def test_an_undone_press_leaves_the_shown_reply_and_the_row_is_ready_again(served, monkeypatch):
    lines = [human("do it", 1), assistant("The answer.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert post(served["released"], lines[-1]["uuid"])[0] == 200
    assert post(served["released"], lines[-1]["uuid"], undo=True) == (200, {"ok": True, "released": False})
    assert texts(served)[-1] == "The answer."
    row = get(served["url"] + "/api/chat")["motion"][0]
    assert "released" not in row and row["jump"]["uuid"] == lines[-1]["uuid"]


def test_a_press_on_a_reply_no_ready_row_holds_is_refused(served, monkeypatch):
    lines = [human("do it", 1), assistant("The answer.", 2)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(3), "ready": epoch(3)}])
    assert post(served["released"], lines[-1]["uuid"])[0] == 404


def test_a_reply_a_stop_hook_refused_is_not_the_held_one_and_the_row_points_at_the_one_the_thread_shows(served, monkeypatch):
    draft, final = assistant("Draft", 4), assistant("Final", 6)
    lines = [human("do it", 1), draft, *refusal(5), final]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"], "the answer is not printed before the tap"
    row = get(served["url"] + "/api/chat")["motion"][0]
    assert row["jump"]["uuid"] == final["uuid"], "the row's jump points at the reply the thread would show"
    assert post(served["released"], draft["uuid"])[0] == 404, "the refused draft is not a reply a tap may release"
    assert post(served["released"], final["uuid"])[0] == 200
    assert texts(served)[-1].startswith("Final")


def test_a_reply_with_no_stop_reason_is_not_the_held_one(served, monkeypatch):
    half, final = assistant("Half", 4, stop=None), assistant("Final", 5)
    lines = [human("do it", 1), half, final]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    assert texts(served) == ["do it"], "the thread needs a stop reason, so Final is the reply the thread would show, and it is held"
    assert get(served["url"] + "/api/chat")["motion"][0]["jump"]["uuid"] == final["uuid"]
    assert post(served["released"], final["uuid"])[0] == 200
    assert texts(served)[-1].startswith("Final")


def test_the_entry_read_of_a_held_reply_answers_no_message_until_the_tap(served, monkeypatch):
    lines = [human("do it", 1), assistant("The answer.", 5)]
    stage(served, monkeypatch, lines, [{"text": "Row A", "at": epoch(1), "ready": epoch(3)}])
    pos = get(served["url"] + "/api/chat")["motion"][0]["jump"]["pos"]
    entry = served["url"] + f"/api/chat/thread?entry={pos}&replies=1"
    assert get(entry)["messages"] == [], "not readable through a search result before the tap"
    assert post(served["released"], lines[-1]["uuid"])[0] == 200
    assert [t for _r, t in said(get(entry)["messages"])] == ["The answer."]
