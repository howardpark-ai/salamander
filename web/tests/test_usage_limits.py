"""GET /api/usage-limits (usagelimits.py): the reading files of the subscription lanes, checked and rebuilt, for a peer
alone.

Every file is a made-up one under tmp_path; the real state folder is never read."""

from __future__ import annotations

import json
import logging
import os
import time

import pytest
from starlette.testclient import TestClient

from sala_web import owner as OW
from sala_web import sessions as S
from sala_web import usagelimits as UL
from sala_web.app import create_app
from sala_web.config import Settings
from test_signin_gate import HEADER

LANES = ("subscription-1", "subscription-2", "subscription-3")
ADDRESS = "user@example.test"
PEER_KEY, READ_KEY = "fake-peer-key-for-tests", "fake-read-key-for-tests"
NOW = 1_900_000_000
SECRET = "do-not-show-this-word"
PATH = "/api/usage-limits"


def reading(lane="subscription-1", read=NOW - 60, **limits) -> dict:
    limits = limits or {"seven_day": {"used_percentage": 87, "resets_at": NOW + 500_000, "read_at": read}}
    return {"lane": lane, "lane_from": "sala-table", "read_at": read, **limits}


def put(folder, name: str, doc) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(doc if isinstance(doc, str) else json.dumps(doc))


def entry(lane="subscription-1", read=NOW - 60, limits=None) -> dict:
    return {
        "lane": lane,
        "readAt": read,
        "limits": limits or [{"kind": "seven_day", "percent": 87, "resetsAt": NOW + 500_000}],
    }


def body(folder) -> dict:
    return UL.answer(folder, LANES, NOW)


def test_a_good_file_with_both_limits(tmp_path):
    put(
        tmp_path,
        "subscription-1.json",
        reading(
            five_hour={"used_percentage": 12.5, "resets_at": NOW + 100, "read_at": NOW - 60},
            seven_day={"used_percentage": 0, "resets_at": NOW + 200},
        ),
    )
    assert body(tmp_path) == {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": NOW - 60,
                "limits": [
                    {"kind": "five_hour", "percent": 12.5, "resetsAt": NOW + 100},
                    {"kind": "seven_day", "percent": 0, "resetsAt": NOW + 200},
                ],
            }
        ]
    }


def test_without_five_hour_and_nothing_extra_comes_out(tmp_path):
    doc = reading(seven_day={"used_percentage": 87, "resets_at": NOW + 500_000, "read_at": NOW - 60, "note": SECRET})
    put(tmp_path, "subscription-1.json", {**doc, "account": SECRET, "extra": {"token": SECRET}})
    assert body(tmp_path) == {"lanes": [entry()]}


@pytest.mark.parametrize(
    "field,value",
    [
        ("used_percentage", True),
        ("used_percentage", SECRET),
        ("used_percentage", "87"),
        ("used_percentage", -1),
        ("used_percentage", 100.5),
        ("used_percentage", float("nan")),
        ("used_percentage", float("inf")),
        ("used_percentage", None),
        ("resets_at", 0),
        ("resets_at", -5),
        ("resets_at", SECRET),
        ("resets_at", False),
        ("resets_at", float("inf")),
        ("resets_at", 10**400),
        ("read_at", NOW + 301),
        ("read_at", 0),
        ("read_at", True),
        ("read_at", SECRET),
        ("read_at", float("nan")),
    ],
)
def test_a_bad_value_leaves_the_limit_out(tmp_path, field, value):
    good = {"used_percentage": 5, "resets_at": NOW + 100, "read_at": NOW - 5}
    put(tmp_path, "subscription-1.json", reading(five_hour={**good, field: value}, seven_day=good))
    assert body(tmp_path) == {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": NOW - 5,
                "limits": [{"kind": "seven_day", "percent": 5, "resetsAt": NOW + 100}],
            }
        ]
    }


def test_a_read_time_a_little_ahead_is_taken(tmp_path):
    put(tmp_path, "subscription-1.json", reading(read=NOW + 299))
    assert body(tmp_path) == {"lanes": [entry(read=NOW + 299)]}


@pytest.mark.parametrize(
    "content",
    [
        reading(lane="subscription-2"),
        reading(lane=SECRET),
        {"seven_day": reading()["seven_day"]},
        "not json " + SECRET,
        "[1, 2]",
        "[" * 3000,
        reading() | {"pad": "x" * UL.FILE_MAX},
    ],
)
def test_a_bad_file_leaves_the_lane_out(tmp_path, content):
    put(tmp_path, "subscription-1.json", content)
    put(tmp_path, "subscription-2.json", reading("subscription-2"))
    assert body(tmp_path) == {"lanes": [entry("subscription-2")]}


def test_no_folder_and_no_file(tmp_path):
    assert body(tmp_path / "none") == {"lanes": []}


def test_a_symlink_a_folder_and_a_pipe_are_not_read(tmp_path):
    put(tmp_path, "target", reading())
    (tmp_path / "subscription-1.json").symlink_to(tmp_path / "target")
    (tmp_path / "subscription-2.json").mkdir()
    os.mkfifo(tmp_path / "subscription-3.json")
    assert body(tmp_path) == {"lanes": []}


def test_only_the_known_lanes_files_are_opened_and_the_folder_is_never_listed(tmp_path, monkeypatch):
    for name in (
        "subscription-1.json",
        "subscription-4.json",
        "11111111-2222-3333-4444-555555555555.json",
        "subscription-1.sent.json",
        "subscription-1.lock",
    ):
        put(tmp_path, name, reading("subscription-4" if "-4" in name else "subscription-1"))
    opened: list[str] = []
    real = os.open

    def spy(path, *a, **k):
        opened.append(os.path.basename(path))
        return real(path, *a, **k)

    def no(*a, **k):
        raise AssertionError("the folder was listed")

    with monkeypatch.context() as m:
        m.setattr(UL.os, "open", spy)
        m.setattr(os, "listdir", no)
        m.setattr(os, "scandir", no)
        got = body(tmp_path)
    assert got == {"lanes": [entry()]}
    assert opened == [f"{lane}.json" for lane in LANES]


def test_the_folder_is_the_state_homes_unless_set(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv(UL.DIR_ENV, raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    assert UL.readings_dir() == tmp_path / "xdg" / "usage"
    monkeypatch.setenv(UL.DIR_ENV, str(tmp_path / "else"))
    assert UL.readings_dir() == tmp_path / "else"


@pytest.fixture
def client(tmp_path, monkeypatch):
    for name in (
        UL.PEERS_ENV,
        "SALA_PEER_KEY_FILE_2",
        "SALA_PEER_SEND",
        "SALA_PEER_CHAT",
        "SALA_PEER_LOCAL_ONLY",
        "SALA_TRUSTED_PROXY_KEY_FILE",
        "SALA_REQUIRE_SIGNIN",
        "SALA_SIGNIN_CHECK_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    for name, key in (("SALA_PEER_KEY_FILE", PEER_KEY), ("SALA_PEER_READ_KEY_FILE", READ_KEY)):
        put(tmp_path, name, key)
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.setattr(S, "LANE_DIRS", {lane: tmp_path / lane for lane in LANES[1:]})
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})
    OW._key_cache.clear()
    OW._key_warned.clear()
    now = int(time.time())
    put(
        tmp_path / "xdg" / "usage",
        "subscription-1.json",
        {
            **reading(read=now - 60, seven_day={"used_percentage": 87, "resets_at": now + 1000, "read_at": now - 60}),
            "x": SECRET,
        },
    )
    put(tmp_path / "xdg" / "usage", "subscription-2.json", "broken " + SECRET)
    app = create_app(Settings(claude_dir=tmp_path / "claude", state_dir=tmp_path / "state"))
    want = {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": now - 60,
                "limits": [{"kind": "seven_day", "percent": 87, "resetsAt": now + 1000}],
            }
        ]
    }
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as c:
        yield c, want


@pytest.mark.parametrize("key", [PEER_KEY, READ_KEY])
def test_a_peer_gets_the_whole_body_and_nothing_is_logged_of_the_files(client, caplog, key):
    c, want = client
    caplog.set_level(logging.DEBUG)
    r = c.get(PATH, headers={"X-Sala-Peer-Key": key})
    assert (r.status_code, r.json()) == (200, want)
    assert r.headers["cache-control"] == "no-store"
    for held in (
        SECRET,
        "used_percentage",
        str(want["lanes"][0]["readAt"]),
        str(want["lanes"][0]["limits"][0]["resetsAt"]),
    ):
        assert held not in caplog.text


def test_anyone_else_is_refused(client):
    c, _ = client
    owner = c.get(PATH, headers={HEADER: ADDRESS})  # the owner's own browser
    assert (owner.status_code, owner.text) == (403, OW.refusal().body.decode())
    for headers, status in (
        ({}, 403),
        ({HEADER: "other@example.test"}, 403),
        ({"X-Sala-Peer-Key": "another-key"}, 401),
        ({"X-Sala-Peer-Key": "another-key", HEADER: ADDRESS}, 401),
    ):
        r = c.get(PATH, headers=headers)
        assert r.status_code == status and "lanes" not in r.text, (headers, r.status_code, r.text)


@pytest.mark.parametrize("key", [PEER_KEY, READ_KEY])
def test_a_query_and_a_write_are_refused(client, key):
    c, _ = client
    head = {"X-Sala-Peer-Key": key}
    for query in ("?lane=subscription-1", "?x=", "?all=1"):
        r = c.get(PATH + query, headers=head)
        assert r.status_code == 403 and "lanes" not in r.text
    assert c.post(PATH, headers=head).status_code == 403


def test_windows_read_at_different_times_are_two_entries_and_at_one_time_one(tmp_path):
    five = {"used_percentage": 5, "resets_at": NOW + 100, "read_at": NOW - 9000}
    week = {"used_percentage": 95, "resets_at": NOW + 200, "read_at": NOW - 10}
    put(tmp_path, "subscription-1.json", reading(five_hour=five, seven_day=week))
    assert body(tmp_path) == {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": NOW - 9000,
                "limits": [{"kind": "five_hour", "percent": 5, "resetsAt": NOW + 100}],
            },
            {
                "lane": "subscription-1",
                "readAt": NOW - 10,
                "limits": [{"kind": "seven_day", "percent": 95, "resetsAt": NOW + 200}],
            },
        ]
    }
    put(tmp_path, "subscription-1.json", reading(five_hour={**five, "read_at": NOW - 10}, seven_day=week))
    assert body(tmp_path) == {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": NOW - 10,
                "limits": [
                    {"kind": "five_hour", "percent": 5, "resetsAt": NOW + 100},
                    {"kind": "seven_day", "percent": 95, "resetsAt": NOW + 200},
                ],
            }
        ]
    }


def test_a_window_past_its_reset_is_left_out(tmp_path):
    over = {"used_percentage": 5, "resets_at": NOW, "read_at": NOW - 9000}
    week = {"used_percentage": 95, "resets_at": NOW + 200, "read_at": NOW - 10}
    put(tmp_path, "subscription-1.json", reading(five_hour=over, seven_day=week))
    put(tmp_path, "subscription-2.json", reading("subscription-2", five_hour=over, seven_day=over))
    assert body(tmp_path) == {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": NOW - 10,
                "limits": [{"kind": "seven_day", "percent": 95, "resetsAt": NOW + 200}],
            }
        ]
    }


@pytest.mark.parametrize("key,lines", [(PEER_KEY, 1), (READ_KEY, 3)])
def test_a_polled_ask_with_a_full_key_is_logged_once(client, caplog, key, lines):
    """As the session list is; the read-only key's every request is logged, as ever."""
    c, _ = client
    caplog.set_level(logging.INFO, logger="sala_web.peer_guard")
    for _ in range(3):
        c.get(PATH, headers={"X-Sala-Peer-Key": key})
    assert caplog.text.count("'/api/usage-limits'") == lines
    c.get("/api/sessions", headers={"X-Sala-Peer-Key": key})
    assert caplog.text.count("'/api/sessions'") == 1  # the one does not hide the other
