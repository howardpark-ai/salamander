"""While the chat session compacts its conversation, the chat view says so beside the working spinner,
in a headless Chromium.

What is held: the line stands on a page opened mid-compaction; it goes when the mod empties its marker
(an interrupted compaction) or removes it (one that ended or failed), and comes when a marker appears, with no reload;
a marker a relaunch left behind (older than the session's process) or one far too old says nothing.
The marker is the file sala's in-session mod writes (mod/hooks/register.ts).
Runs when a Chromium is installed (conftest.py), else is skipped.
Names and texts are invented."""

from __future__ import annotations

import json
import time

import pytest

from conftest import SID
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import DESKTOP, PHONE, open_page
from test_chatturns import assistant, human

SAID = """[...document.querySelectorAll('[data-i18n="chat.compacting"]')].filter((n) =>
  n.checkVisibility({ checkVisibilityCSS: true })
  && n.getBoundingClientRect().height > 0).map((n) => n.textContent)"""
ONE = f"JSON.stringify({SAID}) === JSON.stringify(['Compacting the conversation'])"
NONE = f"{SAID}.length === 0"


def marker(served, monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)     # the state folder's mod/ alone: never the real session's
    path = served["settings"].sala_state_dir / "mod" / f"{SID}.compacting.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def mark(path, at: float) -> None:
    path.write_text(json.dumps({"at": int(at * 1000)}) + "\n")


@pytest.mark.parametrize("size", [PHONE, DESKTOP], ids=["phone", "desktop"])
def test_the_line_stands_while_the_session_compacts(served, browser, monkeypatch, size):
    path = marker(served, monkeypatch)
    write(served, human("Please check the demo build.", 1), assistant("The demo build passed.", 2))
    mark(path, time.time())
    open_page(browser, served, monkeypatch, size, hash_="chat", layer=True)
    assert wait_for(browser, ONE, 10.0), browser.evaluate(SAID)
    path.write_text("{}\n")                                  # interrupted: the mod empties the marker
    assert wait_for(browser, NONE, 10.0)
    mark(path, time.time())
    assert wait_for(browser, ONE, 10.0)
    path.unlink()                                            # ended or failed: the mod removes it
    assert wait_for(browser, NONE, 10.0)


@pytest.mark.parametrize("age", [10 * 365 * 86400, 0], ids=["left-by-an-earlier-process", "far-too-old"])
def test_a_marker_that_is_not_this_run_says_nothing(served, browser, monkeypatch, age):
    from sala_web import modbox
    path = marker(served, monkeypatch)
    write(served, human("Please check the demo build.", 1), assistant("The demo build passed.", 2))
    if age:
        mark(path, time.time() - age)
    else:                                                    # written by this process, and past the cap
        monkeypatch.setattr(modbox, "COMPACT_MAX", 0)
        mark(path, time.time())
    open_page(browser, served, monkeypatch, PHONE, hash_="chat", layer=True)
    assert wait_for(browser, "document.querySelectorAll('#chat > .msg').length === 2", 10.0)
    time.sleep(1.5)
    assert browser.evaluate(NONE)
