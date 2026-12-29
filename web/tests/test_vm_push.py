"""Phone notifications for sessions on another machine (vmpush.py): the far machine's read, this side's asks and rings.
The far machine is either a fake
server on loopback or a real sala-web app behind the peer key; the push service is test_push's. All values are made
up."""

import asyncio
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import uvicorn
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from sala_web import notify as NF
from sala_web import tmuxio as T
from sala_web import vmpush as VP
from sala_web.app import create_app

from test_push import NAME, PushService, Rig

KEY = "made-up-vm-key"
HEAD = {"X-Sala-Events-Key": KEY}
PEER = "made-up-peer-key"


@pytest.fixture
def service():
    s = PushService()
    yield s
    s.close()


@pytest.fixture
def here(tmp_path, monkeypatch, service):
    """The page's machine: it has a subscription and no reply of its own."""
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
                fake.asked.append((self.path, self.headers.get("X-Sala-Events-Key")))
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


def configure(rig, tmp_path, monkeypatch, **urls):
    (tmp_path / "vm.key").write_text(KEY + "\n")
    doc = {
        "vms": [{"name": n.replace("_", "-"), "url": u, "key_file": str(tmp_path / "vm.key")} for n, u in urls.items()]
    }
    (tmp_path / "vms.json").write_text(json.dumps(doc))
    monkeypatch.setenv(VP.FILE_ENV, str(tmp_path / "vms.json"))


# ── this side ────────────────────────────────────────────────────────────────
def test_a_reply_there_rings_once_and_its_tap_opens_that_session(here):
    assert tick(here, {"vm-a": []}) == []
    event = far_event(here)
    (got,) = tick(here, {"vm-a": [event]})
    assert (got["title"], got["body"], got["tag"]) == ("quay", "New reply", "sala-chat:vm-a:ag1")
    assert got["url"] == "s/ag1?host=vm-a"
    assert tick(here, {"vm-a": [event]}) == []
    assert tick(here, {"vm-a": []}) == []  # an outage
    assert tick(here, {"vm-a": [event]}) == []  # and the same answer after it
    here.notifier = NF.Notifier(here.settings, here.store, here.presence, now=lambda: here.clock, grace=0)  # a restart
    assert tick(here, {"vm-a": [event]}) == []


def test_the_chat_session_there_opens_as_its_chat(here):
    tick(here, {"vm-a": []})
    (got,) = tick(here, {"vm-a": [far_event(here, chat=True)]})
    assert got["url"] == "chat?host=vm-a"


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
    assert set(got) == {"id", "agent", "chat", "kind", "ts", "who"} and got["who"] == "quay-main"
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
        "https://127.0.0.1:1",
        "http://127.0.0.1",
        "http://127.0.0.1:1/x",
        "http://u@127.0.0.1:1",
    ],
)
def test_the_key_goes_to_a_loopback_port_alone(tmp_path, monkeypatch, here, url):
    configure(here, tmp_path, monkeypatch, vm_a=url)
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
        assert good.asked[0] == ("/api/push/events?replies=chat", KEY)
    finally:
        good.close()
        slow.close()


# ── the far side, a real app behind the peer key ─────────────────────────────
@pytest.fixture
def far(tmp_path, monkeypatch, service):
    rig = Rig(tmp_path / "far", monkeypatch, service)
    rig.clock = time.time()
    (tmp_path / "peer-key").write_text(KEY + "\n")
    monkeypatch.delenv("SALA_PEER_KEY_FILE", raising=False)
    monkeypatch.setenv("SALA_PUSH_EVENTS_KEY_FILE", str(tmp_path / "peer-key"))
    rig.app = create_app(rig.settings)
    rig.app.state.shutting_down.set()
    rig.client = TestClient(rig.app)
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
    assert far.client.get("/api/push/events").status_code == 403
    assert far.client.get("/api/push/events", headers={**HEAD, **peer}).status_code == 401
    assert far.client.get("/api/sessions", headers={"X-Sala-Peer-Key": KEY}).status_code == 401
    monkeypatch.setenv("SALA_PEER_KEY_FILE", str(tmp_path / "peer-key"))  # one secret for both opens nothing narrow
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 401
    monkeypatch.delenv("SALA_PEER_KEY_FILE")
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 200
    monkeypatch.delenv("SALA_PUSH_EVENTS_KEY_FILE")
    assert far.client.get("/api/push/events", headers=HEAD).status_code == 401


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
    assert set(event) == {"id", "kind", "agent", "chat", "who", "ts"}
    assert (event["id"], event["agent"], event["who"], event["kind"]) == (message, NAME, NAME, "reply")
    assert far.client.get("/api/push/events", headers=HEAD).json()["events"] == first  # asked again, it still says it
    assert far.client.get("/api/push/events", headers={"X-Sala-Events-Key": "wrong"}).status_code == 401
    assert far.client.get("/api/push/events?replies=every", headers=HEAD).status_code == 400
    assert not (far.settings.state_dir / NF.STATE_FILE).exists()


@contextmanager
def served(app):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < until
            time.sleep(0.02)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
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
    (tmp_path / "vm.key").write_text(KEY)
    with served(far.app) as url:
        events = VP.fetch(VP.VM("vm-a", "127.0.0.1", int(url.rsplit(":", 1)[1]), str(tmp_path / "vm.key")), "chat")
    (got,) = tick(here, {"vm-a": events}, later=5)
    assert (got["title"], got["body"]) == (NAME, "New reply")
    assert got["url"] == f"s/{NAME}?host=vm-a"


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
