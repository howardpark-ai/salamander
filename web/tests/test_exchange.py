"""Two machines a release apart (vmhosts.py, the exchange number), and a tap that meets a restart of the other one.
All values are invented."""

from __future__ import annotations

import json
import os

import httpx2
import pytest
from starlette.datastructures import Headers
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import farterm as FT
from sala_web import fartty as FTT
from sala_web import peer_guard as PG
from sala_web import peers as PR
from sala_web import routes_send as RS
from sala_web import vmhosts as VM
from test_front import PID, SEND, configure, example, hostile, serving  # noqa: F401  (fixtures)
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
# The one thing of number 1 that a machine of number 2 does not keep, by name: VMs are updated first and the page server
# last, and until both are, the terminal says that the VM is being updated. Everything else of number 1 stays.
EXEMPT = {TTY_1}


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


def test_a_restart_under_a_tap_is_answered_not_done_and_the_next_try_goes(hostile, here, monkeypatch):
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


@pytest.mark.parametrize("word,lang", [("1", "en"), ("1", "ko"), (OLD, "en")], ids=["older", "korean", "two-behind"])
def test_a_terminal_that_needs_a_newer_format_is_not_opened(hostile, here, monkeypatch, word, lang):
    assert here.put("/api/prefs", json={"lang": lang}).json()["ok"]
    opened = []

    async def websocket(*args, **kwargs):
        opened.append(args)
        raise VM.Failed("unreachable")

    async def prefix(settings):
        return "C-b"

    monkeypatch.setattr(VM, "websocket", websocket)
    monkeypatch.setattr(FTT, "tmux_prefix", prefix)
    hostile.version = word
    said = FTT.REFUSED if word == OLD else FT.UPDATING[lang]   # only the number before is "being updated"
    at = f"/api/vmtty/vm-a/{PID}/{SID}/ws"
    with here.websocket_connect(at, headers={"origin": "https://testserver"}, subprotocols=["tty"]) as ws:
        ws.send_bytes(b'{"AuthToken": "", "columns": 80, "rows": 24}')
        assert ws.receive_bytes()[:1] == b"2"      # the preferences
        assert said.encode() in ws.receive_bytes()
    assert not opened


def test_a_page_server_of_the_older_number_gets_the_line_and_nothing_else(tmp_path, monkeypatch, certificate):
    """The VMs are updated first: the page server still reads {"screen", "input"} and is told why it has no pane."""
    configure(tmp_path, monkeypatch, certificate)
    app = make_app(tmp_path / "a", [(SID, "words on a")])

    async def pane_of(*args):
        raise AssertionError("no pane is read for it")

    monkeypatch.setattr(FT, "_pane_of", pane_of)
    app.state.shutting_down.set()
    with TestClient(app, base_url="https://testserver") as peer:
        with peer.websocket_connect(f"/api/s/{PID}/tty?sid={SID}", headers={**KEYED, "X-Sala-Version": "1"}) as ws:
            assert ws.receive_json() == {"screen": FT.UPDATING["ko"], "input": False}
            with pytest.raises(WebSocketDisconnect):   # closed: nothing typed is taken
                ws.receive_json()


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


# A raise of the number always works with the one before. What follows holds it for whatever the number is: it reads
# the table above at N = vmhosts.EXCHANGE and at N-1, so a raise fails here until both are true of the code.

UP = "0" * 32 + ".png"   # an upload's name; no such file is stored
ANSWER = {"expect": "Which?"}
SEND_BODY = {"text": "hello", "sessionId": SID}
CHAT_REPORT = {"items": [{"id": "a1", "kind": "assistant", "text": "hi"}]}
# What a release of each number sends in the body of each write (uploads, whose bodies are bytes, aside): the least it
# sends first, then the other shapes. A new field goes under the new number; what an older number has is not edited.
BODIES: dict[int, dict[str, list[dict]]] = {
    1: {
        "POST /api/s/{pid:int}/send": [
            SEND_BODY, {**SEND_BODY, "uploads": [UP], "retry": True, "replace": "", "sendId": "0123456789"}],
        "POST /api/s/{pid:int}/dialog": [{**ANSWER, "key": "1"}, {**ANSWER, "picks": [1]}],
        "POST /api/s/{pid:int}/stop": [{}],
        "POST /api/s/{pid:int}/send-now": [{}],
        "POST /api/read": [{"name": "nobody"}],
        "POST /api/wake": [{"name": "nobody"}, {"name": "nobody", "how": "send"}],
        "POST /api/outbox/{name}": [{"text": "hello", "uploads": [UP]}],
        "POST /api/outbox/{name}/{mid}/cancel": [{}],
        "POST /api/outbox/{name}/{mid}/edit": [{"text": "hello"}, {"text": "hello", "uploads": [UP]}],
        "POST /api/chat/rendered": [CHAT_REPORT],
        "POST /api/chat/open": [{"uuid": SID}],
    },
}
BODIES[2] = {**BODIES[1], "POST /api/s/{pid:int}/dialog": [
    *BODIES[1]["POST /api/s/{pid:int}/dialog"], {**ANSWER, "text": "teal"}, {**ANSWER, "text": "teal", "picks": [1]}]}

# What the asked machine says to a body it has read and understood, with a session that has no pane (nothing is typed)
UNDERSTOOD = {
    "POST /api/s/{pid:int}/send": ("noPane", "fileMissing"),
    "POST /api/s/{pid:int}/dialog": ("noPane",),
    "POST /api/s/{pid:int}/stop": ("noPane",),
    "POST /api/s/{pid:int}/send-now": ("noPane",),
    "POST /api/read": ("no live session with that name",),
    "POST /api/wake": ("awake",),
    "POST /api/outbox/{name}": ("fileMissing",),
    "POST /api/outbox/{name}/{mid}/cancel": ("no such message",),
    "POST /api/outbox/{name}/{mid}/edit": ("no such message", "fileMissing"),
    "POST /api/chat/rendered": ("no chat session is set",),
    "POST /api/chat/open": ("no chat session is set",),
}


def before() -> tuple[str, dict]:
    """The number before this side's: the word its release says, and its table."""
    return str(VM.EXCHANGE - 1), EXCHANGED[VM.EXCHANGE - 1]


def routes_of(table: dict) -> list[tuple[str, str]]:
    return [(e.split()[0], e.split()[1]) for e in sorted(table["chat"])]


def address(route: str) -> str:
    return example(route.replace("{mid}", "m1"))


def views(table: dict) -> dict[tuple[str, str], set[str]]:
    return {(e.split()[0], e.split()[1]): set(e.split()[2:]) for e in table["view params"]}


def test_each_number_is_recorded_with_the_bodies_it_sends():
    assert sorted(EXCHANGED) == sorted(BODIES) == list(range(1, VM.EXCHANGE + 1))
    for number, table in EXCHANGED.items():
        writes = {f"{e.split()[0]} {e.split()[1]}" for e in table["chat"]
                  if "write" in e.split() and not e.split()[1].startswith("/api/upload")}
        assert set(BODIES[number]) == writes, number
        assert {k for b in BODIES[number]["POST /api/s/{pid:int}/send"] for k in b} == table["send keys"], number


def test_a_raise_keeps_everything_the_number_before_had():
    _, old = before()
    new = exchanged()
    assert set(old["headers"]) <= set(new["headers"])
    # a whole entry, so a route that is gone, answers another kind or has another `since` is missed
    for part in ("key alone", "chat", "send keys", "field since"):
        assert old[part] - EXEMPT <= new[part], part
    for asked, params in views(old).items():
        assert params <= views(new)[asked], asked
    # the number before refuses a send key it does not know, so a new one is held back from it
    for key in new["send keys"] - old["send keys"]:
        assert PG.FIELD_SINCE[PG.SEND][key] == VM.EXCHANGE, key


@pytest.mark.parametrize("chat", ["on", ""], ids=["chat", "key-alone"])
def test_every_route_of_the_number_before_is_taken_from_it(tmp_path, monkeypatch, certificate, chat):
    word, old = before()
    configure(tmp_path, monkeypatch, certificate)
    monkeypatch.setenv("SALA_PEER_CHAT", chat)
    app = make_app(tmp_path / "a", [(SID, "words on a")])
    guard = PG.PeerGuard(app, app.routes)
    headers = Headers({**KEYED, "X-Sala-Version": word})
    params = views(old)
    asked = [tuple(e.split()) for e in old["key alone"]] + (routes_of(old) if chat else [])
    for method, route in asked:
        scope = {
            "type": "websocket" if method == "WS" else "http",
            "path": address(route),
            "root_path": "",
            "headers": [],
            "query_string": "&".join(f"{p}=1" for p in params.get((method, route), ())).encode(),
            "client": ("127.0.0.1", 1),
            **({} if method == "WS" else {"method": method}),
        }
        assert guard.refused(scope, headers) is None, (method, route)


def test_every_body_of_the_number_before_is_read(tmp_path, monkeypatch, certificate):
    word, _ = before()
    configure(tmp_path, monkeypatch, certificate)
    app = make_app(tmp_path / "a", [(SID, "words on a")])
    record = tmp_path / "a" / "claude" / "sessions" / f"{os.getpid()}.json"
    row = json.loads(record.read_text())
    del row["tmux"]   # no pane: an understood write stops here, and no tmux is asked
    record.write_text(json.dumps(row))
    app.state.shutting_down.set()
    with TestClient(app, base_url="https://testserver") as peer:
        for name, bodies in BODIES[int(word)].items():
            method, route = name.split()
            for body in bodies:
                r = peer.request(method, address(route), headers={**KEYED, "X-Sala-Version": word}, json=body)
                assert any(said in r.text for said in UNDERSTOOD[name]), (name, body, r.status_code, r.text)
                assert r.headers["x-sala-version"] == word


def test_every_route_and_field_of_the_number_before_is_still_sent_to_it(hostile, here, monkeypatch):
    word, old = before()
    monkeypatch.setenv("SALA_CHAT_SESSION", "ada")   # the chat lives there, so the chat view's routes are forwarded
    monkeypatch.setenv("SALA_CHAT_HOST", "vm-a")

    async def asleep(self, peer, name):
        return True

    monkeypatch.setattr(PR.Collector, "sleeps_at", asleep)
    hostile.version, hostile.strict = word, True
    params = views(old)
    for method, route in routes_of(old):
        if method == "WS":
            continue
        path = address(route)
        asked = {"host": "vm-a", **{p: "1" for p in params.get((method, route), ())}}
        if route == "/api/stream":
            asked["pid"] = str(PID)
        for body in BODIES[int(word)].get(f"{method} {route}", [None if method == "GET" else {}]):
            hostile.got.clear()
            r = here.request(method, path, params=asked, json=body)
            got = [g for g in hostile.got if g[0] == method and g[1].split("?")[0] == path]
            assert got, (method, route, body, r.status_code, r.text)
            assert got[0][2]["x-sala-version"] == word
            assert all(f"{p}=1" in got[0][1] for p in params.get((method, route), ())), got[0][1]
            if body:
                sent = json.loads(got[0][3])
                assert {k: sent.get(k) for k in body} == body, (method, route)


def test_the_one_terminal_of_the_number_before_is_the_exempt_one():
    """What the two sides do with it is above: a line that the VM is being updated. Another terminal has to open."""
    _, old = before()
    assert {e for e in old["chat"] if e.startswith("WS ")} == EXEMPT


def test_send_answers_upload_wake_and_stop_are_held_to_the_number_before():
    """What a VM keeps while it waits for its update: the checks above send and take each at the older number."""
    _, old = before()
    held = {" ".join(e.split()[:2]) for e in old["chat"] - EXEMPT}
    assert {f"POST {r}" for r in ("/api/s/{pid:int}/send", "/api/s/{pid:int}/dialog", "/api/s/{pid:int}/stop",
                                  "/api/upload", "/api/wake")} <= held
