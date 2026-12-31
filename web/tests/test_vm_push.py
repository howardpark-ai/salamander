"""Phone notifications for sessions on another machine (vmpush.py): the far machine's read, this side's asks and rings.
The far machine is either a fake
server on loopback or a real sala-web app behind the peer key; the push service is test_push's. All values are made
up."""

import asyncio
import json
import logging
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import uvicorn
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import chatstore as CS
from sala_web import notify as NF
from sala_web import peers as PR
from sala_web import pushwithdraw as PW
from sala_web import tmuxio as T
from sala_web import vmpush as VP
from sala_web.app import create_app
from sala_web.profile import chat_name

from test_peers import _certificate
from test_push import NAME, PushService, Rig

KEY = "made-up-vm-key"
HEAD = {"X-Sala-Peer-Key": KEY}
PEER = "made-up-peer-key"


@pytest.fixture(autouse=True)
def plain_http(monkeypatch):
    """The fake machines here answer plain http on loopback, which is refused outside tests."""
    monkeypatch.setattr(VP, "PLAIN_HTTP", True)


@pytest.fixture
def service():
    s = PushService()
    yield s
    s.close()


@pytest.fixture
def here(tmp_path, monkeypatch, service):
    """The page's machine: it has a subscription and no reply of its own."""
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-a,vm-b")   # the machines whose sessions this page shows
    rig = Rig(tmp_path / "here", monkeypatch, service)
    rig.subscribe()
    return rig


def far_event(rig, key="r-1", **more) -> dict:
    return {
        "id": key,
        "agent": "ag1",
        "chat": False,
        "kind": "reply",
        "who": "quay",
        "name": "quay",
        "ts": int(rig.clock * 1000),
        **more,
    }


def tick(rig, vms, later: float = 1.0) -> list[dict]:
    rig.clock += later
    before = len(rig.service.got)
    rig.notifier.tick([], ("",), vms)
    return [rig.browser.read(body) for _, _, body in rig.service.got[before:]]


class FakeVM:
    def __init__(self, events=(), delay: float = 0.0):
        fake = self
        self.events, self.delay, self.asked, self.release = list(events), delay, [], threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                fake.asked.append((self.path, self.headers.get("X-Sala-Peer-Key")))
                if fake.delay:
                    fake.release.wait(fake.delay)
                body = json.dumps({"events": fake.events}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


def secret(path, text):
    path.write_text(text)
    path.chmod(0o600)


def configure(rig, tmp_path, monkeypatch, **urls):
    vms = []
    for i, (n, u) in enumerate(urls.items()):
        key = tmp_path / f"vm{i}.key"
        secret(key, (f"{KEY}-{i}" if i else KEY) + "\n")
        vms.append({"name": n.replace("_", "-"), "url": u, "key_file": str(key)})
    doc = {"vms": vms}
    (tmp_path / "vms.json").write_text(json.dumps(doc))
    monkeypatch.setenv(VP.FILE_ENV, str(tmp_path / "vms.json"))


# ── this side ────────────────────────────────────────────────────────────────
def test_a_reply_there_rings_once_and_its_tap_opens_that_session(here):
    assert tick(here, {"vm-a": []}) == []
    event = far_event(here)
    (got,) = tick(here, {"vm-a": [event]})
    assert (got["title"], got["body"], got["tag"]) == ("vm-a · quay", "New reply", "sala-chat:vm-a:ag1")
    assert got["url"] == "s/quay%40vm-a"
    assert tick(here, {"vm-a": [event]}) == []
    assert tick(here, {"vm-a": []}) == []  # an outage
    assert tick(here, {"vm-a": [event]}) == []  # and the same answer after it
    here.notifier = NF.Notifier(here.settings, here.store, here.presence, now=lambda: here.clock, grace=0)  # a restart
    assert tick(here, {"vm-a": [event]}) == []


@pytest.mark.parametrize("home, url", [("vm-a", "chat"), ("vm-b", "s/quay%40vm-a"), (None, "s/quay%40vm-a")])
def test_a_chat_session_there_opens_the_chat_only_where_the_page_s_chat_lives(here, monkeypatch, home, url):
    there = home and PR.ChatHome(PR.VM.Peer(home, "127.0.0.1", 1, "k", "p"), "quay", frozenset())
    monkeypatch.setattr(PR, "chat_home", lambda _dir: there)
    tick(here, {"vm-a": []})
    (got,) = tick(here, {"vm-a": [far_event(here, chat=True)]})
    assert got["url"] == url


def test_two_machines_with_the_same_ids_both_ring(here):
    tick(here, {"vm-a": [], "vm-b": []})
    event = far_event(here)
    got = tick(here, {"vm-a": [event], "vm-b": [event]})
    assert sorted(m["tag"] for m in got) == ["sala-chat:vm-a:ag1", "sala-chat:vm-b:ag1"]


def test_what_a_machine_holds_when_it_is_first_configured_is_no_news(here):
    old = far_event(here)
    assert tick(here, {"vm-a": [old]}, later=60) == []


def test_a_reply_made_while_the_machine_could_not_be_reached_rings_when_it_answers(here):
    tick(here, {"vm-a": []})
    here.clock += 30
    event = far_event(here)
    assert tick(here, {"vm-a": []}, later=3600) == []
    assert len(tick(here, {"vm-a": [event]})) == 1


@pytest.mark.parametrize("setting, kind", [({"scheduled": "off"}, "scheduled"), ({"replies": "off"}, "reply")])
def test_this_side_s_settings_decide_what_rings(here, setting, kind):
    tick(here, {"vm-a": []})
    here.set(**setting)
    assert tick(here, {"vm-a": [far_event(here, kind=kind)]}) == []


def test_only_the_listed_fields_are_taken_and_no_text_of_theirs():
    ok = {
        "id": "r-1",
        "agent": "ag1",
        "kind": "reply",
        "ts": 5,
        "who": "quay-main",
        "line": "words of theirs",
        "url": "https://evil.example",
    }
    (got,) = VP.clean({"events": [ok]})
    assert set(got) == {"id", "agent", "chat", "kind", "ts", "urgent", "seen", "who", "name"}
    assert got["who"] == got["name"] == "quay-main"
    (dotted,) = VP.clean({"events": [{**ok, "who": "quay.v2"}]})
    assert (dotted["who"], dotted["name"]) == ("", "quay.v2")    # no title, still an address
    for unusable in ("x" * 129, "a\nb", "\ud800", 7):
        assert VP.clean({"events": [{**ok, "who": unusable}]})[0]["name"] == ""
    bad = [
        {**ok, "id": "a/b"},
        {**ok, "agent": "a?host=x"},
        {**ok, "kind": "yourmove"},
        {**ok, "ts": "5"},
        7,
    ]
    assert VP.clean({"events": bad}) == []
    assert len(VP.clean({"events": [{**ok, "id": f"r-{n}"} for n in range(1000)]})) == VP.MAX_EVENTS
    with pytest.raises(ValueError):
        VP.clean({"events": "x"})


@pytest.mark.parametrize(
    "url",
    [
        "http://192.0.2.5:8000",
        "http://example.com:80",
        "https://127.0.0.1:1",  # no certificate named
        "http://127.0.0.1",
        "http://127.0.0.1:1/x",
        "http://u@127.0.0.1:1",
    ],
)
def test_the_key_goes_to_a_loopback_port_alone(tmp_path, monkeypatch, here, url):
    configure(here, tmp_path, monkeypatch, vm_a=url)
    assert VP.configured() == []


def test_a_plain_http_url_is_refused(tmp_path, monkeypatch, here):
    monkeypatch.setattr(VP, "PLAIN_HTTP", False)
    configure(here, tmp_path, monkeypatch, vm_a="http://127.0.0.1:1")
    assert VP.configured() == []


def test_with_no_machine_configured_nothing_is_asked_or_kept(here, monkeypatch):
    monkeypatch.delenv(VP.FILE_ENV, raising=False)

    async def run():
        return VP.Watch().poll("chat")

    assert asyncio.run(run()) == {}
    tick(here, {})
    assert "vms" not in json.loads(here.notifier.path.read_text())


def test_a_slow_machine_and_a_dead_one_hold_nothing_back(tmp_path, monkeypatch, here):
    good, slow = FakeVM([far_event(here)]), FakeVM(delay=30)
    try:
        configure(here, tmp_path, monkeypatch, vm_slow=slow.url, vm_dead="http://127.0.0.1:1", vm_good=good.url)

        async def run():
            watch = VP.Watch()
            began = time.monotonic()
            watch.poll("chat")
            assert time.monotonic() - began < 0.5  # a poll starts the asks and waits for none
            got = {}
            while not got.get("vm-good"):
                assert time.monotonic() - began < 4
                await asyncio.sleep(0.05)
                got = watch.poll("mine")
            assert got["vm-slow"] == [] and got["vm-dead"] == []
            assert len(slow.asked) == 1  # no second ask while one is out
            watch.stop()
            slow.release.set()
            return got

        got = asyncio.run(run())
        assert [e["id"] for e in got["vm-good"]] == ["r-1"]
        assert good.asked[0] == ("/api/push/events?replies=chat", f"{KEY}-2")
    finally:
        good.close()
        slow.close()


# ── the far side, a real app behind the peer key ─────────────────────────────
@pytest.fixture
def far(tmp_path, monkeypatch, service):
    with monkeypatch.context() as own:     # its own sala state, as another machine has: `here` reads none of it
        own.setenv("SALA_WEB_SALA_STATE", str(tmp_path / "far-sala-state"))
        rig = Rig(tmp_path / "far", monkeypatch, service)
    rig.clock = time.time()
    secret(tmp_path / "peer-key", KEY + "\n")
    monkeypatch.delenv("SALA_PEER_KEY_FILE", raising=False)
    monkeypatch.setenv("SALA_PUSH_EVENTS_KEY_FILE", str(tmp_path / "peer-key"))
    rig.app = create_app(rig.settings)
    rig.app.state.shutting_down.set()
    rig.client = TestClient(rig.app, client=("127.0.0.1", 1))
    monkeypatch.setattr(VP.TW, "check", lambda name: ("", "not a throwaway"))   # no test runs the script
    return rig


def test_words_sent_with_the_peer_key_are_typed_as_the_owner_s_own(far, tmp_path, monkeypatch):
    """A turn there is the owner's when the line holds what was typed and no mark of sala's: a send pastes the words as
    they are."""
    pasted = []

    async def pane_pid(*a):
        return os.getpid()

    async def capture(*a):
        return ""

    async def paste(settings, pane, text):
        pasted.append(text)
        raise T.TmuxError("stop here")

    for name, fake in (("pane_pid", pane_pid), ("capture", capture), ("paste", paste)):
        monkeypatch.setattr(T, name, fake)
    monkeypatch.setattr(T, "input_box", lambda captured: ("empty", ""))
    (tmp_path / "send-key").write_text(PEER)
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "send-key"))
    monkeypatch.setenv("SALA_PEER_SEND", "on")
    far.client.post(
        f"/api/s/{os.getpid()}/send",
        headers={"X-Sala-Peer-Key": PEER},
        json={"text": "is it done?", "sessionId": "11111111-2222-3333-4444-555555555555"},
    )
    assert pasted == ["is it done?"]


def every_request(app):
    for route in app.routes:
        path = re.sub(r"\{[^}]*:int\}", "1", getattr(route, "path", ""))
        path = re.sub(r"\{[^}]*\}", "x", path)
        for method in sorted(getattr(route, "methods", None) or {"GET", "POST"}):
            yield method, path or "/"


def test_the_events_key_opens_the_one_read_and_refuses_every_other_route(far, tmp_path, monkeypatch):
    """A machine set up for notifications alone, and one with typing on for its peers: neither is opened further."""
    for send in ("", "on"):
        monkeypatch.setenv("SALA_PEER_SEND", send)
        asked = [r for r in every_request(far.app) if r != ("GET", "/api/push/events")]
        assert len(asked) > 100
        for method, path in asked:
            got = far.client.request(method, path, headers=HEAD)
            assert got.status_code == 403 and not got.content, (method, path, got.status_code)
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 200
    with pytest.raises(WebSocketDisconnect):
        with far.client.websocket_connect("/ws", headers=HEAD):
            pass


def test_the_peer_key_and_no_key_do_not_open_the_read_and_unsetting_switches_it_off(far, tmp_path, monkeypatch):
    peer = {"X-Sala-Peer-Key": PEER}
    (tmp_path / "send-key").write_text(PEER)
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "send-key"))
    assert far.client.get("/api/push/events", headers=peer).status_code == 403
    got = far.client.get("/api/push/events")
    assert got.status_code == 404 and not got.content
    both = [("X-Sala-Peer-Key", KEY), ("X-Sala-Peer-Key", PEER)]
    assert far.client.get("/api/push/events", headers=both).status_code == 401
    assert far.client.get("/api/sessions", headers=HEAD).status_code == 403
    assert far.client.get("/api/sessions", headers=peer).status_code == 200
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "peer-key"))  # one secret for both opens nothing narrow
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 403  # it is the peer key there
    monkeypatch.delenv("SALA_PEER_KEY_FILE")
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 200
    monkeypatch.delenv("SALA_PUSH_EVENTS_KEY_FILE")
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 401


@pytest.mark.parametrize("env", ["SALA_PEER_KEY_FILE", "SALA_PEER_KEY_FILE_2", "SALA_PEER_READ_KEY_FILE"],
                         ids=["first-peer-key", "second-peer-key", "read-only-key"])
def test_the_events_key_is_no_peer_key(far, tmp_path, monkeypatch, env):
    for name, text in (("events.key", KEY), ("peer.key", PEER)):
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o600)
    monkeypatch.setenv("SALA_PUSH_EVENTS_KEY_FILE", str(tmp_path / "events.key"))
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "peer.key"))
    ask = TestClient(far.app, client=("127.0.0.1", 1)).get
    assert ask("/api/push/events", headers={"X-Sala-Peer-Key": KEY}).status_code == 200
    monkeypatch.setenv(env, str(tmp_path / "events.key"))
    assert ask("/api/push/events", headers={"X-Sala-Peer-Key": KEY}).status_code == 403  # it is that peer key there


def test_the_events_key_is_served_to_this_machine_alone_and_logged_once(far, tmp_path, monkeypatch, caplog):
    secret(tmp_path / "events.key", KEY)
    monkeypatch.setenv("SALA_PUSH_EVENTS_KEY_FILE", str(tmp_path / "events.key"))
    key = {"X-Sala-Peer-Key": KEY}
    near = TestClient(far.app, client=("127.0.0.1", 1))
    away = TestClient(far.app, client=("192.0.2.7", 1))
    monkeypatch.delenv("SALA_PEER_LOCAL_ONLY", raising=False)
    assert away.get("/api/push/events", headers=key).status_code == 403
    with caplog.at_level("INFO", logger="sala_web.peer_guard"):
        assert [near.get("/api/push/events", headers=key).status_code for _ in range(3)] == [200] * 3
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("peer accepted")]
    assert len(lines) == 1 and "SALA_PUSH_EVENTS_KEY_FILE" in lines[0] and KEY not in lines[0]


def test_the_far_read_says_that_a_reply_came_and_none_of_its_words(far):
    far.delivered("please look")
    far.reply("I looked at it.")
    assert far.client.get("/api/push/events", headers=HEAD).json() == {"events": []}
    far.clock = time.time()
    far.typed("is it done?")
    message = far.reply("[answer] It is done.\n\nMore text that no notification shows.")
    far.hooks_passed()
    first = far.client.get("/api/push/events", headers=HEAD).json()["events"]
    (event,) = first
    assert set(event) == {"id", "kind", "agent", "chat", "who", "ts", "urgent", "seen"}
    assert (event["id"], event["agent"], event["who"], event["kind"]) == (message, NAME, NAME, "reply")
    assert far.client.get("/api/push/events", headers=HEAD).json()["events"] == first  # asked again, it still says it
    assert far.client.get("/api/push/events", headers={"X-Sala-Peer-Key": "wrong"}).status_code == 401
    assert far.client.get("/api/push/events?replies=every", headers=HEAD).status_code == 400
    assert not (far.settings.state_dir / NF.STATE_FILE).exists()


@contextmanager
def served(app, **tls):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off", **tls))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < until
            time.sleep(0.02)
        yield f"http{'s' if tls else ''}://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(10)


def test_a_reply_on_a_real_far_app_is_fetched_and_rings_here(tmp_path, far, here):
    here.clock = time.time()
    tick(here, {"vm-a": []})
    far.clock = here.clock + 2
    far.typed("is it done?")
    far.reply("[answer] It is done.")
    far.hooks_passed()
    secret(tmp_path / "vm.key", KEY)
    with served(far.app) as url:
        events = VP.fetch(VP.VM("vm-a", "127.0.0.1", int(url.rsplit(":", 1)[1]), str(tmp_path / "vm.key")), "chat")
    (got,) = tick(here, {"vm-a": events}, later=5)
    assert (got["title"], got["body"]) == (f"vm-a · {NAME}", "New reply")
    assert got["url"] == f"s/{NAME}%40vm-a"


def behind_the_member_door(app, seen):
    """A member's web server (contrib/member/Caddyfile). A request with the peer key's header goes to sala-web's unix
    socket with the address it came from, whatever the request said it was.
    Any other is first asked of /api/tty-auth."""

    async def door(scope, receive, send):
        headers = dict(scope.get("headers", []))
        seen.append(scope.get("path"))
        if b"x-sala-peer-key" not in headers:
            answered = []

            async def keep(message):
                answered.append(message)

            ask = {**scope, "method": "GET", "path": "/api/tty-auth", "raw_path": b"/api/tty-auth", "query_string": b""}
            await app(ask, receive, keep)
            if answered[0]["status"] != 204:
                for message in answered:
                    await send(message)
                return
        source = scope["client"][0].encode()
        kept = [(k, v) for k, v in scope["headers"] if k != b"x-sala-peer-from"]
        await app({**scope, "headers": [*kept, (b"x-sala-peer-from", source)], "client": None}, receive, send)

    return door


def test_the_events_key_elsewhere_is_refused_as_a_request_without_it_is(far, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.com")
    door = TestClient(behind_the_member_door(far.app, []), client=("127.0.0.1", 1))
    asked = [r for r in every_request(far.app) if r != ("GET", "/api/push/events")]
    asked += [(m, "/api/push/events") for m in ("HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")]
    others = ("/", "/tty", "/static/app.js", "/nothing", "/api/push/events/", "/api/push/events/x")
    asked += [("GET", p) for p in others]
    for method, path in asked:
        without = door.request(method, path, follow_redirects=False)
        with_it = door.request(method, path, headers=HEAD, follow_redirects=False)
        assert (without.status_code, with_it.status_code) == (403, 403), (method, path)
        assert not with_it.content, (method, path)
    assert door.get("/api/push/events", headers=HEAD).status_code == 200


@pytest.mark.parametrize(
    "source", ["192.0.2.7", "198.51.100.9", "2001:db8::5"], ids=["outside", "another-vm", "outside-v6"]
)
def test_the_events_key_is_refused_without_the_forward_whatever_the_request_says(far, source):
    forged = {
        "X-Sala-Peer-From": "127.0.0.1",
        "X-Forwarded-For": "127.0.0.1",
        "X-Real-IP": "127.0.0.1",
        "Forwarded": "for=127.0.0.1",
    }
    door = behind_the_member_door(far.app, [])
    away = TestClient(door, client=(source, 1))
    for extra in ({}, forged):
        got = away.get("/api/push/events", headers={**HEAD, **extra})
        assert (got.status_code, got.content) == (403, b""), extra
    assert TestClient(door, client=("127.0.0.1", 1)).get("/api/push/events", headers=HEAD).status_code == 200
    # straight at a network listener, with the source forged
    straight = TestClient(far.app, client=(source, 1))
    assert straight.get("/api/push/events", headers={**HEAD, **forged}).status_code == 403


def test_on_a_unix_socket_with_no_source_said_the_events_key_is_refused(far):
    """A listener in front that says no source address cannot tell the forward from anyone else."""
    bare = TestClient(far.app, client=None)
    assert bare.get("/api/push/events", headers=HEAD).status_code == 403
    said = {**HEAD, "X-Sala-Peer-From": "127.0.0.1"}
    assert bare.get("/api/push/events", headers=said).status_code == 200


def test_the_member_web_server_overwrites_the_source_address_of_a_keyed_request():
    text = (Path(__file__).resolve().parents[2] / "contrib" / "member" / "Caddyfile").read_text()
    peer = text[text.index("@peer header X-Sala-Peer-Key") : text.index("# <<< peer <<<")]
    assert "header_up X-Sala-Peer-From {remote_host}" in peer


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o602], ids=oct)
def test_an_events_key_file_open_to_another_account_is_not_served(far, tmp_path, mode):
    near = TestClient(far.app, client=("127.0.0.1", 1))
    (tmp_path / "peer-key").chmod(mode)
    assert near.get("/api/push/events", headers=HEAD).status_code == 401
    (tmp_path / "peer-key").chmod(0o400)
    assert near.get("/api/push/events", headers=HEAD).status_code == 200


@pytest.mark.parametrize("end", ["removed", "emptied"])
def test_removing_the_secret_on_a_machine_ends_it_there(far, tmp_path, end):
    near = TestClient(far.app, client=("127.0.0.1", 1))
    assert near.get("/api/push/events", headers=HEAD).status_code == 200
    if end == "removed":
        (tmp_path / "peer-key").unlink()
    else:
        (tmp_path / "peer-key").write_text("")
    assert near.get("/api/push/events", headers=HEAD).status_code == 401


@pytest.mark.parametrize("end", ["entry", "key-file", "open-to-others"])
def test_one_machine_is_ended_alone_on_the_page_server(tmp_path, monkeypatch, here, end):
    fakes = [FakeVM(), FakeVM()]
    try:
        configure(here, tmp_path, monkeypatch, vm_a=fakes[0].url, vm_b=fakes[1].url)
        if end == "entry":
            doc = json.loads((tmp_path / "vms.json").read_text())
            (tmp_path / "vms.json").write_text(json.dumps({"vms": doc["vms"][1:]}))
        elif end == "key-file":
            (tmp_path / "vm0.key").unlink()
        else:
            (tmp_path / "vm0.key").chmod(0o644)

        async def run():
            watch = VP.Watch()
            watch.poll("chat")
            await asyncio.gather(*watch._tasks.values())
            return sorted(watch._tasks)

        assert asyncio.run(run()) == ["vm-b"]
        assert fakes[0].asked == [] and len(fakes[1].asked) == 1
    finally:
        for fake in fakes:
            fake.close()


@pytest.mark.parametrize("pinned", [True, False], ids=["its-certificate", "another-certificate"])
def test_the_read_crosses_a_member_s_https_door_to_its_pinned_certificate_alone(
    tmp_path, monkeypatch, far, here, pinned
):
    for name in ("door", "other"):
        _certificate(tmp_path / f"{name}.crt", tmp_path / f"{name}.pem")
    secret(tmp_path / "vm.key", KEY)
    far.typed("is it done?")
    far.reply("[answer] It is done.")
    far.hooks_passed()
    seen: list = []
    tls = {"ssl_certfile": str(tmp_path / "door.crt"), "ssl_keyfile": str(tmp_path / "door.pem")}
    with served(behind_the_member_door(far.app, seen), **tls) as url:
        cert = str(tmp_path / ("door.crt" if pinned else "other.crt"))
        doc = {"vms": [{"name": "vm-a", "url": url, "key_file": str(tmp_path / "vm.key"), "cert_file": cert}]}
        (tmp_path / "vms.json").write_text(json.dumps(doc))
        monkeypatch.setenv(VP.FILE_ENV, str(tmp_path / "vms.json"))
        (vm,) = VP.configured()
        if pinned:
            assert [e["kind"] for e in VP.fetch(vm, "chat")] == ["reply"]
        else:
            with pytest.raises(ValueError, match="certificate"):
                VP.fetch(vm, "chat")
    assert seen == (["/api/push/events"] if pinned else [])   # nothing is sent to another certificate


def test_an_urgent_message_of_the_chat_there_reaches_the_push_service_once(tmp_path, far, here, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    there = PR.ChatHome(PR.VM.Peer("vm-a", "127.0.0.1", 1, "k", "p"), NAME, frozenset())
    monkeypatch.setattr(PR, "chat_home", lambda _dir: there)
    here.clock = time.time()
    tick(here, {"vm-a": []})
    CS.write_send(far.settings.sala_state_dir, NAME, "The pier gate will not close.", send="urgent",
                  reason="writes fail", owner="Rowan", ts_ms=int((here.clock + 2) * 1000))
    secret(tmp_path / "vm.key", KEY)
    with served(far.app) as url:
        vm = VP.VM("vm-a", "127.0.0.1", int(url.rsplit(":", 1)[1]), str(tmp_path / "vm.key"))
        events = VP.fetch(vm, "chat")
        assert events[0]["urgent"] and not events[0]["seen"]
        (got,) = tick(here, {"vm-a": events}, later=5)
        assert tick(here, {"vm-a": VP.fetch(vm, "chat")}, later=60) == []
    assert (got["body"], got["url"].partition("#")[0]) == ("New reply", "chat")
    assert "pier gate" not in caplog.text and "writes fail" not in caplog.text


def move(src, dst):
    """What `sala move` carries, as far as a reply goes: the conversation, the chat store and the registry's row, ids
    and times unchanged. The source has no live session after it."""
    shutil.copytree(src.settings.sala_state_dir, dst.settings.sala_state_dir, dirs_exist_ok=True)
    if src.transcript.exists():
        shutil.copy2(src.transcript, dst.transcript)
    (src.settings.sala_state_dir / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {}}))


@pytest.mark.parametrize("to_there", [True, False], ids=["from-here", "from-there"])
def test_a_reply_that_rang_does_not_ring_again_after_its_session_moves(tmp_path, far, here, monkeypatch, to_there):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    here.clock = time.time()
    src, dst = (here, far) if to_there else (far, here)
    registry = dst.settings.sala_state_dir / "sessions.json"
    row = registry.read_text()
    registry.write_text(json.dumps({"schema": 1, "sessions": {}}))
    tick(here, {"vm-a": []})
    CS.write_send(src.settings.sala_state_dir, NAME, "The pier gate will not close.", send="urgent",
                  reason="writes fail", owner="Rowan", ts_ms=int((here.clock + 2) * 1000))
    secret(tmp_path / "vm.key", KEY)
    with served(far.app) as url:
        vm = VP.VM("vm-a", "127.0.0.1", int(url.rsplit(":", 1)[1]), str(tmp_path / "vm.key"))
        assert len(tick(here, {"vm-a": VP.fetch(vm, "chat")}, later=5)) == 1
        move(src, dst)
        assert registry.read_text() == row     # the session is live where it moved to
        assert tick(here, {"vm-a": VP.fetch(vm, "chat")}, later=60) == []


def test_a_reply_there_under_an_id_rung_here_at_another_time_still_rings(here):
    """Two chat stores of one name count their ids alike."""
    tick(here, {"vm-a": []})
    (here.settings.state_dir / NF.STATE_FILE).write_text(json.dumps(
        {"since": here.clock - 60, "done": {"r-1": here.clock - 30}, "held": [], "vms": {"vm-a": here.clock - 60}}))
    assert len(tick(here, {"vm-a": [far_event(here)]})) == 1


@pytest.mark.parametrize(
    "name", ["w<i>ww.evil.example", "www.evil.example", "https://evil.example", "a\u202eb", "x" * 65, 7]
)
def test_a_name_that_could_read_as_an_address_is_no_title(here, name):
    tick(here, {"vm-a": []})
    (event,) = VP.clean({"events": [far_event(here, who=name)]})
    assert event["who"] == ""
    (got,) = tick(here, {"vm-a": [event]})
    assert got["title"] == "vm-a"


def test_one_answer_cannot_send_many_pushes_and_the_rest_ring_later(here):
    tick(here, {"vm-a": [], "vm-b": []})
    flood = [far_event(here, f"r-{n}", agent=f"ag{n}") for n in range(VP.MAX_EVENTS)]
    got = tick(here, {"vm-a": flood, "vm-b": [far_event(here)]})
    assert len(got) == NF.VM_RINGS + 1  # the other machine's still rings
    assert tick(here, {"vm-a": flood}) == []
    assert len(tick(here, {"vm-a": flood}, later=NF.VM_WINDOW_S)) == NF.VM_RINGS


def test_one_session_there_rings_once_in_a_while(here):
    tick(here, {"vm-a": []})
    many = [far_event(here, f"r-{n}") for n in range(50)]
    assert len(tick(here, {"vm-a": many})) == 1
    later = far_event(here, "r-next")
    later["ts"] += 2000
    assert tick(here, {"vm-a": [later]}) == []
    assert len(tick(here, {"vm-a": [later]}, later=NF.VM_SESSION_GAP_S)) == 1


def test_a_machine_cannot_fill_what_quiet_hours_keep(here):
    tick(here, {"vm-a": []})
    here.set(quiet="00:00-23:59")
    for n in range(10):
        tick(here, {"vm-a": [far_event(here, f"r-{n}-{i}", agent=f"ag{n}-{i}") for i in range(5)]}, later=61)
    assert len(json.loads(here.notifier.path.read_text())["held"]) == NF.VM_HELD


def test_a_reply_timed_far_ahead_is_refused_and_not_saved(here):
    tick(here, {"vm-a": []})
    event = far_event(here)
    event["ts"] += 10**10
    assert tick(here, {"vm-a": [event]}) == []
    assert not [k for k in json.loads(here.notifier.path.read_text())["done"] if k.startswith("vm:")]


@pytest.mark.parametrize("said", [NAME, "Harbour", "vm-b"], ids=["a-session-here", "the-chat", "another-machine"])
def test_a_title_from_another_machine_always_opens_with_its_name_here(here, monkeypatch, said):
    """A machine chooses its sessions' names: one like a session here, the chat or another machine passes for none."""
    monkeypatch.setenv("SALA_CHAT_NAME", "Harbour")
    assert chat_name(here.settings.sala_state_dir / "sessions.json") == "Harbour"
    tick(here, {"vm-a": []})
    (got,) = tick(here, {"vm-a": [far_event(here, who=said, name=said)]})
    assert got["title"] == f"vm-a · {said}"


def test_a_machine_whose_sessions_the_page_does_not_show_opens_the_overview(here, monkeypatch):
    monkeypatch.setenv("SALA_VM_CHAT_HOSTS", "vm-b")
    tick(here, {"vm-a": []})
    (got,) = tick(here, {"vm-a": [far_event(here)]})
    assert got["url"] == "overview"


@pytest.mark.parametrize("setting, kind", [("SALA_PUSH_REPLIES", "reply"), ("SALA_PUSH_SCHEDULED", "scheduled")])
def test_what_is_switched_off_grows_the_state_no_faster_than_what_rings(here, monkeypatch, setting, kind):
    monkeypatch.setenv(setting, "off")
    tick(here, {"vm-a": []})
    for n in range(20):
        flood = [far_event(here, key=f"r-{n}-{i}", agent=f"ag{n}-{i}", kind=kind) for i in range(VP.MAX_EVENTS)]
        assert tick(here, {"vm-a": flood}) == []
    done = json.loads(here.notifier.path.read_text())["done"]
    assert len([k for k in done if k.startswith("vm:")]) <= NF.VM_RINGS


def test_flooding_machines_do_not_push_out_what_quiet_hours_hold_of_this_one(here, monkeypatch):
    monkeypatch.setattr(NF, "in_quiet", lambda *_: True)
    machines = [f"vm-{n}" for n in range(VP.MAX_VMS)]
    tick(here, {m: [] for m in machines})
    state = json.loads(here.notifier.path.read_text())
    mine = [{"kind": "reply", "key": f"k{i}", "tag": f"sala-chat:mine-{i}", "url": "chat", "who": "w", "line": "l"}
            for i in range(20)]
    here.notifier.path.write_text(json.dumps({**state, "held": mine}))
    for n in range(4):
        tick(here, {m: [far_event(here, key=f"{m}-{n}-{i}", agent=f"{m}-{n}-{i}") for i in range(NF.VM_RINGS)]
                    for m in machines}, later=NF.VM_WINDOW_S + 1)
    held = json.loads(here.notifier.path.read_text())["held"]
    assert [h["tag"] for h in held if "vm" not in h] == [h["tag"] for h in mine]
    assert len(held) == NF.HELD_MAX


def mine_event(n: int) -> dict:
    return {"kind": "reply", "key": f"k{n}", "tag": f"sala-chat:mine-{n}", "url": "s/id-1", "who": f"mine-{n}",
            "line": "words of mine"}


def vm_event(here, machine: str = "vm-a", **more) -> dict:
    """One reply of `machine`, as the notifier makes it."""
    state = {"since": here.clock - 60, "done": {}, "vms": {machine: here.clock - 60}}
    prefs = NF.Prefs(yourmove=False, replies="chat", scheduled=True, preview="line", quiet=None)
    (event,) = here.notifier._vm_events(state, {machine: [far_event(here, **more)]}, prefs)
    return event


def test_with_preview_kind_the_title_is_the_machine_and_no_session_name_is_sent(here, monkeypatch):
    monkeypatch.setenv("SALA_PUSH_PREVIEW", "kind")
    tick(here, {"vm-a": []})
    (got,) = tick(here, {"vm-a": [far_event(here)]})
    assert (got["title"], got["url"]) == ("vm-a", "overview")
    assert "quay" not in json.dumps(got)


def test_with_preview_kind_the_chat_there_still_opens_as_the_chat(here):
    event = {**vm_event(here), "url": "chat"}
    got = NF.render([event], "kind", "en")
    assert (got["title"], got["url"]) == ("vm-a", "chat")
    mine = NF.render([mine_event(1)], "kind", "en")
    assert (mine["title"], mine["url"]) == ("sala", "s/id-1")    # this machine's own are as before


@pytest.mark.parametrize("preview", ["line", "kind"])
def test_the_one_notice_for_many_names_every_machine_in_its_title(here, preview):
    events = [mine_event(1), vm_event(here, "vm-b"), vm_event(here), vm_event(here, key="r-2", agent="ag2")]
    got = NF.render(events, preview, "en", combined=True)
    assert got["title"] == f"{NF.WORDS['en']['many'].format(n=4)} · vm-a, vm-b"
    mine = NF.render([mine_event(1), mine_event(2)], preview, "en", combined=True)
    assert mine["title"] == NF.WORDS["en"]["many"].format(n=2)


def test_another_machine_s_lines_do_not_crowd_this_one_s_out_of_the_summary(here):
    theirs = [vm_event(here, key=f"r-{n}", agent=f"ag{n}") for n in range(NF.LINES_SHOWN)]
    lines = NF.render([*theirs, mine_event(1), mine_event(2)], "line", "en", combined=True)["body"].split("\n")
    assert [line.split(":")[0] for line in lines[:3]] == ["mine-1", "mine-2", "vm-a · quay"]
    assert len(lines) == NF.LINES_SHOWN + 1 and lines[-1] == "…"


def test_another_machine_s_notices_take_no_slot_and_no_place_among_those_out(here):
    state = {}
    mine = [PW.note_shown(state, "sala-item:1", [{"kind": "yourmove", "key": "1"}], 0.0, 60.0)]
    theirs = [PW.note_shown(state, f"sala-chat:vm-a:ag{n}", [vm_event(here)], 1.0, 60.0) for n in range(200)]
    assert set(theirs) == {None} and list(state["shown"]) == ["sala-item:1"]
    for n in (2, 3, 4):
        mine.append(PW.note_shown(state, f"sala-item:{n}", [{"kind": "yourmove", "key": str(n)}], 2.0, 60.0))
    assert sorted(mine) == list(range(PW.SLOTS))


def test_a_summary_of_theirs_alone_replaces_the_record_of_the_one_before_it(here):
    state = {}
    PW.note_shown(state, "sala-quiet", [{"kind": "yourmove", "key": "1"}], 0.0, 60.0)
    PW.note_shown(state, "sala-quiet", [vm_event(here), vm_event(here, "vm-b")], 1.0, 60.0)
    assert state["shown"] == {}    # else handling item 1 would close the notice that now holds theirs
    PW.note_shown(state, "sala-quiet", [{"kind": "yourmove", "key": "1"}, vm_event(here)], 2.0, 60.0)
    assert list(state["shown"]) == ["sala-quiet"]


def test_an_entry_that_is_no_machine_is_said_once_without_its_values(tmp_path, monkeypatch, caplog):
    good = {"name": "vm-a", "url": "http://127.0.0.1:1", "key_file": "/k/a"}
    bad = {"name": "vm-b", "url": "http://192.0.2.9:1", "key_file": "/k/secret-name"}
    path = tmp_path / "vms.json"
    path.write_text(json.dumps({"vms": [good, bad, 7]}))
    monkeypatch.setenv(VP.FILE_ENV, str(path))
    with caplog.at_level("WARNING", logger="sala_web.vmpush"):
        assert [v.label for v in VP.configured() + VP.configured()] == ["vm-a", "vm-a"]
    (line,) = [r.getMessage() for r in caplog.records]
    assert "2, 3" in line and not any(word in line for word in ("vm-b", "192.0.2.9", "secret-name"))


def test_one_machine_s_secret_is_never_sent_to_another_and_with_none_nothing_is_asked(tmp_path, monkeypatch, here):
    fake = FakeVM()
    try:
        secret(tmp_path / "shared.key", KEY)
        (tmp_path / "vms.json").write_text(json.dumps({"vms": [
            {"name": name, "url": fake.url, "key_file": str(tmp_path / file)}
            for name, file in (("vm-a", "shared.key"), ("vm-b", "shared.key"), ("vm-c", "missing.key"))]}))
        monkeypatch.setenv(VP.FILE_ENV, str(tmp_path / "vms.json"))

        async def run():
            return VP.Watch().poll("chat")

        assert asyncio.run(run()) == {} and fake.asked == []
    finally:
        fake.close()


def test_with_no_secret_there_the_read_answers_nothing(far, monkeypatch):
    monkeypatch.delenv("SALA_PUSH_EVENTS_KEY_FILE")
    for headers, status in (({}, 404), (HEAD, 401)):
        got = far.client.get("/api/push/events", headers=headers)
        assert (got.status_code, got.content) == (status, b"")


def test_a_reply_already_opened_there_rings_no_phone(here):
    tick(here, {"vm-a": []})
    assert tick(here, {"vm-a": [far_event(here, seen=True)]}) == []
    assert tick(here, {"vm-a": [far_event(here)]}) == []


def test_the_far_read_marks_an_opened_reply_and_lists_no_throwaway(far, monkeypatch):
    far.clock = time.time()
    far.typed("is it done?")
    far.reply("[answer] It is done.")
    far.hooks_passed()
    reader = VP.Reader(far.settings, opened_upto=lambda name, agent_id: 1 << 52)
    assert [e["seen"] for e in reader.events("chat")] == [True]
    monkeypatch.setattr(VP.TW, "check", lambda name: ("row-1", ""))
    assert VP.Reader(far.settings).events("chat") == []
