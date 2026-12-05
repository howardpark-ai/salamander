"""The chat session's own view in a headless Chromium (the text and the payload are test_chat_session_view.py).

The rule: the chat session (SALA_CHAT_SESSION) opens, at "/chat", in sala's own view of a session, with two additions: the strip (on v3 the tabs are in the bar, the
kept-back switch above the thread) and the assistant's text capped to the left. Nothing else differs, and NO SIDEWAYS SCROLL at any width, whatever a session or the
board wrote. (The chat session's entry in the old sidebar is not on v3, where the rail's rows are test_v3_rail_ui.py's.)

Held here, at 1280 x 800 and 390 x 844 (the width rule also at 360 and 320), with api/chat replaced in the page and the real server behind everything else:
  - the strip shows what waits on the owner, what is in progress and the kept-back switch with its count (the tabs pinned in the bar, the switch before #chat in
    #chat-pane), survives the thread being replaced, and is hidden for any other session;
  - one composer, and an image pasted into it is one chip; a working session shows the spinner with no code of its own;
  - the chat session and another session, given the same transcript, differ only in the strip and the cap (header, composer, bubbles, copy button, buttons);
  - no sideways scroll with hostile text (a 300-character word, a long address, wide code, a wide table) in the thread, a waiting subject and a promised
    line, with the drawer open and shut.

What a wrong answer costs: a chat page that looks almost like sala's and drifts from it, a strip a stream event wipes, two rows for one session, a name squeezed to
nothing in the drawer, a phone page that scrolls sideways. Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub
CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import CHAT_READY, NAME, transcript_file, transcript_line
from helpers_board_items_ui import wait_for
from test_composer_attach import WAIT_CHIPS
from helpers_v3_rail_ui import save_advanced
from helpers_chat_session_view_ui import (
    api_chat,
    check,
    code_transcript,
    DESKTOP,
    drawer_open,
    hostile_transcript,
    MEASURE,
    MEASURE_PARITY,
    open_page,
    phone,
    SIZES,
    URL,
    WORD,
)


# ── the strip ────────────────────────────────────────────────────────────────
STRIP = """(() => { const s = document.querySelector('#chat-strip'), pane = document.querySelector('#chat-pane'), chat = document.querySelector('#chat');
  const w = document.querySelector('#chat-strip-wait');
  const t = (q) => [...s.querySelectorAll(q)].map((n) => n.textContent.trim()), tw = (q) => [...w.querySelectorAll(q)].map((n) => n.textContent.trim());
  const sw = s.querySelector('#chat-strip-kept');
  return { hidden: s.hidden, parent: s.parentElement.id, before: !!(s.compareDocumentPosition(chat) & Node.DOCUMENT_POSITION_FOLLOWING), inside: chat.contains(s),
           cls: document.body.classList.contains('chat-session'), position: getComputedStyle(s).position,
           waiting: tw('.wait-row .wait-link'), ids: tw('.wait-row .wait-id'), hrefs: [...w.querySelectorAll('.wait-row .wait-link')].map((a) => a.getAttribute('data-url')), answers: w.querySelectorAll('.answer').length, fresh: tw('.wait-subj .new'), pinHidden: w.hidden, pinInBar: !!w.closest('#v3-bar') && !pane.contains(w), bar: getComputedStyle(document.querySelector('#v3-bar')).position,
           pinParent: w.parentElement.id, pinBefore: !!(w.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING), motion: tw('#chat-strip-onit-panel .back-row .wait-title'),
           none: [...w.querySelectorAll('#chat-strip-onit-panel .wait-empty')].filter((n) => !n.hidden).map((n) => n.textContent.trim()), count: t('.count'),
           switchOn: !!sw && !sw.disabled && !sw.checked, switchText: t('.kept-toggle > span'), msgs: chat.querySelectorAll(':scope > .msg').length }; })()"""


@pytest.mark.parametrize("size", SIZES)
def test_the_strip_shows_what_waits_what_is_in_progress_and_the_kept_back_switch_with_its_count(served, browser, monkeypatch, size):
    open_page(browser, served, monkeypatch, size, api_chat(keptToday=12, keptTodayFloor=True), hash_="chat")
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden && document.querySelectorAll('#chat-strip-wait-panel .wait-row').length === 2", 10.0)
    s = browser.evaluate(STRIP)
    assert s["parent"] == "chat-pane" and s["before"] and not s["inside"] and s["cls"] and s["position"] == "static", s    # the switch scrolls with the thread
    assert not s["pinHidden"] and s["pinParent"] == "v3-bar-strip" and s["pinInBar"] and s["pinBefore"], s   # what waits is pinned (v3: in the bar, outside the thread's scroll box), before the rest of the strip
    assert s["waiting"] == ["Approve the demo budget", "Pick a venue"] and s["ids"] == ["item#1", "item#2"], s       # the id as a label, the title as the link
    assert s["hrefs"] == ["https://example.com/moves/1", "https://example.com/moves/2"] and s["answers"] == 0, s
    assert s["motion"] == ["drawing slide 4"] and s["none"] == [] and s["count"] == ["12+ kept back today"], s
    assert s["switchOn"] and s["switchText"][0].startswith("Show what Ada kept back") and "not active yet" not in s["switchText"], s
    assert s["fresh"] == [], s                                  # the first answer's moves are not "new"
    # a move that came since is marked new; the strip follows the answer
    browser.evaluate("window.__chat = Object.assign({}, window.__chat, { waiting: window.__chat.waiting.concat([{ id: 'item#3', subject: 'A third move', url: '' }]), motion: [] }); loadChatMarks(); ''")
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-wait-panel .wait-row').length === 3", 8.0)
    s = browser.evaluate(STRIP)
    assert s["fresh"] == ["new"] and s["motion"] == [] and s["none"] == ["Nothing in progress right now"], s


def test_the_strip_survives_the_thread_being_replaced_and_is_read_again_after_stream_activity(served, browser, monkeypatch):
    open_page(browser, served, monkeypatch, DESKTOP, api_chat(), hash_="chat")
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-wait-panel .wait-row').length === 2", 10.0)
    browser.evaluate("window.__reads = 0; const f = window.fetch; window.fetch = (u, o) => { if (String(u).startsWith('api/chat')) window.__reads++; return f(u, o); }; "
                     "window.__chat = Object.assign({}, window.__chat, { waiting: [], motion: [] }); selectSession(state.selected, { force: true }); ''")
    browser.wait_ready(CHAT_READY)          # the stream's reset replaced #chat's children
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-wait .wait-row').length === 0 && !document.querySelector('#chat-strip-wait').hidden", 10.0), \
        "the strip was read again after the stream said something changed; with both lists empty the bar and its two tabs stay"
    s = browser.evaluate(STRIP)
    assert not s["hidden"] and s["parent"] == "chat-pane" and s["msgs"] >= 1 and browser.evaluate("window.__reads") >= 1, s


@pytest.mark.parametrize("size", SIZES)
def test_no_strip_and_no_class_for_any_other_session(served, browser, monkeypatch, size):
    save_advanced(served, True)         # the rail (the sessions list on v3) is drawn with Advanced on
    open_page(browser, served, monkeypatch, size, api_chat(session="demo-someone-else"), chat="demo-someone-else")
    s = browser.evaluate(STRIP)
    assert s["hidden"] and not s["cls"] and s["msgs"] >= 1, s
    assert wait_for(browser, "!!state.byName.get(%s) && !!document.querySelector('#v3-rail a[data-key=\"%s\"]')" % (json.dumps(NAME), NAME), 8.0), "its ordinary row stays"
    assert browser.evaluate("document.querySelectorAll('#v3-rail a[data-key]').length") == 1, "the one session is the rail's only row (no front-agent row for another session's name)"


# ── everything else is sala's own ────────────────────────────────────────────
@pytest.mark.parametrize("size", SIZES)
def test_one_composer_and_a_pasted_image_makes_a_chip(served, browser, monkeypatch, size):
    open_page(browser, served, monkeypatch, size, api_chat(), hash_="chat")
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden", 10.0)
    assert browser.evaluate("[document.querySelectorAll('#composer').length, document.querySelectorAll('#composer-editor').length, document.querySelectorAll('#attach').length, "
                            "document.querySelectorAll('#send').length]") == [1, 1, 1, 1]
    assert browser.evaluate("document.querySelector('#chat-strip').querySelector('input[type=text], textarea, [contenteditable]') === null")
    browser.evaluate("""(() => { const dt = new DataTransfer();
      dt.items.add(new File([new Uint8Array(16)], "pasted.png", { type: "image/png" }));
      document.querySelector("#input").dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true })); return ''; })()""")
    got = browser.evaluate(WAIT_CHIPS % 1)
    assert got["chips"] == 1 and got["uploading"] == 0, got


def test_a_working_chat_session_shows_the_sessions_own_spinner(served, browser, monkeypatch):
    """The spinner is the session view's own (app.js updateInflight): the chat session gets it with no code of its own."""
    sess = served["settings"].claude_dir / "sessions"
    for f in sess.glob("*.json"):
        d = json.loads(f.read_text())
        d["status"] = "busy"
        f.write_text(json.dumps(d))
    open_page(browser, served, monkeypatch, DESKTOP, api_chat(busy=True), hash_="chat")
    assert wait_for(browser, "!!document.querySelector('#chat > .inflight .spinner')", 15.0)
    assert browser.evaluate("document.querySelectorAll('#chat-strip .spinner').length") == 0


@pytest.mark.parametrize("size", SIZES)
def test_the_chat_session_and_another_session_differ_only_in_the_strip_and_the_cap(served, browser, monkeypatch, size):
    """The same transcript opened as the chat session and as an ordinary one: header, title, composer, send and attach buttons, the owner's bubble, the copy
    button and the spacing are the same boxes with the same computed style; the assistant's text is capped in one and not in the other."""
    transcript_file(served).write_text(code_transcript())
    open_page(browser, served, monkeypatch, size, None, chat=NAME, hash_="chat")
    assert wait_for(browser, "!document.querySelector('#chat-strip').hidden && document.body.classList.contains('chat-session')", 10.0)
    browser.settle("document.querySelector('#chat')")
    chat = browser.evaluate(MEASURE_PARITY)
    open_page(browser, served, monkeypatch, size, None, chat="demo-someone-else")
    assert wait_for(browser, "document.querySelector('#chat-strip').hidden && !document.body.classList.contains('chat-session')", 10.0)
    browser.settle("document.querySelector('#chat')")
    other = browser.evaluate(MEASURE_PARITY)
    for key in ("header", "bar", "title", "composer", "input", "send", "attach", "bubble", "copy", "userMsg", "assistantMsg", "ts", "fontSize"):
        a, b = chat[key], other[key]
        # the header's name says the chat session's label (its entry's text) and the other session's its name, so the text's width and where the centred name starts differ
        follows_cap = {"copy": {"left"}, "assistantMsg": {"h"}, "ts": {"w", "h"}, "title": {"w", "left"}}.get(key, set())   # the cap narrows the text, so a paragraph wraps in more lines (taller) and the copy button, at its block's right edge, moves in
        assert a is not None and b is not None, (key, a, b)          # every measured node is on both pages
        if isinstance(a, dict):                                       # a box: its geometry and computed style, key by key, minus what follows the cap
            a, b = {k: v for k, v in a.items() if k not in follows_cap}, {k: v for k, v in b.items() if k not in follows_cap}
        assert a == b, (key, a, b)                                    # a scalar (fontSize) is compared as it is
    assert other["md"] in ("none", "100%") and chat["md"] not in ("none", "100%"), (chat["md"], other["md"])     # the cap is a width in ch, the other is the thread's own
    assert chat["mdW"] <= other["mdW"] and chat["scrollW"] <= chat["innerW"] and other["scrollW"] <= other["innerW"], (chat, other)


@pytest.mark.parametrize("width", [1280, 390, 360, 320])
@pytest.mark.parametrize("drawer", [False, True], ids=["drawer-shut", "drawer-open"])
def test_no_sideways_scroll_with_hostile_text_in_the_thread_the_strip_and_the_entry(served, browser, monkeypatch, width, drawer):
    transcript_file(served).write_text(hostile_transcript())
    doc = api_chat(name="A" * 40, busy=True, keptToday=123456, keptTodayFloor=True,
                   waiting=[{"id": f"item#{i}", "subject": "[demo] " + "an item subject that keeps going and going " * 8 + WORD, "url": URL} for i in range(3)],
                   motion=[{"text": WORD + " " + "m" * 100, "at": int(time.time())} for _ in range(6)])
    open_page(browser, served, monkeypatch, (width, 800 if width > 700 else 844), doc, hash_="chat")
    assert wait_for(browser, "document.querySelectorAll('#chat-strip-wait-panel .wait-row').length === 3 && document.querySelectorAll('#chat-strip-onit-panel .back-row').length === 6", 10.0)
    browser.evaluate("document.querySelector('#chat-strip-tab-onit').click(); ''")          # the promised lines' list is the open one while the page is measured
    if width < 700:
        browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": True})
        assert wait_for(browser, f"document.documentElement.clientWidth === {width}", 10.0)
        if drawer:
            drawer_open(browser)
    browser.evaluate("(() => { const t = document.querySelector('#input'); t.focus(); document.execCommand('insertText', false, " + json.dumps(WORD + " " + URL) + "); return ''; })()")
    browser.settle("document.querySelector('#chat')")
    m = browser.evaluate(MEASURE)
    assert m["vw"] == width and m["waiting"] == 3 and m["motion"] == 6 and m["msgs"] >= 2, m
    check(m, f"{width} px, drawer {'open' if drawer else 'shut'}")

