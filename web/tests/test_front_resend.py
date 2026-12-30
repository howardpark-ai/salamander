"""Retry and Replace of a direct send to another machine's session, against two real apps: the other machine types a
message once, whatever was lost on the way. All values are invented."""

from __future__ import annotations

import json
import os
import time

import httpx2
import pytest

from helpers_outbox_send import Pane
from sala_web import tmuxio as T
from sala_web import vmhosts as VM
from test_front import OTHER, configure, serving
from test_peers import ADDRESS, HEADER, PEER_KEY, SID, certificate, clean, here, make_app  # noqa: F401  (fixtures)

SEND = f"/api/s/{os.getpid()}/send"
ID = "abcdef12-send"


def fake_pane(monkeypatch) -> Pane:
    pane = Pane()

    async def pane_pid(_s, _pane):
        return os.getpid()

    async def capture(_s, _pane):
        return pane.screen()

    async def paste(_s, _pane, text):
        pane.draft += text

    async def send_enter(_s, _pane):
        if pane.draft and not pane.swallow:
            pane.submitted.append(pane.draft)
            pane.draft = ""

    async def clear_box(_s, _pane):
        pane.draft = ""
        return True, ""

    for fake in (pane_pid, capture, paste, send_enter, clear_box):
        monkeypatch.setattr(T, fake.__name__, fake)
    return pane


@pytest.fixture
def far(tmp_path, monkeypatch, certificate, here):
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    pane = fake_pane(monkeypatch)
    app = make_app(tmp_path / "vm", [(SID, "words on a")])
    with serving(app, certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        yield here, pane, app, url


def send(here, **body):
    return here.post(SEND + "?host=vm-a", json={"text": "once", "sendId": ID, **body},
                     headers={"Origin": "https://testserver"})


def test_a_retry_after_a_lost_answer_types_nothing(far, monkeypatch):
    here, pane, _, _ = far
    real = VM.request

    async def lost(peer, method, target, **kw):
        answer = await real(peer, method, target, **kw)
        if method != "POST":
            return answer
        await answer.read(1 << 20)
        answer.close()
        raise VM.Failed("unreachable", True)

    with monkeypatch.context() as m:
        m.setattr(VM, "request", lost)
        r = send(here)
    assert (r.status_code, r.json()["why"]) == (502, "unknown")
    again = send(here, retry=True)
    assert (again.status_code, again.json()["duplicate"]) == (409, True)
    assert pane.submitted == ["once"]


def test_a_second_try_is_answered_from_its_record_though_a_dialog_opened_since(far, tmp_path):
    here, pane, _, _ = far
    assert send(here).status_code == 200
    record = tmp_path / "vm" / "claude" / "sessions" / f"{os.getpid()}.json"
    record.write_text(json.dumps({**json.loads(record.read_text()), "status": "waiting"}))  # its words opened it
    again = send(here)
    assert (again.status_code, again.json().get("duplicate")) == (409, True)   # not "nothing typed"
    assert pane.submitted == ["once"]


def test_a_failure_while_typing_is_unknown_and_is_not_typed_again(far, monkeypatch):
    here, pane, _, _ = far

    async def broken(_s, _pane):
        raise T.TmuxError("gone")

    with monkeypatch.context() as m:
        m.setattr(T, "send_enter", broken)
        assert send(here).status_code == 502
    pane.draft = ""
    again = send(here, retry=True)
    assert (again.status_code, again.json()["why"]) == (409, "unknown")
    assert (pane.draft, pane.submitted) == ("", [])


def test_text_in_the_box_is_shown_and_replaced_only_as_it_was_seen(far):
    here, pane, _, _ = far
    pane.draft = "half typed"
    first = send(here)
    assert (first.status_code, first.json()["boxText"]) == (409, "half typed")
    stale = send(here, replace="something else")
    assert (stale.status_code, stale.json()["boxChanged"], pane.submitted) == (409, True, [])
    assert send(here, replace="half typed").json()["ok"] is True
    assert pane.submitted == ["once"]


def test_a_retry_submits_the_message_the_box_already_holds(far):
    here, pane, _, _ = far
    pane.draft = "once"
    assert send(here, retry=True).json()["resubmitted"] is True
    assert pane.submitted == ["once"]


def test_a_held_line_leaves_text_typed_in_the_box_there(far):
    here, pane, app, _ = far
    pane.draft = "half typed"
    r = here.post("/api/outbox/ada?host=vm-a", json={"text": "held one", "cid": "c9"},
                  headers={"Origin": "https://testserver"})
    assert r.status_code == 200
    box = app.state.outbox
    for _ in range(200):      # until it has been tried once and that try has ended
        tried = [e for k in list(box._boxes) for e in box.entries(k)
                 if e["attempts"] and e["state"] != "typing"]
        if tried or pane.submitted:
            break
        time.sleep(0.05)
    assert (pane.draft, pane.submitted) == ("half typed", [])
    assert [e["state"] for e in tried] == ["held"]


def test_only_the_owner_on_both_ends_and_only_with_the_send_s_id(far, certificate):
    here, pane, app, url = far
    r = here.post(SEND + "?host=vm-a", json={"text": "once", "retry": True, "sendId": ID},
                  headers={HEADER: OTHER, "Origin": "https://testserver"})
    assert r.status_code == 403
    keyed = {"x-sala-peer-key": PEER_KEY, VM.VERSION_HEADER: VM.VERSION}
    body = {"text": "once", "sessionId": SID, "retry": True, "sendId": ID}
    with httpx2.Client(verify=False, base_url=url) as c:
        assert c.post(SEND, json=body, headers={**keyed, VM.USER_HEADER: OTHER}).status_code == 403
        owner = {**keyed, VM.USER_HEADER: ADDRESS}
        for bad in ({**body, "sendId": None}, {k: v for k, v in body.items() if k != "sendId"},
                    {**body, "force": True}, {**body, "retry": 1}):
            assert c.post(SEND, json=bad, headers=owner).status_code == 400
    assert pane.submitted == []


def test_with_both_switches_unset_no_search_or_second_try_is_reachable(far, monkeypatch):
    here, pane, _, url = far
    for name in ("SALA_VM_CHAT_HOSTS", "SALA_PEER_CHAT"):
        monkeypatch.delenv(name)
    q = "/api/search?q=words&from=2025-12-30&to=2026-01-03"
    assert here.get(q + "&host=vm-a").json()["results"] == here.get(q).json()["results"]   # ?host= is not read
    assert not any(p.get("chat") for p in here.get("/api/peers").json()["peers"])   # the page asks none of them
    keyed = {"x-sala-peer-key": PEER_KEY, VM.VERSION_HEADER: VM.VERSION, VM.USER_HEADER: ADDRESS}
    body = {"text": "once", "sessionId": SID}
    with httpx2.Client(verify=False, base_url=url) as c:
        assert c.get(q, headers=keyed).status_code == 403
        for extra in ({"retry": True, "sendId": ID}, {"replace": "x", "sendId": ID}, {"sendId": ID}, {"uploads": []}):
            assert c.post(SEND, json={**body, **extra}, headers=keyed).status_code == 400
        pane.draft = "half typed"
        r = c.post(SEND, json=body, headers=keyed)
        assert (r.status_code, "boxText" in r.json()) == (409, False)
    assert (pane.draft, pane.submitted) == ("half typed", [])
