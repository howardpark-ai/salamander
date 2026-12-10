"""The unread reply count and which sessions an unread filter keeps: the pure rules (app.js "the unread reply count").

The rules keep the agents with an unread reply (unread.py: front agents only, the open agent never counted) plus the open agent
until the owner leaves it; background agents have no count, so they never show.

What a wrong answer costs: an unread reply hidden behind a background agent's row, or a total that disagrees with the rows.
The pure rules run in node."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

# ── the pure rules, in node ───────────────────────────────────────────────────
NODE = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const m = /\/\/ <unread-words>[^\n]*\n([\s\S]*?)\/\/ <\/unread-words>/.exec(src);
eval(m[1] + 'globalThis.api = { unreadOfSession, unreadTotal, unreadKept };');
const { unreadOfSession, unreadTotal, unreadKept } = globalThis.api;
const f = (name, n, extra) => ({ name, role: 'front', unread_count: n, unread: n > 0, ...extra });
const all = [f('a', 2), f('b', 0), f('c', 1), f('eng', 0, { role: 'back' }), f('d', 0, { unread_count: undefined, unread: true }),
             f('e', 0, { role: 'side', unread_count: 4 }), f('g', 12),
             f('sf-example-a', 3, { surface: 'slack' })];                 // a slack agent: no count even if a payload carried one
console.log(JSON.stringify({
  of: all.map((s) => unreadOfSession(s, null)),
  ofOpen: unreadOfSession(f('a', 2), 'a'), ofNull: [unreadOfSession(null, null), unreadOfSession({}, null)],
  total: unreadTotal(all, null), totalOpenA: unreadTotal(all, 'a'),
  kept: unreadKept(all, null).map((s) => s.name),
  keptOpenRead: unreadKept(all, 'b').map((s) => s.name),      // the open agent stays although it has nothing unread
  keptOpenA: unreadKept(all, 'a').map((s) => s.name),         // ... and an open agent with replies is the open one, never counted twice
  keptOpenBack: unreadKept(all, 'eng').map((s) => s.name),
  keptOpenSlack: unreadKept(all, 'sf-example-a').map((s) => s.name),
  none: unreadKept([f('x', 0), f('y', 0)], null), noneOpen: unreadKept([f('x', 0), f('y', 0)], 'y').map((s) => s.name),
}));
"""


def test_the_filter_rules_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    out = subprocess.run([node, "-e", NODE, str(STATIC / "shared.js")], capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    assert got["of"] == [2, 0, 1, 0, 1, 0, 12, 0], got        # a count; none for a background, side or slack agent; `unread` with no count reads as 1
    assert got["ofOpen"] == 0 and got["ofNull"] == [0, 0], got
    assert got["total"] == 16 and got["totalOpenA"] == 14, got
    assert got["kept"] == ["a", "c", "d", "g"], got            # background agents never; a side agent has no count
    assert got["keptOpenRead"] == ["a", "b", "c", "d", "g"], got
    assert got["keptOpenA"] == ["a", "c", "d", "g"], got
    assert got["keptOpenBack"] == ["a", "c", "eng", "d", "g"], got   # an open background agent stays too (it is the page's open one)
    assert got["keptOpenSlack"] == ["a", "c", "d", "g", "sf-example-a"], got   # a slack agent never counts, but stays while it is the open one
    assert got["none"] == [] and got["noneOpen"] == ["y"], got


NODE_ROLELESS = r"""
const fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const m = /\/\/ <unread-words>[^\n]*\n([\s\S]*?)\/\/ <\/unread-words>/.exec(src);
eval(m[1] + 'globalThis.api = { unreadOfSession, unreadTotal, unreadKept };');
const { unreadOfSession, unreadTotal, unreadKept } = globalThis.api;
const r = (name, extra) => ({ name, role: null, project: 'projects/alpha', unread_count: 3, unread: true, ...extra });
const all = [r('own'), r('own-nopro', { project: null }), r('own-side', { side: { kind: 'fork' } }), r('own-slack', { surface: 'slack' }),
             r('front', { role: 'front' }), r('back', { role: 'back' }), r('own-nocount', { unread_count: undefined }), r('own-empty', { role: '' })];
console.log(JSON.stringify({
  of: all.map((s) => unreadOfSession(s, null)), openOwn: unreadOfSession(r('own'), 'own'),
  total: unreadTotal(all, null), kept: unreadKept(all, null).map((s) => s.name), keptOpen: unreadKept(all, 'own-nopro').map((s) => s.name),
}));
"""


def test_a_session_with_no_role_and_a_project_has_the_count_a_front_agent_has():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    out = subprocess.run([node, "-e", NODE_ROLELESS, str(STATIC / "shared.js")], capture_output=True, text=True, check=True).stdout
    got = json.loads(out)
    # own, own-nopro, own-side, own-slack, front, back, own-nocount, own-empty
    assert got["of"] == [3, 0, 0, 0, 3, 0, 1, 3], got   # no project, a quick (side) session and a Slack agent: none; `unread` with no count reads as 1
    assert got["openOwn"] == 0, got                      # the open one never has one
    assert got["total"] == 10, got
    assert got["kept"] == ["own", "front", "own-nocount", "own-empty"], got      # "Unread only" keeps it
    assert got["keptOpen"] == ["own", "own-nopro", "front", "own-nocount", "own-empty"], got
