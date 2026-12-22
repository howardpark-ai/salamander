"""GET /api/overview does not wait for its slow reads once they have answered.

The Overview needs `client.py get roles`, `get roster` and `get projects`, and `sala sleep --list --json` while a session sleeps. Each takes hundreds of
milliseconds and each answer expires after 30 s, so a page opened later than that waited for all four in a row. What a wrong answer costs: the page sits
blank for seconds, or it shows the old answer for good. Held here: with every cache expired and every command held back, the Overview answers with the last
answers, and a later poll shows the new ones. The commands are stand-in scripts in tmp_path that wait while a `hold` file is there.
"""

from __future__ import annotations

import json
import stat
import sys
import time

from starlette.testclient import TestClient

from sala_web import sessions as S
from sala_web import spawn as SP
from sala_web.app import create_app
from test_wake_plan import NAME, World, world  # noqa: F401  (`world` is the fixture)

HOLD_MAX = 8.0   # how long a held command waits before it answers anyway, so a server that does wait for it still ends

STUB = r'''#!@@PY@@
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
end = time.monotonic() + @@MAX@@
while os.path.exists(os.path.join(HERE, "hold")) and time.monotonic() < end:
    time.sleep(0.02)
sys.stdout.write(open(os.path.join(HERE, sys.argv[1] + ".json"), encoding="utf-8").read())
'''


def test_expired_reads_do_not_hold_the_overview(world: World, monkeypatch):  # noqa: F811
    cmd = world.dir / "slow"
    cmd.write_text(STUB.replace("@@PY@@", sys.executable).replace("@@MAX@@", str(HOLD_MAX)))
    cmd.chmod(cmd.stat().st_mode | stat.S_IXUSR)

    def answers(tag: str) -> None:
        (world.dir / "roles.json").write_text(json.dumps({"sessions": {NAME: {"role": "front", "project": f"projects/{tag}"}}}))
        (world.dir / "roster.json").write_text(json.dumps({"agents": {NAME: {"sessions": [NAME], "board": f"board-{tag}"}}}))
        (world.dir / "projects.json").write_text(json.dumps([]))
        (world.dir / "sleep.json").write_text(json.dumps([{"name": NAME, "lane": f"lane-{tag}", "model": None, "effort": None, "env": {}}]))

    world.sleeper()
    answers("old")
    settings = world.settings()
    settings.roles_cmd, settings.roster_cmd = [str(cmd), "roles"], [str(cmd), "roster"]
    settings.projects_cmd, settings.sala_cmd = [str(cmd), "projects"], [str(cmd)]   # sala's own first argument is "sleep"
    settings.roles_ttl = settings.roster_ttl = 0.0
    monkeypatch.setattr(SP, "PAGES_TTL", 0.0)
    monkeypatch.setattr(S, "WAKE_PLAN_TTL", 0.0)
    monkeypatch.setattr(S, "roster_boards", lambda roster: {n: a["board"] for n, a in roster.get("agents", {}).items()})

    with TestClient(create_app(settings)) as client:   # one event loop for every ask, as the server has
        def row() -> tuple:
            r = next(x for x in client.get("/api/overview").json()["sessions"] if x["name"] == NAME)
            return r["project"], r["board"], r["lane"]

        old, new = ("projects/old", "board-old", "lane-old"), ("projects/new", "board-new", "lane-new")
        assert row() == old
        answers("new")
        hold = world.dir / "hold"
        hold.write_text("")
        try:
            assert row() == old   # every cache has expired and every command is held: the last answers, not a wait
        finally:
            hold.unlink()
        end = time.monotonic() + 20
        while row() != new:
            assert time.monotonic() < end, "the reads behind the answer never showed up"
            time.sleep(0.05)
