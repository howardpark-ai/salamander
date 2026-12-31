"""Two machines a release apart (vmhosts.py, the exchange number), and a tap that meets a restart of the other one.
All values are invented."""

from __future__ import annotations

import json

import httpx2
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import peer_guard as PG
from sala_web import routes_send as RS
from sala_web import vmhosts as VM
from test_front import PID, SEND, configure, hostile, serving  # noqa: F401  (fixtures)
from test_peers import KEYED, SID, certificate, clean, here, make_app  # noqa: F401  (fixtures)

# what a release from before the numbers says: one hash of its own code, another at each of its commits
OLD, OLD_RESTARTED = "0123456789abcdef", "fedcba9876543210"

# What passes between two machines, under its exchange number. A change here is a change of the format: raise
# vmhosts.EXCHANGE, record the new table under the new number, and where the older side would ignore a new protection
# write that number as the route's `since` (peer_guard.Route), so that both ends refuse the call below it. A new route,
# which a machine from before it refuses outright, is recorded under the number there is.
EXCHANGED = {
    1: {
        "headers": ("x-sala-peer-key", "x-sala-peer-user", "x-sala-version", "x-sala-peer-from"),
        "key alone": {
            "GET /api/sessions",
            "GET /api/s/{pid:int}/transcript",
            "GET /api/sleeping/{name}/transcript",
            "GET /api/retired/{ref}/transcript",   # a new read: an older side refuses it whole, nothing is ignored
            "GET /api/chat/thread",
            "POST /api/s/{pid:int}/send",
            "GET /api/cards",
        },
        "jobs": {
            "GET /api/jobs/{job}/runs json",
            "POST /api/jobs/{job}/switch json write",
            "POST /api/jobs/{job}/run json write",
        },
        "chat": {
            "GET /api/s/{pid:int}/transcript json",
            "GET /api/sleeping/{name}/transcript json",
            "GET /api/retired/{ref}/transcript json",
            "GET /api/s/{pid:int}/stream sse",
            "GET /api/search json",
            "GET /api/s/{pid:int}/dialog json",
            "GET /api/stream sse",
            "GET /api/outbox/{name} json",
            "GET /api/image/{sid}/{uuid}/{i:int}/{j} image",
            "GET /api/file-image/{sid}/{uuid}/{i:int}/{k:int} image",
            "GET /api/md-image/{sid}/{uuid}/{i:int}/{n:int} image",
            "GET /api/upload-image/{name} image",
            "GET /api/upload/{folder}/{name} file",
            "POST /api/upload json write",
            "POST /api/upload/chunked json write",
            "GET /api/upload/chunked/{folder} json write",
            "PUT /api/upload/chunked/{folder} json write",
            "POST /api/upload/chunked/{folder} json write",
            "DELETE /api/upload/chunked/{folder} json write",
            "POST /api/read json write",
            "POST /api/outbox/{name} json write",
            "POST /api/outbox/{name}/{mid}/cancel json write",
            "POST /api/outbox/{name}/{mid}/edit json write",
            "POST /api/wake json write",
            "WS /api/s/{pid:int}/tty tty",
            "POST /api/s/{pid:int}/send json write",
            "POST /api/s/{pid:int}/dialog json write",
            "POST /api/s/{pid:int}/stop json write",
            "POST /api/s/{pid:int}/send-now json write",
            "GET /api/chat json",
            "GET /api/chat/session json",
            "GET /api/chat/thread json",
            "GET /api/chat/replies json",
            "GET /api/chat/ready json",
            "POST /api/chat/rendered json write",
            "POST /api/chat/open json write",
        },
        "view params": {
            "GET /api/chat",
            "GET /api/chat/session",
            "GET /api/chat/thread n before around after entry replies",
            "GET /api/chat/replies ids",
            "GET /api/chat/ready uuid",
            "POST /api/chat/rendered",
            "POST /api/chat/open",
        },
        "send keys": {"text", "sessionId", "uploads", "retry", "replace", "sendId"},
        # added under number 1: a release without it refuses it, and one that does not know it never asks for it
        "shell": "WS /api/shell/tty",
        "session terminal": "WS /api/session/tty/{sid}",     # added the same way
    },
}
# 2: a session is started from the other machine's page
EXCHANGED[2] = {**EXCHANGED[1], "chat": EXCHANGED[1]["chat"] | {"POST /api/start json write since 2",
                                                                "GET /api/start json since 2"}}


def exchanged() -> dict:
    return {
        "headers": (VM.KEY_HEADER, VM.USER_HEADER, VM.VERSION_HEADER, VM.FROM_HEADER),
        "key alone": {f"{m} {p}" for m, p in PG.ALLOWED | {PG.SEND}},
        "chat": {
            f"{m} {p} {r.kind}{' write' if r.write else ''}{f' since {r.since}' if r.since else ''}"
            for (m, p), r in PG.CHAT.items()
        },
        "jobs": {f"{m} {p} {r.kind}{' write' if r.write else ''}{f' since {r.since}' if r.since else ''}"
                 for (m, p), r in PG.JOBS.items()},
        "view params": {" ".join((m, p, *q)) for (m, p), q in PG.CHAT_VIEW.items()},
        "send keys": set(RS._PEER_KEYS),
        "shell": " ".join(PG.SHELL),
        "session terminal": " ".join(PG.SESSION_TTY),
    }


def test_the_exchange_format_does_not_change_under_its_number():
    assert VM.EXCHANGE == max(EXCHANGED) and VM.VERSION == str(VM.EXCHANGE)
    assert exchanged() == EXCHANGED[VM.EXCHANGE], "the format changed: raise vmhosts.EXCHANGE (see EXCHANGED above)"


@pytest.fixture
def first_number(monkeypatch):
    """This side at exchange number 1, the one the releases that said a hash (number 0) are one behind of."""
    monkeypatch.setattr(VM, "EXCHANGE", 1)
    monkeypatch.setattr(VM, "VERSION", "1")


def test_the_asked_machine_serves_its_own_number_and_the_one_before(tmp_path, monkeypatch, certificate, first_number):
    with serving(make_app(tmp_path / "a", [(SID, "words on a")]), certificate) as url:
        configure(tmp_path, monkeypatch, certificate, vm_a=url)
        with httpx2.Client(base_url=url, verify=False) as vm:
            def ask(word):
                r = vm.get(f"/api/s/{PID}/transcript", headers={**KEYED, "X-Sala-Version": word})
                return r.status_code, r.headers["x-sala-version"]

            assert ask(OLD) == (200, OLD)   # answered in its own word, which is what that release checks for
            assert ask("1") == (200, "1")
            assert ask("7") == (409, "1")
            monkeypatch.setattr(VM, "EXCHANGE", 2)
            monkeypatch.setattr(VM, "VERSION", "2")
            assert ask("1") == (200, "1")
            assert ask("2") == (200, "2")
            assert ask(OLD) == (409, "2")   # two behind


def test_a_machine_a_release_behind_takes_writes(hostile, here, monkeypatch, first_number):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    hostile.version, hostile.strict = OLD, True
    assert here.post(SEND + "?host=vm-a", json={"text": "hello"}).status_code == 200
    [(_, _, headers, _)] = hostile.asked(SEND)
    assert headers["x-sala-version"] == OLD


def test_a_machine_one_number_behind_is_spoken_to_in_its_number(hostile, here, monkeypatch):
    monkeypatch.setattr(VM, "EXCHANGE", 2)
    monkeypatch.setattr(VM, "VERSION", "2")
    hostile.version, hostile.strict = "1", True
    assert here.post(SEND + "?host=vm-a", json={"text": "hello"}).status_code == 200
    assert hostile.asked(SEND)[0][2]["x-sala-version"] == "1"


def test_a_long_message_and_many_attachments_reach_a_machine_one_number_behind(hostile, here, monkeypatch):
    """No route and no field is new: an older machine refuses what is over its own limit, in words the page shows."""
    monkeypatch.setattr(VM, "EXCHANGE", 2)
    monkeypatch.setattr(VM, "VERSION", "2")
    hostile.version, hostile.strict = "1", True
    text, names = "\uac00" * 100_000, [f"{'0' * 32}.png"] * 9      # over 256 KB of body
    assert here.post(SEND + "?host=vm-a", json={"text": text, "uploads": names}).status_code == 200
    got = json.loads(hostile.asked(SEND)[0][3])
    assert (got["text"], got["uploads"]) == (text, names)
    hostile.status, hostile.body = 400, b'{"ok": false, "error": "the text is too long"}'
    r = here.post(SEND + "?host=vm-a", json={"text": text})
    assert (r.status_code, r.json()["error"]) == (400, "the text is too long")


def test_a_restart_under_a_tap_is_answered_not_done_and_the_next_try_goes(hostile, here, first_number):
    hostile.version, hostile.strict = OLD, True
    assert here.get(f"/api/s/{PID}/transcript?host=vm-a").status_code == 200   # its word is heard
    hostile.version = OLD_RESTARTED
    r = here.post(SEND + "?host=vm-a", json={"text": "hello"})
    assert (r.status_code, r.json()["why"]) == (502, "version")   # the guard refused it: nothing ran
    assert here.post(SEND + "?host=vm-a", json={"text": "hello"}).status_code == 200
    assert [g[2]["x-sala-version"] for g in hostile.asked(SEND)] == [OLD, OLD_RESTARTED]


def test_a_machine_not_read_yet_does_not_say_its_session_is_gone(tmp_path, monkeypatch, certificate, here):
    configure(tmp_path, monkeypatch, certificate, vm_a="https://127.0.0.1:1")
    r = here.post(SEND + "?host=vm-a", json={"text": "hello"})
    assert (r.status_code, r.json()["why"]) == (502, "unreachable")   # asked again, where "notLive" is not


def test_a_call_that_needs_a_newer_format_is_refused_by_number(hostile, here, monkeypatch):
    monkeypatch.setattr(VM, "EXCHANGE", 2)
    monkeypatch.setattr(VM, "VERSION", "2")
    monkeypatch.setitem(PG.CHAT, PG.SEND, PG.CHAT[PG.SEND]._replace(since=2))
    hostile.version, hostile.strict = "1", True
    r = here.post(SEND + "?host=vm-a", json={"text": "hello"})
    assert (r.status_code, r.json()["why"]) == (502, "version") and not hostile.asked(SEND)
    assert here.post(f"/api/s/{PID}/stop?host=vm-a", json={}).status_code == 200   # a call that needs no more goes
    assert VM.serves("1") and not VM.serves("1", since=2)   # the asked machine's own check


def test_a_terminal_that_needs_a_newer_format_is_not_opened(hostile, here, monkeypatch):
    monkeypatch.setattr(VM, "EXCHANGE", 2)
    monkeypatch.setattr(VM, "VERSION", "2")
    tty = ("WS", "/api/s/{pid:int}/tty")
    monkeypatch.setitem(PG.CHAT, tty, PG.CHAT[tty]._replace(since=2))
    opened = []

    async def websocket(*args, **kwargs):
        opened.append(args)
        raise VM.Failed("unreachable")

    monkeypatch.setattr(VM, "websocket", websocket)
    hostile.version = "1"
    with pytest.raises(WebSocketDisconnect) as closed:
        with here.websocket_connect(f"/api/s/{PID}/tty?host=vm-a&sid={SID}", headers={"origin": "https://testserver"}):
            pass
    assert "different version" in closed.value.reason and not opened


# a chat host, then a host that is not one: that one is told no number, so what needs one is not asked of it either
@pytest.mark.parametrize("chat_hosts", ["vm-a,vm-b", "vm-b"], ids=["chat-host", "other-host"])
@pytest.mark.parametrize("method,route,action,body", [
    ("GET", "/api/s/{pid:int}/transcript", "transcript", None),
    ("POST", "/api/s/{pid:int}/send", "send", {"text": "hello"}),
])
def test_a_peers_page_call_that_needs_a_newer_format_is_refused_by_number(
    hostile, here, monkeypatch, chat_hosts, method, route, action, body
):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", chat_hosts)
    monkeypatch.setattr(VM, "EXCHANGE", 2)
    monkeypatch.setattr(VM, "VERSION", "2")
    monkeypatch.setitem(PG.CHAT, (method, route), PG.CHAT[method, route]._replace(since=2))
    hostile.version, hostile.strict = "1", True
    r = here.request(method, f"/api/peers/vm-a:{SID}/{action}", json=body)
    assert r.status_code >= 400 and not hostile.asked(f"/api/s/{PID}/{action}")


# a command line needs no new field or route: the page server of the number before sends it as today's does
@pytest.mark.parametrize("number", [VM.EXCHANGE - 1, VM.EXCHANGE], ids=["older", "this"])
@pytest.mark.parametrize("chat, status", [(True, 409), (False, 400)], ids=["owner", "key-alone"])
def test_a_command_line_from_either_number_is_the_owner_s_alone(tmp_path, monkeypatch, certificate, number, chat,
                                                                status):
    configure(tmp_path, monkeypatch, certificate)
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", KEYED["X-Sala-Peer-User"])
    if chat:
        monkeypatch.setenv("SALA_PEER_CHAT", "on")
    else:
        monkeypatch.delenv("SALA_PEER_CHAT", raising=False)
    r = TestClient(make_app(tmp_path / "a", [(SID, "x")])).post(
        SEND, headers={**KEYED, "X-Sala-Version": str(number)},
        json={"text": "!ls", "sessionId": "99999999-0000-0000-0000-000000000000"},
    )
    assert r.status_code == status, r.text
