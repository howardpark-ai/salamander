"""The first paint of the chat session's address, frame by frame in a headless Chromium: the rows the chat page keeps above its thread.

The recorder and the held load are those of test_chat_boot_ui.py. The row above the thread (the kept-back switch) is in no frame that shows the thread's loading line, on a load, a
reload, a switch inside the page and a sleeping chat session, while the pinned bar of two tabs is; once a thread or a note stands in the loading line's place the rows are there,
scrolled out of view above a long thread; with a thread that never arrives they stay away; another session never has them.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json
import time

import pytest
from conftest import CWD, NAME, transcript_file
from test_chat_session_view import EN_T
from helpers_chat_session_view_ui import PHONE, SIZES, api_chat, stub
from helpers_sleeping_sessions import SLEEP_UUID, wake  # noqa: F401 (a fixture)
from helpers_chat_boot_ui import CHAT_DRAWN, check_rows, check_rows_above_a_long_thread, frames, LABEL, LATE_STREAM_MS, LET_GO, load, long_thread, NAME_EL, OTHER_SAYS, prepare, QUICK, ROWS, second_session, tabs_drawn, until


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
        assert (seen[-1]["rows"], seen[-1]["tabs"]) == (ROWS, tabs_drawn(seen[-1])), seen[-1]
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
    assert not any(f["on"] or f["rows"] for f in there_now), there_now[:3]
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
    assert (last["loading"], last["on"], last["rows"], last["bar"], last["tabs"]) == (True, True, 0, True, tabs_drawn(last)), last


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
