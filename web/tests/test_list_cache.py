"""The session list is grouped by two slow reads (the roles and the project list), and it does not wait for them again.

It answers from what the last read gave and reads again in the background, one read at a time. It does wait when nothing was
read yet (a server start) and after a change made through sala: a queued operation that ended, or a project written from the
page. Every other reader of the two lists still waits for a read that is due.

The reads here are a stub script that prints a file's text after the delay another file names."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time

import httpx2 as httpx

from sala_web import projpick as PP
from sala_web import sessions as S
from sala_web import spawn as SP
from sala_web.app import create_app
from sala_web.config import Settings

STUB = """import pathlib, sys, time
answer, delay, runs = (pathlib.Path(a) for a in sys.argv[1:4])
with runs.open("a") as f:
    f.write("run\\n")
text = answer.read_text()
if delay.exists():
    time.sleep(float(delay.read_text()))
if not text:
    sys.exit(1)
print(text)
"""
SLOW = 3.0


class World:
    def __init__(self, tmp_path, monkeypatch):
        claude = tmp_path / "claude"
        (claude / "sessions").mkdir(parents=True)
        (claude / "projects").mkdir()
        (claude / "sessions" / "0.json").write_text(json.dumps(
            {"pid": os.getpid(), "sessionId": "sid-0", "name": "demo-a", "cwd": "/tmp", "status": "idle"}))
        monkeypatch.setattr(S, "proc_lane", lambda p: "subscription-1")
        monkeypatch.setattr(S, "launch_flags", lambda p: {})
        monkeypatch.setattr(S, "live_tmux_names", lambda: {})
        monkeypatch.setattr(S, "model_env", lambda p: {})
        monkeypatch.setattr(S.CatalogCache, "for_pid", lambda self, p: {})
        self.roles, self.rows, self.delay, self.runs = (tmp_path / n for n in ("roles.json", "rows.json", "delay", "runs"))
        stub = tmp_path / "stub.py"
        stub.write_text(STUB)
        self.put_roles("projects/alpha")
        self.put_projects("alpha", "beta")
        self.sala_state = tmp_path / "sala-state"
        self.settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=self.sala_state,
                                 tmux_socket_name="salaweb-pytest-unused", sala_models=tmp_path / "models.tsv", brain_dir=None, page_dirs=["projects"],
                                 roles_cmd=[sys.executable, str(stub), str(self.roles), str(self.delay), str(self.runs)],
                                 projects_cmd=[sys.executable, str(stub), str(self.rows), str(self.delay), str(self.runs)])
        self.monkeypatch = monkeypatch
        self.app = create_app(self.settings)

    def put_roles(self, project: str) -> None:
        self.roles.write_text(json.dumps({"sessions": {"demo-a": {"role": "front", "project": project}}}))

    def put_projects(self, *names: str) -> None:
        self.rows.write_text(json.dumps({"projects": [{"key": f"projects/{n}", "title": n, "listed": True} for n in names]}))

    def expire(self) -> None:
        self.monkeypatch.setattr(self.settings, "roles_ttl", 0.0)
        self.monkeypatch.setattr(SP, "PAGES_TTL", 0.0)

    def reads(self) -> int:
        return len(self.runs.read_text().splitlines())

    def run(self, scenario) -> None:
        async def main():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://testserver") as client:
                await scenario(client)

        asyncio.run(main())


async def listed(client) -> tuple[str, str | None]:
    """(the group demo-a is in, the roles error) as the list answers."""
    body = (await client.get("/api/sessions")).raise_for_status().json()
    group = next(g["key"] for g in body["groups"] if any(s["name"] == "demo-a" for s in g["sessions"]))
    return group, body["rolesError"]


async def timed(client) -> tuple[str, float]:
    start = time.monotonic()
    group, _ = await listed(client)
    return group, time.monotonic() - start


async def until(client, want) -> None:
    end = time.monotonic() + 20
    while not want(await listed(client)):
        assert time.monotonic() < end, "the list never showed what the background read found"
        await asyncio.sleep(0.05)


def test_the_first_requests_after_a_start_wait_for_the_one_read(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)
    world.delay.write_text("0.5")

    async def scenario(client):
        both = await asyncio.gather(listed(client), listed(client))
        assert [group for group, _ in both] == ["projects/alpha", "projects/alpha"]
        assert world.reads() == 2   # one of the roles, one of the projects

    world.run(scenario)


def test_the_list_answers_at_once_while_a_slow_read_runs_and_the_form_still_waits(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)

    async def scenario(client):
        assert (await listed(client))[0] == "projects/alpha"
        world.put_roles("projects/beta")
        world.delay.write_text(str(SLOW))
        world.expire()
        before = world.reads()
        for _ in range(3):
            group, took = await timed(client)
            assert group == "projects/alpha" and took < SLOW / 2, (group, took)
            await asyncio.sleep(0.1)
        assert world.reads() - before == 2   # one refresh of each runs, however often the list is asked
        await until(client, lambda got: got[0] == "projects/beta")

        world.put_projects("alpha", "beta", "gamma")
        world.delay.write_text("0.5")
        form = (await client.get("/api/spawn/options")).json()
        assert "projects/gamma" in json.dumps(form)
        world.delay.unlink()
        await until(client, lambda got: True)

    world.run(scenario)


def test_a_failed_refresh_keeps_the_last_good_roles(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)

    async def scenario(client):
        assert await listed(client) == ("projects/alpha", None)
        world.roles.write_text("")
        world.expire()
        await until(client, lambda got: got[1] is not None)
        group, error = await listed(client)
        assert group == "projects/alpha" and "exited 1" in error

    world.run(scenario)


def test_a_queued_operation_that_ended_shows_in_the_next_answer(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)

    async def scenario(client):
        assert (await listed(client))[0] == "projects/alpha"
        world.put_roles("projects/beta")
        done = world.sala_state / "ops" / "done"
        done.mkdir(parents=True)
        (done / "1-1.op").write_text("state=done\n")
        assert (await listed(client))[0] == "projects/beta"

    world.run(scenario)


def test_a_project_listed_from_the_page_shows_in_the_next_answer(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch)
    world.put_projects("alpha")
    world.put_roles("projects/beta")
    monkeypatch.setattr(PP.Stackshot, "list_project", lambda self, body: PP.Reply(200, {"project": {"key": "projects/beta"}}))

    async def scenario(client):
        assert (await listed(client))[0] != "projects/beta"
        world.put_projects("alpha", "beta")
        assert (await client.post("/api/spawn/project-list", json={"key": "projects/beta"})).status_code == 200
        assert (await listed(client))[0] == "projects/beta"

    world.run(scenario)
