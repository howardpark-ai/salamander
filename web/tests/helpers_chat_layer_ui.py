"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json

from conftest import transcript_file
from test_bang_live import LIVE_EVENT


def write(served, *lines: dict) -> None:
    transcript_file(served).write_text("".join(json.dumps(d) + "\n" for d in lines), encoding="utf-8")


def append(served, *lines: dict) -> None:
    with transcript_file(served).open("a", encoding="utf-8") as f:
        f.write("".join(json.dumps(d) + "\n" for d in lines))


def strip_only(doc: dict) -> str:
    """The script that makes api/chat (the strip) answer `doc`; api/chat/thread stays the server's."""
    return """(() => { const real = window.fetch.bind(window);
      window.fetch = (u, o) => String(u) === 'api/chat'
        ? Promise.resolve(new Response(JSON.stringify(Object.assign({ count: (%s.motion || []).length }, %s)), { headers: { 'Content-Type': 'application/json' } })) : real(u, o); })()""" % (json.dumps(doc), json.dumps(doc))

WAITING = {"running": True, "command": "sleep 20", "uuid": "b-1", "text": "code: ABCD-1234"}

# one block, and nothing that is shown stands under it
LIVE_LAST = """(() => { const shown = [...document.querySelector('#chat').children].filter((n) => n.getClientRects().length);
  return document.querySelectorAll('#live-bang').length === 1 && shown.pop() === document.querySelector('#live-bang'); })()"""


def live(browser, event: dict) -> None:
    browser.evaluate(LIVE_EVENT % json.dumps(event))
