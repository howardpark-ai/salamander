"""The reader behind GET /api/chat/ready (`chatrecord.ready_items`) and the route: the messages a reply answered, from the chat record.

Held here: a reply's delivery event gives the inbox messages it addressed (text capped, received time, source); no marker gives [] and the route says
`no_addresses`; an unknown reply is None (404); an addressed id the record lacks is left out; markup comes back as the same string; the route is read-only
(GET only), takes the configured session alone, and says whether that session exists now. All names and texts are made up."""

from __future__ import annotations

import datetime
import json
from zoneinfo import ZoneInfo

import pytest

from conftest import NAME
from sala_web import chatrecord as RC
from sala_web import tz as TZ
from helpers_chat_held import call

ZONE = ZoneInfo("Europe/Berlin")
NOW = int(datetime.datetime(2026, 10, 14, 12, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
MIN = 60_000
DAY = 86_400_000


def inbox(uuid: str, ms: int, text: str, **extra):
    return RC.event("inbox_in", f"i:{uuid}", ms, text, src=extra.pop("src", "peer"), frm=extra.pop("frm", "pat"), **extra)


def delivery(uuid: str, ms: int, addresses, text: str = "the answer"):
    return RC.event("delivery", f"d:{uuid}", ms, text, to="human", addresses=addresses)


# ---------- the reader ----------

def test_the_reader_gives_the_addressed_messages_with_their_received_times(tmp_path):
    RC.append(tmp_path, [inbox("m1", NOW - 30 * MIN, "first note"), inbox("m2", NOW - 20 * MIN, "second note", src="board", frm="lee"),
                         inbox("m3", NOW - 10 * MIN, "not addressed"), delivery("r1", NOW - MIN, ["i:m2", "i:m1"])], ZONE)
    got = RC.ready_items(tmp_path, "r1", NOW, zone=ZONE)
    assert got == [{"id": "i:m1", "text": "first note", "ts": NOW - 30 * MIN, "src": "peer", "frm": "pat"},
                   {"id": "i:m2", "text": "second note", "ts": NOW - 20 * MIN, "src": "board", "frm": "lee"}]


def test_a_message_from_an_earlier_day_is_found(tmp_path):
    RC.append(tmp_path, [inbox("m1", NOW - 2 * DAY, "old note")], ZONE)
    RC.append(tmp_path, [delivery("r1", NOW - MIN, ["i:m1"])], ZONE)
    assert [x["text"] for x in RC.ready_items(tmp_path, "r1", NOW, zone=ZONE)] == ["old note"]


def test_a_reply_with_no_addresses_has_no_original(tmp_path):
    RC.append(tmp_path, [inbox("m1", NOW - 5 * MIN, "note"), delivery("r1", NOW - MIN, []), RC.event("delivery", "d:r2", NOW, "x", to="human")], ZONE)
    assert RC.ready_items(tmp_path, "r1", NOW, zone=ZONE) == []
    assert RC.ready_items(tmp_path, "r2", NOW, zone=ZONE) == []


def test_an_unknown_reply_is_none(tmp_path):
    assert RC.ready_items(tmp_path, "r1", NOW, zone=ZONE) is None                      # no record at all
    RC.append(tmp_path, [inbox("m1", NOW - 5 * MIN, "note"), delivery("r1", NOW - MIN, ["i:m1"])], ZONE)
    assert RC.ready_items(tmp_path, "nope", NOW, zone=ZONE) is None
    assert RC.ready_items(tmp_path, "m1", NOW, zone=ZONE) is None                      # an inbox id is no reply


def test_a_delivery_older_than_the_window_is_not_looked_for(tmp_path):
    RC.append(tmp_path, [delivery("r1", NOW - 40 * DAY, [])], ZONE)
    assert RC.ready_items(tmp_path, "r1", NOW, zone=ZONE) is None
    assert RC.ready_items(tmp_path, "r1", NOW, back=60, zone=ZONE) == []


def test_an_addressed_id_the_record_lacks_is_left_out(tmp_path):
    RC.append(tmp_path, [inbox("m1", NOW - 5 * MIN, "kept"), delivery("r1", NOW - MIN, ["i:gone", "i:m1"])], ZONE)
    assert [x["id"] for x in RC.ready_items(tmp_path, "r1", NOW, zone=ZONE)] == ["i:m1"]
    RC.append(tmp_path, [delivery("r2", NOW - MIN, ["i:gone"])], ZONE)
    assert RC.ready_items(tmp_path, "r2", NOW, zone=ZONE) == []


def test_a_long_text_is_cut_with_an_ellipsis_marker(tmp_path):
    RC.append(tmp_path, [inbox("m1", NOW - 5 * MIN, "x" * 5000), inbox("m2", NOW - 4 * MIN, "y" * RC.PENDING_TEXT_MAX),
                         delivery("r1", NOW - MIN, ["i:m1", "i:m2"])], ZONE)
    a, b = RC.ready_items(tmp_path, "r1", NOW, zone=ZONE)
    assert a["text"] == "x" * RC.PENDING_TEXT_MAX + "…"
    assert b["text"] == "y" * RC.PENDING_TEXT_MAX                                        # exactly the cap: not cut


def test_markup_comes_back_as_the_same_string(tmp_path):
    raw = '<img src=x onerror="alert(1)"> <b>bold</b> & "quotes" {{x}} [link](http://example.invalid)'
    RC.append(tmp_path, [inbox("m1", NOW - 5 * MIN, raw), delivery("r1", NOW - MIN, ["i:m1"])], ZONE)
    got = RC.ready_items(tmp_path, "r1", NOW, zone=ZONE)
    assert got[0]["text"] == raw and isinstance(got[0]["text"], str)


# ---------- the route ----------

@pytest.fixture
def live(served, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    return served


def put(live, events):
    RC.append(live["settings"].sala_state_dir, events, TZ.zone())


def now_ms():
    import time
    return int(time.time() * 1000)


def test_the_route_answers_with_the_items_and_a_session_that_exists(live):
    t = now_ms()
    put(live, [inbox("m1", t - 5 * MIN, "please look <b>now</b>"), delivery("r1", t - MIN, ["i:m1"])])
    code, doc = call(live["url"] + "/api/chat/ready?uuid=r1", method="GET")
    assert code == 200
    assert doc == {"uuid": "r1", "session": True, "no_addresses": False,
                   "items": [{"id": "i:m1", "text": "please look <b>now</b>", "ts": t - 5 * MIN, "src": "peer", "frm": "pat"}]}


def test_the_route_says_session_false_when_no_session_has_the_name(live, monkeypatch):
    t = now_ms()
    put(live, [inbox("m1", t - 5 * MIN, "note"), delivery("r1", t - MIN, ["i:m1"])])
    monkeypatch.setenv("SALA_CHAT_SESSION", "nobody-by-this-name")
    code, doc = call(live["url"] + "/api/chat/ready?uuid=r1", method="GET")
    assert code == 200 and doc["session"] is False and [x["text"] for x in doc["items"]] == ["note"]


def test_the_route_says_no_addresses_for_a_reply_with_no_marker(live):
    put(live, [delivery("r1", now_ms() - MIN, [])])
    code, doc = call(live["url"] + "/api/chat/ready?uuid=r1", method="GET")
    assert code == 200 and doc["items"] == [] and doc["no_addresses"] is True


def test_the_route_is_404_for_an_unknown_reply_and_with_no_chat_session(live, monkeypatch):
    put(live, [delivery("r1", now_ms() - MIN, [])])
    code, doc = call(live["url"] + "/api/chat/ready?uuid=other", method="GET")
    assert code == 404 and doc["error"] == "no such reply"
    monkeypatch.delenv("SALA_CHAT_SESSION")
    code, doc = call(live["url"] + "/api/chat/ready?uuid=r1", method="GET")
    assert code == 404 and doc["error"] == "no chat session is set"


def test_the_route_rejects_a_bad_uuid(live):
    base = live["url"] + "/api/chat/ready"
    assert call(base, method="GET")[0] == 400
    assert call(base + "?uuid=", method="GET")[0] == 400
    assert call(base + "?uuid=a%20b", method="GET")[0] == 400
    assert call(base + "?uuid=" + "x" * 200, method="GET")[0] == 400


def test_the_route_takes_get_only_and_writes_nothing(live):
    put(live, [delivery("r1", now_ms() - MIN, [])])
    before = sorted(p.name for p in live["settings"].sala_state_dir.rglob("*"))
    url = live["url"] + "/api/chat/ready?uuid=r1"
    for method in ("POST", "PUT", "DELETE"):
        assert call(url, b"{}", method=method)[0] == 405
    assert call(url, method="GET")[0] == 200
    assert sorted(p.name for p in live["settings"].sala_state_dir.rglob("*")) == before
