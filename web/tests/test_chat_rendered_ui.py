"""The chat view's report of what it rendered (static/chatrendered.js -> POST /api/chat/rendered -> the delivered log), in a headless Chromium.

"The chat" is what was rendered on the owner's screen in sala's chat view and nothing else, so the log is written by the page, not by the server's answer.
Held here at 1280 x 800 and 390 x 844 (the same code path), against the real server and a real transcript:
  - a message the chat view shows is in the log, by its id as the page knows it (data-uuid) and with its first words; the turns the view keeps back and the
    tool calls are not (they are not on the screen), so `sala chat log --check` says 0 for what was shown and 1 for what was not;
  - a reload of the page logs nothing twice;
  - a message that is in the page and laid out but not on the screen is not in the log: its pane shifted out of the window sideways, faded out (its own
    opacity, or an ancestor's), or covered by a full-screen layer; it is logged once the cover is gone;
  - a hidden tab writes nothing (the messages that arrive or are drawn while the document is hidden are not reported), and the same messages are reported once
    the tab is visible again.

What a wrong answer costs: a message the owner never saw called delivered, or one he saw called not delivered. Runs in a headless Chromium when one is
installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import time
from pathlib import Path

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_kept_ui import open_real, stamp, write
from helpers_chat_session_view_ui import SIZES
from test_chatkeep import scenario

LOG = "chat-rendered.log"
_spec = importlib.util.spec_from_file_location("chatlog_cli", Path(__file__).resolve().parents[2] / "lib" / "chatlog.py")
CLI = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CLI)

HIDDEN = """(() => { window.__hidden = true;
  Object.defineProperty(document, 'visibilityState', { get: () => (window.__hidden ? 'hidden' : 'visible'), configurable: true });
  Object.defineProperty(document, 'hidden', { get: () => window.__hidden, configurable: true }); })()"""


def rows(served) -> list[list[str]]:
    p = served["settings"].sala_state_dir / LOG
    return [x.split("\t") for x in p.read_text().splitlines()] if p.exists() else []


def check(served, text: str) -> int:
    old = os.environ.get("SALA_TZ")
    out, err = io.StringIO(), io.StringIO()
    try:
        return CLI.main(["log", "--session", served["name"], "--check", text], str(served["settings"].sala_state_dir), out, err)
    finally:
        if old is not None:
            os.environ["SALA_TZ"] = old


STATE = """({ vis: document.visibilityState, view: document.body.classList.contains('chat-session'), pending: window.SalaChatRendered && window.SalaChatRendered.pending(), last: window.SalaChatRendered && window.SalaChatRendered.last,
  msgs: document.querySelectorAll('#chat > .msg[data-uuid]').length, innerHeight })"""


def wait_log(browser, served, n: int, secs: float = 15.0) -> bool:
    ok = _until(lambda: len(rows(served)) >= n, browser, secs)
    if not ok:
        print("NOT LOGGED", browser.evaluate(STATE), rows(served))
    return ok


def _until(cond, browser, secs: float) -> bool:
    end = time.time() + secs
    while time.time() < end:
        browser.evaluate("window.SalaChatRendered && window.SalaChatRendered.flush(); ''")
        if cond():
            return True
        time.sleep(0.3)
    return cond()


PLACE = """(() => { const out = { whole: [], touching: [], away: [], text: {} };
  for (const n of document.querySelectorAll('#chat > .msg.user[data-uuid], #chat > .msg.assistant[data-uuid]')) {
    if (!n.getClientRects().length || n.classList.contains('tools-only')) continue;
    const r = n.getBoundingClientRect(), u = n.dataset.uuid;
    out.text[u] = (n.querySelector('.md, .bubble') || n).textContent.trim().replace(/\\s+/g, ' ');
    if (r.top >= 0 && r.bottom <= innerHeight) out.whole.push(u);
    if (r.bottom > 0 && r.top < innerHeight) out.touching.push(u); else out.away.push(u);
  }
  return out; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_what_the_chat_view_shows_is_in_the_log_and_nothing_else(served, browser, monkeypatch, size):
    write(served, stamp(scenario()))
    open_real(browser, served, monkeypatch, size)
    assert wait_log(browser, served, 1)
    # The first report holds what was in view at the page's first look. Until headless Chromium draws a frame an older message keeps its placeholder height
    # (style.css, content-visibility), so more can come into view after that report. The page looks and the view is read in one task, on one layout.
    place = browser.evaluate("window.SalaChatRendered.look(); " + PLACE)
    assert place["whole"], "the chat view has messages in view"
    _until(lambda: set(place["whole"]) <= {r[2] for r in rows(served)}, browser, 15.0)     # that look's report is written
    got = {r[2]: r for r in rows(served)}
    assert set(place["whole"]) <= set(got), "every message wholly in view is in the log"
    assert set(got) <= set(place["touching"]), "nothing that is out of view is"
    assert all(r[1] == served["name"] and r[3] in ("user", "assistant") for r in got.values())
    for u in place["whole"]:
        assert got[u][5] and place["text"][u].startswith(got[u][5][:20])
        assert check(served, place["text"][u][:60]) == 0 and check(served, u) == 0      # `sala chat log --check` says it was shown
    for u in place["away"]:
        assert u not in got                                                                # a message scrolled out of view was not shown
        assert check(served, u) == 1
    for hidden in ("Checking.", "Another Claude session", "The slides are drawn.", "wake up"):
        assert check(served, hidden) == 1, hidden        # the turns the view keeps back were never on the screen


@pytest.mark.parametrize("size", SIZES)
def test_a_reload_logs_nothing_twice(served, browser, monkeypatch, size):
    write(served, stamp(scenario()))
    open_real(browser, served, monkeypatch, size)
    assert wait_log(browser, served, 2)
    before = rows(served)
    open_real(browser, served, monkeypatch, size)
    # the second load's report is answered, so the server has written whatever it was going to write
    assert _until(lambda: browser.evaluate("window.SalaChatRendered.last.status") == 200, browser, 15.0)
    after = rows(served)
    # One load may show a message the other did not: headless Chromium does not always draw a frame, and until it does an older message keeps its
    # placeholder height (style.css, content-visibility), which holds the oldest ones above the view. So a new line is fine, a second line for a message is not.
    assert after[:len(before)] == before
    assert len({r[2] for r in after}) == len(after) == len({r[4] for r in after}), "one line a message, by its id and by its text"


@pytest.mark.parametrize("size", SIZES)
def test_a_hidden_tab_writes_nothing_and_the_visible_one_does(served, browser, monkeypatch, size):
    write(served, stamp(scenario()))
    browser.send("Page.enable")
    # visibilityState alone, which chatrendered.js asks: a page whose document.hidden is true holds no stream (live.js), so its thread is never drawn
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HIDDEN + "; delete document.hidden;"})
    open_real(browser, served, monkeypatch, size)
    assert browser.evaluate("document.visibilityState") == "hidden"
    assert browser.evaluate("document.querySelectorAll('#chat > .msg').length") >= 1
    _until(lambda: False, browser, 5.0)                  # well past the debounce, with messages in the DOM and in view
    assert rows(served) == [], "a hidden tab reports nothing"
    browser.evaluate("window.__hidden = false; document.dispatchEvent(new Event('visibilitychange')); ''")
    assert wait_log(browser, served, 2), "the same messages are reported once the tab is visible"


# what makes a message laid out and "in view" vertically and yet not on the screen: each is put in the page before it draws, then taken away
COVERS = {
    "shifted-sideways": ("#chat { transform: translateX(-4000px) !important; }", False),
    "its-own-opacity-0": ("#chat > .msg { opacity: 0 !important; }", False),
    "an-ancestors-opacity-0": ("#chat { opacity: 0 !important; }", False),
    "faded-by-both": ("#chat { opacity: 0.5 !important; } #chat > .msg { opacity: 0.1 !important; }", False),
    "a-full-screen-layer": ("", True),
}
COVER = """((css, layer) => { const put = () => { const s = document.createElement('style'); s.id = '__cover-style'; s.textContent = css; document.documentElement.appendChild(s);
  if (layer) { const d = document.createElement('div'); d.id = '__cover-layer'; d.style.cssText = 'position:fixed;inset:0;z-index:2147483000;background:#fff'; document.body.appendChild(d); } };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', put); else put(); })(%s, %s)"""
UNCOVER = "document.querySelectorAll('#__cover-style, #__cover-layer').forEach((n) => n.remove()); ''"


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("cover", COVERS)
def test_a_message_that_is_not_on_the_screen_is_not_logged_until_it_is(served, browser, monkeypatch, size, cover):
    css, layer = COVERS[cover]
    write(served, stamp(scenario()))
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": COVER % (json.dumps(css), "true" if layer else "false")})
    open_real(browser, served, monkeypatch, size)
    assert browser.evaluate("document.querySelectorAll('#chat > .msg[data-uuid]').length") >= 1
    assert browser.evaluate("!!document.querySelector('#__cover-style')"), "the cover is in the page"
    _until(lambda: False, browser, 5.0)                  # well past the debounce, with the messages in the DOM, laid out and inside the window's height
    assert rows(served) == [], f"{cover}: nothing the owner could not see is reported"
    browser.evaluate(UNCOVER)
    assert wait_log(browser, served, 2), "the same messages are reported once they are on the screen"

