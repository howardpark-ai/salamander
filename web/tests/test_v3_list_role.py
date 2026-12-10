"""The role word beside a Session list row (/list, static/v3-list.js) is one of the page's translated words.

What a wrong answer costs: the Korean page shows the record's raw values, `front` and `back`, which are not words a reader is given anywhere else.
A role the page has no word for is shown as the record has it.

The script runs in node against a stand-in document: the rows are what its paint() makes. All names are invented."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC

NODE = r"""
const fs = require('fs');
const [listJs] = process.argv.slice(1);
const node = (tag) => ({ tag, className: '', textContent: '', attrs: {}, kids: [],
  setAttribute(k, v) { this.attrs[k] = v; }, append(...k) { this.kids.push(...k); }, replaceChildren(...k) { this.kids = k; }, addEventListener() {} });
const rows = node('div'), pane = node('section');
global.window = {};
global.document = { documentElement: { dataset: { ui: 'v3' } }, body: { classList: { contains: () => true } }, activeElement: null,
  getElementById: (id) => ({ 'list-pane': pane, 'list-rows': rows })[id] || null, createElement: node, querySelector: () => null };
global.SalaI18n = { t: (k) => 'T(' + k + ')' };
const sessions = [{ name: 'ada', role: 'front' }, { name: 'bob', role: 'back' }, { name: 'cy', role: 'scribe' }, { name: 'dee' }];
global.state = { prefs: {} };
global.orderedScopes = () => [{ title: 's' }];
global.orderedGroups = () => [{ title: 'g' }];
global.visibleSessions = () => sessions;
global.dotClass = () => '';
eval(fs.readFileSync(listJs, 'utf8'));
window.SalaV3List.paint();
const out = {};
for (const row of rows.kids[0].kids.slice(1)) {
  const role = row.kids.find((k) => k.className === 'v3-list-role');
  out[row.attrs['data-key']] = role ? [role.textContent, role.attrs['data-i18n'] || null] : null;
}
console.log(JSON.stringify(out));
"""


def test_front_and_back_are_translated_words_and_any_other_role_is_shown_as_it_is():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    out = subprocess.run([node, "-e", NODE, str(STATIC / "v3-list.js")], capture_output=True, text=True, check=True, timeout=30).stdout
    assert json.loads(out) == {
        "ada": ["T(app.list.roleFront)", "app.list.roleFront"],
        "bob": ["T(app.list.roleBack)", "app.list.roleBack"],
        "cy": ["scribe", None],
        "dee": None,
    }
