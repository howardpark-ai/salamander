"""A notice the CLI writes into the chat session is never drawn as the owner's message, in a headless Chromium
(skipped when none is installed).

The CLI hands such a notice to the prompt hook as if it were a prompt, and the payload says nothing of who
wrote it. One is stored before the page opens as the owner's (what the store holds from before the rule knew
it) and the rest arrive while it is open, each as the CLI records it: a transcript line it marks as its own
(isMeta, promptSource "system") and the hook's write to the store. All words invented."""

from __future__ import annotations

import json
import shutil
import time

import pytest

from conftest import NAME, SID, register_session, transcript_file
from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_v3_bar_ui import open_at
from sala_web import chatstore as CS
from test_chatturns import human

OLD_NOTICE = "[Cross-session delivery notice] A made-up message was not delivered."
NOTICES = ("[Cross-session delivery notice] Another made-up message was dropped.",
           '[Cross-session idle notice] "made-up-peer", which you asked to be notified about, has finished.',
           "<task-notification><task-id>t1</task-id><summary>made-up job finished</summary></task-notification>",
           '<agent-notification from="made-up-peer">done</agent-notification>',
           '<agent-message from="made-up-peer">done</agent-message>',
           '<teammate-message teammate_id="made-up-peer">done</teammate-message>')
ASKED, LATER = "Where does the release stand?", "And the second one?"
MINE = "(() => [...document.querySelectorAll('#chat > .msg.user')].map((m) => m.innerText).join(' | '))()"
NEEDLES = ("made-up", "Cross-session")


@pytest.fixture(autouse=True)
def _rm_tmp(tmp_path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)


@pytest.mark.parametrize("size", [pytest.param(PHONE, id="phone"), pytest.param(DESKTOP, id="desktop")])
def test_a_harness_notice_is_not_the_owners_bubble_in_history_or_live(served, browser, monkeypatch, size):
    monkeypatch.delenv("SALA_CHAT_FROM", raising=False)
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    root = served["settings"].sala_state_dir
    register_session(served, NAME, SID)
    lines = []

    def recorded(entry: dict) -> None:
        entry["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        lines.append(entry)
        transcript_file(served).write_text("".join(json.dumps(e) + "\n" for e in lines))

    def injected(text: str, n: int) -> dict:
        message = {"role": "user", "content": text}
        return {"type": "user", "uuid": f"notice-{n}", "isMeta": True, "promptSource": "system", "message": message}

    recorded(human(ASKED, 1))
    recorded(injected(OLD_NOTICE, 0))
    now = int(time.time() * 1000)
    CS.write_input(root, NAME, ASKED, "hook-prompt", ts_ms=now - 9000)
    CS.append(root, NAME, frm="user", to=NAME, body=OLD_NOTICE, src="hook-prompt", ts_ms=now - 8000)

    open_at(browser, served, monkeypatch, "/chat", size, chat=NAME, layer=True)
    assert wait_for(browser, f"{MINE}.includes({ASKED!r})", 15.0), browser.evaluate(MINE)
    assert [w for w in NEEDLES if w in browser.evaluate(MINE)] == [], browser.evaluate(MINE)

    for n, text in enumerate(NOTICES):
        recorded(injected(text, n + 1))
        CS.write_input(root, NAME, text, "hook-prompt", ts_ms=now + n)
    recorded(human(LATER, 20))
    # typed after them: once it shows, the notices have arrived too
    CS.write_input(root, NAME, LATER, "hook-prompt", ts_ms=now + len(NOTICES))
    assert wait_for(browser, f"{MINE}.includes({LATER!r})", 15.0), browser.evaluate(MINE)
    assert [w for w in NEEDLES if w in browser.evaluate(MINE)] == [], browser.evaluate(MINE)
