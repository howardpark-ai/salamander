"""What the sleeping copy's rules leave open: a VM that answers without the session, a peers file that can not be
read, messages held from before, a former name of the chat session, and where the lists are read. All values are
invented."""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from helpers_outbox_send import NAME, SID, env, until as soon  # noqa: F401  (the fixture)
from sala_web import clientkind as CK
from sala_web import movedaway as MA
from sala_web import outbox as OB
from sala_web import peers as PR
from sala_web import sessions as S
from test_moved_copies import listed, refused
from test_moved_session import AGENT, front, isolated  # noqa: F401  (fixtures)
from test_peers import ADDRESS, certificate, clean  # noqa: F401  (fixtures)
from test_signin_gate import HEADER

CHAT = "99999999-2222-3333-4444-555555555555"     # the chat session's id, where it is not the sleeper's


@pytest.mark.parametrize("chats", ["vm-a", ""], ids=["chat-host", "not-a-chat-host"])
def test_a_vm_that_answers_without_the_session_is_not_called_unreachable(front, monkeypatch, chats):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    front.machines["vm-a"].row = None
    front.client.get("/api/peers")
    assert front.client.get("/api/peers").json()["rows"] == []
    assert listed(front) == [] and front.overview() == []
    refused(front)


@pytest.mark.parametrize("broken", ["", '{"peers": [{"name": "vm-a", "url": "https://127.'], ids=["empty", "half"])
@pytest.mark.parametrize("by", ["released", "chat home"])
def test_a_peers_file_that_can_not_be_read_keeps_the_refusal(front, monkeypatch, tmp_path, by, broken):
    if by == "chat home":
        front.vms(vm_a=None)
        front.never.write_text("")
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
        monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    assert front.listed() == [("vm-a", False)]
    (tmp_path / "peers.json").write_text(broken)
    assert listed(front) == []
    refused(front)
    front.register()   # awake here again: nothing refuses it
    assert listed(front) == [(None, False, False)]
    assert front.client.post(f"/api/outbox/{NAME}", json={"text": "a line"}).status_code == 200


def test_a_peers_file_that_lists_nothing_lifts_the_refusal(front, tmp_path):
    assert front.listed() == [("vm-a", False)]
    (tmp_path / "peers.json").write_text('{"peers": []}')
    assert listed(front) == [(None, True, False)]


def held(front, text: str) -> None:
    """A message taken while the session was still this machine's, asleep."""
    key = OB.key_of(next(s for s in S.read_sleeping_sessions(front.settings, [])))
    front.client.app.state.outbox.add(key, text, [], None)


def unsent(front) -> list[dict]:
    r = front.client.get("/api/moved-unsent")
    assert r.status_code == 200, r.text
    return r.json()["messages"]


def said(front) -> list[tuple[str, str, str, str | None]]:
    return [(m["to"], m["text"], m["state"], m["why"]) for m in unsent(front)]


def cancel(front) -> None:
    m = unsent(front)[0]
    assert front.client.post(f"/api/outbox/{m['key']}/{m['id']}/cancel").status_code == 200
    assert unsent(front) == []


def stays_hidden(front) -> None:
    """The copy is neither listed, nor opened by any address, nor typed to."""
    assert [s for s in listed(front) if s[0] is None] == []
    assert NAME not in (front.resolved(NAME), front.resolved(AGENT), front.resolved(SID))
    assert front.client.post(f"/api/outbox/{NAME}", json={"text": "a line"}).status_code == 409
    assert front.client.get(f"/api/sleeping/{NAME}/transcript").status_code == 404
    assert front.pane.submitted == []


@pytest.mark.parametrize("chats", ["vm-a", ""], ids=["chat-host", "not-a-chat-host"])
def test_a_message_held_for_a_hidden_copy_is_shown_with_the_vm_session(front, monkeypatch, chats):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    held(front, "from before")
    there = f"{NAME}@vm-a" if chats else f"peer:vm-a:{SID}"
    time.sleep(1.0)    # several ticks of the sender
    assert said(front) == [(there, "from before", "held", None)]
    stays_hidden(front)
    cancel(front)


@pytest.mark.parametrize("by", ["chat home", "answers without it", "silent"])
def test_a_held_message_has_an_address_whatever_the_vm_says(front, monkeypatch, by):
    if by == "chat home":
        front.vms(vm_a=None)
        front.never.write_text("")
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
        monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    elif by == "answers without it":
        front.machines["vm-a"].row = None
    else:
        front.machines["vm-a"].close()
    held(front, "from before")
    time.sleep(1.0)    # several ticks of the sender
    assert said(front) == [(f"{NAME}@vm-a", "from before", "held", None)]
    stays_hidden(front)


def test_a_message_that_waits_for_the_move_is_shown_and_can_be_cancelled(front, monkeypatch):
    front.machines["vm-a"].row = None   # not running there yet, so nothing is sent on
    folder = front.marker.parent.with_name(front.marker.parent.name + ".moving")
    folder.mkdir()
    (folder / SID).write_text("vm-a\n")
    held(front, "from before")
    assert said(front) == [(f"{NAME}@vm-a", "from before", "held", None)]
    cancel(front)


def test_nothing_held_is_told_to_an_account_that_sees_no_other_machine(front):
    held(front, "from before")
    assert soon(lambda: len(unsent(front)) == 1)
    front.client.headers[HEADER] = "someone@example.test"
    r = front.client.get("/api/moved-unsent")
    assert r.status_code != 200 or r.json()["messages"] == []


@pytest.mark.parametrize("recorded", [True, False], ids=["own-record", "no-record"])
def test_a_former_name_of_the_chat_session_takes_nothing_from_another(front, monkeypatch, recorded):
    rows = {CHAT: {"id": CHAT, "name": "host", "aliases": [NAME], "state": "live", "transcripts": []}}
    if recorded:
        rows[AGENT] = {"id": AGENT, "name": NAME, "state": "live", "transcripts": [{"id": SID}]}
    (front.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"sessions": rows}))
    front.vms(vm_a=None)
    front.never.write_text("")
    front.machines["vm-a"].row = None
    monkeypatch.setenv("SALA_CHAT_SESSION", CHAT)
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")
    groups = front.client.get("/api/sessions").json()["groups"]
    kept = [s for g in groups for s in g["sessions"] if s["sessionId"] == SID]
    assert [("sleeping" in s, "movedTo" in s) for s in kept] == [(True, False)]
    ref = kept[0]["name"]   # one with no record that bears a registered name is listed under its conversation id
    assert ref == (NAME if recorded else SID)
    assert front.client.post(f"/api/outbox/{ref}", json={"text": "a line"}).status_code == 200
    assert front.resolved(ref) != "host@vm-a"


def test_the_list_files_are_not_read_on_the_event_loop(front, monkeypatch):
    on_loop = []

    def watched(real):
        def read(*a, **kw):
            try:
                asyncio.get_running_loop()
                on_loop.append(real.__name__)
            except RuntimeError:
                pass
            return real(*a, **kw)
        return read

    monkeypatch.setattr(MA, "gone", watched(MA.gone))
    monkeypatch.setattr(S, "read_live_sessions", watched(S.read_live_sessions))
    monkeypatch.setattr(PR, "chat_home", watched(PR.chat_home))
    for path in ("/api/peers", "/api/peers", "/api/sessions", "/api/overview"):
        assert front.client.get(path).status_code == 200
    assert on_loop == []


def marked(front) -> None:
    folder = front.marker.parent.with_name(front.marker.parent.name + ".moving")
    folder.mkdir()
    (folder / SID).write_text("vm-a\n")


@pytest.mark.parametrize("text", ["from before", CK.stamp("from before", {"kind": "web", "label": "a browser"})],
                         ids=["plain", "with-the-sent-from-line"])
@pytest.mark.parametrize("chats", ["vm-a", ""], ids=["chat-host", "not-a-chat-host"])
def test_nothing_held_is_typed_into_the_session_on_the_other_machine(front, monkeypatch, chats, text):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chats)
    marked(front)      # slept for the move, and it runs in the VM now, which takes typing (SALA_PEER_SEND)
    held(front, text)
    time.sleep(1.0)    # several ticks of the sender
    assert front.machines["vm-a"].sent == []
    got = unsent(front)
    assert [(m["text"], m["state"]) for m in got] == [("from before", "held")]
    assert "goes" not in got[0]
    cancel(front)


def test_held_messages_outlive_the_time_failed_ones_are_kept_and_cancel_takes_one(front):
    for text in ("one", "two", "three"):
        held(front, text)
    time.sleep(1.0)    # several ticks of the sender
    box = front.client.app.state.outbox
    later = box._clock() + 2 * OB.RETAIN_S * 1000
    box._clock = lambda: later
    got = unsent(front)
    assert front.client.post(f"/api/outbox/{got[1]['key']}/{got[1]['id']}/cancel").status_code == 200
    assert [(m["text"], m["state"]) for m in unsent(front)] == [("one", "held"), ("three", "held")]


def test_with_no_owner_list_a_held_message_is_still_seen_and_dismissed(front, monkeypatch):
    monkeypatch.delenv("SALA_OWNER_EMAILS")
    monkeypatch.delenv("SALA_OWNER_IDENTITY_HEADER")
    del front.client.headers[HEADER]
    held(front, "from before")
    time.sleep(1.0)    # several ticks of the sender
    assert said(front) == [(NAME, "from before", "held", None)]
    cancel(front)
