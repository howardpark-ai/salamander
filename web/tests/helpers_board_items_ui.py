"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import os
import time

from helpers_overview_columns import row

WEB = "https://board.example.test"

FAKE = "pytest-fake"   # conftest's live session (its pid is this process): the one the tests open

NAMES = [FAKE, "demo", "gamma-quiet", "gamma-held", "gamma-many"]


def sess(name, pid):
    return {"pid": pid, "sessionId": name, "name": name, "cwd": "/x", "status": "idle", "tmux": "x:@0.%0", "tmuxSession": name,
            "paneId": "%0", "role": "front", "project": "projects/demo", "lane": "subscription-1", "updatedAt": None, "startedAt": None}


def it(shown, subject, needs=(), held=False, state=None):
    """An item as the server passes it through. `state` is stackshot's per-row state; unless given, a decision is
    your-call, a held item parked, an external one outside and the rest doing."""
    low = [n.lower() for n in needs]
    if state is None:
        state = "parked" if held else "your-call" if "decision" in low else "outside" if "external" in low else "doing"
    return {"id": shown, "subject": subject, "needs": list(needs), "waiting": "decision" in low and not held,
            "held": held, "url": f"{WEB}/items/{shown.split('#')[-1]}", "state": state}

BOARD = {
    FAKE: {"items": [it("board#21", "[gamma] decide the sheet", ["decision"]), it("board#25", "[gamma] board items in sala", ["demo", FAKE]),
                     it("board#18", "[gamma] parked question", ["decision"], held=True)], "waiting": 1},
    "demo": {"items": [], "waiting": 0},
    "gamma-quiet": {"items": [it("board#10", "[gamma] one", ["external"]), it("board#11", "[gamma] two")], "waiting": 0},
    "gamma-held": {"items": [it("board#20", "[gamma] on hold only", held=True)], "waiting": 0},
    "gamma-many": {"items": [it(f"board#{300 + i}", f"[gamma] item {i} " + "with a long subject that wraps on a phone " * 2) for i in range(40)], "waiting": 0},
}

OVERVIEW_ROWS = [row(n, "claude-opus-5-5", "high") for n in NAMES]


def stub(sessions_pids: dict, board: dict, gated: bool = False) -> str:
    """fetch stubs for api/sessions (one scope, one project, these sessions), api/overview (the same as rows) and
    api/board-items (`board`; with gated, answered only once window.__releaseBoard() is called; failing while
    window.__boardFail is set); counts the board requests in window.__boardCalls."""
    sessions = {"scopes": [{"key": "example", "title": "example", "groups": [{"key": "projects/demo", "title": "demo", "scope": "example",
                                                                            "sessions": [sess(n, p) for n, p in sessions_pids.items()]}]}],
                "rolesError": None}
    sessions["groups"] = sessions["scopes"][0]["groups"]
    return """(() => {
  const real = window.fetch.bind(window), json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  window.__boardCalls = 0; window.__boardFail = false;
  let release = null; const gate = new Promise((r) => { release = r; }); window.__releaseBoard = () => release();
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/sessions")) return Promise.resolve(json(%s));
    if (u.startsWith("api/overview")) return Promise.resolve(json({ sessions: %s, rolesError: null }));
    if (u.startsWith("api/board-items")) {
      window.__boardCalls++;
      if (window.__boardFail) return Promise.resolve(new Response("", { status: 503 }));
      const body = json({ sessions: %s, fetchedAt: Date.now() });
      return %s ? gate.then(() => body) : Promise.resolve(body);
    }
    return real(url, opts);
  };
})();""" % (json.dumps(sessions), json.dumps(OVERVIEW_ROWS), json.dumps(board), "true" if gated else "false")

PIDS = {FAKE: os.getpid(), **{n: 1 for n in NAMES if n != FAKE}}

# WCAG 2 contrast of an element's text on its own (opaque) background, as the browser computed both
CONTRAST = r"""((sel) => {
  const parse = (s) => { let m = /^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)$/.exec(s);
    if (m) return { c: [+m[1] / 255, +m[2] / 255, +m[3] / 255], a: m[4] === undefined ? 1 : +m[4] };
    m = /^color\(srgb ([\d.e-]+) ([\d.e-]+) ([\d.e-]+)(?: \/ ([\d.]+))?\)$/.exec(s);
    if (m) return { c: [+m[1], +m[2], +m[3]], a: m[4] === undefined ? 1 : +m[4] };
    throw new Error("colour " + s); };
  const lum = ({ c }) => c.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4))
    .reduce((s, x, i) => s + x * [0.2126, 0.7152, 0.0722][i], 0);
  return [...document.querySelectorAll(sel)].map((t) => {
    const cs = getComputedStyle(t), fg = parse(cs.color), bg = parse(cs.backgroundColor);
    const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a);
    return { cls: t.className, text: t.textContent.slice(0, 30), fgAlpha: fg.a, bgAlpha: bg.a, ratio: (hi + 0.05) / (lo + 0.05), size: parseFloat(cs.fontSize), bg: cs.backgroundColor };
  });
})"""


def wait_for(browser, expr, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        if browser.evaluate(expr):
            return True
        time.sleep(0.1)
    return False


def wait_side(browser) -> None:
    """The phone sidebar slides in over .18 s (style.css): measure it only once it is in place."""
    assert wait_for(browser, "document.getElementById('sidebar').getBoundingClientRect().left === 0", 5.0)
