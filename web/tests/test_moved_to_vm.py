"""A session moved into a VM keeps its old address: the front's sleeping copy names the VM from the front's own move
mark (`<sleep dir>.moving/<conversation>`), and only that VM's row of that conversation is taken. All values are
invented."""

from __future__ import annotations

import os
import time

import pytest
from starlette.testclient import TestClient

from test_front import configure, serving
from test_peers import (  # noqa: F401  (fixtures)
    ADDRESS,
    CWD,
    HEADER,
    SID,
    certificate,
    clean,
    make_app,
)

MOVED = "99999999-8888-7777-6666-555555555555"


@pytest.fixture
def front(tmp_path, monkeypatch):
    """This machine, its owner signed in, with one sleeping session."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    app = make_app(tmp_path / "here", [])
    app.state.shutting_down.set()
    state = tmp_path / "here" / "sala"
    (state / "sleeping").mkdir(parents=True)
    (state / "sleeping.moving").mkdir()
    (state / "sleeping" / MOVED).write_text("2026-11-26T01:00:00Z ada\n")
    (state / "pane-map.tsv").write_text(f"x\t{MOVED}\tada\t{CWD}\n")
    with TestClient(app, base_url="https://testserver", follow_redirects=False, headers={HEADER: ADDRESS}) as client:
        yield client, state


def rows_after_the_read(client, want: int) -> list[dict]:
    for _ in range(100):
        doc = client.get("/api/sessions").json()
        rows = [s for g in doc["groups"] for s in g["sessions"]]
        if len(rows) >= want:
            break
        time.sleep(0.05)
    time.sleep(0.3)   # the other machine of two has been read too
    return [s for g in client.get("/api/sessions").json()["groups"] for s in g["sessions"]]


def seen(rows):
    return sorted((r.get("host", ""), r["sessionId"], r.get("opensIn", "")) for r in rows)


def test_the_moved_session_is_listed_once_and_keeps_its_old_address(tmp_path, monkeypatch, certificate, front):
    client, state = front
    (state / "sleeping.moving" / MOVED).write_text("vm-a\n")
    with serving(make_app(tmp_path / "a", [(MOVED, "words on a")]), certificate) as a:
        with serving(make_app(tmp_path / "b", [(MOVED, "a claim of b")]), certificate) as b:
            configure(tmp_path, monkeypatch, certificate, vm_a=a, vm_b=b)
            assert seen(rows_after_the_read(client, 1)) == [("vm-a", MOVED, "")]
            assert client.get("/api/resolve/ada").json()["name"] == "ada@vm-a"
            r = client.get(f"/api/s/{os.getpid()}/transcript?host=vm-a")
            assert r.status_code == 200 and "words on a" in r.text


@pytest.mark.parametrize("mark", [None, "vm-unknown"])
def test_a_machine_cannot_take_a_session_this_one_did_not_move_there(tmp_path, monkeypatch, certificate, front, mark):
    client, state = front
    if mark:
        (state / "sleeping.moving" / MOVED).write_text(mark + "\n")
    with serving(make_app(tmp_path / "a", [(MOVED, "a claim"), ]), certificate) as a:
        configure(tmp_path, monkeypatch, certificate, vm_a=a)
        assert seen(rows_after_the_read(client, 2)) == [("", MOVED, "")]
