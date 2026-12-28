"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_onit_ui import MOVE_TAB, click
from helpers_chat_session_view_ui import PHONE, api_chat, open_page
from test_chatturns import assistant, human

OPEN = {"state": "open", "height": 200}

PAGE = """<!doctype html><meta charset="utf-8"><body style="margin:0;background:#345">stand-in frame
<script>
const ITEM = %(item)s, LOAD = %(load)d, FIRST = %(first)s;
const say = (data) => parent.postMessage(Object.assign({ source: "stackshot", kind: "answer-frame", v: 1, item: ITEM, height: 200, state: "open", typing: false }, data), "*");
const note = (path, body) => fetch(path, { method: "POST", body: JSON.stringify(Object.assign({ item: ITEM, load: LOAD }, body)) });
addEventListener("message", (e) => {
  if (e.data && e.data.test === "say") say(e.data.data);
  else note("/heard", { origin: e.origin, data: e.data });
});
if (FIRST) say(FIRST);
addEventListener("click", () => note("/heard", { tapped: true }));
const PRESS = { source: "stackshot", kind: "answer-frame", v: 1, item: ITEM, event: "pressed" };
if (%(presses)s) addEventListener("pointerdown", () => parent.postMessage(PRESS, "*"), true);
note("/ready", {});
</script>
"""

# A page that says its own height, as the board's does. A moment after it loads it takes its full size: `tall` px above a row of two words as wide as the
# frame, which wrap, 20 px taller, where a scrollbar takes room. A frame exactly as tall as the short page is a hair too small for it (the element 1 px
# below the row), as a browser's rounding of a frame's size can make the board's. `room` is the width a scrollbar takes from the page.
SIZED = """<!doctype html><meta charset="utf-8"><body style="margin:0;display:flow-root;background:#345">
<div id="above" style="height:20px"></div><div id="words" style="font-size:0;line-height:0"></div>
<div id="hair" style="position:absolute;width:1px;height:1px;display:none"></div>
<script>
setTimeout(() => {
  const half = document.documentElement.clientWidth / 2 - 3;
  above.style.height = "%(tall)dpx";
  for (let i = 0; i < 2; i++) words.insertAdjacentHTML("beforeend", `<span style="display:inline-block;vertical-align:top;height:20px;width:${half}px"></span>`);
  Object.assign(hair.style, { top: "%(under)dpx", display: "" });
}, 400);
let last = "";
const post = () => {
  const m = { source: "stackshot", kind: "answer-frame", v: 1, item: %(item)s, state: "open", typing: false,
    height: Math.ceil(document.body.getBoundingClientRect().height), room: innerWidth - document.documentElement.clientWidth };
  if (JSON.stringify(m) !== last) { last = JSON.stringify(m); parent.postMessage(m, "*"); }
};
post();                  // at once, as the board's does: the frame is hidden until it hears from it
setInterval(post, 50);   // a change is said by the clock: a headless Chromium does not always draw, and a ResizeObserver waits for a drawing
</script>
"""


class Frames:
    """The stand-in board: `loads` (item, query) of every frame page served, `ready` the loads whose script runs, `heard` what the page posted to a frame,
    `first[item]` what that item's frame says as it loads (None: nothing; unset: open, 200 px high), `sized[item]` makes its page one that says its own
    height (SIZED), `presses` the items whose frame says `pressed` on a pointerdown, as a board of today does."""

    def __init__(self):
        self.loads, self.ready, self.heard, self.first, self.sized, self.presses = [], [], [], {}, {}, set()
        frames = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                u = urlsplit(self.path)
                parts = u.path.strip("/").split("/")
                if len(parts) != 3 or parts[0] != "items" or parts[2] != "answer-frame" or not parts[1].isdigit():
                    self.send_error(404)
                    return
                item = parts[1]
                frames.loads.append((item, {k: v[0] for k, v in parse_qs(u.query).items()}))
                if item in frames.sized:
                    body = (SIZED % {"item": json.dumps(item), "tall": frames.sized[item], "under": frames.sized[item] + 20}).encode()
                else:
                    first = json.dumps(frames.first.get(item, OPEN))
                    body = (PAGE % {"item": json.dumps(item), "load": frames.count(item), "first": first,
                                    "presses": json.dumps(item in frames.presses)}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                (frames.ready if self.path == "/ready" else frames.heard).append(d)
                self.send_response(204)
                self.end_headers()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def url(self, n: int) -> str:
        return f"{self.origin}/items/{n}"

    def count(self, item: str) -> int:
        return sum(1 for i, _ in self.loads if i == item)

    def row(self, n: int, subject: str = "Approve the demo budget") -> dict:
        return {"id": f"item#{n}", "subject": subject, "url": self.url(n)}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


@pytest.fixture
def frames():
    f = Frames()
    yield f
    f.close()


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    """No setting of the machine's own, and the test's folder removed at its end."""
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

# Before any script of the page: api/chat (the strip) answers window.__chat, which a test changes; the thread stays the server's.
STUB = """(() => { if (window.top !== window) return; const real = window.fetch.bind(window); window.__chat = %s;
  window.fetch = (u, o) => String(u) === 'api/chat' ? Promise.resolve(new Response(JSON.stringify(Object.assign({ count: (window.__chat.motion || []).length }, window.__chat)), { headers: { 'Content-Type': 'application/json' } })) : real(u, o); })()"""

# the module's two waits, shortened for a test
TIMING = """(() => { if (window.top !== window) return;
  Object.defineProperty(window, 'SalaAnswerFrame', { configurable: true, get() {}, set(v) { Object.assign(v.timing, %s);
    Object.defineProperty(window, 'SalaAnswerFrame', { configurable: true, writable: true, value: v }); } }); })()"""

ROWS = "[...document.querySelectorAll('#chat-strip-wait-panel .wait-row')]"


def row(n: int) -> str:
    return f"{ROWS}.find((r) => r.querySelector('.wait-id').textContent === 'item#{n}')"


def until(ok, what: str, timeout: float = 15.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        if ok():
            return
        time.sleep(0.05)
    raise AssertionError(what)


def ready(frames: Frames, item: str, n: int = 1) -> None:
    until(lambda: sum(1 for r in frames.ready if r["item"] == item) >= n, f"frame {item} did not load {n} times: {frames.loads}")


def wait(browser, expr: str, timeout: float = 15.0) -> None:
    assert wait_for(browser, expr, timeout), expr


def talk(*replies: str) -> list[dict]:
    out = [human("Where do things stand?", 1)]
    for i, text in enumerate(replies):
        out.append(assistant(text, i + 1))
        if i + 1 < len(replies):
            out.append(human("And then?", i + 2))
    return out


def open_answer(browser, served, monkeypatch, waiting: list[dict], replies=("Nothing new to report.",), size=PHONE,
                timing: dict | None = None, listed: bool = True) -> None:
    """The chat session's page with `waiting` as its first list (opened unless `listed` is False) and `replies` in its thread."""
    write(served, *talk(*replies))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB % json.dumps(api_chat(waiting=waiting))})
    if timing:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": TIMING % json.dumps(timing)})
    open_page(browser, served, monkeypatch, size, layer=True)
    wait(browser, f"!document.querySelector('#chat-strip').hidden && {ROWS}.length === {len(waiting)}")
    if waiting and listed:
        wait(browser, "!document.querySelector('#chat-strip-wait').hidden")
        click(browser, MOVE_TAB)
        wait(browser, "!document.querySelector('#chat-strip-wait-panel').hidden")


def tap(browser, n: int) -> None:
    click(browser, f"{row(n)}.querySelector('button.ans-toggle')")
