"""The first paint of the chat session's address, frame by frame in a headless Chromium: a launch with no address, every other load, a hold that never stays, a switch inside the page.

The recorder and the held load are those of test_chat_boot_ui.py. Held here, in English and Korean, at 1280 x 800 and 390 x 844:
  - a launch with no address that reopens the chat is held like the chat's own address, and no other address is held;
  - another session's load is the same with a chat session set as with none;
  - it never stays held: not running, asleep, a failed read and a script error each end on the page as it is without this;
  - going to the chat session inside the page, from another session or the Overview, shows only where it came from and the chat.

Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented."""

from __future__ import annotations

import json

import pytest
from conftest import NAME
from helpers_back_button import STANDALONE
from test_chat_session_view import EN_T
from helpers_chat_session_view_ui import DESKTOP, PHONE, SIZES
from helpers_sleeping_sessions import wake  # noqa: F401 (a fixture)
from helpers_chat_boot_ui import CHAT_DRAWN, check_chat_load, frames, LABEL, LANGS, LET_GO, load, NAME_EL, OTHER_SAYS, PICKS, prepare, second_session, steps, until, WORDS


LAST_VIEW = "try { if (location.protocol === 'http:') localStorage.setItem('salaweb.lastView3', %s); } catch (e) {}"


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
        assert not any(f["on"] or f["rows"] for f in seen), "none of the chat page's kept-back row on another session (the bar is the shell's)"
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
    until(browser, f"document.getElementById('chat').textContent.includes({json.dumps(EN_T['app.ref.none'])})")   # the server's answer replaces the plain not-live line
    seen = frames(browser)
    assert released_at(seen) < 8000, "let go by what the page drew, not by the time limit"
    assert seen[-1]["head"] == said and EN_T["app.ref.none"] in seen[-1]["chat"], seen[-1]   # a name nobody knows: the page says so (the server's answer replaces the plain not-live line)


def test_a_sleeping_chat_session_shows_the_page_as_it_is(wake, served, browser, monkeypatch):  # noqa: F811
    wake.sleeper(name="demo-asleep")
    prepare(browser, served, monkeypatch)
    load(browser, served, monkeypatch, PHONE, "chat", chat="demo-asleep")
    until(browser, f"!!{NAME_EL} && {NAME_EL}.textContent === 'demo-asleep' && !!document.querySelector('#title .dot.sleeping') && {LET_GO}")
    seen = frames(browser)
    assert released_at(seen) < 8000
    assert seen[-1]["head"] == "demo-asleep", seen[-1]


def test_a_failed_read_of_the_sessions_shows_the_page_as_it_is(served, browser, monkeypatch):
    prepare(browser, served, monkeypatch, fail=["api/chat/session"])   # the chat view reads its own row, not the list
    load(browser, served, monkeypatch, PHONE, "chat")
    said = EN_T["app.notRunning"].replace("{name}", NAME)
    until(browser, f"!!{NAME_EL} && {NAME_EL}.textContent === {json.dumps(said)} && {LET_GO}", 40.0)
    seen = frames(browser)
    released_at(seen)
    assert seen[-1]["head"] == said, seen[-1]


def test_a_failed_read_of_the_chat_lets_the_session_s_name_show_after_the_time_limit(served, browser, monkeypatch):
    prepare(browser, served, monkeypatch, fail=["api/chat$"])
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
