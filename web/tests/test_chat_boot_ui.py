"""The first paint of the chat session's address, frame by frame in a headless Chromium (what the server serves and the script's decision are test_chat_boot.py).

A recorder put in the page ahead of its scripts reads, on every animation frame from the first, what is VISIBLE in the header's name and in #chat. The page's first
script at the end of the body, its reads and its transcript stream are held back, so each step of a load is on screen for a while, as on a slow link. Held here, in
English and Korean, at 1280 x 800 and 390 x 844 (also 360 and 320):
  - the chat session's address, opened directly, through /chat, reloaded, or reached by a phone's or the installed app's launch with no address, never shows "Select a
    session", "Pick a session" or the session's bare name: nothing, then the loading line, then the chat under its label;
  - no frame scrolls sideways.

The rest of the first paint is in test_chat_boot_held_ui.py (a launch with no address, every other load, it never stays held, going to the chat session inside the page) and
test_chat_boot_rows_ui.py (the rows above the thread). What a wrong answer costs: another view flashing on the chat's address, a header or a thread left blank. Runs in a headless Chromium
when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it. All names are invented. Not covered: a real phone's network (the delays
are staged) and what is painted before the first animation frame callback runs."""

from __future__ import annotations

import json
import time

import pytest
from conftest import NAME
from sala_web import sessions as S
from helpers_chat_session_view_ui import DESKTOP, SIZES
from helpers_chat_boot_ui import CHAT_DRAWN, check_chat_load, frames, LABEL, LANGS, load, prepare, until


# ── the chat session's address ───────────────────────────────────────────────
# A pairwise set of (address, size, language), not their 12-case product: each address is tried at both sizes and in both languages, and each size in each language (two
# rows an address; the address is what the page's script decides on, the language and the size only change the words and the layout it paints).
LOADS = [("chat", "phone", "en"), ("chat", "desktop", "ko"), ("#chat", "desktop", "en"), ("#chat", "phone", "ko"), ("", "phone", "en"), ("", "desktop", "ko")]
IDS = {"chat": "direct", "#chat": "older-link", "": "no-address"}


@pytest.mark.parametrize("path,size,lang", [pytest.param(p, next(z for z in SIZES if z.id == z_).values[0], lang, id=f"{lang}-{z_}-{IDS[p]}") for p, z_, lang in LOADS])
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
    """Each is longer than the delays leave between the steps: the sessions answered after api/chat's own delay, or no frame from the header's label until after
    api/chat's and the stream's delays."""
    extra = []
    if late == "the-frames":
        extra = [LATE_FRAMES % (json.dumps(LABEL), 2500)]
    else:
        real = S.attach_agent_ids

        def slow(*args):
            time.sleep(2.0)             # on a worker thread of the server: api/chat is answered meanwhile
            real(*args)

        monkeypatch.setattr(S, "attach_agent_ids", slow)
    prepare(browser, served, monkeypatch, extra=extra, in_turn=True)
    reload_and_check(browser, served, monkeypatch, DESKTOP, "en")
