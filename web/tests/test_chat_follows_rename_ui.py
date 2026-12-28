"""A rename of the chat session under an open /chat page, in a headless Chromium (the function and the text of the script are test_chat_follows_rename.py).

The rule: the chat session is renamed (SALA_CHAT_SESSION names another session, the same chat log carried under it) while /chat is open. At the page's next read of
api/chat it rebinds with no reload: the reply written under the new name is drawn in order, the sender line and the tab's title say the configured chat name
(SALA_CHAT_NAME), never the old session name or the last word of a session name.

Held here against the real server and a real transcript, with the chat layer. A second test renames a plain session ("#s=<name>") the same way and holds that the
page moves to the live name api/resolve gives. What a wrong answer costs: a page that stops at the owner's last prompt, an in-progress row with no reply, a tab titled
with a dead name, until the page is reloaded. Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else is skipped; GitHub CI runs it.
All names are invented."""

from __future__ import annotations

import json
import os
import shutil

import pytest

from conftest import SID, advanced_on
from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import append, write
from helpers_chat_session_view_ui import DESKTOP, open_page
from test_chatturns import assistant, human

OLD, NEW = "demo-cos", "demo-chat"
DISPLAY = "Ada"
PROMPT, FIRST, SECOND = "Please plan the demo.", "The plan is ready.", "One more thing under the new name."


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_CHAT_NAME", DISPLAY)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def rename(served, monkeypatch, new: str, chat: bool) -> None:
    """The session registry names the same process `new` (a `sala rename`); with `chat` the setting follows it."""
    f = served["settings"].claude_dir / "sessions" / f"{os.getpid()}.json"
    d = json.loads(f.read_text())
    d["name"] = new
    f.write_text(json.dumps(d))
    if chat:
        monkeypatch.setenv("SALA_CHAT_SESSION", new)


def texts() -> str:
    return "[...document.querySelectorAll('#chat > .msg:not(.tools-only)')].map((m) => m.querySelector('.bubble, .md') ? m.querySelector('.bubble, .md').textContent.trim() : m.textContent.trim())"


@pytest.mark.parametrize("served", [{"name": OLD}], indirect=True)
def test_the_open_chat_follows_a_rename_of_the_chat_session_without_a_reload(served, browser, monkeypatch):
    write(served, human(PROMPT, 1), assistant(FIRST, 2))
    open_page(browser, served, monkeypatch, DESKTOP, None, chat=OLD, hash_="chat", layer=True, ready=False)
    assert wait_for(browser, f"{texts()}.includes({FIRST!r})", 20.0), browser.evaluate(texts())
    assert wait_for(browser, f"state.selected === {OLD!r} && !!state.es", 20.0)   # the thread is drawn before the session is selected
    browser.evaluate("window.__same_page = 1; ''")
    # the rename, and the reply the chat wrote after it
    rename(served, monkeypatch, NEW, chat=True)
    append(served, assistant(SECOND, 3))
    browser.evaluate("loadSessions(); loadChatMarks(); ''")      # the page's next poll
    assert wait_for(browser, f"state.selected === {NEW!r}", 15.0), browser.evaluate("state.selected")
    assert wait_for(browser, f"{texts()}.includes({SECOND!r})", 15.0), browser.evaluate(texts())
    got = browser.evaluate(texts())
    assert [t for t in got if t in (PROMPT, FIRST, SECOND)] == [PROMPT, FIRST, SECOND], got       # in order
    assert browser.evaluate("window.__same_page") == 1                                              # no reload
    assert wait_for(browser, f"document.title === {DISPLAY + ' \u00b7 sala'!r}", 10.0), browser.evaluate("document.title")
    assert browser.evaluate("document.querySelector('#title .name').textContent") == DISPLAY
    assert wait_for(browser, "document.querySelectorAll('#chat .v3-who .v3-name').length >= 1", 10.0)
    assert set(browser.evaluate("[...document.querySelectorAll('#chat .v3-who .v3-name')].map((n) => n.textContent)")) == {DISPLAY}


@pytest.mark.parametrize("served", [{"name": OLD}], indirect=True)
def test_an_open_plain_session_moves_to_its_new_name(served, browser, monkeypatch):
    monkeypatch.delenv("SALA_CHAT_SESSION", raising=False)
    advanced_on(served)   # the page is opened by the session's name, an address in Advanced only
    open_page(browser, served, monkeypatch, DESKTOP, None, chat=None, hash_="#s=" + OLD)
    assert browser.evaluate("state.selected") == OLD
    browser.evaluate("window.__same_page = 1; ''")
    rename(served, monkeypatch, NEW, chat=False)
    st = served["settings"].sala_state_dir       # sala's registry keeps the old name as an alias of the session (what api/resolve reads)
    st.mkdir(parents=True, exist_ok=True)
    row = {"id": "b" * 8 + "-0000-4000-8000-000000000002", "name": NEW, "aliases": [OLD], "project": "projects/demo-a", "role": "front", "state": "live",
           "created": "2026-01-01T00:00:00Z", "retired_at": None, "transcripts": [{"id": SID}]}
    (st / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {row["id"]: row}}))
    browser.evaluate("loadSessions(); ''")
    assert wait_for(browser, f"state.selected === {NEW!r} && !!state.current && state.current.name === {NEW!r}", 15.0), browser.evaluate("state.selected")
    assert browser.evaluate("document.title") == NEW + " \u00b7 sala" and browser.evaluate("window.__same_page") == 1
    assert browser.evaluate("SalaAddress.here()") == "#s=" + NEW
