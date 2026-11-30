"""A reply that is only `[quiet]` (no browser here; test_quiet_reply_ui.py holds the page).

A background agent that answers a turn it did not start, with nothing for the owner, writes exactly `[quiet]` as the whole reply. Such a reply is no news:
it never counts as an unread reply (transcript.is_quiet, read by _reply_of, so the sidebar count and the "latest reply" marker both pass it by), and the page
draws it as one dim line (shared.js isQuietMessage decides, in node here). A reply that only contains the marker is an ordinary reply.

What a wrong answer costs: a flood of unread counts for replies with nothing in them, or a real reply that is hidden because it mentioned the marker.
All names are invented."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web import transcript as TR
from sala_web.app import STATIC

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="node is not installed")
T0 = 1_790_000_000_000


def iso(ms: int) -> str:
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms / 1000)) + f".{ms % 1000:03d}Z"


def reply(ms: int, text: str, uuid: str) -> str:
    d = {"type": "assistant", "uuid": uuid, "timestamp": iso(ms), "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}
    return json.dumps(d) + "\n"


# ── the server's rule ────────────────────────────────────────────────────────
@pytest.mark.parametrize("text, quiet", [
    ("[quiet]", True), ("  [quiet]\n", True), ("\n\n[quiet]  \n", True),
    ("[quiet] and more", False), ("Nothing new [quiet]", False), ("[Quiet]", False), ("[quiet][quiet]", False), ("quiet", False), ("", False),
])
def test_is_quiet_is_the_whole_trimmed_text_only(text, quiet):
    assert TR.is_quiet(text) is quiet


def test_a_quiet_reply_is_not_a_reply_and_is_not_counted(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(reply(T0 + 1000, "Done.", "r1") + reply(T0 + 2000, "[quiet]", "q1") + reply(T0 + 3000, "  [quiet]\n", "q2"))
    assert TR.latest_reply(p) == {"uuid": "r1", "ts": T0 + 1000}
    assert TR.count_replies_since(p, T0) == 1
    assert TR.count_replies_since(p, T0 + 1000) == 0


def test_a_reply_that_only_contains_the_marker_still_counts(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text(reply(T0 + 1000, "[quiet] but see item 7.", "r1") + reply(T0 + 2000, "[quiet]", "q1"))
    assert TR.latest_reply(p) == {"uuid": "r1", "ts": T0 + 1000}
    assert TR.count_replies_since(p, T0) == 1


def test_a_quiet_reply_given_as_plain_string_content_is_quiet(tmp_path):
    p = tmp_path / "t.jsonl"
    d = {"type": "assistant", "uuid": "q1", "timestamp": iso(T0 + 1000), "message": {"role": "assistant", "content": "[quiet]"}}
    p.write_text(json.dumps(d) + "\n")
    assert TR.latest_reply(p) is None
    assert TR.count_replies_since(p, T0) == 0


# ── the page's rule, run in node ─────────────────────────────────────────────
PROGRAM = r"""
const fs = require('fs');
const text = fs.readFileSync(process.argv[1], 'utf8');
const block = (name) => new RegExp('// <' + name + '>[^\\n]*\\n([\\s\\S]*?)// </' + name + '>').exec(text)[1];
eval(block('quiet-words') + 'globalThis.api = { isQuietMessage };');
const f = globalThis.api.isQuietMessage;
const msg = (blocks, role = 'assistant') => ({ role, uuid: 'u', blocks });
const t = (x) => ({ kind: 'text', text: x });
console.log(JSON.stringify({
  exact: f(msg([t('[quiet]')])), padded: f(msg([t(' \n[quiet]\n ')])), withThinking: f(msg([{ kind: 'thinking', text: 'hm' }, t('[quiet]')])),
  inside: f(msg([t('[quiet] and a word')])), after: f(msg([t('Hello [quiet]')])), twoBlocks: f(msg([t('[quiet]'), t('more')])),
  withTool: f(msg([t('[quiet]'), { kind: 'tool_use', name: 'Bash' }])), owner: f(msg([t('[quiet]')], 'user')),
  noText: f(msg([{ kind: 'thinking', text: '[quiet]' }])), empty: f(msg([])), none: [f(null), f(undefined), f({})],
}));
"""


@needs_node
def test_the_page_calls_a_message_quiet_only_when_its_whole_text_is_the_marker():
    out = subprocess.run([NODE, "-e", PROGRAM, str(STATIC / "shared.js")], capture_output=True, text=True, check=True, timeout=60).stdout
    got = json.loads(out)
    assert got == {"exact": True, "padded": True, "withThinking": True, "inside": False, "after": False, "twoBlocks": False,
                   "withTool": False, "owner": False, "noText": False, "empty": False, "none": [False, False, False]}


def test_the_page_and_the_server_name_the_same_marker():
    assert 'const QUIET_TEXT = "[quiet]"' in (STATIC / "shared.js").read_text(encoding="utf-8")
    assert TR.QUIET == "[quiet]"
