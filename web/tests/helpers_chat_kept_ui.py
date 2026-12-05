"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time

from conftest import transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import open_page

OWNER = "Rowan"


def stamp(lines: list[dict], end_ms: int | None = None) -> list[dict]:
    """The lines with the clock of the last few seconds (the count is of today), in order."""
    end = (end_ms or int(time.time() * 1000)) - 1000
    out = []
    for i, d in enumerate(lines):
        d = json.loads(json.dumps(d))
        t = end - (len(lines) - i) * 5
        d["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t / 1000)) + ".%03dZ" % (t % 1000)
        out.append(d)
    return out


def write(served, lines: list[dict]) -> None:
    transcript_file(served).write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")


def open_real(browser, served, monkeypatch, size, **kw) -> None:
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    open_page(browser, served, monkeypatch, size, None, **{"hash_": "chat", **kw})   # the chat view, v3's address "/chat"; no layer by default: with the layer (chatlayer.js) the thread draws no kept line
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden && document.querySelector('#chat-strip .count') !== null", 15.0)

LINES = """(() => { const chat = document.querySelector('#chat'), shown = (n) => n.getClientRects().length > 0;
  const kept = [...chat.querySelectorAll(':scope > .msg.kept')];
  return { kept: kept.length, visible: kept.filter(shown).length, count: (document.querySelector('#chat-strip .count') || {}).textContent || '',
           on: document.body.classList.contains('chat-kept-on'), text: kept.map((n) => n.textContent.trim()),
           page: document.body.innerText,
           dom: chat.textContent + ' | ' + document.querySelector('#chat-strip').textContent + ' | ' + chat.innerHTML,
           sw: (() => { const s = document.querySelector('#chat-strip-kept'); return s ? { disabled: s.disabled, checked: s.checked } : null; })(),
           soon: document.querySelector('#chat-strip .kept-toggle').textContent.includes('not active') }; })()"""


def click_switch(browser) -> None:
    browser.evaluate("document.querySelector('#chat-strip-kept').click(); ''")
