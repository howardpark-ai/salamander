"""The page's side of a second machine's sessions (remote.py): the row in the Agents list, its conversation in the chat
view, nothing to send with. Headless Chromium; the other machine is a stand-in (helpers_remote_sessions.py)."""

from __future__ import annotations

import json

import pytest

from conftest import NAME
from helpers_board_items_ui import wait_for
from helpers_remote_sessions import FAR_NAME, LABEL, LIVE_ID, Far, configure, conversation

KEY = f"{LABEL}:{LIVE_ID}"
ROW = "[...document.querySelectorAll('#sp-table tbody tr')].find((r) => r.querySelector('.sp-remote'))"
SHOWN = "(q) => { const e = document.querySelector(q); return !!e && e.getClientRects().length > 0; }"


@pytest.fixture
def remote(served, advanced, tmp_path, monkeypatch):
    far = Far(tmp_path)
    far.live()
    far.transcript(LIVE_ID, conversation(6))
    configure(served, far, monkeypatch)
    return served


def shown(browser, selector: str) -> bool:
    return browser.evaluate(f"({SHOWN})({json.dumps(selector)})")


def chat_has(browser, words: str) -> bool:
    return wait_for(browser, f"document.querySelector('#chat').textContent.includes({json.dumps(words)})", 30.0)


def test_a_remote_session_opens_read_only_from_the_list(browser, remote):
    browser.open(remote["url"] + "/overview")
    browser.wait_ready()
    assert wait_for(browser, f"!!{ROW}", 45.0)
    assert browser.evaluate(f"{ROW}.querySelector('a').textContent") == FAR_NAME
    assert browser.evaluate(f"{ROW}.querySelector('.sp-remote').textContent") == LABEL
    browser.evaluate(f"{ROW}.querySelector('a').click()")
    assert chat_has(browser, "far line 5")
    assert browser.evaluate("document.querySelector('#title .name').textContent") == FAR_NAME
    assert shown(browser, "#remote-band")
    for control in ("#composer .cm-content", "#send", ".tab[data-tab='terminal']"):
        assert not shown(browser, control), control
    # the explanation waits for a press on the (?), and is on screen then
    assert not shown(browser, "#remote-band .exp-pop")
    browser.evaluate("document.querySelector('#remote-band .exp-help').click()")
    assert browser.evaluate(
        "(() => { const r = document.querySelector('#remote-band .exp-pop').getBoundingClientRect();"
        " return r.height > 0 && r.top >= 0 && r.left >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; })()")
    # a local session still has its composer
    browser.evaluate(f"selectSession({json.dumps(NAME)}, {{ force: true }})")
    assert wait_for(browser, f"({SHOWN})('#composer .cm-content')", 30.0)
    assert not shown(browser, "#remote-band")


def test_a_remote_sessions_own_address_opens_it(browser, remote):
    browser.open(remote["url"] + "/s/" + KEY.replace(":", "%3A"))
    browser.wait_ready()
    assert chat_has(browser, "far line 5")
    assert browser.evaluate("document.querySelector('#title .name').textContent") == FAR_NAME
    assert not shown(browser, "#composer .cm-content")
