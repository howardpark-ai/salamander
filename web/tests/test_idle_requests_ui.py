"""What an idle page asks the server for, screen by screen, in a real page.

A page is loaded with made-up data, then its clock is stopped and moved by hand: ten idle minutes pass in a few seconds. The
requests are counted as the browser sends them (DevTools), by path template, visible and then hidden.

- a hidden page sends no request at all, and asks for the config and the open count at once when it is shown again;
- a card the server's configuration turns off is never asked for; one that is on still appears;
- the account is read at load and when the account menu opens, not on every sidebar repaint;
- the Machines and Usage tabs do not read the Agents list, whose tab count and fleet line stay current;
- no screen sends anything at all while idle: one stream (GET /api/stream) carries what changed;
- the full-size terminal page keeps its 10 s presence beat only while no stream serves, and its stream holds a release as the beat did;
- data that changes while a screen is open is on screen with no request at all.
  With no stream the timers read as they did. A hidden page holds no stream, a shown one brings what changed
  meanwhile, a stream that is cut or goes silent is opened again, and a reply, a question and a new session show within 3 s. When a
  notification is about to go, the server asks over the stream and the page answers with one presence POST.

The page's clock is a small one of this file's own (CI has a Chromium but no Playwright): setTimeout, setInterval and Date, which
run with real time until the test pauses them. Runs in a headless Chromium when one is installed, else skipped (conftest.py).
"""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from conftest import NAME, NO_STREAM_ANSWERS, advanced_on
from helpers_chat_answer_ui import ROWS, STUB, row
from helpers_chat_layer_ui import append, write
from helpers_chat_onit_ui import MOVE_TAB
from helpers_chat_session_view_ui import api_chat
from sala_web import app as A
from sala_web import lanes as LN
from sala_web import notify as NF
from sala_web import quota as Q
from sala_web import routes_logincard, routes_stream, usagecard
from sala_web import sessions as S
from sala_web import tmuxio as T
from test_chat_answer_ui import STEP_STUB
from test_chatturns import assistant, human, ts
from test_push import Browser, PushService, item

IDLE_S, STEP_S = 600, 5
ASKED, ANSWERED = "Please check the demo build.", "The demo build passed."
ASKED_NEXT, ANSWERED_NEXT = "And the tests?", "The demo tests passed too."

CLOCK = """(() => {
  const RealDate = Date, every = setInterval.bind(window), later = setTimeout.bind(window);
  const timers = new Map();   // id -> { due, gap, fn, args }
  let now = RealDate.now(), real = now, seq = 1, paused = false;
  function run(until) {
    for (;;) {
      let id = null, t = null;
      for (const [k, v] of timers) if (v.due <= until && (!t || v.due < t.due)) { id = k; t = v; }
      if (!t) break;
      now = Math.max(now, t.due);
      if (t.gap) t.due += t.gap; else timers.delete(id);
      try { t.fn(...t.args); } catch (e) { later(() => { throw e; }); }
    }
    now = until;
  }
  const add = (fn, ms, repeat, args) => {
    const gap = Math.max(Number(ms) || 0, repeat ? 1 : 0);
    timers.set(seq, { due: now + gap, gap: repeat ? gap : 0, fn, args });
    return seq++;
  };
  window.setTimeout = (fn, ms, ...args) => add(fn, ms, false, args);
  window.setInterval = (fn, ms, ...args) => add(fn, ms, true, args);
  window.clearTimeout = window.clearInterval = (id) => { timers.delete(id); };
  window.Date = class extends RealDate {
    constructor(...a) { if (a.length) super(...a); else super(now); }
    static now() { return now; }
  };
  every(() => { const t = RealDate.now(); if (!paused) run(now + t - real); real = t; }, 10);
  window.__clock = { pause() { paused = true; }, advance(ms) { run(now + ms); } };
  window.__hidden = false;
  Object.defineProperty(document, 'hidden', { get: () => window.__hidden, configurable: true });
  Object.defineProperty(document, 'visibilityState', { get: () => window.__hidden ? 'hidden' : 'visible', configurable: true });
})()"""

# the server says push is on for this device (the page then beats its presence)
PUSH_ON = """(() => { /* stream answers stand */ const real = window.fetch.bind(window);
  window.fetch = async (u, o) => { const r = await real(u, o); return String(u) === 'api/push' ? new Response('{"active":true}') : r; }; })()"""


def template(url: str) -> str:
    path = urlsplit(url).path
    path = re.sub(r"/api/s/\d+/", "/api/s/{pid}/", path)
    return re.sub(r"/api/lanes/[^/]+", "/api/lanes/{lane}", path)


class Page:
    """The app's page on the fixture's Chromium, with the clock above and its requests counted."""

    def __init__(self, c, served: dict, path: str, push: bool = False, scripts: tuple = ()):
        self.c, self.origin = c, served["url"] + "/"
        advanced_on(served)
        c.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
        c.send("Page.enable")
        c.send("Network.enable")
        c.send("Network.setBypassServiceWorker", {"bypass": True})
        for script in (CLOCK, *([PUSH_ON] if push else []), *scripts):
            c.send("Page.addScriptToEvaluateOnNewDocument", {"source": script})
        c.events.clear()
        self.read, self.flying, self.docs = 0, {}, {}
        c.send("Page.navigate", {"url": served["url"] + path})
        if path == "/terminal":   # its own page, with no app.js to wait for
            self.until("document.readyState === 'complete' && !!window.__clock")
        else:
            c.wait_ready()
        time.sleep(1.0)
        c.evaluate("__clock.pause()")
        time.sleep(0.3)
        self.loaded = self.taken()

    def taken(self) -> Counter:
        """The requests sent to the app's origin since the last call (a web font from elsewhere is not the app asking)."""
        self.c.evaluate("0")   # the DevTools events waiting in the pipe are read with the answer
        sent = Counter(template(e["params"]["request"]["url"]) for e in self.c.events
                       if e.get("method") == "Network.requestWillBeSent" and e.get("sessionId") == self.c.session
                       and e["params"]["request"]["url"].startswith(self.origin))
        self._read()
        self.c.events.clear()
        self.read = 0
        return sent

    def _read(self) -> bool:
        """Takes in the DevTools events not read yet (requests in flight, the stream's latest answer of each topic);
        whether any is news."""
        news = False
        for e in self.c.events[self.read:]:
            method, params = e.get("method"), e.get("params", {})
            if e.get("sessionId") != self.c.session:
                continue
            if method == "Network.requestWillBeSent":
                url = params["request"]["url"]
                if url.startswith(self.origin) and not template(url).endswith("/stream"):
                    self.flying[params["requestId"]] = url
                    news = True
            elif method in (
                "Network.responseReceived", "Network.loadingFinished", "Network.loadingFailed",
            ) and params["requestId"] in self.flying:
                del self.flying[params["requestId"]]
                news = True
            elif method == "Network.eventSourceMessageReceived" and params["eventName"] == "changed":
                said = json.loads(params["data"])
                doc = json.loads(gzip.decompress(base64.b64decode(said["z"]))) if "z" in said else said.get("doc")
                self.docs[said["topic"]] = doc
                news = True
        self.read = len(self.c.events)
        return news

    def answered(self, timeout: float = 20.0) -> None:
        """Waits until the server has no answer left to give: no request of the page is in flight, no topic's
        latest answer on the stream says a read still runs behind it (the server reads that one again 2 s later),
        and nothing new came for a moment."""
        end = time.time() + timeout
        quiet = time.time()
        while True:
            self.c.evaluate("0")
            if self._read():
                quiet = time.time()
            running = [topic for topic, doc in self.docs.items() if routes_stream._refreshing(doc)]
            if not self.flying and not running and time.time() - quiet >= 0.5:
                return
            assert time.time() < end, (
                f"still answering: {len(self.flying)} requests, reads behind {running} " + str(self.flying)
            )
            time.sleep(0.05)

    def idle(self, seconds: int = IDLE_S) -> Counter:
        for _ in range(seconds // STEP_S):
            self.c.evaluate(f"__clock.advance({STEP_S * 1000})")
            time.sleep(0.02)   # what was asked is answered, so a timer set by the answer is set
        time.sleep(0.2)
        return self.taken()

    def settle(self) -> None:
        """Runs out what the load itself leaves to a later minute, once: a first board answer still pending is asked again, and the
        empty board frame, which holds no terminal 3 s after its load, has signin.js ask whether the sign-in ended."""
        self.idle(60)

    def visibility(self, hidden: bool) -> Counter:
        """Hide or show the page; what that change itself sends."""
        self.c.evaluate(f"window.__hidden = {json.dumps(hidden)}; document.dispatchEvent(new Event('visibilitychange'))")
        time.sleep(0.5)
        return self.taken()

    def until(self, condition: str, timeout: float = 20.0, tick: bool = False):
        """Waits for `condition`; with `tick` the page's clock moves on meanwhile, at about the pace of real time."""
        end = time.time() + timeout
        while True:
            if tick:
                self.c.evaluate("__clock.advance(100)")
            try:
                got = self.c.evaluate(condition)
            except RuntimeError:
                got = None
            if got:
                return got
            assert time.time() < end, f"never true: {condition}"
            time.sleep(0.1)


@pytest.fixture
def same_origin_board(served, monkeypatch):
    monkeypatch.setenv("SALA_BOARD_URL", served["url"])   # the board on the page's own origin, as behind one front door
    monkeypatch.delenv("SALA_LOGIN_CARD", raising=False)
    monkeypatch.delenv("SALA_USAGE_CARD", raising=False)


@pytest.fixture
def fast_stream(monkeypatch):
    """The stream runs in real time while the page's clock is moved by hand, minutes in seconds: it looks and pings often enough for
    the page's watch over a silent stream."""
    monkeypatch.setattr(routes_stream, "TICK", 0.05)
    monkeypatch.setattr(routes_stream, "PING_S", 0.05)


class Streams:
    """The streams the server is writing now; cut() breaks the next one at the word it is about to say."""

    def __init__(self):
        self.now, self.cuts = 0, 0

    def count(self, n: int, timeout: float = 10.0) -> None:
        end = time.time() + timeout
        while self.now != n:
            assert time.time() < end, f"{self.now} streams are open, not {n}"
            time.sleep(0.05)


@pytest.fixture
def streams(monkeypatch):
    got = Streams()

    class Counted(routes_stream.StreamingResponse):
        def __init__(self, content, **kw):
            async def counted():
                got.now += 1
                try:
                    async for piece in content:
                        if got.cuts:
                            got.cuts -= 1
                            raise ConnectionResetError("the test cuts the stream")
                        yield piece
                finally:
                    got.now -= 1

            super().__init__(counted(), **kw)

    monkeypatch.setattr(routes_stream, "StreamingResponse", Counted)
    return got


@pytest.fixture
def notifiers(monkeypatch):
    """The app's notifier, with its own loop asleep after its first tick: the test ticks. It must come before `served`."""
    got = []
    made = NF.Notifier.__init__

    def init(self, *args, **kw):
        made(self, *args, **kw)
        got.append(self)

    monkeypatch.setattr(NF.Notifier, "__init__", init)
    monkeypatch.setattr(NF, "TICK_S", 3600.0)
    return got


@pytest.fixture
def push_service():
    got = PushService()
    try:
        yield got
    finally:
        got.close()


@pytest.fixture
def chat_screen(served, same_origin_board, monkeypatch):
    """The fixture's session is the chat session, with one finished turn."""
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    write(served, human(ASKED, 1), assistant(ANSWERED, 2))
    return served


def says(words: str) -> str:
    return f"document.getElementById('chat').textContent.includes({json.dumps(words)})"


SCREENS = [
    ("root", "/", "idle", ""),
    ("lane", "/lane/subscription-2", "idle", ""),
    ("machines", "/machines", "idle", ""),
    ("usage", "/usage", "idle", ""),
    ("jobs", "/jobs", "idle", ""),
    ("new-session", "/new", "idle", ""),
    ("search", "/search", "idle", ""),
    ("terminal", "/terminal", "idle", ""),
    ("session-idle", "/s/" + NAME, "idle", ""),
    ("session-busy", "/s/" + NAME, "busy", ""),
    ("session-waiting", "/s/" + NAME, "waiting", ""),
    ("chat", "/chat", "idle", "chat"),
    ("chat-waiting", "/chat", "waiting", "chat"),
    ("chat-push-on", "/chat", "idle", "chat push"),
]


@pytest.mark.parametrize("served,screen", [pytest.param({"status": s[2]}, s, id=s[0]) for s in SCREENS], indirect=["served"])
def test_idle_screen(served, screen, same_origin_board, streams, fast_stream, monkeypatch, browser):
    label, path, _status, opts = screen
    chat = "chat" in opts
    if chat:
        monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    page = Page(browser, served, path, push="push" in opts)
    page.answered()   # a board answer still pending is read again 2 s later (real time), and the stream says so then
    page.settle()
    visible = page.idle()
    page.visibility(hidden=True)
    hidden = page.idle()
    streams.count(0)   # a hidden page holds no stream
    shown = page.visibility(hidden=False)
    print("\nIDLE " + json.dumps({"screen": label, "visible": sum(visible.values()), "hidden": sum(hidden.values()),
                                  "visible_by_path": dict(sorted(visible.items())), "hidden_by_path": dict(sorted(hidden.items()))}), flush=True)

    assert not hidden, f"a hidden page asked: {dict(hidden)}"
    every = page.loaded + visible
    assert not every["/api/s/{pid}/logincard"] and not every["/api/s/{pid}/usagecard"], f"a card that is off was asked for: {dict(every)}"
    assert not visible["/api/account"], f"the account was read again by an idle page: {visible['/api/account']}"
    assert not visible, f"an idle screen asked: {dict(visible)}"
    if label != "terminal":   # its own page, with no account and no config to catch up on
        assert page.loaded["/api/account"] == 1, page.loaded
        assert shown["/api/config"] and shown["/open-counts.json"], f"a page shown again catches up at once: {dict(shown)}"
    assert shown["/api/stream"] == 1, f"a page shown again opens its stream: {dict(shown)}"
    streams.count(1)


# A row the owner left open holds its item's words (api/v3/item), a copy that goes stale by age. With a revision the chat data says when it changed; without
# one (a board that sends none, a row off the first list) only the stream's word that something changed does
@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
@pytest.mark.parametrize("rev", [{}, {"rev": 1}], ids=["no-revision", "revision"])
def test_an_open_row_of_the_chat_screen_is_read_on_change_not_on_a_timer(chat_screen, streams, fast_stream, browser, rev):
    step = {"id": "item#1", "subject": "Move the sample file", "url": chat_screen["url"] + "/items/1", "kind": "step", **rev}
    page = Page(browser, chat_screen, "/chat", scripts=(STUB % json.dumps(api_chat(waiting=[step])), STEP_STUB % json.dumps({"1": "Copy the file"})))
    reads = lambda: browser.evaluate("window.__steps.length")
    page.until(f"{ROWS}.length === 1", tick=True)
    browser.evaluate(f"{MOVE_TAB}.click()")
    browser.evaluate(f"{row(1)}.querySelector('button.v3-title').click()")
    page.until(f"{row(1)}.textContent.includes('Copy the file')", tick=True)
    page.settle()
    browser.evaluate("window.__told = 0; for (const t of ['chat', 'board']) SalaLive.on(t, () => { window.__told += 1; })")
    told = lambda: browser.evaluate("window.__told")
    before, heard = reads(), told()
    page.idle()
    visible, changes = reads() - before, told() - heard
    # with a revision only a new one reads; without one, at most one read for each time the stream says something changed
    assert visible <= (0 if rev else changes), f"an open row was read {visible} times in ten idle minutes, {changes} changes said"
    page.visibility(hidden=True)
    streams.count(0)
    before = reads()
    page.idle()
    assert reads() == before, f"a hidden page read an open row {reads() - before} times"
    page.visibility(hidden=False)
    streams.count(1)
    time.sleep(0.5)   # the new stream's first words are in
    page.idle(120)
    caught_up = reads() - before
    assert (0 if rev else 1) <= caught_up <= 2, f"a page shown again read the open row {caught_up} times"
    browser.evaluate("SalaLive.serving = () => false")   # the stream is down: the timers read as they did
    before = reads()
    page.idle(120)
    assert reads() > before, "with no stream the open row is read on the timer"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_chat_screen_shown_again_brings_what_changed_while_hidden(chat_screen, streams, browser):
    page = Page(browser, chat_screen, "/chat")
    page.until(says(ANSWERED), tick=True)
    streams.count(1)
    page.settle()
    page.visibility(hidden=True)
    streams.count(0)
    write(chat_screen, human(ASKED, 1), assistant(ANSWERED, 2), human(ASKED_NEXT, 3), assistant(ANSWERED_NEXT, 4))
    assert not page.idle()
    assert not browser.evaluate(says(ANSWERED_NEXT))
    page.visibility(hidden=False)
    page.until(says(ANSWERED_NEXT), tick=True)
    streams.count(1)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_reply_and_a_question_show_within_3s_on_the_chat_screen(chat_screen, streams, monkeypatch, browser):
    fixtures = Path(__file__).parent / "fixtures"
    pane = {"screen": (fixtures / "capture-empty.txt").read_text()}

    async def pane_pid(_settings, _pane_id):
        return os.getpid()

    async def capture(_settings, _pane_id):
        return pane["screen"]

    monkeypatch.setattr(T, "pane_pid", pane_pid)
    monkeypatch.setattr(T, "capture", capture)
    page = Page(browser, chat_screen, "/chat")   # with the stream's own pace: no fast_stream
    page.until(says(ANSWERED), tick=True)
    streams.count(1)
    page.taken()
    write(chat_screen, human(ASKED, 1), assistant(ANSWERED, 2), human(ASKED_NEXT, 3), assistant(ANSWERED_NEXT, 4))
    page.until(says(ANSWERED_NEXT), timeout=3.0, tick=True)
    assert not browser.evaluate("!!document.querySelector('.q-card')")
    pane["screen"] = (fixtures / "capture-dialog.txt").read_text()
    page.until("!!document.querySelector('.q-card')", timeout=3.0, tick=True)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
@pytest.mark.parametrize("path", ["/chat", "/terminal"])
def test_an_open_page_answers_when_a_push_is_about_to_go(notifiers, chat_screen, push_service, streams, fast_stream, browser, path):
    notifier = notifiers[0]
    notifier.store.add(Browser(f"http://127.0.0.1:{push_service.server.server_port}/send/demo").sub)
    notifier._ready_at = 0.0
    notifier.tick([])
    page = Page(browser, chat_screen, path)
    if path == "/chat":
        page.until(says(ANSWERED), tick=True)
    streams.count(1)
    page.settle()
    assert not page.idle()
    notifier.presence._pages.clear()      # its last POST is over PRESENCE_TTL_S old, as after half a minute of idling
    tick = threading.Thread(target=notifier.tick, args=([item(1)],))
    tick.start()
    tick.join(timeout=10)
    assert push_service.got == [], "a live visible page holds the push back"
    time.sleep(0.5)
    assert page.taken() == Counter({"/api/push/presence": 1})


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_terminal_page_beats_with_no_stream_and_holds_a_release_with_one(served, streams, fast_stream, monkeypatch, browser):
    monkeypatch.setattr(routes_stream, "PRESENCE_S", 0.05)
    page = Page(browser, served, "/terminal")
    streams.count(1)
    page.settle()
    viewed = served["settings"].socket.parent / "viewed"   # what deploy.sh reads before it restarts the app
    viewed.unlink(missing_ok=True)
    assert not page.idle(30)
    assert viewed.exists(), "an open stream of a visible page holds a release back"
    browser.evaluate("SalaLive.serving = () => false")
    assert page.idle(120)["/api/push/presence"] >= 10, "with no stream the page beats every 10 s"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_cut_stream_is_opened_again_and_brings_what_it_lost(chat_screen, streams, fast_stream, monkeypatch, browser):
    monkeypatch.setattr(routes_stream, "PING_S", 1000.0)   # the next word is the reply's
    page = Page(browser, chat_screen, "/chat")
    page.until(says(ANSWERED), tick=True)
    streams.count(1)
    page.taken()
    streams.cuts = 1
    write(chat_screen, human(ASKED, 1), assistant(ANSWERED, 2), human(ASKED_NEXT, 3), assistant(ANSWERED_NEXT, 4))
    page.until(says(ANSWERED_NEXT), tick=True)
    assert streams.cuts == 0, "the stream was cut before it said the reply"
    assert page.taken()["/api/stream"] == 1
    streams.count(1)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_silent_stream_is_opened_again(chat_screen, streams, fast_stream, monkeypatch, browser):
    monkeypatch.setattr(routes_stream, "PING_S", 1000.0)
    page = Page(browser, chat_screen, "/chat")
    page.until(says(ANSWERED), tick=True)
    time.sleep(1.0)   # the open's own words are in
    page.taken()
    assert page.idle(30)["/api/stream"] == 0, "a stream silent for less than its limit stays"
    assert page.idle(30)["/api/stream"] == 1
    streams.count(1)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_card_turned_on_still_appears(served, same_origin_board, monkeypatch, browser):
    async def login_card(_settings, *_args, **_kw):
        return 0, json.dumps({"card": {"state": "open"}})

    monkeypatch.setattr(routes_logincard, "_run", login_card)
    monkeypatch.setattr(usagecard, "card", lambda *_a: {"card": {"state": "limit", "limit": "session", "resetsAt": None, "passed": False}})
    page = Page(browser, served, "/s/" + NAME)
    assert not browser.evaluate("!!document.querySelector('.lc-card')"), "no card while both are off"
    monkeypatch.setenv("SALA_LOGIN_CARD", "on")
    monkeypatch.setenv("SALA_USAGE_CARD", "on")
    reconnect = "window.dispatchEvent(new Event('online'))"   # a switch changes with a restart: the new stream says every topic
    browser.evaluate(reconnect)
    page.until("!!document.querySelector('.lc-card:not(.uc-card)') && !!document.querySelector('.uc-card')", tick=True)
    monkeypatch.setenv("SALA_LOGIN_CARD", "off")
    monkeypatch.setenv("SALA_USAGE_CARD", "off")
    browser.evaluate(reconnect)
    page.until("!document.querySelector('.lc-card')", tick=True)


@pytest.fixture
def other_session(served):
    """A second live session, registered when the test calls this; its process and record go with the test."""
    registry = served["settings"].claude_dir / "sessions"
    other = subprocess.Popen(["sleep", "600"])

    def register(name: str = "other-fake") -> None:
        first = json.loads((registry / f"{os.getpid()}.json").read_text())
        (registry / f"{other.pid}.json").write_text(json.dumps(
            {**first, "pid": other.pid, "sessionId": "other", "name": name, "status": "waiting", "procStart": S.proc_start(other.pid)}))

    try:
        yield register
    finally:
        other.kill()
        other.wait()


def listed(name: str) -> str:
    return f"state.byName.has({json.dumps(name)})"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_new_session_and_a_rename_show_within_5s_on_a_session_view(served, same_origin_board, streams, other_session, browser):
    page = Page(browser, served, "/s/" + NAME)   # with the stream's own pace: no fast_stream
    streams.count(1)
    time.sleep(1.0)   # the open's own words are in
    other_session()
    page.until(listed("other-fake"), timeout=5.0, tick=True)
    time.sleep(10.0)   # one change of the list in ten seconds is said at once; the next waits out the rest of them
    other_session("renamed-fake")
    page.until(listed("renamed-fake") + " && !" + listed("other-fake"), timeout=5.0, tick=True)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_session_view_shown_again_adds_what_it_missed_and_keeps_what_was_loaded(served, same_origin_board, streams, browser):
    def turn(n: int, asked: str, answered: str) -> tuple[dict, dict]:
        hour = 10 + n // 30
        return human(asked, n % 30 * 2, timestamp=ts(n % 30 * 2, hour)), assistant(answered, n % 30 * 2 + 1) | {"timestamp": ts(n % 30 * 2 + 1, hour)}

    turns = [r for n in range(150) for r in turn(n, f"demo question {n}.", f"demo answer {n}.")]
    write(served, *turns)   # 300 messages: the stream's tail holds the last 200
    page = Page(browser, served, "/s/" + NAME)
    page.until(says("demo answer 149."), tick=True)
    browser.evaluate("pane().scrollTop = 0")
    page.until(says("demo question 0."), tick=True)
    time.sleep(1.0)
    page.visibility(hidden=True)
    streams.count(0)
    write(served, *turns, *turn(150, ASKED_NEXT, ANSWERED_NEXT))
    page.visibility(hidden=False)
    page.until(says(ANSWERED_NEXT), tick=True)
    assert browser.evaluate(says("demo question 0.")), "the older messages the reader loaded are still there"
    assert browser.evaluate("[...document.querySelectorAll('#chat > .msg')].filter((m) => m.textContent.includes('demo answer 149.')).length") == 1


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_with_a_live_stream_the_list_counts_as_fresh(served, same_origin_board, streams, fast_stream, browser):
    page = Page(browser, served, "/")
    streams.count(1)
    page.answered()   # the open's own words are in
    page.idle(60)
    # with Advanced off a name is no address: one a current list does not hold is written as the root, one a list too old to say stays
    named = "(() => { const real = SalaV3Advanced.daily; SalaV3Advanced.daily = () => true; " \
            "try { return SalaAddress.path('#s=nobody-fake'); } finally { SalaV3Advanced.daily = real; } })()"
    assert "nobody-fake" not in browser.evaluate(named), "a name the list does not hold is not unknown"
    page.taken()
    browser.evaluate("route()")   # what every move between views runs
    time.sleep(0.5)
    assert not page.taken()["/api/sessions"]


# the board's count feed, answered in the page: __mine is the count, null a read that fails
COUNT_FEED = """(() => { const real = window.fetch.bind(window);
  window.fetch = (url, ...rest) => !String(url).includes('open-counts.json') ? real(url, ...rest)
    : Promise.resolve(window.__mine === null ? new Response('', { status: 503 }) : new Response(JSON.stringify({ mine: window.__mine })));
})()"""


def counted(n: int) -> str:
    return f"document.getElementById('v3-board-open-count').dataset.n === '{n}'"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_failed_read_of_the_open_count_is_tried_again(served, same_origin_board, streams, browser):
    page = Page(browser, served, "/s/" + NAME)
    streams.count(1)
    page.answered()
    browser.evaluate(COUNT_FEED)
    browser.evaluate("window.__mine = null; SalaBoardOpen.fresh()")
    time.sleep(0.5)
    browser.evaluate("window.__mine = 3")
    page.idle(10)
    page.until(counted(3), timeout=3.0)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_open_count_is_read_on_reconnect_and_when_shown_again(served, same_origin_board, streams, browser):
    page = Page(browser, served, "/s/" + NAME)
    streams.count(1)
    page.answered()
    browser.evaluate(COUNT_FEED)
    browser.evaluate("window.__mine = 3; SalaBoardOpen.fresh()")
    page.until(counted(3))
    page.idle(10)
    browser.evaluate("window.__mine = 5; window.dispatchEvent(new Event('online'))")
    page.until(counted(5), tick=True)
    page.visibility(hidden=True)
    streams.count(0)
    page.idle(10)
    browser.evaluate("window.__mine = 7")
    page.visibility(hidden=False)
    page.until(counted(7), tick=True)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_account_is_read_when_its_menu_opens(served, same_origin_board, browser):
    page = Page(browser, served, "/")
    assert page.loaded["/api/account"] == 1
    assert not page.idle(120)["/api/account"]
    browser.evaluate("document.getElementById('v3-acc-row').click()")
    time.sleep(0.5)
    assert page.taken()["/api/account"] == 1


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_agents_count_and_fleet_line_stay_current_on_the_machines_tab(served, same_origin_board, browser):
    registry = served["settings"].claude_dir / "sessions"
    page = Page(browser, served, "/machines")
    page.until("document.getElementById('ov-n-agents').textContent === '1'", tick=True)
    other = subprocess.Popen(["sleep", "600"])
    try:
        first = json.loads((registry / f"{os.getpid()}.json").read_text())
        (registry / f"{other.pid}.json").write_text(json.dumps(
            {**first, "pid": other.pid, "sessionId": "other", "name": "other-fake", "status": "waiting", "procStart": S.proc_start(other.pid)}))
        page.until("document.getElementById('ov-n-agents').textContent === '2'", tick=True)
        sent = page.taken()
        assert not sent["/api/overview"] and not sent["/api/sessions"], sent
        assert "1" in browser.evaluate("document.getElementById('v3-fleet').textContent")
        browser.evaluate("document.getElementById('ov-tab-sessions').click()")
        time.sleep(1.0)
        assert 1 <= page.taken()["/api/overview"] <= 2, "back on the Agents tab its list is read at once, and once more at the stream's word"
        page.until("document.getElementById('sp-table').textContent.includes('other-fake')")
    finally:
        other.kill()
        other.wait()


@pytest.fixture
def static_copy(tmp_path, monkeypatch):
    """The app serves this copy of static/, which the test changes the way a release does (it must come before `served`)."""
    dst = tmp_path / "static"
    shutil.copytree(A.STATIC, dst)
    monkeypatch.setattr(A, "STATIC", dst)
    return dst


def test_a_page_shown_again_learns_of_a_new_version(static_copy, served, same_origin_board, browser):
    page = Page(browser, served, "/")
    page.idle(60)   # the first load's own follow-up asks are done
    page.visibility(hidden=True)
    app_js = static_copy / "app.js"
    app_js.write_text(app_js.read_text() + "\n// a release changed the page\n")
    assert not page.idle()
    assert browser.evaluate("upd.available") is False
    page.visibility(hidden=False)
    page.until("upd.available && !document.getElementById('update-banner').hidden")


# The page's clock is stopped in the tests below, so no timer of the page runs: what changes on screen came over the stream.
@pytest.fixture
def often(monkeypatch):
    """The topics with no file to watch are read again after a moment, not a minute."""
    monkeypatch.setattr(routes_stream, "SLOW_S", 0.2, raising=False)   # so the tests also run, and fail, on code without it


def shows(element: str, words: str) -> str:
    return f"document.getElementById({json.dumps(element)}).textContent.includes({json.dumps(words)})"


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_the_overview_shows_a_new_session_with_no_timer(served, same_origin_board, streams, fast_stream, other_session, browser):
    page = Page(browser, served, "/")
    streams.count(1)
    time.sleep(1.0)   # the open's own words are in
    page.settle()     # the load's own follow-up asks are done
    page.taken()
    other_session()
    page.until(shows("sp-table", "other-fake"), timeout=25.0, tick=True)
    page.until(listed("other-fake"), tick=True)
    assert page.taken() + page.idle(30) == Counter()


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_changed_usage_figure_redraws_its_card_with_no_request(served, same_origin_board, streams, fast_stream, often, monkeypatch, browser):
    reading = {"percent": 11}

    async def quota(_self, _dormant=None):
        return [{"lane": "subscription-1", "fetchedAt": int(time.time() // 3600) * 3600000,
                 "limits": [{"kind": "session", "percent": reading["percent"], "resetsAt": None}]}]

    monkeypatch.setattr(Q.QuotaCache, "get", quota)
    page = Page(browser, served, "/")
    page.until(shows("q-cards", "11%"))
    time.sleep(1.0)
    page.taken()
    reading["percent"] = 77
    page.until(shows("q-cards", "77%"), timeout=5.0)
    assert page.taken() == Counter()


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_lane_page_follows_its_record_and_leaves_the_topic_with_the_page(served, same_origin_board, streams, fast_stream, often, browser):
    page = Page(browser, served, "/lane/subscription-2")
    streams.count(1)
    time.sleep(1.0)
    page.taken()
    browser.evaluate("window.__told = 0; SalaLive.on('lane', () => { window.__told += 1; })")
    browser.evaluate("window.dispatchEvent(new Event('online'))")
    page.until("window.__told > 0", timeout=5.0)   # the new stream says the record again, and brings it
    assert not page.idle(10)["/api/lanes/{lane}"]
    browser.evaluate("document.getElementById('ov-tab-sessions').click()")
    time.sleep(1.0)
    page.taken()
    assert not page.idle(120)["/api/lanes/{lane}"]


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_reply_reaches_the_open_chat_with_no_request(chat_screen, streams, fast_stream, browser):
    page = Page(browser, chat_screen, "/chat")
    page.until(says(ANSWERED), tick=True)
    page.answered()
    page.settle()
    append(chat_screen, human(ASKED_NEXT, 3), assistant(ANSWERED_NEXT, 4))
    page.until(says(ANSWERED_NEXT), tick=True)
    time.sleep(2.0)
    sent = page.taken() + page.idle(30)
    del sent["/api/chat/rendered"]   # the page's own report that the reply was seen, not a read
    assert sent == Counter(), dict(sent)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_lane_page_takes_its_record_from_the_stream(served, same_origin_board, streams, fast_stream, often, monkeypatch, browser):
    held = {}
    monkeypatch.setattr(LN, "state_of", lambda *_a: held.get("state") or {"state": "active"})
    page = Page(browser, served, "/lane/subscription-2")
    page.answered()
    page.settle()
    words = "document.body.textContent.includes(tl('ov.lane.notSetUp'))"
    assert not browser.evaluate(words)
    held["state"] = {"state": "not set up"}
    page.until(words, tick=True)
    time.sleep(1.0)
    sent = page.taken() + page.idle(30)
    assert sent == Counter(), dict(sent)


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_server_that_sends_no_answer_is_read(chat_screen, streams, fast_stream, browser):
    page = Page(browser, chat_screen, "/chat", scripts=(NO_STREAM_ANSWERS,))   # as a server from before answers came with the word
    page.until(says(ANSWERED), tick=True)
    page.answered()
    page.settle()
    append(chat_screen, human(ASKED_NEXT, 3), assistant(ANSWERED_NEXT, 4))
    page.until(says(ANSWERED_NEXT), tick=True)
    time.sleep(2.0)
    assert page.taken()["/api/chat/thread"]


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_with_no_stream_the_overview_reads_on_its_timers(served, same_origin_board, browser):
    page = Page(browser, served, "/lane/subscription-2")
    browser.evaluate("SalaLive.serving = () => false")
    sent = page.idle(120)
    for path in ("/api/overview", "/api/quota", "/api/spend", "/api/bedrock-key", "/api/lanes/{lane}"):
        assert sent[path], f"{path} was not read with no stream: {dict(sent)}"


# this browser shows two notices, and remembers which the page closed
SHOWN = """(() => { window.__closed = [];
  const note = (tag) => ({ tag, close() { window.__closed.push(tag); } });
  navigator.serviceWorker.getRegistration = async () => ({ getNotifications: async () => [note('seen-fake'), note('open-fake')] });
})()"""


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_withdrawn_notice_closes_over_the_stream(notifiers, served, same_origin_board, streams, fast_stream, browser):
    notifier = notifiers[0]
    page = Page(browser, served, "/", scripts=(SHOWN,))
    streams.count(1)
    page.answered()
    page.taken()
    notifier.path.parent.mkdir(parents=True, exist_ok=True)
    notifier.path.write_text(json.dumps({"since": time.time(), "done": {}, "held": [], "gone": ["seen-fake"]}))
    page.until("window.__closed.includes('seen-fake')", timeout=5.0)
    assert not browser.evaluate("window.__closed.includes('open-fake')")
    assert not page.taken()["/api/push/gone"]


# this browser shows a notice only once the test says so: a push delivered after its withdrawal was sent
LATE = """(() => { window.__closed = []; window.__late = false;
  navigator.serviceWorker.getRegistration = async () => ({ getNotifications: async () =>
    window.__late ? [{ tag: 'seen-fake', close() { window.__closed.push('seen-fake'); } }] : [] });
})()"""


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_notice_delivered_after_its_withdrawal_goes_within_a_minute(notifiers, served, same_origin_board, streams, fast_stream, browser):
    notifier = notifiers[0]
    notifier.path.parent.mkdir(parents=True, exist_ok=True)
    notifier.path.write_text(json.dumps({"since": time.time(), "done": {}, "held": [], "gone": ["seen-fake"]}))
    page = Page(browser, served, "/", scripts=(LATE,))
    streams.count(1)
    page.answered()
    page.taken()
    browser.evaluate("window.__late = true")
    sent = page.idle(70)
    assert browser.evaluate("window.__closed") == ["seen-fake"]
    assert not sent["/api/push/gone"], sent


# every EventSource the page opens, so a test can hand it an event
SOURCES = """(() => { const Real = window.EventSource; window.__sources = [];
  window.EventSource = class extends Real { constructor(...a) { super(...a); window.__sources.push(this); } }; })()"""


@pytest.mark.parametrize("served", [{"status": "idle"}], indirect=True)
def test_a_quota_word_with_no_figures_reads_the_route_once(served, same_origin_board, streams, fast_stream, browser):
    page = Page(browser, served, "/", scripts=(SOURCES,))
    streams.count(1)
    page.answered()
    page.settle()
    browser.evaluate("window.__sources.at(-1).dispatchEvent(new MessageEvent('changed', { data: JSON.stringify({ topic: 'quota' }) }))")
    time.sleep(1.0)
    assert page.taken() == Counter({"/api/quota": 1})
