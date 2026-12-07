"""The "Unread only" filter: the rules, and its Session list box (app.js "the unread reply count").

The filter keeps the agents with an unread reply (unread.py: front agents only, the open agent never counted) plus the open agent
until the owner leaves it; background agents have no count, so they never show. The on/off is the `unreadOnly` pref, kept by the
server like "Show all sessions", so the phone and the desktop agree and a reload keeps it.

What a wrong answer costs: an unread reply hidden behind a background agent's row, a total that disagrees with the rows, or a filter
that is forgotten on reload. The pure rules run in node; the page is a headless Chromium on the Session list (`/list`, Advanced).
api/sessions is a stub, api/prefs the app's own."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from sala_web.app import STATIC
from helpers_board_items_ui import wait_for
from helpers_unread_filter import get_prefs, put_prefs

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


# ── the page ──────────────────────────────────────────────────────────────────
SESS = """(() => {
  const real = window.fetch.bind(window), json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  // window.__unread: name -> the unread reply count the server would send (a front agent only)
  window.__unread = %s;
  const sess = (n, role) => ({ pid: 1, sessionId: n, name: n, cwd: "/x", status: "idle", tmux: "x:@0.%%0", tmuxSession: n, paneId: "%%0",
    role, project: "", lane: "subscription-1", updatedAt: null, startedAt: null, agentId: "agent-" + n,
    unread_count: role === "front" ? (window.__unread[n] || 0) : 0, unread: role === "front" && (window.__unread[n] || 0) > 0 });
  const proj = (key, names) => ({ key: "projects/" + key, title: key, scope: "example", sessions: names.map((n) => sess(n, n.endsWith("-engineer") ? "back" : "front")) });
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/sessions")) {
      const groups = [proj("alpha", ["example-alpha-engineer", "example-alpha-main", "example-alpha-ui"]), proj("beta", ["example-beta-main", "example-beta-x"]),
                      proj("gamma", ["example-gamma-engineer", "example-gamma-main"])];
      return Promise.resolve(json({ scopes: [{ key: "example", title: "example", groups }], groups, rolesError: null }));
    }
    if (u.startsWith("api/board-items")) return Promise.resolve(json({ sessions: {}, fetchedAt: Date.now() }));
    return real(url, opts);
  };
})();"""
UNREAD = {"example-alpha-main": 2, "example-beta-main": 1, "example-gamma-main": 3}
ROWS = "[...document.querySelectorAll('#list-pane .v3-list-row')].map((r) => r.dataset.key)"
UNREAD_ROWS = ["example-alpha-main", "example-beta-main", "example-gamma-main"]
EVERY_ROW = ["example-alpha-main", "example-alpha-ui", "example-beta-main", "example-beta-x", "example-gamma-main"]   # background agents are not listed without Show all sessions


def open_list(browser, served) -> None:
    """The Session list (#list, Advanced) drawn from the stub's sessions."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SESS % json.dumps(UNREAD)})
    browser.width, browser.height = 1280, 800
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Page.navigate", {"url": f"{served['url']}/list"})
    browser.wait_ready()
    assert wait_for(browser, "document.body.classList.contains('list-open') && document.querySelectorAll('#list-pane .v3-list-row').length > 0", 15.0), browser.evaluate(ROWS)


def wait_rows(browser, want: list, secs: float = 6.0) -> None:
    assert wait_for(browser, f"JSON.stringify({ROWS}) === {json.dumps(json.dumps(want, separators=(',', ':')))}", secs), browser.evaluate(ROWS)


def test_the_choice_is_kept_by_the_server_and_survives_a_reload(served, advanced, browser):
    assert get_prefs(served)["unreadOnly"] is False
    open_list(browser, served)
    wait_rows(browser, EVERY_ROW)
    assert browser.evaluate("document.getElementById('list-unread-only').checked") is False
    browser.evaluate("document.getElementById('list-unread-only').click(); ''")
    wait_rows(browser, UNREAD_ROWS)
    for _ in range(50):                                                                       # the save is asynchronous
        if get_prefs(served)["unreadOnly"]:
            break
        browser.evaluate("new Promise((r) => setTimeout(r, 100))")
    assert get_prefs(served)["unreadOnly"] is True
    browser.reload()
    assert wait_for(browser, "document.body.classList.contains('list-open') && document.querySelectorAll('#list-pane .v3-list-row').length > 0", 15.0)
    wait_rows(browser, UNREAD_ROWS)                                                           # the first paint after the reload is already filtered
    assert browser.evaluate("document.getElementById('list-unread-only').checked") is True
    # another device that turned it off: the next load shows everything
    put_prefs(served, {"unreadOnly": False})
    browser.reload()
    assert wait_for(browser, "document.body.classList.contains('list-open') && document.querySelectorAll('#list-pane .v3-list-row').length > 0", 15.0)
    wait_rows(browser, EVERY_ROW)
    assert browser.evaluate("document.getElementById('list-unread-only').checked") is False
