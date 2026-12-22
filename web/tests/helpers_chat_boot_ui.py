"""Helpers that other web test files import, moved here from the test file that first defined them."""

import asyncio
import json
import os
import time
import urllib.error
import urllib.request
from sala_web import app as APP
from sala_web import sessions as S
from starlette.responses import PlainTextResponse

from conftest import CWD, NAME, register_session, transcript_file, transcript_line
from helpers_chat_session_view_ui import NO_LAYER
from helpers_sleeping_sessions import SLEEP_UUID
from test_chat_session_view import EN_T, KO_T

LABEL = "Demo One"

WORDS = {"en": EN_T, "ko": KO_T}

PICKS = [t[k] for t in WORDS.values() for k in ("ui.chat.pick", "app.pickSession")]

# how late each read answers, in ms (the first prefix that matches): the sessions before api/chat, so the chat is open for a while with its label unknown
READS = [["api/chat", 1600], ["api/sessions", 700], ["api/", 300]]

STREAM_MS = 500

RECORDER = """(() => {
  const frames = window.__frames = [];
  const seen = (n) => n.checkVisibility({ checkVisibilityCSS: true, visibilityProperty: true });
  const text = (root, shown = seen) => { if (!root) return ""; let out = ""; const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n; (n = walk.nextNode());) if (shown(n.parentElement)) out += n.data; return out.trim(); };
  // The v3 page draws no header (#top is display: none; the bar and the sidebar show instead), but app.js still writes the session's name into the header's name
  // and chatboot.js still hides it with visibility: so a frame reads the name by its own visibility and display, which is what the page and the script do to it.
  const named = (n) => { const cs = getComputedStyle(n); return cs.visibility === "visible" && cs.display !== "none"; };
  const read = () => {
    const name = document.querySelector("#title .name"), chat = document.querySelector("#chat"), root = document.documentElement;
    const pane = document.querySelector("#chat-pane"), strip = document.querySelector("#chat-strip"), bar = document.querySelector("#chat-strip-wait");
    if (name) frames.push({ t: performance.now(), head: text(name, named), chat: text(chat).slice(0, 400), raw: name.textContent,
      pick: !!document.querySelector('#chat > [data-i18n="ui.chat.pick"]'), msgs: document.querySelectorAll("#chat > .msg").length,
      loading: !!document.querySelector('#chat > .empty[data-i18n="app.loadingTranscript"]'), on: !!strip && !strip.hidden,
      rows: strip ? [...strip.querySelectorAll(".kept-row")].filter(seen).length : 0, bar: !!bar && seen(bar),
      tabs: bar ? [...bar.querySelectorAll("[role=tab]")].filter(seen).length : 0, narrow: root.clientWidth <= 760,
      below: pane ? Math.round(pane.scrollHeight - pane.scrollTop - pane.clientHeight) : 0, wide: pane ? pane.scrollWidth - pane.clientWidth : 0,
      hold: root.hasAttribute("data-chat-boot"), over: root.scrollWidth - root.clientWidth });
    requestAnimationFrame(read);
  };
  requestAnimationFrame(read);
})();"""

SLOW = """(() => {
  const READS = %s, FAIL = %s, NAMED = %s, real = window.fetch.bind(window);
  // with NAMED (the session's bare name): resolves once the recorder has a frame that `is` accepts; without it, at once
  const recorded = (is) => new Promise((r) => { const look = () => (NAMED === null || window.__frames.some(is) ? r() : setTimeout(look, 20)); look(); });
  window.fetch = (url, opts) => { const u = String(url), hit = READS.find(([p]) => u.startsWith(p));
    return new Promise((r) => setTimeout(r, hit ? hit[1] : 0)).then(() => u === "api/chat" && recorded((f) => f.raw === NAMED)).then(() => {
      if (FAIL.some((p) => (p.endsWith("$") ? u === p.slice(0, -1) : u.startsWith(p)))) throw new TypeError("staged: the read failed");
      return real(url, opts); }); };
  const Real = window.EventSource;
  window.EventSource = class {
    static CLOSED = 2;
    constructor(url) { this.on = []; this.es = null; this.shut = false;
      setTimeout(() => recorded((f) => f.loading).then(() => {
        if (this.shut) return; this.es = new Real(url); for (const [t, f] of this.on) this.es.addEventListener(t, f); }), %d); }
    addEventListener(t, f) { if (this.es) this.es.addEventListener(t, f); else this.on.push([t, f]); }
    close() { this.shut = true; if (this.es) this.es.close(); }
    get readyState() { return this.es ? this.es.readyState : this.shut ? 2 : 0; }
  };
})();"""


def prepare(browser, served, monkeypatch, lang="en", fail=(), extra=(), broken=None, reads=READS, stream_ms=STREAM_MS, in_turn=False, layer=False) -> None:
    """The recorder and the delays, ahead of every document the page loads from here on. `fail`: the reads that throw, by prefix (ending in "$": that address
    alone). `broken`: a static file served as a script that throws; `reads` and
    `stream_ms`: how late the reads and the transcript's stream answer. `in_turn`, for check_chat_load: also, api/chat is not asked for before a frame has shown
    the header's bare name, nor the stream before one has shown the loading line. The delays alone do not order these: a slow server or a late frame undoes them."""
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"lang": lang}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        assert r.status == 200
    monkeypatch.setenv("SALA_CHAT_NAME", LABEL)
    real = APP.RevalidatedStatic.get_response

    async def get_response(self, path, scope):
        if path == broken:
            return PlainTextResponse("throw new Error('staged');", media_type="text/javascript")
        if path != "i18n-en.js":
            return await real(self, path, scope)
        await asyncio.sleep(1.0)          # the first script at the end of the body: the served markup is on screen while it is on its way
        resp = await real(self, path, scope)
        resp.headers["Cache-Control"] = "no-store"   # on every load: a browser would otherwise keep it and not ask again (app.py RevalidatedStatic)
        return resp

    monkeypatch.setattr(APP.RevalidatedStatic, "get_response", get_response)
    browser.send("Page.enable")
    # the chat view's thread is asked for as the page starts (chatboot.js), not after the stream: it is made as late as the stream, and then some for
    # app.js to have started, so that there is a while with the loading line up
    reads = [["api/chat/thread", stream_ms + 1500], *reads]
    for source in (*(() if layer else (NO_LAYER,)), RECORDER, SLOW % (json.dumps(reads), json.dumps(list(fail)), json.dumps(NAME if in_turn else None), stream_ms), *extra):
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})


def until(browser, expr: str, secs: float = 90.0) -> None:   # a bound for a machine under load: it ends as soon as the condition holds
    end, last = time.time() + secs, None
    while time.time() < end:
        try:
            if browser.evaluate(expr):
                return
        except RuntimeError as e:        # the document was replaced under the call
            last = e
        time.sleep(0.1)
    state = browser.evaluate("({ url: location.href, last: (window.__frames || []).slice(-1)[0] })")
    raise AssertionError(f"never true: {expr}; the page: {state}; last error: {last}")


def chat_hop(served) -> None:
    """/chat is the page itself (the chat view, no redirect)."""
    with urllib.request.urlopen(served["url"] + "/chat", timeout=60) as r:
        assert r.status == 200 and r.geturl() == served["url"] + "/chat", r.geturl()


def load(browser, served, monkeypatch, size, path: str, chat=NAME) -> None:
    """A real load of `path` under the served root at `size`, with SALA_CHAT_SESSION=`chat` (None: unset)."""
    if chat is None:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    else:
        monkeypatch.setenv("SALA_CHAT_SESSION", chat)
    browser.send("Page.navigate", {"url": "about:blank"})
    until(browser, "location.href === 'about:blank'", 10.0)
    browser.width, browser.height = size
    if path == "chat":
        chat_hop(served)   # the address of the chat view is the page itself, no redirect
    url = f"{served['url']}/{path}"
    if size[0] < 700:
        browser.open(url, dark=True)
    else:
        browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": False})
        browser.send("Page.navigate", {"url": url})


def frames(browser) -> list[dict]:
    time.sleep(0.5)                     # a few frames of the end state
    return browser.evaluate("window.__frames")

NAME_EL = "document.querySelector('#title .name')"

LET_GO = "!document.documentElement.hasAttribute('data-chat-boot')"

CHAT_DRAWN = (f"location.protocol === 'http:' && !!{NAME_EL} && {NAME_EL}.textContent === '{LABEL}' && "
              f"document.querySelectorAll('#chat > .msg').length >= 1 && {LET_GO}")


def check_chat_load(seen: list[dict], lang: str) -> None:
    assert seen, "no frame was recorded"
    for f in seen:
        assert f["head"] in ("", LABEL), f                                      # never the served header, the bare name or "not running"
        assert not any(p in f["chat"] for p in PICKS), f
        assert f["over"] <= 0, f
    # the recorder was there for the steps that used to show: the served markup, and the chat open ahead of its label
    assert any(f["pick"] and f["hold"] and f["head"] == "" and f["chat"] == "" for f in seen), seen[:5]
    assert any(f["raw"] == NAME and f["hold"] and f["head"] == "" for f in seen), "the bare name was never held back"
    assert any(f["chat"] == WORDS[lang]["app.loadingTranscript"] for f in seen), "the loading line, in the page's language"
    assert (seen[-1]["head"], seen[-1]["hold"]) == (LABEL, False) and seen[-1]["msgs"] >= 1, seen[-1]

# ── inside the page ──────────────────────────────────────────────────────────
OTHER_SAYS = "words of the other session"


def second_session(served) -> None:
    sid, pid = "bbbbbbbb-0000-4000-8000-000000000002", os.getppid()
    (served["settings"].claude_dir / "sessions" / f"{pid}.json").write_text(json.dumps(
        {"pid": pid, "sessionId": sid, "name": "demo-other", "cwd": CWD, "status": "idle", "tmux": "x:@1.%1", "procStart": S.proc_start(pid)}))
    transcript_file(served).with_name(sid + ".jsonl").write_text(
        transcript_line("user", [{"type": "text", "text": "hello"}], "o-1", human=True)
        + transcript_line("assistant", [{"type": "text", "text": OTHER_SAYS}], "o-2", model="claude-opus-5-5"))
    register_session(served, "demo-other", sid)   # outside Advanced the page opens it by its id

# ── the rows above the thread ────────────────────────────────────────────────
# api/chat answers at once (a stand-in with two moves that wait) and the thread comes late, so the strip is on all the while the loading line stands
QUICK = [["api/sleeping/", 1200], ["api/sessions", 300], ["api/", 100]]

LATE_STREAM_MS = 1200

ROWS = 1     # the kept-back switch

TABS = 0     # the pinned part draws no tab at any width (the top is the phone's: the drawer's rows open the list); the waiting messages are the band above the input


def tabs_drawn(f: dict) -> int:
    """The tabs a frame `f` shows: none, on a phone or on a wide screen."""
    return TABS

PANE = """(() => { const box = (s) => document.querySelector(s).getBoundingClientRect(), p = document.querySelector('#chat-pane');
  return { paneTop: box('#chat-pane').top, paneBottom: box('#chat-pane').bottom, stripTop: box('#chat-strip').top, stripBottom: box('#chat-strip').bottom,
    stripH: box('#chat-strip').height, barTop: box('#chat-strip-wait').top, barBottom: box('#chat-strip-wait').bottom, barH: box('#chat-strip-wait').height,
    top: p.scrollTop, below: p.scrollHeight - p.scrollTop - p.clientHeight, wide: p.scrollWidth - p.clientWidth }; })()"""


def long_thread() -> str:
    """A thread many screens long, every turn the owner's own, so none is kept back."""
    return "".join(transcript_line("user", [{"type": "text", "text": f"question {i}"}], f"long-u{i}", human=True)
                   + transcript_line("assistant", [{"type": "text", "text": f"answer {i}: " + "a line of the reply. " * 12}], f"long-a{i}", model="claude-opus-5-5")
                   for i in range(30))


def check_rows(seen: list[dict]) -> None:
    for f in seen:
        assert not (f["loading"] and f["rows"]), f                   # never above a thread still loading
        assert f["over"] <= 0 and f["wide"] <= 0, f
    # the case was staged: the strip was on (api/chat had answered) while the loading line stood, which is where its rows showed; the pinned part stood there too
    waited = [f for f in seen if f["loading"] and f["on"]]
    assert waited, "the strip was never on while the thread loaded"
    assert all(f["bar"] and f["tabs"] == tabs_drawn(f) for f in waited), waited[:3]


def check_rows_above_a_long_thread(browser, rows: int = ROWS) -> None:
    """The thread is in and the view is at its end: the strip is in the pane, scrolled out above; at the top it is under the pinned bar. `rows`: how many of its rows
    show (none with the chat layer on, whose sheet hides the kept-back switch: the strip then takes no height)."""
    end = browser.evaluate(PANE)
    assert (end["stripH"] > 0) is (rows > 0) and end["top"] > 0 and end["below"] <= 1 and end["wide"] <= 0, end
    assert end["stripBottom"] <= end["paneTop"] + 1, end
    phone = browser.evaluate("innerWidth <= 760")
    assert end["barH"] <= 0.5, end      # the bar has no height at any width, its controls float over the pane
    top = browser.evaluate(f"(document.querySelector('#chat-pane').scrollTop = 0, {PANE})")     # one call: nothing scrolls between the two
    if phone:
        assert top["paneTop"] + 51 <= top["stripTop"] <= top["stripBottom"] <= top["paneBottom"], top      # under the floating controls
    else:
        assert top["paneTop"] - 1 <= top["stripTop"] <= top["stripBottom"] <= top["paneBottom"], top      # a wide screen's pane has no room kept for the controls


LANGS = ["en", "ko"]


def steps(seen: list[dict]) -> list[tuple[str, str]]:
    """What was on screen, in order: (header, thread), a step shorter than 150 ms (between two scripts of one load) left out."""
    runs: list[tuple[tuple[str, str], float]] = []
    for f in seen:
        key = (f["head"], f["chat"])
        if not runs or runs[-1][0] != key:
            runs.append((key, f["t"]))
    kept = [k for i, (k, t) in enumerate(runs) if i == len(runs) - 1 or runs[i + 1][1] - t >= 150]
    return [k for i, k in enumerate(kept) if i == 0 or kept[i - 1] != k]
