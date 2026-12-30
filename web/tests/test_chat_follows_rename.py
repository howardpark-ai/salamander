"""An open page follows a rename of its session (the function and the text of the script here; test_chat_follows_rename_ui.py holds the page).

The rule: the chat view ("#chat") is bound to the name api/chat last gave, so when the setting SALA_CHAT_SESSION names another session under an open page (the
chat session was renamed) the page rebinds to it: shared.js chatFollowTo says which name. A plain session ("#s=<name>") that the list lost is asked once of
api/resolve and the page moves to the live name it answers (renamedTo).

What a wrong answer costs: a page bound to a dead name that shows no new turn (the chat layer refuses a thread that names another session), and a tab title and a
sender line that still say the old name, until the owner reloads. Held here without a browser: the two functions (run in node) and the places that call them.
All names are invented."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")

APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")

PROGRAM = r"""
const fs = require('fs');
const text = fs.readFileSync(process.argv[1], 'utf8');
const block = (name) => new RegExp('// <' + name + '>[^\\n]*\\n([\\s\\S]*?)// </' + name + '>').exec(text)[1];
eval(block('follow-words') + 'globalThis.api = { chatFollowTo, renamedTo, listedByRef };');
const { chatFollowTo: c, renamedTo: r, listedByRef: l } = globalThis.api;
const rows = [{ name: 'demo-a@vm-a', host: 'vm-a', agentId: 'id-1@vm-a', aliases: ['demo-old@vm-a'] },
  { name: 'demo-b', agentId: 'id-2' }];
const by = (ref, host) => (l(rows.values(), ref, host) || {}).name || null;
const chat = { configured: true, session: 'demo-chat', name: 'Ada' };
console.log(JSON.stringify({
  listed: [by('id-1@vm-a', 'vm-a'), by('demo-old@vm-a', 'vm-a')],
  notListed: [by('id-1@vm-b', 'vm-b'), by('id-1@vm-a', 'vm-b'), by('id-2', ''), by('id-3@vm-a', 'vm-a')],
  renamed: c(chat, 'demo-cos', true),
  same: c(chat, 'demo-chat', true),
  notAtChat: [c(chat, 'demo-cos', false), c(chat, 'demo-cos', undefined), c(chat, 'demo-cos', 'yes')],
  notConfigured: [c({ ...chat, configured: false }, 'demo-cos', true), c({ ...chat, configured: 1 }, 'demo-cos', true)],
  noSession: [c({ configured: true }, 'demo-cos', true), c({ ...chat, session: '' }, 'demo-cos', true), c({ ...chat, session: 7 }, 'demo-cos', true)],
  unanswered: [c(null, 'demo-cos', true), c(undefined, 'demo-cos', true)],
  live: r({ found: true, state: 'live', name: 'demo-new' }, 'demo-old'),
  liveSame: r({ found: true, state: 'live', name: 'demo-old' }, 'demo-old'),
  retired: r({ found: true, state: 'retired', name: 'demo-new' }, 'demo-old'),
  notFound: [r({ found: false }, 'demo-old'), r({}, 'demo-old'), r(null, 'demo-old'), r({ found: true, state: 'live', name: '' }, 'demo-old'), r({ found: true, state: 'live', name: 3 }, 'demo-old')],
}));
"""


def run() -> dict:
    out = subprocess.run([NODE, "-e", PROGRAM, str(STATIC / "shared.js")], capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(out)


@needs_node
def test_the_chat_view_follows_the_name_api_chat_gives_and_only_then():
    r = run()
    assert r["renamed"] == "demo-chat"
    assert r["same"] is None
    assert r["notAtChat"] == [None, None, None]           # a plain session is bound to its own name
    assert r["notConfigured"] == [None, None]
    assert r["noSession"] == [None, None, None]
    assert r["unanswered"] == [None, None]


@needs_node
def test_a_plain_session_moves_only_to_the_live_name_the_server_gives():
    r = run()
    assert r["live"] == "demo-new"
    assert r["liveSame"] is None and r["retired"] is None
    assert r["notFound"] == [None] * 5


def test_the_page_rebinds_when_api_chat_names_another_session_and_asks_where_a_vanished_one_went():
    i = APP_JS.index("function chatMarks(d)")
    marks = APP_JS[i:APP_JS.index("\n}\n", i)]
    assert 'chatFollowTo(d, state.selected, V3 && state.chatOpen && here() === "#chat")' in marks and "selectSession(to, { force: true })" in marks
    j = APP_JS.index("async function followRename(name)")
    follow = APP_JS[j:APP_JS.index("\n}\n", j)]
    assert "loadChatMarks()" in follow and "api/resolve/" in follow and "renamedTo(d, name)" in follow
    assert "followRename(state.selected)" in APP_JS       # the sessions read calls it when the open session left the list


@needs_node
def test_an_id_or_old_name_of_another_machine_is_the_listed_row_of_that_machine():
    r = run()
    assert r["listed"] == ["demo-a@vm-a", "demo-a@vm-a"]   # api/resolve is not asked of another machine
    assert r["notListed"] == [None, None, None, None]
