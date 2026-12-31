"""GET /api/stream (routes_stream.py): the one stream a chat screen reads in place of its timers.

Held, on the app served on a loopback port with no tmux (the pane, the login card's script and the board are stand-ins):
  - every watched topic is said once at the open and once per change of its source, and nothing is said when nothing changed;
  - no stream, no read;
  - the server does not end a stream that the page holds;
  - a `changed` carries the answer of the route the topic stands for, under that route's guard: the owner's topics, a card's switch, the
    sign-in, the key door's proxy key; one stream's answer does not reach another, and a render through the view door gets none;
  - before a notification goes, the owner's open stream is asked whether its page is visible: a page that answers gets none, one that does
    not answer gets it, and a page that said it is hidden is not asked."""

from __future__ import annotations

import base64
import gzip
import http.client
import json
import os
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from conftest import SID, transcript_line
from sala_web import chatpage as CP
from sala_web import chatrendered as RN
from sala_web import chatstore as CS
from sala_web import chatsuperseded as SUP
from sala_web import emergency as EM
from sala_web import livehub as LH
from sala_web import notify as NF
from sala_web import routes_logincard as RL
from sala_web import routes_stream as RS
from sala_web import sessions as S
from sala_web import shelllink as SL
from sala_web import tmuxio as T
from sala_web import transcript as TR
from sala_web.app import create_app
from sala_web.config import Settings
from test_push import Browser, PushService, item

FIX = Path(__file__).parent / "fixtures"
EMPTY_PANE = (FIX / "capture-empty.txt").read_text()
DIALOG_PANE = (FIX / "capture-dialog.txt").read_text()
ALL = "rows,chat,board,config,push,dialog,logincard,usagecard"
OWNER, OTHER = "owner@example.test", "trial@example.test"
HEADER = "X-Test-Identity"
FAST = 8.0     # the hub's clock: its periods (10 s to 60 s) pass in seconds


class Stream:
    """The events of one stream, read in a thread: [(name, data)], and the last `id:` seen."""

    def __init__(self, url: str, path: str, headers: dict | None = None):
        self.events: list[tuple[str, object]] = []
        self.last_id = ""
        self.ended = threading.Event()
        self.conn = http.client.HTTPConnection(urlsplit(url).netloc, timeout=30)
        self.conn.request("GET", path, headers=headers or {})
        self.resp = self.conn.getresponse()
        self.status = self.resp.status
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        name = None
        try:
            for raw in self.resp:
                line = raw.decode().rstrip("\r\n")
                if line.startswith("id: "):
                    self.last_id = line[4:]
                elif line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: ") and name:
                    self.events.append((name, json.loads(line[6:])))
                    name = None
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            pass
        finally:
            self.ended.set()

    def topics(self, start: int = 0) -> list[str]:
        return [d["topic"] for n, d in self.events[start:] if n == "changed"]

    def names(self, start: int = 0) -> list[str]:
        return [n for n, _ in self.events[start:]]

    def mark(self) -> int:
        return len(self.events)

    def wait(self, pred, timeout: float = 15.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if pred(self):
                return True
            time.sleep(0.02)
        return False

    def close(self):
        try:
            if self.conn.sock:
                self.conn.sock.shutdown(socket.SHUT_RDWR)
            self.conn.close()
        except OSError:
            pass
        self.thread.join(timeout=5)


class Live:
    def __init__(self, tmp_path, monkeypatch):
        for k in ("SALA_OWNER_EMAILS", "SALA_OWNER_IDENTITY_HEADER", "SALA_ACCOUNT_SOURCE", "SALA_REQUIRE_SIGNIN"):
            monkeypatch.delenv(k, raising=False)
        self.config = tmp_path / "config"
        self.config.write_text("")
        monkeypatch.setenv("SALA_CONFIG", str(self.config))
        monkeypatch.setenv("SALA_CHAT_SESSION", "me")
        monkeypatch.setenv("SALA_LOGIN_CARD", "on")
        monkeypatch.setenv("SALA_USAGE_CARD", "on")
        monkeypatch.setattr(S, "live_tmux_names", lambda: {})
        claude = tmp_path / "claude"
        (claude / "sessions").mkdir(parents=True)
        project = claude / "projects" / TR.project_slug("/tmp")
        project.mkdir(parents=True)
        self.transcript = project / f"{SID}.jsonl"
        self.transcript.write_text(transcript_line("user", [{"type": "text", "text": "Please check the demo build."}], "u-1", human=True)
                                   + transcript_line("assistant", [{"type": "text", "text": "The demo build passed."}], "a-1", model="claude-opus-5-5"))
        pid = self.pid = os.getpid()
        self.registry = claude / "sessions" / f"{pid}.json"
        self.record = {"pid": pid, "sessionId": SID, "cwd": "/tmp", "name": "me", "status": "idle", "tmux": "me:@0.%7", "procStart": S.proc_start(pid)}
        self.registry.write_text(json.dumps(self.record))
        self.screen = EMPTY_PANE
        self.card = {"card": None}
        self.board = {"items": [], "note": "one"}
        self.reads = {"board": 0, "logincard": 0}

        async def pane_pid(_settings, pane_id):
            return pid

        async def capture(_settings, pane_id):
            return self.screen

        async def card_script(_settings, *args, stdin=None):
            self.reads["logincard"] += 1
            return 0, json.dumps(self.card)

        async def board_get(*_a, **_kw):
            self.reads["board"] += 1
            return dict(self.board)

        monkeypatch.setattr(T, "pane_pid", pane_pid)
        monkeypatch.setattr(T, "capture", capture)
        monkeypatch.setattr(RL, "_run", card_script)

        class FastHub(LH.Hub):
            def __init__(self):
                super().__init__(clock=lambda: time.monotonic() * FAST)

        monkeypatch.setattr(LH, "Hub", FastHub)
        monkeypatch.setattr(RS, "TICK", 0.05)
        monkeypatch.setattr(RS, "GUARD_S", 0.2)
        self.settings = Settings(socket=tmp_path / "s.sock", state_dir=tmp_path / "state", claude_dir=claude, sala_state_dir=tmp_path / "sala",
                                 tmux_socket_name="salaweb-pytest-unused", roles_cmd=["false"])
        self.app = create_app(self.settings)
        monkeypatch.setattr(self.app.state.board, "get", board_get)
        self.presence: NF.Presence = self.app.state.notifier.presence
        from helpers_serve import serve_app
        self.server, self.server_thread, port = serve_app(self.app)
        self.url = f"http://127.0.0.1:{port}"
        self.streams: list[Stream] = []

    def open(self, watch: str = ALL, pid: bool = True, page: str = "page-one", headers: dict | None = None, extra: str = "") -> Stream:
        query = f"watch={watch}&page={page}" + (f"&pid={self.pid}&backlog=0" if pid else "") + extra
        got = Stream(self.url, f"/api/stream?{query}", headers)
        self.streams.append(got)
        return got

    def login_card(self, state: str) -> None:
        d = self.settings.sala_state_dir / "logincards"
        d.mkdir(parents=True, exist_ok=True)
        (d / "demo.json").write_text(json.dumps({"state": state, "at": time.time()}))
        self.card = {"card": {"id": "c1", "state": state}}

    def close(self) -> None:
        for s in self.streams:
            s.close()
        self.app.state.shutting_down.set()
        self.server.should_exit = True
        self.server_thread.join(timeout=10)


@pytest.fixture
def live(tmp_path, monkeypatch):
    got = Live(tmp_path, monkeypatch)
    try:
        yield got
    finally:
        got.close()


@pytest.fixture
def quiet_notifier(monkeypatch):
    """The app's own notifier loop ticks once at the start and then sleeps: the test ticks. It must come before `live`."""
    monkeypatch.setattr(NF, "TICK_S", 3600.0)


@pytest.fixture
def service():
    got = PushService()
    try:
        yield got
    finally:
        got.close()


def pushing(live: Live, service: PushService) -> NF.Notifier:
    """A subscription at a stand-in push service, and a notifier that has read what is there now."""
    notifier = live.app.state.notifier
    notifier.store.add(Browser(f"http://127.0.0.1:{service.server.server_port}/send/demo").sub)
    notifier._ready_at = 0.0
    notifier.tick([])
    return notifier


def say(live: Live, page: str, visible: bool) -> None:
    """The page's own presence POST (static/v3-push.js)."""
    conn = http.client.HTTPConnection(urlsplit(live.url).netloc, timeout=10)
    conn.request("POST", "/api/push/presence", json.dumps({"page": page, "visible": visible}), {"Content-Type": "application/json"})
    assert conn.getresponse().status == 200
    conn.close()


def timed(call, *args) -> float:
    t0 = time.monotonic()
    call(*args)
    return time.monotonic() - t0


def opened(stream: Stream, watch: str = ALL) -> None:
    want = set(watch.split(","))
    assert stream.wait(lambda s: set(s.topics()) >= want), stream.events
    assert sorted(stream.topics()) == sorted(want), stream.events     # once each


def one_change(stream: Stream, topic: str, touch, within: float = 3.0) -> None:
    """`touch()` changes a source: `topic` is said once, within `within` seconds, and not again."""
    at, t0 = stream.mark(), time.monotonic()
    touch()
    assert stream.wait(lambda s: topic in s.topics(at), timeout=within), (topic, time.monotonic() - t0, stream.events[at:])
    time.sleep(1.5)
    assert stream.topics(at).count(topic) == 1, (topic, stream.events[at:])


def test_each_source_says_its_topic_once_and_no_change_says_nothing(live):
    stream = live.open()
    opened(stream)
    assert stream.names()[0] == "version"
    reset = next(d for n, d in stream.events if n == "reset")
    assert [m["blocks"] for m in reset["messages"]] == [[]]      # the chat view's stream: no backlog
    at = stream.mark()
    time.sleep(8)          # by the hub's clock over a minute: every source was read again
    assert stream.topics(at) == [], stream.events[at:]
    assert live.reads["board"] >= 2

    def board():
        live.board = {"items": [], "note": "two"}

    def config():
        live.config.write_text("SALA_BRAND_SUFFIX=demo\n")

    def push():
        live.app.state.notifier.store.add({"endpoint": "https://push.example.test/demo", "p256dh": "a", "auth": "b", "device": "desk"})

    def dialog():
        live.screen = DIALOG_PANE

    def usagecard():
        stop = {"type": "assistant", "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), "isApiErrorMessage": True, "error": "rate_limit",
                "apiError": "usage_limit_reached", "quotaLimits": {"status": "rejected", "rateLimitType": "seven_day", "resetsAt": int(time.time()) + 7200},
                "message": {"model": "<synthetic>", "role": "assistant", "content": [{"type": "text", "text": "limit"}]}}
        with live.transcript.open("a") as f:
            f.write(json.dumps(stop) + "\n")

    one_change(stream, "dialog", dialog)
    one_change(stream, "logincard", lambda: live.login_card("open"))
    one_change(stream, "usagecard", usagecard)
    one_change(stream, "config", config)
    one_change(stream, "board", board, within=12)      # read again after 60 s, as the page did (7.5 s here)
    one_change(stream, "push", push)
    one_change(stream, "rows", lambda: live.registry.write_text(json.dumps({**live.record, "status": "waiting"})))


def test_a_reply_and_the_status_arrive_as_the_sessions_events(live):
    stream = live.open()
    opened(stream)
    at, t0 = stream.mark(), time.monotonic()
    with live.transcript.open("a") as f:
        f.write(transcript_line("assistant", [{"type": "text", "text": "A second demo reply."}], "a-2", model="claude-opus-5-5"))
    assert stream.wait(lambda s: "append" in s.names(at), timeout=3), stream.events[at:]
    assert time.monotonic() - t0 < 3
    live.registry.write_text(json.dumps({**live.record, "status": "busy"}))
    assert stream.wait(lambda s: ("status", {"status": "busy"}) in s.events[at:], timeout=4)
    live.registry.unlink()
    assert stream.wait(lambda s: "gone" in s.names(at), timeout=4)
    assert stream.ended.wait(4)


def test_no_stream_means_nothing_is_read(live):
    time.sleep(2)
    assert live.reads == {"board": 0, "logincard": 0}
    stream = live.open()
    opened(stream)
    stream.close()
    time.sleep(1.5)      # the server sees the close, and a read already started ends
    before = dict(live.reads)
    time.sleep(5)        # by the hub's clock 40 s: the card's source was due many times over
    assert live.reads == before


def test_the_server_does_not_end_a_stream(live, monkeypatch):
    monkeypatch.setattr(RS, "PING_S", 1.0)
    real = time.monotonic
    stream = live.open()
    opened(stream)
    monkeypatch.setattr(RS.time, "monotonic", lambda: real() * 100)     # hours of the stream's own clock
    time.sleep(2)
    assert not stream.ended.is_set() and "bye" not in stream.names(), stream.events[-5:]


def got(stream: Stream, topic: str) -> object:
    """The answer the last `changed` of `topic` carried; fails when it carried none."""
    data = [d for n, d in stream.events if n == "changed" and d["topic"] == topic][-1]
    if "z" in data:
        return json.loads(gzip.decompress(base64.b64decode(data["z"])))
    assert "doc" in data, data
    return data["doc"]


def route(live: Live, path: str, headers: dict | None = None) -> tuple[int, object]:
    conn = http.client.HTTPConnection(urlsplit(live.url).netloc, timeout=20)
    try:
        conn.request("GET", path, headers=headers or {})
        r = conn.getresponse()
        body = r.read()
        return r.status, json.loads(body) if r.status == 200 else None
    finally:
        conn.close()


CLOCKS = {"fetchedAt", "offset", "serverTime", "now", "at", "age", "ageS"}


def plain(doc: object) -> object:
    """An answer without the fields that say when it was read."""
    if isinstance(doc, dict):
        return {k: plain(v) for k, v in doc.items() if k not in CLOCKS}
    return [plain(x) for x in doc] if isinstance(doc, list) else doc


def test_a_changed_word_carries_the_answer_of_its_route(live):
    stream = live.open()
    opened(stream)
    version = next(d for n, d in stream.events if n == "version")
    assert set(version["carries"]) == set(ALL.split(",")) - {"push"}
    pid = live.pid
    routes = {"rows": "/api/sessions", "chat": "/api/chat", "board": "/api/board-items", "config": "/api/config",
              "dialog": f"/api/s/{pid}/dialog", "logincard": f"/api/s/{pid}/logincard", "usagecard": f"/api/s/{pid}/usagecard"}
    for topic, path in routes.items():
        status, want = route(live, path)
        assert status == 200 and plain(got(stream, topic)) == plain(want), topic
    live.screen = DIALOG_PANE
    at = stream.mark()
    assert stream.wait(lambda s: "dialog" in s.topics(at), timeout=3)
    assert got(stream, "dialog")["card"] and got(stream, "dialog") == route(live, routes["dialog"])[1]


def test_the_open_chat_is_carried_as_the_thread_reads_it(live):
    stream = live.open(watch="rows,thread")
    opened(stream, "rows,thread")
    want = route(live, "/api/chat/thread?session=me&n=40&rest=1")[1]
    assert plain(got(stream, "thread")) == plain(want)
    at = stream.mark()
    with live.transcript.open("a") as f:   # a turn the person typed: the chat view keeps back the reply to any other
        f.write(transcript_line("user", [{"type": "text", "text": "A second demo question."}], "u-9", human=True))
        reply = json.loads(transcript_line("assistant", [{"type": "text", "text": "A second demo reply."}], "a-2", model="claude-opus-5-5"))
        reply["message"]["stop_reason"] = "end_turn"   # what makes it the turn's final reply
        f.write(json.dumps(reply) + "\n")
    assert stream.wait(lambda s: "thread" in s.topics(at) and "A second demo reply." in json.dumps(got(s, "thread")), timeout=20), stream.events[at:]


def test_a_sent_message_reaches_the_open_thread_with_no_line_in_the_transcript(live, monkeypatch):
    monkeypatch.setitem(globals(), "FAST", 1.0)   # real time: the thread is otherwise read again only every 30 s
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)   # the thread as it is served: from the chat store
    stream = live.open(watch="rows,thread")
    opened(stream, "rows,thread")
    at = stream.mark()
    state = live.settings.sala_state_dir
    CS.write_send(state, "me", "A demo note that was just sent.", send="news", owner="Rowan", soon=True)
    assert stream.wait(lambda s: "thread" in s.topics(at) and "just sent" in json.dumps(got(s, "thread")),
                       timeout=8), stream.events[at:]


def test_a_tap_made_elsewhere_reaches_the_open_strip(live, monkeypatch):
    monkeypatch.setitem(globals(), "FAST", 1.0)   # real time: the chat answer is otherwise read again only every 25 s
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    state = live.settings.sala_state_dir
    CS.write_send(state, "me", "A demo note.", send="news", owner="Rowan", soon=True)
    draft = CS.write_send(state, "me", "A demo answer that waits.", send="answer", owner="Rowan")[0]
    stream = live.open(watch="chat")
    opened(stream, "chat")
    assert "waits" in json.dumps(got(stream, "chat")) and '"writing"' not in json.dumps(got(stream, "chat"))
    at = stream.mark()
    SUP.add_tap(state, [draft], [draft], "[open-reply demo]")
    assert stream.wait(lambda s: "chat" in s.topics(at) and '"writing": true' in json.dumps(got(s, "chat")),
                       timeout=8), stream.events[at:]


def test_the_chats_strip_is_sent_when_the_open_transcript_grows_without_the_thread_watched(live, monkeypatch):
    monkeypatch.setitem(globals(), "FAST", 1.0)   # real time: the chat answer is otherwise read again only every 25 s
    stream = live.open(watch="chat")
    opened(stream, "chat")
    before = got(stream, "chat")["keptLines"]
    at = stream.mark()
    with live.transcript.open("a") as f:   # a turn another session's message started: the chat view keeps it back, and the strip counts it
        line = json.loads(transcript_line("user", [{"type": "text", "text": "Another Claude session sent a message:\nfrom: demo-other\n\nBuild please."}], "u-9"))
        line["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())   # the strip counts today's
        f.write(json.dumps(line) + "\n")
    assert stream.wait(lambda s: "chat" in s.topics(at), timeout=8), stream.events[at:]
    assert got(stream, "chat")["keptLines"] == route(live, "/api/chat")[1]["keptLines"] > before


def test_the_chats_strip_is_sent_again_after_a_reply_is_reported_seen(live, monkeypatch):
    monkeypatch.setitem(globals(), "FAST", 1.0)
    assemble, log = CP.assemble, live.settings.sala_state_dir / RN.LOG_NAME   # stands for the rows that read the delivered log
    monkeypatch.setattr(CP, "assemble", lambda **kw: {**assemble(**kw), "logged": log.stat().st_size if log.exists() else 0})
    stream = live.open(watch="chat", pid=False)
    opened(stream, "chat")
    assert got(stream, "chat")["logged"] == 0
    at = stream.mark()
    assert RN.record(live.settings.sala_state_dir, "me", [{"id": "a-1", "kind": "assistant", "text": "The demo build passed."}]) == 1
    assert stream.wait(lambda s: "chat" in s.topics(at), timeout=8), stream.events[at:]
    assert got(stream, "chat")["logged"] > 0


def test_a_stream_for_another_session_than_the_chats_carries_no_thread(live, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", "another")
    stream = live.open(watch="rows,thread")
    opened(stream, "rows")
    time.sleep(1.5)
    assert "thread" not in stream.topics() and next(d for n, d in stream.events if n == "version")["carries"] == ["rows"]


def test_a_large_answer_comes_gzipped_to_a_page_that_takes_it(live):
    live.board = {"items": [], "note": "demo " * 2000}
    zipped = live.open(watch="board", extra="&z=1")
    opened(zipped, "board")
    bare = live.open(watch="board")
    opened(bare, "board")
    words = {s: next(d for n, d in s.events if n == "changed") for s in (zipped, bare)}
    assert set(words[zipped]) == {"topic", "z"} and set(words[bare]) == {"topic", "doc"}
    assert got(zipped, "board") == got(bare, "board") == live.board


def status_of(live: Live, path: str, headers: dict) -> int:
    conn = http.client.HTTPConnection(urlsplit(live.url).netloc, timeout=10)
    conn.request("GET", path, headers=headers)
    code = conn.getresponse().status
    conn.close()
    return code


def test_an_answer_goes_to_the_owner_alone_as_its_route_says_it(live, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    live.login_card("open")
    everything = ALL + ",overview,lane,quota,credit,spend,bedrock,gone"
    owner = live.open(watch=everything, headers={HEADER: OWNER}, page="page-owner", extra="&lane=api")
    assert owner.wait(lambda s: {"rows", "chat", "config", "overview", "logincard", "gone"} <= set(s.topics())), owner.events
    assert status_of(live, f"/api/stream?watch={everything}&page=page-other&pid={live.pid}&lane=api", {HEADER: OTHER}) == 403
    for topic, path in (("rows", "/api/sessions"), ("chat", "/api/chat"), ("config", "/api/config"), ("overview", "/api/overview")):
        assert plain(got(owner, topic)) == plain(route(live, path, {HEADER: OWNER})[1]), topic


def test_a_stream_brings_the_linked_terminals_to_their_admin_alone(live, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    monkeypatch.setattr(SL, "page_config", lambda: {"shellHost": "vm-a", "vmTerminalHosts": ["vm-a"]})
    for named, told in ((OWNER, True), (OTHER, False)):
        monkeypatch.setenv("SALA_PEER_ADMIN_EMAIL", named)
        stream = live.open(watch="config", headers={HEADER: OWNER}, page=f"page-{told}")
        opened(stream, "config")
        assert ("shellHost" in got(stream, "config")) is told and ("vmTerminalHosts" in got(stream, "config")) is told


def test_a_render_through_the_view_door_is_given_no_answer(live):
    render = live.open(headers={"X-Sala-View-Door": "1"}, page="page-render")
    opened(render)
    assert next(d for n, d in render.events if n == "version")["carries"] == []
    assert [set(d) for n, d in render.events if n == "changed"] == [{"topic"}] * len(render.topics())


def test_no_answer_leaves_a_sign_in_that_has_ended(live, monkeypatch):
    monkeypatch.setattr(RS, "GUARD_S", 3600.0)     # only the check made before an answer goes is left
    stream = live.open()
    opened(stream)
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "on")
    at = stream.mark()
    live.board = {"items": [], "note": "two"}
    live.screen = DIALOG_PANE
    assert stream.ended.wait(6), stream.events[at:]
    assert "changed" not in stream.names(at), stream.events[at:]


BOTH = pytest.mark.parametrize("which", ["page", "session"])     # GET /api/stream and GET /api/s/{pid}/stream: the same guards on each


def session_path(live: Live) -> str:
    return f"/api/s/{live.pid}/stream"


def open_one(live: Live, which: str, headers: dict | None = None) -> Stream:
    """An open stream that has said something, the page's or the session's own."""
    if which == "page":
        stream = live.open(headers=headers)
        opened(stream)
        return stream
    stream = Stream(live.url, session_path(live), headers)
    live.streams.append(stream)
    assert stream.status == 200 and stream.wait(lambda s: s.events), stream.status
    return stream


@BOTH
def test_a_stream_ends_when_its_reader_stops_being_the_owner(live, monkeypatch, which):
    stream = open_one(live, which)
    monkeypatch.setenv("SALA_OWNER_EMAILS", "owner@example.test")
    live.board = {"items": [], "note": "two"}
    assert stream.ended.wait(6), stream.events


def test_an_answer_the_guard_held_back_is_sent_when_its_topic_is_allowed_again(live, monkeypatch):
    monkeypatch.setattr(RS, "GUARD_S", 3600.0)     # only the check made before an answer goes is left
    on, real = [True], RS.card_on
    monkeypatch.setattr(RS, "CARD_SWITCH", {**RS.CARD_SWITCH, "board": "DEMO_BOARD_SWITCH"})   # a switch the test can turn
    monkeypatch.setattr(RS, "card_on", lambda name: on[0] if name == "DEMO_BOARD_SWITCH" else real(name))
    stream = live.open(watch="board")
    opened(stream, "board")
    on[0] = False
    at, reads = stream.mark(), live.reads["board"]
    live.board = {"items": [], "note": "two"}
    deadline = time.monotonic() + 20
    while live.reads["board"] == reads and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(2)          # the new answer is read, and the stream has looked at it
    assert live.reads["board"] > reads and stream.topics(at) == [], stream.events[at:]
    on[0] = True
    assert stream.wait(lambda s: "board" in s.topics(at), timeout=4), stream.events[at:]
    assert got(stream, "board") == live.board


@BOTH
def test_the_key_door_stream_ends_when_the_proxy_key_changes(live, monkeypatch, which):
    monkeypatch.setattr(RS, "is_key_door", lambda headers: True)
    ok = [True]
    monkeypatch.setattr(RS, "proxy_key_matches", lambda headers: ok[0])
    stream = open_one(live, which)
    ok[0] = False
    assert stream.ended.wait(4), stream.events


def test_another_account_holds_no_stream_and_only_the_owner_s_page_is_asked(live, monkeypatch):
    monkeypatch.setenv("SALA_OWNER_EMAILS", OWNER)
    monkeypatch.setenv("SALA_OWNER_IDENTITY_HEADER", HEADER)
    assert status_of(live, "/api/stream?watch=rows&page=page-other", {HEADER: OTHER}) == 403
    assert not live.presence.ask()           # only the owner's page is asked, as only it may POST api/push/presence
    owner = live.open(headers={HEADER: OWNER}, page="page-owner")
    opened(owner)
    asking = threading.Thread(target=live.presence.ask)
    asking.start()
    assert owner.wait(lambda s: "here" in s.topics(), timeout=3)
    live.presence.beat("page-owner", True)
    asking.join(timeout=10)


def test_a_card_that_is_off_is_not_watched(live, monkeypatch):
    monkeypatch.setenv("SALA_LOGIN_CARD", "off")
    stream = live.open()
    opened(stream, "rows,chat,board,config,push,dialog,usagecard")
    time.sleep(1.5)
    assert "logincard" not in stream.topics() and live.reads["logincard"] == 0


@BOTH
def test_a_stream_ends_when_the_request_is_signed_in_no_more(live, monkeypatch, which):
    stream = open_one(live, which)
    monkeypatch.setenv("SALA_REQUIRE_SIGNIN", "on")
    assert stream.ended.wait(6), stream.events
    late = live.open() if which == "page" else Stream(live.url, session_path(live))
    live.streams.append(late)
    assert late.status in (401, 403) or late.status // 100 == 3


def answers(live: Live, stream: Stream, page: str = "page-one") -> bool:
    """The server asks; the page behind `stream` answers as static/v3-push.js does, if it hears the question."""
    got: list[bool] = []
    at = stream.mark()
    asking = threading.Thread(target=lambda: got.append(live.presence.ask()))
    asking.start()
    end = time.monotonic() + 3
    while asking.is_alive() and time.monotonic() < end and "here" not in stream.topics(at):
        time.sleep(0.02)
    if "here" in stream.topics(at):
        say(live, page, True)
    asking.join(timeout=10)
    return got == [True]


def test_only_a_page_that_is_looking_is_asked_and_a_hidden_word_wins(live, monkeypatch):
    monkeypatch.setattr(NF, "CONFIRM_S", 1.0)
    silent = live.open(page="")
    opened(silent)
    render = live.open(headers={"X-Sala-View-Door": "1"}, page="page-render")
    opened(render)
    assert timed(live.presence.ask) < 0.5 and not live.presence.visible()      # no page id, or a headless render: nobody to ask
    silent.close()
    render.close()

    stream = live.open()
    opened(stream)
    assert not live.presence.visible()       # an open stream alone says nothing
    assert answers(live, stream) and live.presence.visible()
    # the page's own visibility beat: hidden. The stream is still open for a moment, and nothing is asked over it
    say(live, "page-one", False)
    time.sleep(0.5)
    at = stream.mark()
    assert timed(live.presence.ask) < 0.5 and "here" not in stream.topics(at)
    # the page is shown again and opens a new stream: asked from then
    again = live.open()
    opened(again)
    assert answers(live, again)


def test_an_open_stream_holds_back_a_deploy_as_a_visible_page_does(live):
    viewed = live.settings.socket.parent / "viewed"   # what deploy.sh reads before it restarts the app
    render = live.open(headers={"x-sala-view-door": "1"}, page="page-render")
    opened(render)
    assert not viewed.exists()
    opened(live.open())
    end = time.monotonic() + 10
    while not viewed.exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert viewed.exists()


def test_a_sleeping_or_named_chat_watches_its_outbox_by_name(live):
    stream = live.open(watch="rows,outbox,dialog", pid=False, extra="&name=me")
    opened(stream, "rows,outbox")          # no pid: the session's own topics are not watched, and no session events come
    assert set(stream.names()) <= {"version", "changed", "ping"}
    at = stream.mark()
    live.app.state.outbox.add("me", "a demo message", [])
    assert stream.wait(lambda s: "outbox" in s.topics(at), timeout=3), stream.events[at:]


def test_a_pid_that_is_not_live_is_404(live):
    for bad in ("999999999", "x"):
        got = Stream(live.url, f"/api/stream?watch=rows&pid={bad}")
        assert got.status == 404
        got.close()


def test_the_stream_pings_as_an_event(live, monkeypatch):
    monkeypatch.setattr(RS, "PING_S", 0.5)
    stream = live.open(watch="rows", pid=False)
    assert stream.wait(lambda s: s.names().count("ping") >= 2, timeout=4), stream.events


def test_a_stream_that_does_not_answer_holds_no_push_back(quiet_notifier, live, service):
    stream = live.open()                  # open on the server's side, and no word ever comes back: a page that lost its network
    opened(stream)
    notifier = pushing(live, service)
    took = timed(notifier.tick, [item(1)])
    assert len(service.got) == 1, "the page did not answer: the push goes out"
    assert took < 7, took
    took = timed(notifier.tick, [item(1), item(2)])
    assert len(service.got) == 2 and took < 1, "found out once: the next push is not delayed"


def test_a_visible_page_that_answers_gets_no_push(quiet_notifier, live, service):
    stream = live.open()
    opened(stream)
    notifier = pushing(live, service)
    at = stream.mark()
    tick = threading.Thread(target=notifier.tick, args=([item(1)],))
    tick.start()
    if stream.wait(lambda s: "here" in s.topics(at), timeout=3):
        say(live, "page-one", True)
    tick.join(timeout=10)
    assert service.got == []
    assert timed(notifier.tick, [item(1), item(2)]) < 1 and service.got == []      # its answer counts as any presence POST does


@BOTH
def test_a_stream_ends_with_its_emergency_session_where_no_sign_in_is_asked(tmp_path, monkeypatch, which):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state-home"))     # before the app is made: its store reads it then
    monkeypatch.delenv("SALA_SIGNIN_CHECK_URL", raising=False)
    monkeypatch.delenv("SALA_SIGNIN_CHECK_DECIDES", raising=False)
    store = EM.Store()
    held = {"Cookie": f"{EM.COOKIE}={store.redeem(store.issue())}"}
    live = Live(tmp_path, monkeypatch)
    try:
        stream = open_one(live, which, held)
        store.sign_out(held["Cookie"])
        assert stream.ended.wait(6), stream.events
        path = "/api/stream?watch=rows&page=page-two" if which == "page" else session_path(live)
        assert status_of(live, path, held) == 401      # and the ended cookie opens no new one
    finally:
        live.close()
