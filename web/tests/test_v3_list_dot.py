"""The dot of a Session list row (/list, static/v3-list.js) says what the session is doing.

What a wrong answer costs: a working session reads as an idle one, or as a sleeping one. Each status takes its own class (style.css draws them, and
v3-work.css gives `busy` its ring: test_v3_list_dot_ui.py reads what a browser draws); only a sleeper (the server's `sleeping` key) carries the
sleeping one.

The script runs in node against a stand-in document: the rows are what its paint() makes. All names are invented."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

NODE = r"""
const fs = require('fs');
const [listJs, appJs] = process.argv.slice(1);
const node = (tag) => ({ tag, className: '', attrs: {}, kids: [],
  setAttribute(k, v) { this.attrs[k] = v; }, append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; }, addEventListener() {} });
const rows = node('div'), pane = node('section');
global.window = {};
global.document = { documentElement: { dataset: { ui: 'v3' } }, body: { classList: { contains: () => true } }, activeElement: null,
  getElementById: (id) => ({ 'list-pane': pane, 'list-rows': rows })[id] || null, createElement: node, querySelector: () => null };
global.SalaI18n = { t: (k) => k };
const sessions = [
  { name: 'ada', status: 'busy' }, { name: 'bob', status: 'idle' }, { name: 'cy', status: 'sleeping', sleeping: '2026-01-01T00:00:00Z' },
  { name: 'dee', status: 'waiting' }, { name: 'eve', status: 'shell' },
];
global.state = { prefs: { showSleeping: true } };
global.orderedScopes = () => [{ title: 's' }];
global.orderedGroups = () => [{ title: 'g' }];
global.visibleSessions = () => sessions;
global.dotClass = eval(fs.readFileSync(appJs, 'utf8').match(/^const dotClass = (.*);$/m)[1]);
eval(fs.readFileSync(listJs, 'utf8'));
window.SalaV3List.paint();
const out = {};
for (const row of rows.kids[0].kids.slice(1)) out[row.attrs['data-key']] = { row: row.className, dot: row.kids[0].className };
console.log(JSON.stringify(out));
"""


def drawn() -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    out = subprocess.run([node, "-e", NODE, str(STATIC / "v3-list.js"), str(STATIC / "app.js")], capture_output=True, text=True, check=True, timeout=30).stdout
    return json.loads(out)


def test_a_working_session_does_not_take_the_idle_dot():
    got = drawn()
    assert got["ada"] == {"row": "v3-list-row", "dot": "dot busy"}, got
    assert got["bob"] == {"row": "v3-list-row", "dot": "dot idle"}, got


def test_a_sleeper_a_waiting_session_and_a_shell_keep_their_own_dots():
    got = drawn()
    assert got["cy"] == {"row": "v3-list-row v3-list-asleep", "dot": "dot sleeping"}, got
    assert got["dee"] == {"row": "v3-list-row", "dot": "dot waiting"}, got
    assert got["eve"] == {"row": "v3-list-row", "dot": "dot shell"}, got
