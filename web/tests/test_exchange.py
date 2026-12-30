"""Two machines a release apart (vmhosts.py, the exchange number), and a tap that meets a restart of the other one.
All values are invented."""

from __future__ import annotations

import httpx2
import pytest

from sala_web import fartty as FTT
from sala_web import peer_guard as PG
from sala_web import routes_send as RS
from sala_web import vmhosts as VM
from test_front import PID, SEND, configure, hostile, serving  # noqa: F401  (fixtures)
from test_peers import KEYED, SID, certificate, clean, here, make_app  # noqa: F401  (fixtures)

# what a release from before the numbers says: one hash of its own code, another at each of its commits
OLD, OLD_RESTARTED = "0123456789abcdef", "fedcba9876543210"

# What passes between two machines, under its exchange number. A change here is a change of the format: raise
# vmhosts.EXCHANGE, record the new table under the new number, and where the older side would ignore a new protection
# write that number as the route's `since` (peer_guard.Route), so that both ends refuse the call below it.
EXCHANGED = {
    1: {
        "headers": ("x-sala-peer-key", "x-sala-peer-user", "x-sala-version", "x-sala-peer-from"),
        "key alone": {
            "GET /api/sessions",
            "GET /api/s/{pid:int}/transcript",
            "GET /api/sleeping/{name}/transcript",
            "GET /api/chat/thread",
            "POST /api/s/{pid:int}/send",
        },
        "chat": {
            "GET /api/s/{pid:int}/transcript json",
            "GET /api/sleeping/{name}/transcript json",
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
        "field since": set(),
    },
}
# 2: the dialog route takes `text` (a side of number 1 would pass over it,
# submitting a multi-select's marks without it),
# and the terminal's frames (farterm.py) became a tmux client's bytes and size, which number 1 does not speak
TTY_1 = "WS /api/s/{pid:int}/tty tty"
EXCHANGED[2] = {**EXCHANGED[1], "chat": EXCHANGED[1]["chat"] - {TTY_1} | {f"{TTY_1} since 2"},
                "field since": {"POST /api/s/{pid:int}/dialog text 2"}}


def exchanged() -> dict:
    return {
        "headers": (VM.KEY_HEADER, VM.USER_HEADER, VM.VERSION_HEADER, VM.FROM_HEADER),
        "key alone": {f"{m} {p}" for m, p in PG.ALLOWED | {PG.SEND}},
        "chat": {
            f"{m} {p} {r.kind}{' write' if r.write else ''}{f' since {r.since}' if r.since else ''}"
            for (m, p), r in PG.CHAT.items()
        },
        "view params": {" ".join((m, p, *q)) for (m, p), q in PG.CHAT_VIEW.items()},
        "send keys": set(RS._PEER_KEYS),
        "field since": {f"{m} {p} {k} {n}" for (m, p), fields in PG.FIELD_SINCE.items() for k, n in fields.items()},
    }


def at_number(monkeypatch, number: int) -> None:
    """This side as the release of exchange number `number`."""
    monkeypatch.setattr(VM, "EXCHANGE", number)
    monkeypatch.setattr(VM, "VERSION", str(number))


def test_the_exchange_format_does_not_change_under_its_number():
    assert VM.EXCHANGE == max(EXCHANGED) and VM.VERSION == str(VM.EXCHANGE)
    assert exchanged() == EXCHANGED[VM.EXCHANGE], "the format changed: raise vmhosts.EXCHANGE (see EXCHANGED above)"


def test_the_asked_machine_serves_its_own_number_and_the_one_before(tmp_path, monkeypatch, certificate):
    at_number(monkeypatch, 1)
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


def test_a_machine_a_release_behind_takes_writes(hostile, here, monkeypatch):
    at_number(monkeypatch, 1)   # a release from before the numbers is one behind number 1 alone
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


def test_a_restart_under_a_tap_is_answered_not_done_and_the_next_try_goes(hostile, here):
    at_number(monkeypatch, 1)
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
    opened = []

    async def websocket(*args, **kwargs):
        opened.append(args)
        raise VM.Failed("unreachable")

    async def prefix(settings):
        return "C-b"

    monkeypatch.setattr(VM, "websocket", websocket)
    monkeypatch.setattr(FTT, "tmux_prefix", prefix)
    hostile.version = "1"
    at = f"/api/vmtty/vm-a/{PID}/{SID}/ws"
    with here.websocket_connect(at, headers={"origin": "https://testserver"}, subprotocols=["tty"]) as ws:
        ws.send_bytes(b'{"AuthToken": "", "columns": 80, "rows": 24}')
        assert ws.receive_bytes()[:1] == b"2"      # the preferences
        assert FTT.REFUSED.encode() in ws.receive_bytes()
    assert not opened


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


@pytest.mark.parametrize("picks", [{}, {"picks": [1]}], ids=["one-answer", "several"])
def test_a_typed_answer_is_not_sent_to_a_machine_that_would_pass_over_it(hostile, here, monkeypatch, picks):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    at_number(monkeypatch, 2)
    hostile.version, hostile.strict = "1", True
    dialog = f"/api/s/{PID}/dialog"
    r = here.post(dialog + "?host=vm-a", json={"expect": "Which?", "text": "teal", **picks})
    assert (r.status_code, r.json()["why"]) == (502, "version") and not hostile.asked(dialog)
    for plain in ({"key": "1"}, {"picks": [1]}):
        assert here.post(dialog + "?host=vm-a", json={"expect": "Which?", **plain}).status_code == 200
    assert [g[2]["x-sala-version"] for g in hostile.asked(dialog)] == ["1", "1"]


def test_a_typed_answer_goes_to_a_machine_of_the_number_that_reads_it(hostile, here, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a")
    hostile.strict = True
    assert here.post(f"/api/s/{PID}/dialog?host=vm-a", json={"expect": "Which?", "text": "teal"}).status_code == 200
    assert len(hostile.asked(f"/api/s/{PID}/dialog")) == 1
