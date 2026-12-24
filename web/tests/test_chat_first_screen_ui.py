"""A session's long history shows its newest messages first and adds the older ones after that screen is on view, in a headless Chromium.

Held here against the real server, with a transcript of 160 messages:
  - rows are on the screen before all of them are built, and the finished chat is the same, row for row, as one drawn all at once;
  - a reader who scrolls up before the older rows are in keeps the message they are reading where it is;
  - a message that arrives meanwhile goes to the end, and a late tool result still lands inside its call;
  - another session opened meanwhile gets none of the first one's rows.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest
from conftest import CWD, NAME, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import append, write
from helpers_chat_session_view_ui import PHONE, open_page
from helpers_chat_held import shifted
from sala_web import sessions as S
from test_strip_facts import assistant, say, use, user

OTHER = "demo-other"
OTHER_SID = "bbbbbbbb-0000-4000-8000-000000000001"

ROWS = "[...document.querySelectorAll('#chat > .msg[data-uuid]')].map((n) => n.dataset.uuid)"
COUNT = "document.querySelectorAll('#chat > .msg[data-uuid]').length"

# the number of rows at the first frame that shows any
FIRST_FRAME = """(() => { const look = () => { const n = document.querySelectorAll('#chat > .msg[data-uuid]').length;
  if (n) window.__first = n; else requestAnimationFrame(look); }; requestAnimationFrame(look); })()"""

# holds the older rows back until __release(), so that a test can act while the chat is half drawn
HOLD = """(() => { const real = window.setTimeout.bind(window), held = []; let on = true;
  window.setTimeout = (fn, ms, ...rest) => { if (on && typeof fn === 'function' && fn.name === 'step') { held.push(fn); return 0; } return real(fn, ms, ...rest); };
  window.__release = () => { on = false; for (const fn of held.splice(0)) fn(); }; })()"""

# one "now" for the page: the times on the rows ("5 min ago") cannot tick over between two draws that are compared
STILL_CLOCK = "(() => { const t = Date.now(); Date.now = () => t; })()"


def tool_result(uuid: str, sec: int, ident: str, text: str) -> dict:
    return user(uuid, sec, [{"type": "tool_result", "tool_use_id": ident, "content": text}], origin=None)


def history() -> list[dict]:
    """160 messages: a call near the top that has no result yet, and a call just before the newest 30 whose result is among them."""
    lines = []
    for i in range(80):
        lines += [user(f"u{i}", 2 * i, f"Question {i} about the plan"), assistant(f"a{i}", 2 * i + 1, say(f"Answer {i}.\n\n- one\n- two"))]
    lines[11] = assistant("a5", 11, use("late", "Bash", command="sleep 60"), stop="tool_use")
    lines[127] = assistant("a63", 127, use("near", "Bash", command="ls"), stop="tool_use")
    lines[131] = tool_result("r1", 131, "near", "a file list")
    return lines


def open_history(browser, served, monkeypatch, *scripts: str) -> list[dict]:
    lines = shifted(history(), time.time() - 1000)
    write(served, *lines)
    browser.send("Page.enable")
    for source in scripts:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
    open_page(browser, served, monkeypatch, PHONE, chat=None)
    return lines


def at_end(browser) -> bool:
    return browser.evaluate("(() => { const p = document.querySelector('#chat-pane'); return p.scrollHeight - p.scrollTop - p.clientHeight < 80; })()")


def test_the_newest_rows_show_first_and_the_finished_chat_is_the_one_drawn_at_once(served, browser, monkeypatch):
    lines = open_history(browser, served, monkeypatch, FIRST_FRAME, STILL_CLOCK)
    uuids = [d["uuid"] for d in lines if d["uuid"] != "r1"]   # the result is drawn inside its call, not as a row
    assert wait_for(browser, f"{COUNT} === {len(uuids)}", 20.0)
    assert 0 < browser.evaluate("window.__first") < len(uuids)
    assert browser.evaluate(ROWS) == uuids
    assert browser.evaluate("document.querySelector('[data-uuid=a63] .result-slot').textContent").startswith("a file list")
    assert wait_for(browser, "document.querySelector('#chat').firstChild.className.startsWith('older')", 5.0)
    assert at_end(browser)
    in_steps = browser.evaluate("document.querySelector('#chat').innerHTML")
    # the reference: a page in a hidden tab draws the whole tail in one step
    browser.evaluate("""(() => { const real = showTail; showTail = (...args) => { Object.defineProperty(document, 'hidden', { get: () => true, configurable: true });
      try { real(...args); } finally { delete document.hidden; } window.__whole = true; }; selectSession(state.selected, { force: true }); })()""")
    assert wait_for(browser, "!!window.__whole", 20.0)
    assert wait_for(browser, f"{COUNT} === {len(uuids)}", 20.0)
    assert wait_for(browser, f"document.querySelector('#chat').innerHTML === {json.dumps(in_steps)}", 10.0)


def test_a_reader_who_scrolls_up_meanwhile_stays_on_the_same_message(served, browser, monkeypatch):
    open_history(browser, served, monkeypatch, HOLD)
    assert wait_for(browser, f"{COUNT} > 0", 20.0)
    assert browser.evaluate(COUNT) < 159
    browser.evaluate("const p = document.querySelector('#chat-pane'); p.scrollTop = Math.round(p.scrollHeight / 3); ''")
    assert wait_for(browser, "!chatScroll.pinned", 5.0)
    time.sleep(0.5)   # off-screen rows are measured as they come into view (content-visibility)
    at = browser.evaluate("(() => { const a = scrollAnchor(); return [a.uuid, a.off]; })()")
    browser.evaluate("window.__release(); ''")
    assert wait_for(browser, f"{COUNT} === 159", 20.0)
    top = f"(document.querySelector('#chat > [data-uuid=\"{at[0]}\"]').getBoundingClientRect().top - document.querySelector('#chat-pane').getBoundingClientRect().top)"
    assert wait_for(browser, f"Math.abs({top} - ({at[1]})) < 3", 5.0), (browser.evaluate(top), at)
    assert not browser.evaluate("chatScroll.pinned")


@pytest.mark.parametrize("drawn", ["while away", "after the return"])
def test_a_reader_who_looks_at_the_terminal_meanwhile_comes_back_to_the_same_message(served, browser, monkeypatch, drawn):
    open_history(browser, served, monkeypatch, HOLD)
    assert wait_for(browser, f"{COUNT} > 0", 20.0)
    browser.evaluate("const p = document.querySelector('#chat-pane'); p.scrollTop = Math.round(p.scrollHeight / 3); ''")
    assert wait_for(browser, "!chatScroll.pinned", 5.0)
    time.sleep(0.5)
    at = browser.evaluate("(() => { const a = scrollAnchor(); return [a.uuid, a.off]; })()")
    browser.evaluate("setTab('terminal'); ''")
    if drawn == "while away":
        browser.evaluate("window.__release(); ''")
        assert wait_for(browser, f"{COUNT} === 159", 20.0)
    browser.evaluate("setTab('chat'); ''")
    if drawn == "after the return":
        time.sleep(0.5)
        browser.evaluate("window.__release(); ''")
        assert wait_for(browser, f"{COUNT} === 159", 20.0)
    time.sleep(0.5)
    top = f"(document.querySelector('#chat > [data-uuid=\"{at[0]}\"]').getBoundingClientRect().top - document.querySelector('#chat-pane').getBoundingClientRect().top)"
    assert abs(browser.evaluate(top) - at[1]) < 3, (browser.evaluate(top), at)
    assert not browser.evaluate("chatScroll.pinned")


def test_a_message_that_arrives_meanwhile_goes_to_the_end_and_a_late_result_into_its_call(served, browser, monkeypatch):
    lines = open_history(browser, served, monkeypatch, HOLD)
    assert wait_for(browser, f"{COUNT} > 0", 20.0)
    now = time.time()
    append(served, *shifted([tool_result("r2", 0, "late", "done at last"), assistant("new", 1, say("A new reply."))], now))
    uuids = [d["uuid"] for d in lines if d["uuid"] != "r1"] + ["new"]
    assert wait_for(browser, f"{ROWS}.includes('new')", 20.0)
    assert browser.evaluate(ROWS) == uuids
    assert browser.evaluate("document.querySelector('[data-uuid=a5] .result-slot').textContent").startswith("done at last")
    browser.evaluate("window.__release(); ''")
    time.sleep(0.5)
    assert browser.evaluate(ROWS) == uuids   # nothing is put in twice
    assert at_end(browser)


def test_another_session_opened_meanwhile_gets_none_of_the_first_ones_rows(served, browser, monkeypatch):
    other = subprocess.Popen(["sleep", "600"])
    try:
        claude = served["settings"].claude_dir
        (claude / "sessions" / f"{other.pid}.json").write_text(json.dumps(
            {"pid": other.pid, "sessionId": OTHER_SID, "name": OTHER, "cwd": CWD, "status": "idle", "tmux": "y:@0.%1", "procStart": S.proc_start(other.pid)}))
        theirs = shifted([assistant(f"b{i}", i, say(f"Other {i}.")) for i in range(60)], time.time() - 500)
        transcript_file(served).with_name(f"{OTHER_SID}.jsonl").write_text("".join(json.dumps(d) + "\n" for d in theirs))
        open_history(browser, served, monkeypatch, HOLD)
        assert wait_for(browser, f"{COUNT} > 0 && state.byName.has('{OTHER}')", 20.0)
        assert browser.evaluate("state.selected") == NAME
        browser.evaluate(f"go('#s={OTHER}'); ''")
        assert wait_for(browser, f"{ROWS}.includes('b59')", 20.0)
        browser.evaluate("window.__release(); ''")
        assert wait_for(browser, f"{COUNT} === 60", 20.0)
        assert browser.evaluate(ROWS) == [d["uuid"] for d in theirs]
    finally:
        other.kill()
        other.wait()
