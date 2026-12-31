"""Another host's machine readings over the peer link (machinepeers.py). Fakes only; every name is made up."""

from __future__ import annotations

import asyncio
import time

from machines_world import TOML, settings, world
from sala_web import machinepeers as MP
from sala_web import machines as M
from sala_web import peers as PR
from sala_web import vmhosts as VM
from test_machines_readings_page import card, entry, put, rows


def doc(w, machines: dict) -> dict:
    return {"schema": 1, "written": int(w.now - 10), "machines": machines}


def test_the_answer_holds_only_the_fixed_fields():
    with world() as w:
        s = put(w, {"gamma-box": {**entry(w.now, claude="2.1.5"), "cpu": 5, "extra": "x"}}, test_slots={"ok": True})
        got = MP.answer(s.machine_readings_file, w.now)
        assert MP.answer(None, w.now) is None
    assert set(got) == {"schema", "written", "machines"}
    assert set(got["machines"]["gamma-box"]) == {"read_at", "last_seen", "online", "versions", "points", "why"}


def test_the_newer_reading_wins_and_no_local_file_is_needed():
    with world() as w:
        local = put(w, {"gamma-box": entry(w.now, age=300, claude="2.1.1"), "eps-host": entry(w.now, claude="2.1.5")})
        peer = doc(w, {"gamma-box": entry(w.now, claude="2.1.5"), "eps-host": entry(w.now, age=300, claude="2.1.1"),
                       "zeta-host": entry(w.now, age=-9000, claude="9.9.9")})
        both = M.collect(local, toml=TOML, now=w.now, peers=[peer])
        alone = M.collect(settings(w), toml=TOML, now=w.now, peers=[peer, {"schema": 2}])
    for name in ("gamma-box", "eps-host"):
        assert rows(both, name)[0][1] == "2.1.5"
    assert rows(both, "zeta-host") == []   # a time in the future is not believed
    assert rows(alone, "gamma-box")[0][1] == "2.1.5" and alone["machines"]["readings"]["state"] == "ok"
    assert card(alone, "alpha-box")["why"]["sala"] == "no_reading"


def test_a_slow_peer_is_not_waited_for_and_its_last_answer_stays(monkeypatch):
    good = {"schema": 1, "written": int(time.time()), "machines": {}}
    said = [(200, good), (500, {})]

    def ask(peer, method, path, seconds, limit):
        assert (method, path, limit) == ("GET", MP.PATH, MP.ANSWER_MAX)
        return said.pop(0)

    monkeypatch.setattr(PR, "ask", ask)
    monkeypatch.setattr(VM, "host", lambda name: object())
    monkeypatch.setattr(MP, "ASK_EVERY", 0.0)

    async def run():
        p = MP.PeerReadings()
        first = p.poll(["far-host"])
        waiting = p.waiting_first
        await asyncio.gather(*p._tasks.values())
        second = p.poll(["far-host"])
        await asyncio.gather(*p._tasks.values())
        return first, waiting, second, p.docs

    first, waiting, second, docs = asyncio.run(run())
    assert first == [] and waiting and second == [good] and docs == {"far-host": good}


def test_the_route_refuses_the_owners_browser(tmp_path, monkeypatch):
    from starlette.applications import Starlette
    from starlette.testclient import TestClient

    with world() as w:
        s = put(w, {})
        app = Starlette(routes=MP.routes(s))
        assert TestClient(app).get(MP.PATH).status_code == 403
        monkeypatch.setattr(MP, "is_peer", lambda scope: True)
        assert TestClient(app).get(MP.PATH + "?a=1").status_code == 403
        assert TestClient(app).get(MP.PATH).json()["schema"] == 1
