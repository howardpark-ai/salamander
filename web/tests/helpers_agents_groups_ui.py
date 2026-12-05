"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json

from helpers_board_items_ui import wait_for

SLEPT = "2026-11-22T06:10:00Z"


def row(name, role, *, status="idle", lane="subscription-1", surface=None, project="alpha", model="claude-opus-5-5", effort="high", sleeping=None, board="home"):
    d = {"name": name, "pid": 0 if sleeping else 1, "sessionId": name, "scope": "example", "project": ("projects/" + project) if project else None,
         "projectTitle": project or None, "role": role, "status": status, "lane": lane, "model": model, "effort": effort,
         "modelSource": "launch", "effortSource": "launch", "modelAlias": None, "board": board}
    if surface:
        d["surface"] = surface
    if sleeping:
        d["sleeping"] = SLEPT
    return d

ROWS = [
    row("example-alpha-main", "front"),
    row("example-alpha-slack", "front", surface="slack", status="needs input", model="claude-sonnet-5-5", effort="low"),
    row("example-alpha-engineer", "back", model="claude-sonnet-5-5", effort="medium"),
    row("example-beta-main", "front", status="working", lane="bedrock", project="beta"),
    row("example-beta-engineer", "back", status="shell", lane="bedrock", project="beta", model="claude-fable-5-1", effort="max"),
    row("example-gamma-nap", "front", status="sleeping", lane="bedrock", project="gamma", sleeping=True),
    row("scratch-20261125-amber", "", lane="api", project=None, model="claude-haiku-5-5"),
]


def stub(rows, held) -> str:
    """The page's fetch: api/overview answers `rows`; api/prefs answers the real prefs with `held` over them and keeps a PUT (window.__puts)."""
    return """(() => {
  const rows = %s, held = %s, real = window.fetch.bind(window);
  const json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  window.__puts = [];
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/overview")) return Promise.resolve(json({ sessions: rows, rolesError: null }));
    if (u.startsWith("api/prefs")) {
      if (opts && opts.method === "PUT") { const b = JSON.parse(opts.body); window.__puts.push(b); Object.assign(held, b); return Promise.resolve(json({ ok: true, ...held })); }
      return real(url, opts).then((r) => r.json()).then((d) => json({ ...d, ...held }));
    }
    return real(url, opts);
  };
})();""" % (json.dumps(rows), json.dumps(held))


def open_agents(browser, served, rows=ROWS, held=None, width=1280, links=None, path="/old/") -> None:
    """Open the Agents tab with `rows` and the saved prefs `held`. `links`: how many agent names the list draws once it is up (the rows, unless a saved fold
    hides some: a folded group draws its heading and none of its rows, so a test that opens with folds says how many are left). `path`: the page's path, "/old/"
    (the default) or "/" (the v3 page, which draws the table with Advanced saved on: the `advanced` fixture)."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(rows, held or {})})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Page.navigate", {"url": served["url"] + path + "#sessions"})
    want = f"document.querySelectorAll('#sp-table tbody tr td a').length === {len(rows) if links is None else links}"
    assert wait_for(browser, f"document.readyState === 'complete' && !!({want})", 30.0)
    browser.settle("document.getElementById('overview-pane')")


def puts(browser) -> list:
    return browser.evaluate("window.__puts")
