"""The page server's side of the weekly limits (usagelimits.py PeerReadings, quota.py): with SALA_USAGE_LIMITS_PEERS set
the cards show what made-up peers answer, and no sign-in file is read and Anthropic is asked nothing (both raise
here)."""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import threading
import time
from datetime import UTC, datetime

import pytest
import uvicorn
from starlette.testclient import TestClient

from sala_web import peers as PR
from sala_web import quota as Q
from sala_web import sessions as S
from sala_web import usage as USG
from sala_web import usagelimits as UL
from sala_web.app import create_app
from sala_web.config import Settings
from sala_web.vmhosts import Failed
from test_member_access import _certificate

LANES = ("subscription-1", "subscription-2", "subscription-3")
SECRET = "do-not-show-this-word"


def iso(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def lane(name="subscription-1", read=None, week=(40, None), five=None) -> dict:
    """A peer's lane entry; a limit is (percent, resetsAt)."""
    now = int(time.time())
    limits = [
        {"kind": kind, "percent": v[0], "resetsAt": v[1] or now + 3600}
        for kind, v in (("five_hour", five), ("seven_day", week))
        if v
    ]
    return {"lane": name, "readAt": read or now - 30, "limits": limits}


class Peers:
    """What each named peer answers: a lane list, (status, body), an exception or a threading.Event to wait for
    first."""

    def __init__(self, tmp_path, monkeypatch, *names):
        self.answers: dict = {name: [] for name in names}
        self.asked: list[str] = []
        put = tmp_path / "peers.json"
        put.write_text(
            json.dumps(
                {
                    "peers": [
                        {"name": n, "url": "https://127.0.0.1:1", "key_file": "/none", "cert_file": "/none"}
                        for n in names
                    ]
                }
            )
        )
        monkeypatch.setenv("SALA_PEERS_FILE", str(put))
        monkeypatch.setenv(UL.PEERS_ENV, ",".join(names))
        monkeypatch.setattr(PR, "ask", self.ask)

    def ask(self, peer, method, path, seconds, limit, *a, **k):
        assert (method, path) == ("GET", "/api/usage-limits")
        self.asked.append(peer.label)
        got = self.answers[peer.label]
        if isinstance(got, tuple) and isinstance(got[0], threading.Event):
            assert got[0].wait(10)
            got = got[1]
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, tuple) else (200, {"lanes": got})


@pytest.fixture(autouse=True)
def alone(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    for name in (UL.PEERS_ENV, "SALA_PEERS_FILE", "SALA_OWNER_EMAILS", "SALA_REQUIRE_SIGNIN", "SALA_SIGNIN_CHECK_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(S, "LANE_DIRS", {name: tmp_path / name for name in LANES[1:]})
    monkeypatch.setattr(S, "live_tmux_names", lambda: {})


def forbid_sign_in(monkeypatch):
    def no(*a, **k):
        raise AssertionError("a sign-in was read or Anthropic asked")

    for name in ("read_sign_in", "read_plan", "fetch_usage"):
        monkeypatch.setattr(Q, name, no)
    monkeypatch.setattr(Q.urllib.request, "urlopen", no)


def make(tmp_path, monkeypatch, sala_state=None):
    forbid_sign_in(monkeypatch)
    app = create_app(
        Settings(
            claude_dir=tmp_path / "claude", state_dir=tmp_path / "state", sala_state_dir=sala_state or tmp_path / "sala"
        )
    )
    app.state.quota.fetch = Q.fetch_usage  # the one that raises
    return app


def cards(c) -> dict:
    """The answer once no ask is running."""
    for _ in range(300):
        got = {x["lane"]: x for x in c.get("/api/quota").json()["lanes"]}
        if not any(x.get("refreshing") for x in got.values()):
            return got
        time.sleep(0.01)
    raise AssertionError("the asks never ended")


def later(monkeypatch, seconds=UL.ASK_EVERY + 1):
    now = time.monotonic()
    monkeypatch.setattr(UL.time, "monotonic", lambda: now + seconds)


def row(label, percent, resets, read):
    return {"label": label, "percent": percent, "severity": "normal", "resetsAt": iso(resets), "readAt": read * 1000}


def test_the_figures_are_shown_in_the_pages_shape_with_one_ask_for_all_lanes(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    now = int(time.time())
    peers.answers["vm-a"] = [lane(read=now - 7200, five=(5, now + 100), week=(87, now + 9000))]
    app = make(tmp_path, monkeypatch)
    with TestClient(app) as c:
        got = cards(c)
        cards(c)
        assert peers.asked == ["vm-a"]  # one ask serves every lane and is reused
        later(monkeypatch)
        cards(c)
        assert peers.asked == ["vm-a", "vm-a"]
    assert got["subscription-1"] == {
        "lane": "subscription-1",
        "peer": True,
        "fetchedAt": (now - 7200) * 1000,
        "limits": [row("Current session", 5, now + 100, now - 7200), row("This week", 87, now + 9000, now - 7200)],
    }
    assert got["subscription-2"] == {"lane": "subscription-2", "peer": True, "fetchedAt": None, "limits": []}
    assert "stale" not in got["subscription-1"] and not Q.is_stale(got["subscription-1"])


def test_two_peers_with_different_lanes(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a", "vm-b")
    peers.answers = {
        "vm-a": [lane("subscription-1", week=(11, None))],
        "vm-b": [lane("subscription-3", week=(33, None))],
    }
    with TestClient(make(tmp_path, monkeypatch)) as c:
        got = cards(c)
    assert [got[n]["limits"][0]["percent"] if got[n]["limits"] else None for n in LANES] == [11, None, 33]


def test_the_same_lane_on_two_peers_takes_the_newer_reading_of_each_limit(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a", "vm-b")
    now = int(time.time())
    peers.answers = {
        "vm-a": [lane(read=now - 100, five=(10, None), week=(20, None))],
        "vm-b": [lane(read=now - 500, week=(99, None))],
    }
    with TestClient(make(tmp_path, monkeypatch)) as c:
        got = cards(c)["subscription-1"]
        assert [x["percent"] for x in got["limits"]] == [10, 20] and got["fetchedAt"] == (now - 100) * 1000
        peers.answers = {"vm-a": [], "vm-b": [lane(read=now - 40, week=(21, None))]}  # b has the newer week alone
        later(monkeypatch)
        got = cards(c)["subscription-1"]
        assert [x["percent"] for x in got["limits"]] == [10, 21]
        assert got["fetchedAt"] == (now - 100) * 1000  # the oldest reading among the figures shown
        peers.answers = {"vm-a": [], "vm-b": [lane(read=now - 9000, five=(1, None), week=(2, None))]}
        later(monkeypatch, 2 * UL.ASK_EVERY + 5)
        assert [x["percent"] for x in cards(c)["subscription-1"]["limits"]] == [
            10,
            21,
        ]  # an older answer replaces nothing


@pytest.mark.parametrize(
    "bad",
    [
        Failed("unreachable"),
        OSError(SECRET),
        (404, {"lanes": []}),
        (403, {}),
        (200, {"lanes": SECRET}),
        (200, {"error": SECRET}),
        (200, {"lanes": []}),
    ],
)
def test_a_peer_that_gives_nothing_empties_nothing(tmp_path, monkeypatch, caplog, bad):
    caplog.set_level(logging.DEBUG)
    peers = Peers(tmp_path, monkeypatch, "vm-a", "vm-b")
    now = int(time.time())
    peers.answers = {"vm-a": [lane("subscription-1", read=now - 4000, week=(11, None))], "vm-b": bad}
    with TestClient(make(tmp_path, monkeypatch)) as c:
        first = cards(c)
        assert first["subscription-1"]["limits"][0]["percent"] == 11 and first["subscription-2"]["limits"] == []
        peers.answers["vm-a"] = bad  # the one that had it is now away: the last reading stays, with its time
        later(monkeypatch)
        got = cards(c)
    assert got == first and got["subscription-1"]["fetchedAt"] == (now - 4000) * 1000
    assert "error" not in got["subscription-1"] and SECRET not in caplog.text + json.dumps(got)


def test_a_slow_peer_holds_back_neither_the_page_nor_another_peer(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a", "vm-b")
    gate = threading.Event()
    peers.answers = {"vm-a": (gate, [lane("subscription-3")]), "vm-b": [lane("subscription-1", week=(7, None))]}
    with TestClient(make(tmp_path, monkeypatch)) as c:
        try:
            for _ in range(300):
                got = {x["lane"]: x for x in c.get("/api/quota").json()["lanes"]}
                if got["subscription-1"]["limits"]:
                    break
                time.sleep(0.01)
            assert got["subscription-1"]["limits"][0]["percent"] == 7
            assert got["subscription-3"]["pending"] and got["subscription-3"]["refreshing"]  # still on its way
        finally:
            gate.set()
        assert cards(c)["subscription-3"]["limits"]


def test_a_restart_keeps_the_reading_and_unset_goes_back_to_the_fifteen_minute_rule(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    now = int(time.time())
    peers.answers["vm-a"] = [lane(read=now - 4000)]
    with TestClient(make(tmp_path, monkeypatch)) as c:
        first = cards(c)["subscription-1"]
    peers.answers["vm-a"] = Failed("unreachable")
    with TestClient(make(tmp_path, monkeypatch)) as c:
        assert cards(c)["subscription-1"] == first
    saved = Q.QuotaCache({"subscription-1": tmp_path / "claude"}, state_dir=tmp_path / "state")
    monkeypatch.delenv(UL.PEERS_ENV)
    [plain] = saved.saved()
    assert "peer" not in plain and Q.is_stale(plain)


def test_a_limit_past_its_reset_is_no_figure(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    now = int(time.time())
    peers.answers["vm-a"] = [lane(read=now - 100, five=(55, now - 10), week=(60, now + 10_000))]
    app = make(tmp_path, monkeypatch)
    with TestClient(app) as c:
        got = cards(c)["subscription-1"]
    assert [(x["label"], x["percent"]) for x in got["limits"]] == [("This week", 60)]
    [first, *_] = app.state.quota.saved()
    week = USG.weekly_limit(
        first
    )  # the Usage tab's weekly reset comes from the same cache, and its figure is not called stale
    assert USG.reset_epoch(week) == now + 10_000 and week["percent"] == 60 and not Q.is_stale(first)


def test_a_dormant_lane_keeps_its_resting_card_and_reads_no_sign_in(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    peers.answers["vm-a"] = [lane("subscription-1")]
    (tmp_path / "sala").mkdir()
    (tmp_path / "sala" / "lane-state.tsv").write_text(
        "subscription-2\tdormant\tno seat\t2026-01-05T00:00:00Z\t1\tsomeone\n"
    )
    with TestClient(make(tmp_path, monkeypatch)) as c:
        got = cards(c)["subscription-2"]
    assert got == {"lane": "subscription-2", "dormant": got["dormant"]} and got["dormant"]["reason"] == "no seat"


@pytest.mark.parametrize("names", ["nobody-knows-this", socket.gethostname().split(".")[0].lower()])
def test_an_unknown_name_and_this_machine_itself_give_no_reading(tmp_path, monkeypatch, names):
    peers = Peers(tmp_path, monkeypatch, socket.gethostname().split(".")[0].lower())
    monkeypatch.setenv(UL.PEERS_ENV, names)
    with TestClient(make(tmp_path, monkeypatch)) as c:
        r = c.get("/api/quota")
    assert r.status_code == 200 and peers.asked == []
    assert r.json() == {"lanes": [{"lane": n, "limits": [], "fetchedAt": None, "peer": True} for n in LANES]}


def test_a_peers_answer_is_checked_as_strictly_as_the_file():
    now = int(time.time())
    good = {"kind": "seven_day", "percent": 5, "resetsAt": now + 100}
    for field, value in (
        ("percent", True),
        ("percent", 101),
        ("percent", float("nan")),
        ("percent", SECRET),
        ("resetsAt", 0),
        ("resetsAt", float("inf")),
        ("kind", SECRET),
        ("kind", [1]),
    ):
        assert (
            UL.checked(
                {"lanes": [{"lane": "subscription-1", "readAt": now, "limits": [{**good, field: value}]}]}, LANES, now
            )
            == {}
        ), field
    for field, value in (
        ("lane", "subscription-9"),
        ("lane", ["x"]),
        ("readAt", now + 301),
        ("readAt", True),
        ("limits", SECRET),
    ):
        assert (
            UL.checked(
                {"lanes": [{"lane": "subscription-1", "readAt": now, "limits": [good], field: value}]}, LANES, now
            )
            == {}
        ), field
    extra = {
        "lanes": [
            None,
            {"lane": "subscription-1", "readAt": now, "x": SECRET, "limits": [{**good, "label": SECRET}, None]},
        ],
        "y": 1,
    }
    assert UL.checked(extra, LANES, now) == {"subscription-1": [(now, good)]}
    assert UL.checked([], LANES, now) == UL.checked({"lanes": None}, LANES, now) == {}


def test_the_usage_job_waits_for_the_peers(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    peers.answers["vm-a"] = [lane(week=(8, None))]
    forbid_sign_in(monkeypatch)
    cache = Q.QuotaCache({name: tmp_path / name for name in LANES}, state_dir=tmp_path / "state")

    async def run():
        await cache.refresh_due()
        return cache.saved()

    assert asyncio.run(run())[0]["limits"][0]["percent"] == 8


def test_over_the_real_peer_link(tmp_path, monkeypatch):
    """One app answering on a loopback TLS listener with its reading file, another asking it with the read-only key."""
    now = int(time.time())
    (tmp_path / "xdg" / "usage").mkdir(parents=True)
    (tmp_path / "xdg" / "usage" / "subscription-1.json").write_text(
        json.dumps(
            {
                "lane": "subscription-1",
                "read_at": now - 50,
                "seven_day": {"used_percentage": 87, "resets_at": now + 5000},
            }
        )
    )
    cert, private, key = tmp_path / "vm.crt", tmp_path / "vm.key", tmp_path / "read.key"
    _certificate(cert, private)
    key.write_text("fake-read-key-for-tests\n")
    monkeypatch.setenv("SALA_PEER_READ_KEY_FILE", str(key))
    there = create_app(Settings(claude_dir=tmp_path / "there-claude", state_dir=tmp_path / "there-state"))
    srv = uvicorn.Server(
        uvicorn.Config(
            there, host="127.0.0.1", port=0, ssl_certfile=str(cert), ssl_keyfile=str(private), log_level="warning"
        )
    )
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if srv.started:
                break
            time.sleep(0.05)
        port = srv.servers[0].sockets[0].getsockname()[1]
        peers = tmp_path / "peers.json"
        peers.write_text(
            json.dumps(
                {
                    "peers": [
                        {
                            "name": "vm-a",
                            "url": f"https://127.0.0.1:{port}",
                            "key_file": str(key),
                            "cert_file": str(cert),
                        }
                    ]
                }
            )
        )
        monkeypatch.setenv("SALA_PEERS_FILE", str(peers))
        monkeypatch.setenv(UL.PEERS_ENV, "vm-a")
        with TestClient(make(tmp_path, monkeypatch)) as c:
            got = cards(c)["subscription-1"]
    finally:
        there.state.shutting_down.set()
        srv.should_exit = True
        thread.join(timeout=10)
    assert got == {
        "lane": "subscription-1",
        "peer": True,
        "fetchedAt": (now - 50) * 1000,
        "limits": [row("This week", 87, now + 5000, now - 50)],
    }


def answered(folder, five=None, week=None) -> list:
    """What a machine answers for a reading file of one lane; a window is (percent, seconds since it was read)."""
    now = int(time.time())
    doc = {"lane": "subscription-1", "read_at": now}
    for kind, window in (("five_hour", five), ("seven_day", week)):
        if window:
            doc[kind] = {"used_percentage": window[0], "resets_at": now + 9000, "read_at": now - window[1]}
    folder.mkdir(exist_ok=True)
    (folder / "subscription-1.json").write_text(json.dumps(doc))
    return UL.answer(folder, LANES, time.time())["lanes"]


def figures(got: dict) -> dict:
    return {x["label"]: x["percent"] for x in got["subscription-1"]["limits"]}


def test_a_new_week_beside_an_old_five_hour_reading_is_taken(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    peers.answers["vm-a"] = answered(tmp_path / "a", five=(5, 9000), week=(40, 9000))
    with TestClient(make(tmp_path, monkeypatch)) as c:
        assert figures(cards(c)) == {"Current session": 5, "This week": 40}
        peers.answers["vm-a"] = answered(tmp_path / "a", five=(5, 9000), week=(95, 10))
        later(monkeypatch)
        assert figures(cards(c)) == {"Current session": 5, "This week": 95}


@pytest.mark.parametrize("first", ["vm-a", "vm-b"])
def test_an_older_week_never_replaces_a_newer_one_in_either_order(tmp_path, monkeypatch, first):
    peers = Peers(tmp_path, monkeypatch, "vm-a", "vm-b")
    said = {
        "vm-a": answered(tmp_path / "a", five=(5, 9000), week=(95, 10)),
        "vm-b": answered(tmp_path / "b", week=(60, 5000)),
    }
    second = "vm-b" if first == "vm-a" else "vm-a"
    gate = threading.Event()
    peers.answers = {first: said[first], second: (gate, said[second])}
    app = make(tmp_path, monkeypatch)
    with TestClient(app) as c:
        try:
            for _ in range(300):
                c.get("/api/quota")
                if app.state.quota.saved()[0]["limits"]:  # the first answer is in
                    break
                time.sleep(0.01)
        finally:
            gate.set()
        assert figures(cards(c)) == {"Current session": 5, "This week": 95}


def test_a_lane_given_twice_is_read_at_each_entrys_time_and_a_kind_given_twice_takes_the_newer():
    now = int(time.time())
    five, week = (
        {"kind": "five_hour", "percent": 1, "resetsAt": now + 50},
        {"kind": "seven_day", "percent": 2, "resetsAt": now + 50},
    )
    rows = [
        {"lane": "subscription-1", "readAt": now - 100, "limits": [five, {**week, "percent": 9}]},
        {"lane": "subscription-1", "readAt": now - 5, "limits": [week]},
        {"lane": "subscription-1", "readAt": now - 500, "limits": [{**week, "percent": 8}]},
    ]
    assert UL.checked({"lanes": rows}, LANES, now) == {"subscription-1": [(now - 100, five), (now - 5, week)]}


def sign_in_answer(state, *limits, age=9 * 86400) -> None:
    """A saved answer from before the move, as quota.py wrote it."""
    state.mkdir(parents=True, exist_ok=True)
    (state / "quota-subscription-1.json").write_text(
        json.dumps(
            {
                "lane": "subscription-1",
                "fetchedAt": int((time.time() - age) * 1000),
                "limits": [
                    {"label": label, "percent": percent, "severity": "normal", "resetsAt": resets}
                    for label, percent, resets in limits
                ],
            }
        )
    )


@pytest.mark.parametrize("resets", [None, "soon", 12])
def test_a_saved_limit_with_no_readable_reset_is_no_figure(tmp_path, monkeypatch, resets):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    sign_in_answer(
        tmp_path / "state", ("Current session", 0, resets), ("This week", 33, resets), ("Demo week", 4, resets)
    )
    with TestClient(make(tmp_path, monkeypatch)) as c:
        assert figures(cards(c)) == {"This week": None}
        # nor does it hold back a reading that has a reset, however much older
        peers.answers["vm-a"] = answered(tmp_path / "a", week=(70, 10 * 86400))
        later(monkeypatch)
        assert figures(cards(c)) == {"This week": 70}


def test_a_five_hour_row_goes_once_its_window_has_passed_and_the_week_stays_unknown(tmp_path, monkeypatch):
    Peers(tmp_path, monkeypatch, "vm-a")
    sign_in_answer(
        tmp_path / "state",
        ("Current session", 12, iso(int(time.time()) - 60)),
        ("This week", 33, iso(int(time.time()) - 60)),
    )
    with TestClient(make(tmp_path, monkeypatch)) as c:
        assert figures(cards(c)) == {"This week": None}


def test_the_usage_tab_leaves_out_a_peers_percent_older_than_an_hour(tmp_path, monkeypatch):
    now = int(time.time())

    def shown(quota) -> object:
        lanes = [{"code": "subscription-1", "quota": quota}]
        return USG.select_week({"weeks": [], "rows": [], "lanes": lanes, "generated": now - 7200}, 0)["lanes"][0][
            "quota"
        ]

    old, fresh = (
        {"percent": 9, "resetsAt": now + 50, "readAt": now - 3700},
        {"percent": 9, "resetsAt": now + 50, "readAt": now - 60},
    )
    before = {"percent": 9, "resetsAt": now + 50}  # a count saved before the move: as old as the count
    assert shown(old) == old and shown(before) == before  # no peer set: as ever
    monkeypatch.setenv(UL.PEERS_ENV, "vm-a")
    assert (shown(old), shown(before), shown(fresh)) == (None, None, fresh)


def test_a_dormant_lanes_time_is_not_an_old_limit_without_a_reset(tmp_path, monkeypatch):
    peers = Peers(tmp_path, monkeypatch, "vm-a")
    now = int(time.time())
    peers.answers["vm-a"] = [lane(read=now - 100, week=(40, now + 9000))]
    sign_in_answer(tmp_path / "state", ("Current session", 0, None))
    (tmp_path / "sala").mkdir()
    with TestClient(make(tmp_path, monkeypatch)) as c:
        cards(c)
        (tmp_path / "sala" / "lane-state.tsv").write_text(
            "subscription-1\tdormant\tno seat\t2026-01-05T00:00:00Z\t1\tsomeone\n"
        )
        got = cards(c)["subscription-1"]
    assert got["dormant"] and got["fetchedAt"] == (now - 100) * 1000


@pytest.mark.parametrize("later_first", [True, False])
def test_at_one_read_time_the_later_reset_is_taken(later_first):
    now = int(time.time())
    a, b = (
        {"fetchedAt": 1000, "limits": [{"label": "This week", "percent": pct, "resetsAt": iso(now + reset)}]}
        for pct, reset in ((10, 9000), (20, 50))
    )
    got = UL._newest(*((a, b) if later_first else (b, a)), now=now)
    assert [x["percent"] for x in got] == [10]
