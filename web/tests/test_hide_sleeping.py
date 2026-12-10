"""Sleeping sessions are left out of the rail unless one is open; the Overview's Agents table lists every one.

A session sala put to sleep stays in the registry of the page, so a list of every agent of a project would grow a row for each one
that nobody is working with. The rail lists the default set (`showSleeping`, a pref the server keeps, off by default), and the open
session never leaves it. The Agents table lists every session, a sleeper included.

What a wrong answer costs: a sleeper the owner cannot find to wake (the Agents table dropping it too), or the session he is looking at
vanishing from under him when it is a sleeper. The rail is drawn by a headless Chromium over `/`: from a stub of api/sessions for the
projects (an all-sleeping one included), and from the app's own server for the real sleeper. api/prefs is the app's own."""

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

SLEEP_AT = "2026-11-22T06:10:00Z"
# alpha: two awake, one asleep; beta: every session asleep; gamma: one awake, one asleep (beside a background agent)
STUB = """(() => {
  const real = window.fetch.bind(window), json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  const sess = (n, role) => ({ pid: n.includes("-nap") ? 0 : 1, sessionId: n, name: n, cwd: "/x", status: n.includes("-nap") ? "sleeping" : "idle",
    tmux: "x:@0.%%0", tmuxSession: n, paneId: "%%0", role, project: "", lane: "subscription-1", updatedAt: null, startedAt: null, agentId: "agent-" + n,
    unread_count: 0, unread: false, ...(n.includes("-nap") ? { sleeping: "%(at)s" } : {}) });
  const proj = (key, names) => ({ key: "projects/" + key, title: key, scope: "example", sessions: names.map((n) => sess(n, n.endsWith("-engineer") ? "back" : "front")) });
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/sessions")) {
      const groups = [proj("alpha", ["example-alpha-main", "example-alpha-nap", "example-alpha-ui"]), proj("beta", ["example-beta-nap", "example-beta-nap2"]),
                      proj("gamma", ["example-gamma-engineer", "example-gamma-main", "example-gamma-nap"])];
      return Promise.resolve(json({ scopes: [{ key: "example", title: "example", groups }], groups, rolesError: null }));
    }
    if (u.startsWith("api/board-items")) return Promise.resolve(json({ sessions: {}, fetchedAt: Date.now() }));
    return real(url, opts);
  };
})();""" % {"at": SLEEP_AT}
# the rail (#v3-rail, Advanced) shows the default list, the open session kept
RAIL = "[...document.querySelectorAll('#v3-rail .v3-rail-row')].map((r) => r.dataset.key)"
AWAKE = ["example-alpha-main", "example-alpha-ui", "example-gamma-main"]


def open_stub(browser, served, hash_) -> None:
    """The page on a desktop, drawn from the stub, at `hash_`."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.width, browser.height = 1280, 800
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
    browser.send("Page.navigate", {"url": f"{served['url']}/{hash_}"})
    browser.wait_ready()
    assert wait_for(browser, "state.byName.size > 0", 10.0)


def wait_rows(browser, want: list, secs: float = 6.0) -> None:
    assert wait_for(browser, f"JSON.stringify({RAIL}) === {json.dumps(json.dumps(want, separators=(',', ':')))}", secs), browser.evaluate(RAIL)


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


# ── the rail ─────────────────────────────────────────────────────────────────
def test_the_open_sleeper_stays_in_the_rail_while_it_is_open(served, advanced, browser):
    """The rail lists a sleeper only while it is open: it does not vanish under the owner."""
    open_stub(browser, served, "#s=example-beta-nap2")
    wait_rows(browser, ["example-alpha-main", "example-alpha-ui", "example-beta-nap2", "example-gamma-main"])   # not its sleeping neighbour
    browser.evaluate("location.hash = '#s=example-alpha-nap'; ''")         # leaving it for another sleeper: the first goes, the new one stays
    wait_rows(browser, ["example-alpha-main", "example-alpha-nap", "example-alpha-ui", "example-gamma-main"])
    browser.evaluate("location.hash = '#sessions'; ''")                    # leaving it for the Overview: no session is open, so none stays
    wait_rows(browser, AWAKE)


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


def test_the_overview_lists_a_sleeper_the_rail_leaves_out(slept, advanced, browser):
    open_page(browser, slept, "#sessions")
    assert wait_for(browser, SLEEPING_ROWS + ".length > 0", 15.0)
    rows = browser.evaluate(SLEEPING_ROWS)
    assert len(rows) == 1 and NAME in rows[0], rows
    assert wait_for(browser, "%s.includes(%s)" % (RAIL, json.dumps(slept["name"])), 10.0)   # the rail keeps the awake one ...
    assert NAME not in browser.evaluate(RAIL)                                               # ... and has no row for the sleeper


def test_a_real_sleeper_that_is_open_stays_listed(slept, advanced, browser):
    open_page(browser, slept, "#s=" + NAME)
    assert wait_for(browser, "%s.includes(%s)" % (RAIL, json.dumps(NAME)), 10.0)   # the rail keeps the open sleeper
    browser.evaluate("location.hash = '#sessions'; ''")
    assert wait_for(browser, "!%s.includes(%s)" % (RAIL, json.dumps(NAME)), 10.0)
