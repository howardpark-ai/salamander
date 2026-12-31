"""Another machine's rows in the session list read as this machine's own do: role, model, effort and board as that
machine has them, under the tag its entry asks for; and a moved session stands once. Two real apps over loopback TLS;
all values are invented."""

from __future__ import annotations

import json
import threading
import time

import pytest

from conftest import advanced_on
from helpers_outbox_send import NAME, env  # noqa: F401  (the fixture)
from helpers_serve import serve_app
from sala_web import peers as PR
from sala_web import routes_reads as RR
from sala_web import sessions as S
from sala_web import vmhosts as VM
from test_front import configure, serving
from test_moved_session import front, isolated  # noqa: F401  (fixtures)
from test_peers import ADDRESS, SID, certificate, clean, make_app  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER
from test_unread_count import reply

MODEL, EFFORT, BOARD, TAG = "claude-opus-5-5", "high", "team-board", "team-vm"
FACTS = ("role", "model", "effort", "modelSource", "effortSource", "board", "lane")
OTHER_SID = "cafebabe-1111-2222-3333-444444444444"


@pytest.fixture
def machines(tmp_path, monkeypatch, certificate):
    """(this machine, the VM): the VM's session has a role in its registry, a model record and a board."""
    monkeypatch.setenv("SALA_OWNER_EMAILS", ADDRESS)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    models = tmp_path / "models.tsv"
    models.write_text(f"x\t{MODEL}\t{EFFORT}\n")
    monkeypatch.setenv("SALA_WEB_SALA_MODELS", str(models))
    monkeypatch.setattr(S, "roster_boards", lambda roster: {"ada": BOARD})
    there = make_app(tmp_path / "vm", [(SID, "words on the other machine")])
    root = there.state.settings.sala_state_dir
    root.mkdir(parents=True, exist_ok=True)
    (root / "sessions.json").write_text(json.dumps({"sessions": {"agent-ada": {
        "id": "agent-ada", "name": "ada", "state": "live", "role": "front", "transcripts": [{"id": SID}]}}}))
    here = make_app(tmp_path / "here", [])
    with serving(there, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        peers = tmp_path / "peers.json"
        doc = json.loads(peers.read_text())
        doc["peers"][0]["label"] = TAG
        peers.write_text(json.dumps(doc))
        yield here, there


@pytest.fixture
def served(machines, browser):
    here = machines[0]
    server, thread, port = serve_app(here)
    browser.send("Network.enable")
    browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
    try:
        yield browser, f"http://127.0.0.1:{port}"
    finally:
        here.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.parametrize("width", [390, 1280])
def test_the_vm_row_reads_as_a_local_one(machines, served, width):
    the_vm_has_its_facts()
    browser, url = served
    browser.width = width
    advanced_on({"settings": machines[0].state.settings})
    browser.open(url + "/agents")
    browser.wait_ready()
    row = "[...document.querySelectorAll('#sp-table tbody tr')].map((t) => t.textContent).join('|')"
    until(browser, f"({row}).includes('{TAG}') && ({row}).includes('{BOARD}')")
    text = browser.evaluate(row)
    for want in ("front", "Opus", EFFORT, BOARD, TAG):
        assert want in text, (want, text)
    assert "no answer yet" not in text and "not set" not in text and "vm-a" not in text, text
    assert browser.evaluate("document.querySelector('#sp-table .hosttag').textContent") == TAG
    assert browser.evaluate("document.querySelector('#sp-table tbody a').getAttribute('href').includes('vm-a')")


def test_the_vm_s_facts_and_tag_come_across(machines):
    from starlette.testclient import TestClient

    here, there = machines
    the_vm_has_its_facts()
    with TestClient(here, base_url="https://testserver", headers={HEADER: ADDRESS}) as client:
        client.get("/api/peers")
        [row] = [r for r in client.get("/api/overview").json()["sessions"] if r.get("host")]
        got = {k: row[k] for k in FACTS if k != "lane"}
        assert got == {"role": "front", "model": MODEL, "effort": EFFORT, "modelSource": "record",
                       "effortSource": "record", "board": BOARD}
        assert (row["host"], row["tag"]) == ("vm-a", TAG)          # the address keeps the entry's name
        scopes = client.get("/api/sessions").json()["scopes"]
        [scope] = [s for s in scopes if s.get("host")]
        [far] = scope["groups"][0]["sessions"]
        assert (scope["title"], scope["key"], far["role"], far["tag"]) == (TAG, "host:vm-a", "front", TAG)
        here.state.shutting_down.set()


def ask_the_vm(seconds: float = PR.LIST_SECONDS) -> list[dict]:
    """The VM's session list as this machine's read of it gets it."""
    status, doc = PR.ask(VM.hosts()[0], "GET", "/api/sessions", seconds, PR.LIST_BYTES, seen=[])
    assert status == 200
    return [s for g in doc["groups"] for s in g["sessions"]]


def the_vm_has_its_facts() -> None:
    """The VM's list carries the facts from the read after its first, which starts them."""
    end = time.monotonic() + 20
    while not all("model" in s for s in ask_the_vm()):
        assert time.monotonic() < end
        time.sleep(0.1)


@pytest.mark.parametrize("how", ["slow", "failing"])
def test_the_vm_s_list_never_waits_for_its_overview(machines, monkeypatch, how):
    release = threading.Event()

    def overview_rows(*a, **kw):
        if how == "slow":
            release.wait(20)
        raise RuntimeError("no overview")

    monkeypatch.setattr(S, "overview_rows", overview_rows)
    try:
        for _ in range(2):
            assert [s["name"] for s in ask_the_vm(seconds=3)] == ["ada"]
    finally:
        release.set()


def test_only_well_formed_facts_are_taken():
    base = {"sessionId": SID, "name": "ada", "pid": 4}
    bad = {"role": "<img>", "model": "x" * 200, "effort": ["high"], "modelSource": "elsewhere",
           "effortSource": {"a": 1}, "board": "Bad Board", "tag": "claimed", "host": "vm-z"}
    got = PR.clean_row({**base, **bad})
    assert got is not None and "tag" not in got and "host" not in got
    assert [got[k] for k in ("role", "model", "effort", "modelSource", "effortSource", "board")] == [None] * 6


def test_a_moved_session_with_a_new_conversation_there_stands_once(front):
    front.machines["vm-a"].row["sessionId"] = OTHER_SID

    def rows(path: str, key: str) -> list:
        front.client.get("/api/peers")
        doc = front.client.get(path).json()
        found = doc[key] if key == "sessions" else [s for g in doc[key] for s in g["sessions"]]
        return [(s.get("host"), "sleeping" in s) for s in found if s["name"] == NAME]

    assert rows("/api/sessions", "groups") == [("vm-a", False)]
    assert rows("/api/overview", "sessions") == [("vm-a", False)]
    assert front.marker.exists()                  # the copy is kept, only not listed
    front.never.write_text("")                    # the release withdrawn: the copy counts again
    assert (None, True) in rows("/api/sessions", "groups")


def far_row(name: str, sid: str, **more) -> dict:
    return {"sessionId": sid, "name": name, "host": "vm-a", "role": "front", **more}


def test_a_row_carries_its_project_and_unread_count():
    base = {"sessionId": SID, "name": "ada", "pid": 4}
    got = PR.clean_row({**base, "project": "projects/demo-docs", "unread_count": 3, "unread": False})
    assert got is not None and (got["project"], got["unread_count"]) == ("projects/demo-docs", 3)
    for project, count in (("<img>", -1), ("Unregistered", 11), ("a" * 200, "3"), (["p"], True)):
        got = PR.clean_row({**base, "project": project, "unread_count": count})
        assert got is not None and (got["project"], got["unread_count"]) == (None, 0), (project, count)


def test_a_vm_row_stands_in_its_project_group():
    here = {"sessionId": OTHER_SID, "name": "zed", "role": "back"}
    group = {"key": "projects/demo", "title": "demo", "scope": "other", "sessions": [here]}
    mine = {"scopes": [{"key": "other", "title": "other", "groups": [group]}], "groups": [group]}
    rows = [far_row("ada", SID, project="projects/demo"),
            far_row("bea", "beefbeef-1111-2222-3333-444444444444", project="projects/notes"),
            far_row("cy", "cccccccc-1111-2222-3333-444444444444", project=None)]
    listed = RR.with_remote(mine, rows, {})
    got = [(sc["key"], [(g["key"], g["title"], [s["name"] for s in g["sessions"]]) for g in sc["groups"]])
           for sc in listed["scopes"]]
    assert got == [("other", [("projects/demo", "demo", ["ada", "zed"]), ("projects/notes", "notes", ["bea"])]),
                   ("host:vm-a", [("host:vm-a", "vm-a", ["cy"])])]
    assert listed["groups"] == [g for sc in listed["scopes"] for g in sc["groups"]]
    assert group["sessions"] == [here] and len(mine["scopes"][0]["groups"]) == 1   # the kept answer is not changed


def test_a_new_project_scope_stands_before_the_unregistered_one(monkeypatch):
    monkeypatch.setenv("SALA_SCOPES", "team")
    loose = {"key": S.UNREGISTERED, "title": S.UNREGISTERED, "scope": S.UNREGISTERED, "sessions": []}
    mine = {"scopes": [{"key": S.UNREGISTERED, "title": S.UNREGISTERED, "flat": True, "groups": [loose]}],
            "groups": [loose]}
    listed = RR.with_remote(mine, [far_row("team-ada", SID, project="projects/team-docs")], {})
    assert [(sc["key"], sc["groups"][0]["title"]) for sc in listed["scopes"]] == \
        [("team", "docs"), (S.UNREGISTERED, S.UNREGISTERED)]


def test_a_vm_reply_counts_as_unread_before_the_session_was_ever_opened(machines):
    """The page's server holds no sessions: its list read is the only one the VM gets until a session is opened."""
    from starlette.testclient import TestClient

    here, there = machines
    the_vm_has_its_facts()
    [transcript] = there.state.settings.projects_dir.glob(f"*/{SID}.jsonl")
    with transcript.open("a") as f:
        f.write(reply(int(time.time() * 1000) + 60_000))
    with TestClient(here, base_url="https://testserver", headers={HEADER: ADDRESS}) as client:
        end = time.monotonic() + 20
        row = None
        while row is None or not row["unread"]:
            assert time.monotonic() < end, row
            client.get("/api/peers")
            groups = client.get("/api/sessions").json()["groups"]
            row = next((s for g in groups for s in g["sessions"] if s.get("host")), None)
            time.sleep(0.2)
        assert row["unread_count"] == 1
        here.state.shutting_down.set()
