"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import pytest
import time

from conftest import CHAT_READY, NAME, transcript_line
from helpers_board_items_ui import wait_for
from helpers_unread_filter import SIDE_IN

WORD = "w" * 300

URL = "https://example.com/" + "a-very-long-path-segment/" * 12 + "end?query=" + "q" * 120

CODE = "const veryLongLine = " + "someFunction(argumentNumberOne, argumentNumberTwo, argumentNumberThree) + " * 6 + "done;"

TABLE = "| " + " | ".join(f"column-{i}-with-a-long-heading" for i in range(8)) + " |\n|" + "---|" * 8 + "\n| " + " | ".join("x" * 40 for _ in range(8)) + " |\n"

PHONE, DESKTOP = (390, 844), (1280, 800)

SIZES = [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")]


def api_chat(**over) -> dict:
    """What GET api/chat answers for the chat session (chatpage.assemble's shape), with what a test changes."""
    d = {"configured": True, "session": NAME, "name": "Ada", "present": "live", "busy": False,
         "keptToday": 7, "keptTodayFloor": False,
         "waiting": [{"id": "item#1", "subject": "Approve the demo budget", "url": "https://example.com/moves/1"},
                     {"id": "item#2", "subject": "Pick a venue", "url": "https://example.com/moves/2"}],
         "motion": [{"text": "drawing slide 4", "at": int(time.time())}]}
    d.update(over)
    return d


def stub(doc: dict) -> str:
    """api/chat answers `window.__chat` (a test changes it live); the rest of the page talks to the real server, the chat session's row (api/chat/session) among it."""
    return """(() => {
  const real = window.fetch.bind(window), json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  window.__chat = %s;
  window.fetch = (url, opts) => String(url).startsWith("api/chat") && !String(url).startsWith("api/chat/session") ? Promise.resolve(json(Object.assign({ count: (window.__chat.motion || []).length }, window.__chat))) : real(url, opts);
})()""" % json.dumps(doc)


def hostile_transcript() -> str:
    reply = f"Here: {WORD}\n\n{URL}\n\n```\n{CODE}\n```\n\n{TABLE}\n`{'c' * 200}`\n"
    # the owner's own turn (a line he typed: the chat session keeps back a user line that has no human origin; the hostile text inside a kept line is test_chat_kept_ui.py's)
    return (transcript_line("user", [{"type": "text", "text": f"{WORD} {URL}"}], "h-1", human=True)
            + transcript_line("assistant", [{"type": "text", "text": reply}], "h-2", model="claude-opus-5-5"))


def code_transcript() -> str:
    return (transcript_line("user", [{"type": "text", "text": "show me the code"}], "p-1", human=True)
            + transcript_line("assistant", [{"type": "text", "text": "Here it is.\n\n```sh\nsala ls\n```\n\nAnd a second paragraph that is long enough to wrap onto a few "
                                             "lines in a narrow window, so the width of the text matters.\n"}], "p-2", model="claude-opus-5-5"))

# A page whose layer files (chatlayer.js, chatanswer.js) are not there: the shared script finds no window.SalaThreadLayer or window.SalaAnswerFrame and draws the chat
# session's thread itself, as it does for a sleeping chat session. Most tests of the session view's own drawing open the page this way; the layer's tests ask
# for the layer (open_page(..., layer=True)).
NO_LAYER = """(() => { for (const k of ['SalaThreadLayer', 'SalaAnswerFrame'])
  Object.defineProperty(window, k, { get: () => undefined, set: () => {}, configurable: true }); })()"""


def open_page(browser, served, monkeypatch, size, doc=None, chat=NAME, hash_=None, ready=True, layer=False) -> None:
    """The page at `size` with SALA_CHAT_SESSION=`chat` (None: unset) and api/chat answering `doc` (None: the real answer); `layer`: the chat session's own layer
    (without it the page is drawn as if the layer's files had not loaded)."""
    if chat is None:
        monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    else:
        monkeypatch.setenv("SALA_CHAT_SESSION", chat)
    browser.send("Page.enable")
    browser.send("Page.navigate", {"url": "about:blank"})           # a second open in one test must be a real load, not a change of the hash
    assert wait_for(browser, "location.href === 'about:blank'", 10.0)
    if not layer:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": NO_LAYER})
    if doc is not None:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(doc)})
    browser.width, browser.height = size
    url = f"{served['url']}/{hash_ if hash_ is not None else '#s=' + NAME}"
    if size[0] < 700:
        browser.open(url, dark=True)
    else:   # a desktop: the sidebar pinned open
        browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": False})
        browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
        browser.send("Page.navigate", {"url": url})
    browser.wait_ready(CHAT_READY if ready else "")


def phone(size) -> bool:
    return size[0] < 700


def drawer_open(browser) -> None:
    if browser.evaluate("document.getElementById('sidebar').getBoundingClientRect().left") != 0:
        browser.evaluate("document.querySelector('#side-open').click(); ''")
    assert wait_for(browser, SIDE_IN, 5.0)

MEASURE_PARITY = """(() => {
  const props = ['display', 'position', 'fontFamily', 'fontSize', 'fontWeight', 'lineHeight', 'color', 'backgroundColor', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft',
                 'marginRight', 'marginLeft', 'borderTopWidth', 'borderTopColor', 'borderRadius', 'letterSpacing', 'opacity'];
  const one = (sel, pos) => { const n = document.querySelector(sel); if (!n) return null; const r = n.getBoundingClientRect(), cs = getComputedStyle(n);
    const o = { w: Math.round(r.width * 10) / 10, h: Math.round(r.height * 10) / 10, left: Math.round(r.left * 10) / 10 }; if (pos) o.top = Math.round(r.top * 10) / 10;
    for (const p of props) o[p] = cs[p]; return o; };
  return { header: one('#shell-top', true), bar: one('#v3-bar', true), title: one('#title .name', true), composer: one('#composer', true), input: one('#composer-editor', true), send: one('#send', true), attach: one('#attach', true),
           bubble: one('#chat .msg.user .bubble'), copy: one('#chat .code-copy'), userMsg: one('#chat .msg.user'), assistantMsg: one('#chat .msg.assistant'),
           ts: one('#chat .msg.assistant .md p'), md: getComputedStyle(document.querySelector('#chat .msg.assistant .md')).maxWidth,
           mdW: document.querySelector('#chat .msg.assistant .md').getBoundingClientRect().width,
           fontSize: getComputedStyle(document.querySelector('#chat .msg.assistant .md')).fontSize, scrollW: document.documentElement.scrollWidth, innerW: innerWidth }; })()"""

# ── no sideways scroll ───────────────────────────────────────────────────────
MEASURE = r"""(() => {
  const vw = document.documentElement.clientWidth, root = document.scrollingElement, out = [], scrollers = [];
  const sidebar = document.getElementById('sidebar'), open = sidebar.getBoundingClientRect().left >= 0;
  for (const n of document.querySelectorAll('#sidebar *, #chat-strip, #chat-strip *, #chat, #chat *, #composer, #composer *, #shell-top, #shell-top *, #v3-bar, #v3-bar *')) {
    if (!open && sidebar.contains(n)) continue;       // a shut drawer is off the screen on purpose
    if (n.closest('.md table')) continue;             // sala's own rule for every session: a table wider than the thread scrolls inside its own block (.md table), the page never does
    const cs = getComputedStyle(n);
    if (cs.display === 'none' || !n.getClientRects().length) continue;
    const r = n.getBoundingClientRect();
    if (r.width && (r.right > vw + 0.5 || r.left < -0.5)) out.push((n.id || n.className || n.tagName) + ' ' + (n.textContent || '').trim().slice(0, 24) + ' ' + Math.round(r.left) + '-' + Math.round(r.right));
    if ((cs.overflowX === 'auto' || cs.overflowX === 'scroll') && n.scrollWidth > n.clientWidth + 0.5 && !n.matches('.cm-scroller, .cm-content, #input, #composer-editor *')) scrollers.push(n.tagName + '.' + (n.id || n.className));
  }
  const pane = document.getElementById('chat-pane'), strip = document.getElementById('chat-strip'), pin = document.getElementById('chat-strip-wait');
  return { vw, page: [root.scrollWidth, root.clientWidth], body: [document.body.scrollWidth, document.body.clientWidth], pane: [pane.scrollWidth, pane.clientWidth],
           strip: [strip.scrollWidth, strip.clientWidth, strip.getBoundingClientRect().right], pin: [pin.scrollWidth, pin.clientWidth, pin.getBoundingClientRect().right], outside: out.slice(0, 8), scrollers, open,
           waiting: pin.querySelectorAll('#chat-strip-wait-panel .wait-row').length, motion: document.querySelectorAll('#chat-strip-onit-panel .back-row').length, msgs: document.querySelectorAll('#chat > .msg').length }; })()"""


def check(m: dict, where: str) -> None:
    assert m["page"][0] <= m["page"][1] and m["body"][0] <= m["body"][1], f"{where}: the page scrolls sideways: {m}"
    assert m["pane"][0] <= m["pane"][1], f"{where}: the pane scrolls sideways: {m}"
    assert m["strip"][0] <= m["strip"][1] and m["strip"][2] <= m["vw"] + 0.5, f"{where}: the strip is wider than the window: {m}"
    assert m["pin"][0] <= m["pin"][1] and m["pin"][2] <= m["vw"] + 0.5, f"{where}: the pinned line is wider than the window: {m}"
    assert m["scrollers"] == [], f"{where}: something scrolls by its own overflow: {m}"
    assert m["outside"] == [], f"{where}: something ends outside the window: {m}"
