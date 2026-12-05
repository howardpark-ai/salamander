"""The first paint of the chat session's address, frame by frame in a headless Chromium (what the server serves and the script's decision are test_chat_boot.py).

A recorder put in the page ahead of its scripts reads, on every animation frame from the first, what is VISIBLE in the header's name and in #chat. The page's first
script at the end of the body, its reads and its transcript stream are held back, so each step of a load is on screen for a while, as on a slow link. Held here, in
English and Korean, at 1280 x 800 and 390 x 844 (also 360 and 320):
  - the chat session's address, opened directly, through /chat, reloaded, or reached by a phone's or the installed app's launch with no address, never shows "Select a
    session", "Pick a session" or the session's bare name: nothing, then the loading line, then the chat under its label;
  - another session's load is the same with a chat session set as with none, and no other address is held;
  - it never stays held: not running, asleep, a failed read and a script error each end on the page as it is without this;
  - going to the chat session inside the page, from another session or the Overview, shows only where it came from and the chat;
  - the row the chat page keeps above its thread (the kept-back switch) is in no frame that shows the thread's loading line, on a load, a reload,
    a switch inside the page and a sleeping chat session, while the pinned bar of two tabs is; once a thread or a note stands in the loading line's place
    the rows are there, scrolled out of view above a long thread; with a thread that never arrives they stay away; another session never has them;
  - no frame scrolls sideways.

What a wrong answer costs: another view flashing on the chat's address, a header or a thread left blank, another session's load changed. Runs in a headless Chromium
when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented. Not covered: a real phone's network (the delays
are staged) and what is painted before the first animation frame callback runs."""

from __future__ import annotations

import asyncio
import json
import os
import time
import urllib.error
import urllib.request

import pytest
from starlette.responses import PlainTextResponse

from conftest import CWD, NAME, transcript_file, transcript_line
from sala_web import app as APP
from sala_web import sessions as S
from helpers_back_button import STANDALONE
from test_chat_session_view import EN_T, KO_T
from helpers_chat_session_view_ui import DESKTOP, NO_LAYER, PHONE, SIZES, api_chat, stub
from helpers_sleeping_sessions import SLEEP_UUID, wake  # noqa: F401 (a fixture)
from helpers_chat_boot_ui import (
    CHAT_DRAWN,
    check_chat_load,
    check_rows,
    check_rows_above_a_long_thread,
    frames,
    LABEL,
    LATE_STREAM_MS,
    LET_GO,
    load,
    long_thread,
    NAME_EL,
    OTHER_SAYS,
    PICKS,
    prepare,
    QUICK,
    ROWS,
    second_session,
    TABS,
    until,
    WORDS,
)

HEADS = [t["ui.hdr.selectSession"] for t in WORDS.values()]
LANGS = ["en", "ko"]


LAST_VIEW = "try { if (location.protocol === 'http:') localStorage.setItem('salaweb.lastView3', %s); } catch (e) {}"


# ── the chat session's address ───────────────────────────────────────────────
@pytest.mark.parametrize("path", ["chat", "#chat", ""], ids=["direct", "older-link", "no-address"])
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("lang", LANGS)
def test_a_load_of_the_chat_address_shows_nothing_of_another_view(served, browser, monkeypatch, lang, size, path):
    """v3: the chat view's address is /chat (also written /#chat); a launch with no address opens it too, whatever the width."""
    prepare(browser, served, monkeypatch, lang, in_turn=True)
    load(browser, served, monkeypatch, size, path)
    until(browser, CHAT_DRAWN)
    assert browser.evaluate("SalaAddress.here()") == "#chat"
    check_chat_load(frames(browser), lang)


@pytest.mark.parametrize("width", [360, 320])
def test_the_narrowest_phones_neither_flash_nor_scroll_sideways(served, browser, monkeypatch, width):
    prepare(browser, served, monkeypatch, "ko", in_turn=True)
    load(browser, served, monkeypatch, (width, 844), "chat")
    until(browser, CHAT_DRAWN)
    assert browser.evaluate("document.documentElement.clientWidth") == width
    check_chat_load(frames(browser), "ko")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("lang", LANGS)
def test_a_reload_of_the_chat_address_shows_nothing_of_another_view(served, browser, monkeypatch, lang, size):
    prepare(browser, served, monkeypatch, lang, in_turn=True)
    reload_and_check(browser, served, monkeypatch, size, lang)


def reload_and_check(browser, served, monkeypatch, size, lang) -> None:
    load(browser, served, monkeypatch, size, "chat")
    until(browser, CHAT_DRAWN)
    browser.evaluate("window.__stale = true; ''")
    browser.send("Page.reload")
    until(browser, "!window.__stale && " + CHAT_DRAWN)
    check_chat_load(frames(browser), lang)


# no animation frame for a while (the second value, in ms) from the moment the header says a name (the first), as when a loaded machine draws none
LATE_FRAMES = """(() => { const real = window.requestAnimationFrame.bind(window); let end = 0;
  new MutationObserver((_, watch) => { const name = document.querySelector("#title .name");
    if (name && name.textContent === %s) { watch.disconnect(); end = performance.now() + %d; } }).observe(document, { subtree: true, childList: true, characterData: true });
  window.requestAnimationFrame = (f) => real(function wait(t) { if (performance.now() < end) real(wait); else f(t); });
})();"""


@pytest.mark.parametrize("late", ["the-sessions-read", "the-frames"])
def test_a_late_read_or_late_frames_leave_the_load_in_its_steps(served, browser, monkeypatch, late):
    """Each is longer than the delays leave between the steps: the sessions answered after api/chat's own delay, or no frame from the bare name until after
    api/chat's and the stream's delays."""
    extra = []
    if late == "the-frames":
        extra = [LATE_FRAMES % (json.dumps(NAME), 2500)]
    else:
        real = S.attach_agent_ids

        def slow(*args):
            time.sleep(2.0)             # on a worker thread of the server: api/chat is answered meanwhile
            real(*args)

        monkeypatch.setattr(S, "attach_agent_ids", slow)
    prepare(browser, served, monkeypatch, extra=extra, in_turn=True)
    reload_and_check(browser, served, monkeypatch, DESKTOP, "en")


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("lang", LANGS)
def test_a_launch_with_no_address_that_reopens_the_chat_shows_nothing_of_another_view(served, browser, monkeypatch, lang, size):
    """A phone's width in any browser, and the installed app at a desktop's: app.js opens the last view again, after its reads."""
    extra = [LAST_VIEW % json.dumps("#chat")] + ([STANDALONE] if size == DESKTOP else [])
    prepare(browser, served, monkeypatch, lang, extra=extra, in_turn=True)
    load(browser, served, monkeypatch, size, "")
    until(browser, CHAT_DRAWN)
    assert browser.evaluate("SalaAddress.here()") == "#chat"
    check_chat_load(frames(browser), lang)


# ── every other load ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("size, path, last, drawn", [
    pytest.param(DESKTOP, "#sessions", "#chat", "overview-open", id="wide-browser-overview"),   # v3: a wide browser with no address opens the chat view (held, above), so the Overview is asked for
    pytest.param(PHONE, "", "#sessions", "overview-open", id="phone-last-view-overview"),
    pytest.param(PHONE, "#sessions", "#chat", "overview-open", id="overview"),
    pytest.param(DESKTOP, "#new", "#s=" + NAME, "new-open", id="new-session", marks=pytest.mark.old_page),   # v3 has no New session page (the gate's "never": #new is replaced by the Overview)
    pytest.param(PHONE, "#search", "#chat", "search-open", id="search"),
])
def test_another_address_is_not_held(served, browser, monkeypatch, size, path, last, drawn):
    prepare(browser, served, monkeypatch, extra=[LAST_VIEW % json.dumps(last)])
    load(browser, served, monkeypatch, size, path)
    until(browser, f"!!document.body && document.body.classList.contains('{drawn}')")
    seen = frames(browser)
    assert not any(f["hold"] for f in seen)
    first = next(f for f in seen if f["pick"])      # the served markup shows as it did, which also shows the recorder sees it when nothing hides it
    assert (first["head"], first["chat"]) == (EN_T["ui.hdr.selectSession"], EN_T["ui.chat.pick"]), first


def steps(seen: list[dict]) -> list[tuple[str, str]]:
    """What was on screen, in order: (header, thread), a step shorter than 150 ms (between two scripts of one load) left out."""
    runs: list[tuple[tuple[str, str], float]] = []
    for f in seen:
        key = (f["head"], f["chat"])
        if not runs or runs[-1][0] != key:
            runs.append((key, f["t"]))
    kept = [k for i, (k, t) in enumerate(runs) if i == len(runs) - 1 or runs[i + 1][1] - t >= 150]
    return [k for i, k in enumerate(kept) if i == 0 or kept[i - 1] != k]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("lang", LANGS)
def test_another_sessions_load_is_the_same_with_a_chat_session_set(served, browser, monkeypatch, lang, size):
    prepare(browser, served, monkeypatch, lang)
    load(browser, served, monkeypatch, size, "#s=" + NAME, chat=None)      # not measured: both measured loads then start from the same browser storage
    until(browser, "location.protocol === 'http:' && document.querySelectorAll('#chat > .msg').length >= 1")
    got = []
    for chat in (None, "demo-chat"):
        load(browser, served, monkeypatch, size, "#s=" + NAME, chat=chat)
        until(browser, f"location.protocol === 'http:' && !!{NAME_EL} && {NAME_EL}.textContent === '{NAME}' && "
                       "document.querySelectorAll('#chat > .msg').length >= 1")
        until(browser, "performance.now() > 3500")      # api/chat has answered too
        seen = frames(browser)
        assert not any(f["hold"] for f in seen)
        assert not any(f["on"] or f["rows"] or f["bar"] for f in seen), "none of the chat page's rows on another session"
        assert seen[-1]["below"] <= 1 and not any(f["wide"] > 0 for f in seen), seen[-1]
        got.append(steps(seen))
    without, with_chat = got
    assert with_chat == without
    # the sequence as it is: the served markup first, the loading line under the session's own name, then its thread
    assert without[0] == (EN_T["ui.hdr.selectSession"], EN_T["ui.chat.pick"]), without
    assert (NAME, WORDS[lang]["app.loadingTranscript"]) in without and without[-1][0] == NAME, without


# ── it never stays held ──────────────────────────────────────────────────────
def released_at(seen: list[dict]) -> float:
    """When the page was let go, in ms from the start of the load; it must have been held first."""
    held = [i for i, f in enumerate(seen) if f["hold"]]
    assert held, "the page was never held"
    after = seen[held[-1] + 1:]
    assert after and not seen[-1]["hold"], seen[-1]
    return after[0]["t"]


@pytest.mark.parametrize("size", SIZES)
def test_a_chat_session_that_is_not_running_shows_the_page_as_it_is(served, browser, monkeypatch, size):
    prepare(browser, served, monkeypatch)
    load(browser, served, monkeypatch, size, "chat", chat="demo-absent")
    said = EN_T["app.notRunning"].replace("{name}", "demo-absent")
    until(browser, f"!!{NAME_EL} && {NAME_EL}.textContent === {json.dumps(said)} && {LET_GO}")
    seen = frames(browser)
    assert released_at(seen) < 8000, "let go by what the page drew, not by the time limit"
    assert seen[-1]["head"] == said and EN_T["app.notLive"] in seen[-1]["chat"], seen[-1]


@pytest.mark.old_page   # v3 opens the chat view of a configured chat session that is gone, with "not live" in it, not the Overview
def test_a_launch_whose_last_view_is_a_chat_session_that_is_gone_opens_the_overview(served, browser, monkeypatch):
    prepare(browser, served, monkeypatch, extra=[LAST_VIEW % json.dumps("#s=demo-absent")])
    load(browser, served, monkeypatch, PHONE, "", chat="demo-absent")
    until(browser, f"!!document.body && document.body.classList.contains('overview-open') && {LET_GO}")
    seen = frames(browser)
    assert released_at(seen) < 8000
    assert seen[-1]["head"] == EN_T["common.overview"], seen[-1]


def test_a_sleeping_chat_session_shows_the_page_as_it_is(wake, served, browser, monkeypatch):  # noqa: F811
    wake.sleeper(name="demo-asleep")
    prepare(browser, served, monkeypatch)
    load(browser, served, monkeypatch, PHONE, "chat", chat="demo-asleep")
    until(browser, f"!!{NAME_EL} && {NAME_EL}.textContent === 'demo-asleep' && !!document.querySelector('#title .dot.sleeping') && {LET_GO}")
    seen = frames(browser)
    assert released_at(seen) < 8000
    assert seen[-1]["head"] == "demo-asleep", seen[-1]


def test_a_failed_read_of_the_sessions_shows_the_page_as_it_is(served, browser, monkeypatch):
    prepare(browser, served, monkeypatch, fail=["api/sessions"])
    load(browser, served, monkeypatch, PHONE, "chat")
    said = EN_T["app.notRunning"].replace("{name}", NAME)
    until(browser, f"!!{NAME_EL} && {NAME_EL}.textContent === {json.dumps(said)} && {LET_GO}", 40.0)
    seen = frames(browser)
    released_at(seen)
    assert seen[-1]["head"] == said, seen[-1]


def test_a_failed_read_of_the_chat_lets_the_session_s_name_show_after_the_time_limit(served, browser, monkeypatch):
    prepare(browser, served, monkeypatch, fail=["api/chat"])
    load(browser, served, monkeypatch, PHONE, "chat")
    until(browser, f"!!{NAME_EL} && {NAME_EL}.textContent === '{NAME}' && {LET_GO} && document.querySelectorAll('#chat > .msg').length >= 1", 40.0)
    seen = frames(browser)
    assert released_at(seen) >= 10000
    assert any(f["hold"] and f["msgs"] and f["head"] == "" for f in seen), "the thread was drawn while the name waited"
    assert seen[-1]["head"] == NAME, seen[-1]


def test_a_script_error_shows_the_page_as_it_is(served, browser, monkeypatch):
    prepare(browser, served, monkeypatch, broken="app.js")
    load(browser, served, monkeypatch, PHONE, "chat")
    until(browser, f"document.readyState === 'complete' && location.protocol === 'http:' && {LET_GO}")
    seen = frames(browser)
    assert released_at(seen) < 8000
    assert seen[-1]["head"] == EN_T["ui.hdr.selectSession"] and seen[-1]["chat"] == EN_T["ui.chat.pick"], seen[-1]


@pytest.mark.parametrize("start, head", [("#s=demo-other", "demo-other"), ("#sessions", EN_T["common.overview"])], ids=["from-a-session", "from-the-overview"])
@pytest.mark.parametrize("size", SIZES)
def test_going_to_the_chat_session_inside_the_page_shows_no_other_view_on_the_way(served, browser, monkeypatch, size, start, head):
    second_session(served)
    prepare(browser, served, monkeypatch)
    load(browser, served, monkeypatch, size, start)
    there = f"document.querySelector('#chat').textContent.includes('{OTHER_SAYS}')" if "demo-other" in start else "document.body.classList.contains('overview-open')"
    until(browser, f"location.protocol === 'http:' && !!document.querySelector('#side-chat') && !document.querySelector('#side-chat').hidden && "
                   f"{NAME_EL}.textContent === {json.dumps(head)} && {there}")
    browser.evaluate("window.__frames.length = 0; document.querySelector('#v3-go-chat').click(); ''")
    until(browser, CHAT_DRAWN)
    seen = frames(browser)
    assert seen and not any(f["hold"] for f in seen)
    for f in seen:
        assert f["head"] in (head, LABEL), f
        assert not any(p in f["chat"] for p in PICKS), f
        assert f["head"] != LABEL or OTHER_SAYS not in f["chat"], f          # the chat's header never over the other thread
        assert f["over"] <= 0, f
    assert seen[-1]["head"] == LABEL, seen[-1]


def prepare_rows(browser, served, monkeypatch, session=NAME, stream_ms=LATE_STREAM_MS, fail=()) -> None:
    prepare(browser, served, monkeypatch, fail=fail, reads=QUICK, stream_ms=stream_ms, extra=[stub(api_chat(session=session, name=LABEL))])


@pytest.mark.parametrize("size", SIZES)
def test_the_rows_above_the_thread_wait_for_it_on_a_load_and_a_reload(served, browser, monkeypatch, size):
    transcript_file(served).write_text(long_thread())
    prepare_rows(browser, served, monkeypatch)
    load(browser, served, monkeypatch, size, "chat")
    for again in (False, True):
        if again:
            browser.evaluate("window.__stale = true; ''")
            browser.send("Page.reload")
        until(browser, "!window.__stale && " + CHAT_DRAWN)
        seen = frames(browser)
        check_rows(seen)
        assert (seen[-1]["rows"], seen[-1]["tabs"]) == (ROWS, TABS), seen[-1]
        check_rows_above_a_long_thread(browser)


@pytest.mark.parametrize("start, head", [("#s=demo-other", "demo-other"), ("#sessions", EN_T["common.overview"])], ids=["from-a-session", "from-the-overview"])
@pytest.mark.parametrize("size", SIZES)
def test_the_rows_above_the_thread_wait_for_it_on_a_switch_inside_the_page(served, browser, monkeypatch, size, start, head):
    transcript_file(served).write_text(long_thread())
    second_session(served)
    prepare_rows(browser, served, monkeypatch)
    load(browser, served, monkeypatch, size, start)
    there = f"document.querySelector('#chat').textContent.includes('{OTHER_SAYS}')" if "demo-other" in start else "document.body.classList.contains('overview-open')"
    until(browser, f"location.protocol === 'http:' && !!document.querySelector('#side-chat') && !document.querySelector('#side-chat').hidden && "
                   f"{NAME_EL}.textContent === {json.dumps(head)} && {there}")
    browser.evaluate("window.__frames.length = 0; document.querySelector('#v3-go-chat').click(); ''")
    until(browser, CHAT_DRAWN)
    seen = frames(browser)
    check_rows(seen)
    assert seen[-1]["rows"] == ROWS, seen[-1]
    check_rows_above_a_long_thread(browser)
    # and on to the other session: its loading line and its thread with nothing of the chat page above them
    browser.evaluate("window.__frames.length = 0; location.hash = 's=demo-other'; ''")
    until(browser, f"{NAME_EL}.textContent === 'demo-other' && document.querySelector('#chat').textContent.includes('{OTHER_SAYS}')")
    seen = frames(browser)
    there_now = [f for f in seen if f["head"] == "demo-other"]
    assert any(f["loading"] for f in there_now), seen[:5]
    assert not any(f["on"] or f["rows"] or f["bar"] for f in there_now), there_now[:3]
    assert not any(f["over"] > 0 or f["wide"] > 0 for f in seen), seen[-1]


@pytest.mark.parametrize("size", [*SIZES, pytest.param((320, 844), id="narrowest")])
def test_a_thread_that_never_arrives_keeps_the_rows_away_and_the_pinned_bar(served, browser, monkeypatch, size):
    prepare_rows(browser, served, monkeypatch, stream_ms=600_000)
    load(browser, served, monkeypatch, size, "chat")
    until(browser, f"location.protocol === 'http:' && !!{NAME_EL} && {NAME_EL}.textContent === '{LABEL}' && {LET_GO} && "
                   "!document.querySelector('#chat-strip').hidden && !document.querySelector('#chat-strip-wait').hidden")
    time.sleep(1.0)
    seen = frames(browser)
    check_rows(seen)
    last = seen[-1]
    assert (last["loading"], last["on"], last["rows"], last["bar"], last["tabs"]) == (True, True, 0, True, TABS), last


@pytest.mark.parametrize("fail", [(), ("api/sleeping/",)], ids=["the-thread-arrives", "the-read-fails"])
@pytest.mark.parametrize("size", SIZES)
def test_a_sleeping_chat_session_s_rows_wait_for_its_thread_or_its_note(wake, served, browser, monkeypatch, size, fail):  # noqa: F811
    wake.sleeper(name="demo-asleep", cwd=CWD)
    transcript_file(served).with_name(SLEEP_UUID + ".jsonl").write_text(long_thread())
    prepare_rows(browser, served, monkeypatch, session="demo-asleep", fail=fail)
    load(browser, served, monkeypatch, size, "chat", chat="demo-asleep")
    drawn = "#chat > .sleeping-note" if fail else "#chat > .msg"
    until(browser, f"location.protocol === 'http:' && !!document.querySelector('{drawn}') && !document.querySelector('#chat-strip').hidden && "
                   "!document.querySelector('#chat-strip-wait').hidden")
    seen = frames(browser)
    check_rows(seen)
    assert seen[-1]["rows"] == ROWS, seen[-1]
    if not fail:
        check_rows_above_a_long_thread(browser)


def test_a_chat_thread_with_no_messages_shows_the_rows(served, browser, monkeypatch):
    transcript_file(served).write_text("")
    prepare_rows(browser, served, monkeypatch)
    load(browser, served, monkeypatch, PHONE, "chat")
    until(browser, """location.protocol === 'http:' && !!document.querySelector('#chat > [data-i18n="app.noMessages"]')""")
    seen = frames(browser)
    check_rows(seen)
    assert seen[-1]["rows"] == ROWS, seen[-1]
