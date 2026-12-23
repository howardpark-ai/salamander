"""A tap on a reply's notification opens the chat AT that message and lights it, in a headless Chromium (conftest.py: `served`, `browser`); GitHub CI runs it.

The push's link is `chat#m=<message id>`: the id of the message in the chat's own thread (its `data-uuid`). Held here, against the real server:
  - a link with the id, opened as a new page (the app's own tap path: the Android shell loads the link; a browser opens a new window at it), scrolls the
    message to the middle of the thread and lights it (.search-hit), the same mark a Search result gets;
  - the same with the page already open: the service worker posts the open window {source: "sala", kind: "open-message", url, id} and the page does what
    Search's openAt does;
  - the Android shell loads the link into a page that already shows the chat: the address changes by its fragment alone, no new page, and the page follows it;
  - the address is rewritten to the view's own path after it is taken, so a reload does not light the message again.
Names and texts are invented; every temporary folder is removed as the test ends."""

from __future__ import annotations

import json
import shutil

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_layer_ui import write
from helpers_chat_session_view_ui import DESKTOP
from test_chat_layer_ui import NAME, OWNER, open_chat, thread_is   # noqa: F401
from test_chatturns import assistant, human

LIT = "document.querySelector('#chat > .msg.search-hit')"
IN_VIEW = """(() => { const m = document.querySelector('#chat > .msg.search-hit'); if (!m) return null; const r = m.getBoundingClientRect();
  return r.top >= 0 && r.bottom <= window.innerHeight; })()"""
FILLER = " The demo build log has nothing else to report on this step."


@pytest.fixture(autouse=True)
def own_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "sala-config"))
    monkeypatch.setenv("SALA_OWNER_NAME", OWNER)
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


def long_thread() -> tuple[list[dict], dict]:
    """Twenty turns, the thread opens at the newest; the target is the answer of the third, far above the bottom."""
    lines = []
    for n in range(20):
        lines += [human(f"Question number {n}.", n), assistant(f"Answer number {n}." + FILLER * 6, n)]
    return lines, lines[5]


def lit_uuid(browser):
    return browser.evaluate(f"(() => {{ const m = {LIT}; return m ? m.dataset.uuid : null; }})()")


def test_a_link_with_a_message_id_opens_the_chat_at_that_message_and_lights_it(served, browser, monkeypatch):
    lines, target = long_thread()
    write(served, *lines)
    open_chat(browser, served, monkeypatch, DESKTOP, hash_=f"chat#m={target['uuid']}")
    assert wait_for(browser, f"!!{LIT}", 30.0), browser.evaluate("document.querySelector('#send-status').textContent")
    assert lit_uuid(browser) == target["uuid"]
    assert browser.evaluate(IN_VIEW) is True, "the lit message is scrolled into view"
    assert browser.evaluate("location.pathname.endsWith('/chat') && location.hash === ''") is True, "the address is the view's own path"


def test_a_notice_link_opens_the_chat_at_its_message_and_the_open_chat_follows_the_next(served, browser, monkeypatch):
    lines, target = long_thread()
    write(served, *lines)
    link = f"chat?notice={target['uuid']}#m={target['uuid']}"
    open_chat(browser, served, monkeypatch, DESKTOP, hash_=link)
    assert wait_for(browser, f"!!{LIT}", 30.0), browser.evaluate("document.querySelector('#send-status').textContent")
    assert lit_uuid(browser) == target["uuid"] and browser.evaluate(IN_VIEW) is True
    other = lines[-7]
    browser.evaluate("navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: %s })); 0"
                     % json.dumps({"source": "sala", "kind": "open-message", "url": f"chat?notice={other['uuid']}#m={other['uuid']}", "id": other["uuid"]}))
    assert wait_for(browser, f"!!document.querySelector('#chat > .msg.search-hit[data-uuid=\"{other['uuid']}\"]')", 30.0), lit_uuid(browser)


def test_the_open_chat_follows_what_the_service_worker_posts(served, browser, monkeypatch):
    lines, target = long_thread()
    write(served, *lines)
    open_chat(browser, served, monkeypatch, DESKTOP)
    wait_for(browser, "document.querySelectorAll('#chat > .msg').length > 10", 30.0)
    assert browser.evaluate(f"!{LIT}") is True
    url = f"chat#m={target['uuid']}"
    browser.evaluate("navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: %s })); 0"
                     % json.dumps({"source": "sala", "kind": "open-message", "url": url, "id": target["uuid"]}))
    assert wait_for(browser, f"!!{LIT}", 30.0), browser.evaluate("document.querySelector('#send-status').textContent")
    assert lit_uuid(browser) == target["uuid"]
    assert browser.evaluate(IN_VIEW) is True


def test_a_message_the_page_was_not_sent_by_sala_is_ignored(served, browser, monkeypatch):
    lines, target = long_thread()
    write(served, *lines)
    open_chat(browser, served, monkeypatch, DESKTOP)
    wait_for(browser, "document.querySelectorAll('#chat > .msg').length > 10", 30.0)
    browser.evaluate("navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: %s })); 0"
                     % json.dumps({"kind": "open-message", "url": "chat", "id": target["uuid"]}))
    assert browser.evaluate(f"!{LIT}") is True


def test_a_link_loaded_into_the_open_chat_by_its_fragment_alone_is_followed(served, browser, monkeypatch):
    lines, target = long_thread()
    write(served, *lines)
    open_chat(browser, served, monkeypatch, DESKTOP)
    wait_for(browser, "document.querySelectorAll('#chat > .msg').length > 10", 30.0)
    browser.evaluate(f"location.hash = {json.dumps('m=' + target['uuid'])}; 0")
    assert wait_for(browser, f"!!{LIT}", 30.0), browser.evaluate("document.querySelector('#send-status').textContent")
    assert lit_uuid(browser) == target["uuid"]
    assert browser.evaluate("location.hash === ''") is True


def test_the_worker_posts_a_root_relative_link_to_a_chat_open_on_its_session_page(served, browser, monkeypatch):
    """The window is at s/<id> (a folder below the root): the link `chat#m=..` is still the root's, not s/chat."""
    lines, target = long_thread()
    write(served, *lines)
    open_chat(browser, served, monkeypatch, DESKTOP, hash_=f"s/{NAME}")
    wait_for(browser, "document.querySelectorAll('#chat > .msg').length > 10", 30.0)
    assert browser.evaluate(f"!{LIT}") is True
    browser.evaluate("navigator.serviceWorker.dispatchEvent(new MessageEvent('message', { data: %s })); 0"
                     % json.dumps({"source": "sala", "kind": "open-message", "url": f"chat#m={target['uuid']}", "id": target["uuid"]}))
    assert wait_for(browser, f"!!{LIT}", 30.0), browser.evaluate("document.querySelector('#send-status').textContent")
    assert lit_uuid(browser) == target["uuid"]
