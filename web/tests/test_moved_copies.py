"""The copy this machine keeps asleep of a session that runs in a VM: not listed, not opened, not woken and takes no
text, whether or not the VM answers and whether or not its chats are served here. All values are invented."""

from __future__ import annotations

import json

import pytest

from conftest import advanced_on
from helpers_outbox_send import NAME, SID, env, until as soon  # noqa: F401  (the fixture)
from helpers_serve import serve_app
from sala_web import peers as PR
from test_moved_session import AGENT, OTHER, front, isolated  # noqa: F401  (fixtures)
from test_peers import ADDRESS, certificate, clean  # noqa: F401  (fixtures)
from test_peers_ui import until
from test_signin_gate import HEADER

NEW = "77777777-2222-3333-4444-555555555555"   # a conversation this machine has no record of


def listed(front) -> list[tuple[str | None, bool, bool]]:
    """(host, asleep, unreachable) of every row of the session list under NAME."""
    groups = front.client.get("/api/sessions").json()["groups"]
    return [(s.get("host"), "sleeping" in s, s.get("unreachable", False))
            for g in groups for s in g["sessions"] if s["name"] == NAME]


def refused(front) -> None:
    """No route types into the copy kept here or starts it."""
    r = front.client.post(f"/api/outbox/{NAME}", json={"text": "a line"})
    assert (r.status_code, r.json()["why"]) == (409, "movedAway"), r.text
    r = front.client.post(f"/api/outbox/{NAME}/nothing/edit", json={"text": "a line"})
    assert r.status_code == 409, r.text
    for how in ("send", "button", None):
        r = front.client.post("/api/wake", json={"name": NAME, **({"how": how} if how else {})})
        assert (r.status_code, r.json()["code"]) == (409, "refused"), r.text
    for ref in (NAME, SID):
        assert front.client.get(f"/api/sleeping/{ref}/transcript").status_code == 404
    assert front.msgs() == [] and front.pane.submitted == []


@pytest.mark.parametrize("by", ["released", "move mark", "chat home"])
def test_a_vm_that_does_not_answer_leaves_one_row_that_takes_nothing(front, monkeypatch, by):
    if by != "released":
        front.vms(vm_a=None)
        front.never.write_text("")
    if by == "move mark":
        folder = front.marker.parent.with_name(front.marker.parent.name + ".moving")
        folder.mkdir()
        (folder / SID).write_text("vm-a\n")
    if by == "chat home":
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
        monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    front.machines["vm-a"].close()
    front.client.get("/api/peers")
    assert listed(front) == [("vm-a", False, True)]
    assert [(s.get("host"), s["status"]) for s in front.client.get("/api/overview").json()["sessions"]
            if s["name"] == NAME] == [("vm-a", "unreachable")]
    assert front.resolved(NAME) == front.resolved(AGENT) == front.resolved(SID) == f"{NAME}@vm-a"
    refused(front)


def test_rows_read_before_the_vm_went_silent_stay_marked(front, monkeypatch):
    monkeypatch.setattr(PR, "LIST_EVERY", 0.0)
    assert front.listed() == [("vm-a", False)]
    front.machines["vm-a"].close()
    assert soon(lambda: front.client.get("/api/peers") and listed(front) == [("vm-a", False, True)])
    refused(front)


def test_a_vm_whose_chats_are_not_served_here_gives_one_row_and_the_old_addresses(front, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "")
    there = front.client.get("/api/peers").json()["rows"]
    assert [(r["machine"], r["name"], r.get("unreachable", False)) for r in there] == [("vm-a", NAME, False)]
    assert listed(front) == [] and front.overview() == []
    key = f"peer:vm-a:{SID}"
    assert front.resolved(NAME) == front.resolved(AGENT) == front.resolved(SID) == key
    refused(front)
    front.machines["vm-a"].row = None   # it answers without the session: still one row, from this machine's record
    monkeypatch.setattr(PR, "LIST_EVERY", 0.0)
    assert soon(lambda: [(r["key"], r.get("unreachable")) for r in front.client.get("/api/peers").json()["rows"]]
                 == [(key, True)])


def test_a_vm_row_never_stands_beside_a_session_awake_here(front, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "")
    front.marker.unlink()
    front.register()
    assert front.client.get("/api/peers").json()["rows"] == []
    assert listed(front) == [(None, False, False)]
    assert front.resolved(NAME) == NAME and front.resolved(SID) is None


@pytest.mark.parametrize("chats", ["vm-a,vm-b", ""], ids=["chat-host", "not-a-chat-host"])
def test_an_id_this_machine_has_no_record_of_opens_the_vm_row_that_has_it(front, monkeypatch, chats):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    front.vms(vm_a=None)
    front.marker.unlink()
    front.machines["vm-a"].row.update(sessionId=NEW, name="bea")
    assert front.resolved(NEW) == ("bea@vm-a" if chats else f"peer:vm-a:{NEW}")


def test_an_id_two_vms_claim_opens_neither(front, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "")   # a chat host's list already keeps one claim of an id
    front.vms(vm_a=None, vm_b=None)
    front.marker.unlink()
    for m in front.machines.values():
        m.row.update(sessionId=NEW, name="bea")
    assert front.resolved(NEW) is None


def test_an_older_conversation_of_a_session_kept_here_is_not_given_away(front):
    """The front's record has it: a VM row under that id redirects nothing without a release or a mark."""
    (front.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"sessions": {AGENT: {
        "id": AGENT, "name": NAME, "state": "live", "transcripts": [{"id": OTHER}, {"id": SID}]}}}))
    front.vms(vm_a=None)
    front.marker.unlink()
    front.machines["vm-a"].row.update(sessionId=OTHER, name="bea")
    assert front.resolved(OTHER) is None


@pytest.mark.parametrize("chats", ["vm-a", ""], ids=["chat-host", "not-a-chat-host"])
def test_the_page_of_a_silent_vm_s_session_has_nothing_to_type_in(front, browser, monkeypatch, chats):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    front.machines["vm-a"].close()
    app = front.client.app
    advanced_on({"settings": app.state.settings})
    server, thread, port = serve_app(app)
    try:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.width = 1280
        browser.open(f"http://127.0.0.1:{port}/s/{SID}")
        browser.wait_ready()
        until(browser, "document.querySelector('#peer-band').textContent.includes('not reachable right now')")
        assert browser.evaluate("document.querySelector('#composer-editor').checkVisibility()") is False
        assert browser.evaluate("document.querySelector('#peer-text')") is None
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)


@pytest.mark.parametrize("chats", ["vm-a", ""], ids=["chat-host", "not-a-chat-host"])
def test_the_conversation_id_and_the_session_id_open_the_same_vm_session(front, monkeypatch, chats):
    """The VM's session has a conversation this machine never saw: both of its addresses lead to it."""
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    front.machines["vm-a"].row["sessionId"] = NEW
    there = f"{NAME}@vm-a" if chats else f"peer:vm-a:{NEW}"
    assert front.resolved(NEW) == front.resolved(AGENT) == there
    assert listed(front) == ([("vm-a", False, False)] if chats else [])
    refused(front)


def test_a_session_moved_to_a_vm_with_no_entry_takes_nothing_and_says_where_it_is(front):
    front.vms()   # no linked VM at all
    front.never.write_text("")
    folder = front.marker.parent.with_name(front.marker.parent.name + ".moving")
    folder.mkdir()
    (folder / SID).write_text("vm-z\n")
    assert listed(front) == [(None, True, False)]   # its own row, the only one there is, "in its own VM"
    assert front.resolved(SID) == front.resolved(NAME) == front.resolved(AGENT) == NAME
    refused(front)
    assert front.client.post(f"/api/outbox/{NAME}", json={"text": "a line"}).json()["machine"] == "vm-z"


def test_a_name_only_on_the_never_start_list_is_not_said_to_run_elsewhere(front):
    front.vms()
    groups = front.client.get("/api/sessions").json()["groups"]
    assert [("movedTo" in s, "sleeping" in s) for g in groups for s in g["sessions"]] == [(False, True)]
    r = front.client.get(f"/api/sleeping/{NAME}/transcript")
    assert r.status_code == 200
    assert front.client.post(f"/api/outbox/{NAME}", json={"text": "a line"}).status_code != 409


def test_with_one_vm_a_chat_host_and_one_not_each_gives_one_row(front, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    front.vms(vm_a=[], vm_b=[NAME])
    front.machines["vm-a"].row.update(sessionId=OTHER, name="other")
    there = front.client.get("/api/peers").json()["rows"]
    assert [(r["machine"], r["name"]) for r in there] == [("vm-b", NAME)]
    assert listed(front) == [] and front.resolved(SID) == front.resolved(NAME) == f"peer:vm-b:{SID}"
    refused(front)


@pytest.mark.parametrize("width", [390, 1280])
def test_the_old_address_of_a_session_in_an_unlinked_vm_offers_no_composer(front, browser, width):
    front.vms()
    front.never.write_text("")
    folder = front.marker.parent.with_name(front.marker.parent.name + ".moving")
    folder.mkdir()
    (folder / SID).write_text("vm-z\n")
    app = front.client.app
    advanced_on({"settings": app.state.settings})
    server, thread, port = serve_app(app)
    try:
        browser.send("Network.enable")
        browser.send("Network.setExtraHTTPHeaders", {"headers": {HEADER: ADDRESS}})
        browser.width = width
        browser.open(f"http://127.0.0.1:{port}/s/{SID}")
        browser.wait_ready()
        until(browser, "document.querySelector('#peer-band').textContent.includes('runs in vm-z')")
        assert browser.evaluate("document.querySelector('#composer-editor').checkVisibility()") is False
    finally:
        app.state.shutting_down.set()
        server.should_exit = True
        thread.join(timeout=10)
