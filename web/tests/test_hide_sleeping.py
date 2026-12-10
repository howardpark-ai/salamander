"""A sleeping session is left out of the old sidebar's list unless it is open; the Overview's Agents table lists every one.

A session sala put to sleep stays in the registry of the page. The old sidebar's list leaves it out (`showSleeping`, a pref the server keeps,
off by default), and the open session counts as listed (the rule, in node). The v3 sidebar lists no session, and the Agents table lists
every one, a sleeper included.

What a wrong answer costs: a sleeper the owner cannot find to wake (the Agents table dropping it), or a saved setting the server no longer
takes. The table is drawn by a headless Chromium from the app's own server, with a real sleeper. api/prefs is the app's own."""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.request

import pytest

from sala_web.app import STATIC
from helpers_board_items_ui import wait_for
from helpers_sleeping_sessions import NAME, Wake, no_tmux_names, open_page, slept, wake  # noqa: F401 (fixtures)
from helpers_unread_filter import get_prefs


# ── the rule, in node ────────────────────────────────────────────────────────
NODE = r"""
const fs = require('fs');
const text = fs.readFileSync(process.argv[1], 'utf8');
const m = /\/\/ <sleeping-words>[^\n]*\n([\s\S]*?)\/\/ <\/sleeping-words>/.exec(text);
eval(m[1] + 'globalThis.api = { sleepersKept };');
const { sleepersKept } = globalThis.api;
const live = (name) => ({ name, status: 'idle', pid: 1 }), nap = (name, at) => ({ name, status: 'sleeping', pid: 0, sleeping: at === undefined ? '2026-11-22T06:10:00Z' : at });
const project = [live('a'), nap('b'), live('c'), nap('d', '')];             // a sleeper's key may be an empty word: it is still a sleeper
const names = (l) => l.map((s) => s.name);
console.log(JSON.stringify({
  off: names(sleepersKept(project, null, false)),
  offOpenSleeper: names(sleepersKept(project, 'b', false)),
  offOpenAwake: names(sleepersKept(project, 'a', false)),
  offOpenOther: names(sleepersKept(project, 'zzz', false)),
  on: names(sleepersKept(project, null, true)),
  onOpen: names(sleepersKept(project, 'b', true)),
  onlySleepers: names(sleepersKept([nap('x'), nap('y')], null, false)),
  onlySleepersOpen: names(sleepersKept([nap('x'), nap('y')], 'y', false)),
  empty: names(sleepersKept([], null, false)),
  undefinedBox: names(sleepersKept(project, null, undefined)),
  sameRows: sleepersKept(project, null, true) === project,
}));
"""


def test_the_rule_in_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("no node")
    out = subprocess.run([node, "-e", NODE, str(STATIC / "shared.js")], capture_output=True, text=True, check=True, timeout=30).stdout
    got = json.loads(out)
    assert got["off"] == ["a", "c"], got                       # off: the sleepers go, the others keep their order
    assert got["offOpenSleeper"] == ["a", "b", "c"], got       # the open sleeper stays, its sleeping neighbour does not
    assert got["offOpenAwake"] == ["a", "c"] and got["offOpenOther"] == ["a", "c"], got
    assert got["on"] == ["a", "b", "c", "d"] and got["onOpen"] == ["a", "b", "c", "d"] and got["sameRows"] is True, got   # on: everyone, in place
    assert got["onlySleepers"] == [] and got["onlySleepersOpen"] == ["y"], got   # a project that only sleeps lists nothing (so it has no heading), unless one is open
    assert got["empty"] == [] and got["undefinedBox"] == ["a", "c"], got         # a pref the server never sent reads as off


def test_the_page_draws_its_list_through_the_rule_and_saves_the_box():
    app_js = (STATIC / "app.js").read_text()
    assert "sleepersKept(" in app_js and 'savePrefs({ showSleeping: e.target.checked })' in app_js
    assert '$("#show-sleeping").checked = !!state.prefs.showSleeping' in app_js


# ── the saved choice ─────────────────────────────────────────────────────────
def test_the_prefs_route_refuses_a_box_that_is_not_true_or_false(served):
    req = urllib.request.Request(f"{served['url']}/api/prefs", data=json.dumps({"showSleeping": "yes"}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
        raise AssertionError("a string was taken for a bool")
    except urllib.error.HTTPError as e:
        assert e.code == 400
    assert get_prefs(served)["showSleeping"] is False


# ── the Overview and a real sleeper ──────────────────────────────────────────
SLEEPING_ROWS = "[...document.querySelectorAll('#sp-table tbody tr')].filter(r => /sleeping/.test(r.textContent)).map(r => r.textContent)"


def test_the_overview_lists_a_sleeper_with_the_saved_box_off(slept, advanced, browser):
    assert get_prefs(slept)["showSleeping"] is False
    open_page(browser, slept, "#sessions")
    assert wait_for(browser, SLEEPING_ROWS + ".length > 0", 15.0)
    rows = browser.evaluate(SLEEPING_ROWS)
    assert len(rows) == 1 and NAME in rows[0], rows
