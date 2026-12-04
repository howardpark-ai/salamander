"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json

from helpers_board_items_ui import wait_for

SESS = """(() => {
  const real = window.fetch.bind(window), json = (o) => new Response(JSON.stringify(o), { headers: { "Content-Type": "application/json" } });
  const sess = (n, extra) => ({ pid: 1, sessionId: n, name: n, cwd: "/x", status: "idle", tmux: "x:@0.%%0", tmuxSession: n, paneId: "%%0",
                                role: "front", project: "projects/alpha", lane: "subscription-1", updatedAt: null, startedAt: null, ...extra });
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/sessions")) {
      const sessions = [sess("example-alpha-main"), sess("example-alpha-main-side-onyx07"), sess("example-alpha-sdk", { lane: "sdk", tmux: "", tmuxSession: "", paneId: "" }),
                        sess("example-alpha-api", { lane: "api" })];
      const groups = [{ key: "projects/alpha", title: "alpha", scope: "example", sessions }];
      return Promise.resolve(json({ scopes: [{ key: "example", title: "example", groups }], groups, rolesError: null }));
    }
    if (u.startsWith("api/board-items")) return Promise.resolve(json({ sessions: {}, fetchedAt: Date.now() }));
    return real(url, opts);
  };
})();"""

ROWS = "[...document.querySelectorAll('#session-list .sess')].map((r) => ({ name: r.dataset.key, more: !!r.querySelector('.sess-more') }))"

SIDE_IN = "document.getElementById('sidebar').getBoundingClientRect().left === 0"


def open_list(browser, served) -> None:
    """The sidebar pinned open at 1280 x 800. `browser.open()` emulates a phone, so the desktop viewport is set here and the page is
    loaded after it. Headless Chromium reports `hover: none` and `pointer: fine` either way, which is why the stylesheet's touch rule
    is `(pointer: coarse) and (hover: none)`, the repo's own phone test, and does not apply in the harness."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SESS})
    browser.width, browser.height = 1280, 800
    # browser.open() emulates a phone before it navigates; a hovering desktop is set up the same way, before the page loads
    browser.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
    browser.send("Page.navigate", {"url": f"{served['url']}/#new"})
    browser.wait_ready()   # the "new session" page has no chat message
    browser.evaluate("document.querySelector('#side-open').click(); ''")
    assert wait_for(browser, SIDE_IN, 5.0)
    assert wait_for(browser, "document.querySelectorAll('#session-list .sess').length === 4", 5.0), browser.evaluate(ROWS)


def box(browser, sel: str) -> dict:
    return browser.evaluate(f"(() => {{ const r = document.querySelector({json.dumps(sel)}).getBoundingClientRect(); return {{ x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height }}; }})()")


def row_sel(name: str, more: bool = False) -> str:
    return f'#session-list .sess[data-key="{name}"]' + (" .sess-more" if more else "")


def hover(browser, name: str) -> None:
    b = box(browser, row_sel(name))
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": b["x"] - 30, "y": b["y"]})
