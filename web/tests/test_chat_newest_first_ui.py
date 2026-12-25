"""The chat session's thread draws its newest messages first and the older ones after that screen (chatlayer.js startFill, app.js inSlices), in a headless Chromium.

Held here against the real server, with a synthetic thread of 200 messages:
  - at the first drawing the newest message is there and the oldest is not; in the end every message is there, the same as one drawing of all of them;
  - the reader's place does not move: at the bottom it stays at the bottom, scrolled up it stays on the same message;
  - while the older messages are still being built: a live message arrives under them, a reconnect keeps them coming, a jump to the oldest lands, and leaving
    the chat leaves none of them behind.

The older messages are held back by holding the steps that build them (HOLD), so "while they are still being built" is not a race.
Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import time

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_chat_boot_ui import OTHER_SAYS, second_session
from helpers_chat_held import shifted
from helpers_chat_layer_ui import append, write
from helpers_chat_session_view_ui import DESKTOP, PHONE, open_page
from helpers_timing_debug import wait_log
from test_strip_facts import assistant, say, user

PAIRS = 100   # one page of the thread (appconst.TAIL_N messages): nothing older is left to page in
TOTAL = 2 * PAIRS
NEWEST, OLDEST = f"a{PAIRS - 1}", "u0"

UUIDS = "[...document.querySelectorAll('#chat > .msg[data-uuid]')].map((n) => n.dataset.uuid)"
HTML = "[...document.querySelectorAll('#chat > .msg[data-uuid]')].map((n) => n.outerHTML.replace(/>[^<>]* ago</g, '>ago<'))"
FROM_BOTTOM = "(() => { const p = document.querySelector('#chat-pane'); return p.scrollHeight - p.scrollTop - p.clientHeight; })()"

# the steps that build the older messages (app.js inSlices) wait in window.__held until release()
HOLD = """(() => { const real = window.setTimeout.bind(window); window.__held = []; let on = true;
  window.setTimeout = (f, ms, ...a) => (on && !ms && f.name === 'step' ? (window.__held.push(() => f(...a)), 0) : real(f, ms, ...a));
  window.release = () => { on = false; for (const f of window.__held.splice(0)) real(f, 0); }; })()"""

# the first drawing that holds a message, noted as it is made; `up`: the reader scrolls up right then, and the message now at the top of the view is noted
FIRST = """(() => { window.__first = null;
  new MutationObserver((_, o) => {
    const all = document.querySelectorAll('#chat > .msg[data-uuid]');
    if (!all.length) return;
    o.disconnect();
    const note = { uuids: [...all].map((n) => n.dataset.uuid) };
    const done = () => { window.__first = note; };
    if (!%s) return done();
    requestAnimationFrame(() => {   // after the name lines are on (v3-names.js), ahead of the first step that builds the older messages
      const p = document.querySelector('#chat-pane'), top = p.getBoundingClientRect().top;
      p.scrollTop -= 500;
      p.dispatchEvent(new Event('scroll'));
      const m = [...all].find((n) => n.getBoundingClientRect().bottom > top);
      note.anchor = { uuid: m.dataset.uuid, off: m.getBoundingClientRect().top - top };
      done();
    });
  }).observe(document, { childList: true, subtree: true }); })()"""


def thread() -> list:
    lines = []
    for i in range(PAIRS):
        body = f"Answer {i}.\n\n- one point of the plan\n- another, with `code`\n\n" + "Some words of a reply about the work. " * (6 + i % 17)
        if i % 9 == 0:
            body += "\n\n| name | value |\n|---|---|\n| first | 1 |\n| second | 2 |"
        lines += [user(f"u{i}", 2 * i, f"Question {i} " + "about the plan " * (1 + i % 5)), assistant(f"a{i}", 2 * i + 1, say(body))]
    return shifted(lines, time.time() - len(lines) - 400)


def start(served, browser, monkeypatch, size, up=False, hold=False) -> None:
    write(served, *thread())
    browser.send("Page.enable")
    if hold:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": HOLD})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": FIRST % ("true" if up else "false")})
    open_page(browser, served, monkeypatch, size, hash_="chat", layer=True)
    assert wait_for(browser, "!!window.__first", 30.0)


def all_in(browser) -> None:
    assert wait_for(browser, f"{UUIDS}.length >= {TOTAL}", 30.0), browser.evaluate(f"{UUIDS}.length")
    time.sleep(0.5)   # the frames after it: sizes settle and the place is put back


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_the_newest_come_first_and_the_end_is_the_same(served, browser, monkeypatch, size):
    start(served, browser, monkeypatch, size)
    first = browser.evaluate("window.__first.uuids")
    assert first[-1] == NEWEST and OLDEST not in first and 30 <= len(first) <= 32, len(first)
    all_in(browser)
    assert browser.evaluate(UUIDS) == [f"{k}{i}" for i in range(PAIRS) for k in ("u", "a")]
    assert abs(browser.evaluate(FROM_BOTTOM)) < 2
    filled = browser.evaluate(HTML)
    browser.evaluate("SalaThreadLayer.reword(); ''")   # every node made again, all in one drawing
    time.sleep(0.3)
    assert browser.evaluate(HTML) == filled


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_reader_scrolled_up_stays_on_the_same_message(served, browser, monkeypatch, size):
    start(served, browser, monkeypatch, size, up=True)
    note = browser.evaluate("window.__first")
    assert OLDEST not in note["uuids"]
    all_in(browser)
    uuid = note["anchor"]["uuid"]
    now = browser.evaluate(f"document.querySelector('#chat > .msg[data-uuid=\"{uuid}\"]').getBoundingClientRect().top - document.querySelector('#chat-pane').getBoundingClientRect().top")
    assert abs(now - note["anchor"]["off"]) < 3, (uuid, note["anchor"]["off"], now)
    assert browser.evaluate(FROM_BOTTOM) > 200


def test_the_open_record_says_the_page_and_the_phone(served, browser, monkeypatch):
    start(served, browser, monkeypatch, PHONE)
    all_in(browser)
    browser.evaluate("window.dispatchEvent(new Event('pagehide')); ''")
    recs = wait_log(served, lambda rs: any(x["name"] == "open" for x in rs))
    assert [(x["page"], x["device"]) for x in recs if x["name"] == "open"] == [("chat", "phone")]


def held(served, browser, monkeypatch, up=False) -> None:
    start(served, browser, monkeypatch, PHONE, up=up, hold=True)
    assert wait_for(browser, "window.__held.length > 0 && !!state.es && !SalaThreadLayer.settling()", 20.0)
    assert OLDEST not in browser.evaluate(UUIDS)


def test_a_live_message_and_a_reconnect_while_the_older_are_built(served, browser, monkeypatch):
    held(served, browser, monkeypatch, up=True)
    at = time.time() - 30
    append(served, *shifted([user("live-u", 0, "One more thing"), assistant("live-a", 1, say("Done."))], at))
    assert wait_for(browser, f"{UUIDS}.includes('live-a')", 30.0)
    assert OLDEST not in browser.evaluate(UUIDS)
    assert browser.evaluate("!document.querySelector('#jump').hidden && chatScroll.unseen")
    browser.evaluate("state.es.close(); openStream(state.byName.get(state.selected), { resume: true }); ''")
    time.sleep(1.0)
    assert OLDEST not in browser.evaluate(UUIDS)
    browser.evaluate("release(); ''")
    assert wait_for(browser, f"{UUIDS}.length >= {TOTAL + 2}", 30.0)
    assert browser.evaluate(UUIDS) == [f"{k}{i}" for i in range(PAIRS) for k in ("u", "a")] + ["live-u", "live-a"]


def test_a_jump_to_the_oldest_while_the_older_are_built(served, browser, monkeypatch):
    held(served, browser, monkeypatch)
    browser.evaluate(f"openAt({NAME!r}, '{OLDEST}', {{ chat: true }}); ''")
    assert wait_for(browser, f"""(() => {{ const m = document.querySelector('#chat > .msg[data-uuid="{OLDEST}"]');
      if (!m || !m.classList.contains('search-hit')) return false;
      const r = m.getBoundingClientRect(), b = document.querySelector('#chat-pane').getBoundingClientRect(); return r.bottom > b.top && r.top < b.bottom; }})()""", 10.0)
    assert browser.evaluate(f"{UUIDS}.length") == TOTAL
    browser.evaluate("release(); ''")
    time.sleep(0.5)
    assert browser.evaluate(f"{UUIDS}.length") == TOTAL


def test_leaving_the_chat_while_the_older_are_built_leaves_none_behind(served, browser, monkeypatch):
    second_session(served)
    held(served, browser, monkeypatch)
    browser.evaluate("readList().then(() => go('#s=demo-other')); ''")   # the chat view reads its own row alone
    assert wait_for(browser, f"document.querySelector('#chat').textContent.includes('{OTHER_SAYS}')", 20.0)
    browser.evaluate("release(); ''")
    time.sleep(1.5)
    assert browser.evaluate(UUIDS) == ["o-1", "o-2"]
