"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time
import urllib.request
from urllib.parse import urlsplit

from helpers_board_items_ui import BOARD, FAKE, NAMES, PIDS, stub, wait_for

A, B, C = FAKE, "demo", "gamma-quiet"

SENTINEL = "/manifest.webmanifest"   # a document of the same origin, before sala in the tab's history

LAST = "salaweb.lastView3"

# DevTools cannot emulate display-mode (Chromium 155: no such media feature in Emulation.setEmulatedMedia, no
# setDisplayModeOverride), so the installed app is emulated where the page asks: its (display-mode: standalone) query
# answers true, every other query is the browser's
STANDALONE = """(() => { const real = window.matchMedia.bind(window);
  window.matchMedia = (q) => { const m = real(q); if (!/display-mode:\\s*standalone/.test(q)) return m;
    return new Proxy(m, { get: (t, k) => (k === "matches" ? true : typeof t[k] === "function" ? t[k].bind(t) : t[k]) }); }; })();"""

# the list drawn, no layers of an earlier page still being walked back over (a reload with layers)
READY = """typeof nav !== 'undefined' && !!nav.cur && nav.reload === 0 && document.querySelectorAll('#session-list .sess').length === %d""" % len(NAMES)

# the same on the v3 page, whose sidebar lists the sessions as rail rows (Advanced on, which open_app saves for it)
RAIL = "#v3-rail .v3-rail-row"
READY_V3 = """typeof nav !== 'undefined' && !!nav.cur && nav.reload === 0 && document.querySelectorAll('%s').length === %d""" % (RAIL, len(NAMES))

# set by open_app: the page the tests are on (the old one under /old/, or v3 at the root)
ON_V3 = False


def ready() -> str:
    return READY_V3 if ON_V3 else READY


# no history step in flight, and the drawer not mid-slide (.18 s; a tap meanwhile would land on it)
SETTLED = """typeof nav === 'undefined' || (!nav.busy && nav.pending === null && nav.reload === 0
  && (() => { const r = document.getElementById("sidebar").getBoundingClientRect();
              return innerWidth > 760 || (document.body.classList.contains("side-open") ? r.left === 0 : r.right <= 0); })())"""

PAGE = """(() => typeof nav === 'undefined' ? { sala: false, href: location.href, hash: location.hash, len: history.length } : {
  sala: true, href: location.href, hash: SalaAddress.here(), len: history.length, state: history.state && history.state.sala,
  overview: document.body.classList.contains("overview-open"), selected: state.selected,
  drawer: document.body.classList.contains("side-open"), newOpen: ns.open, msgs: document.querySelectorAll("#chat > .msg").length,
  name: document.querySelector("#title .name").textContent, tab: state.tab, replace: replaceMode(),
  active: document.activeElement && (document.activeElement.id || document.activeElement.className) })()"""


def open_app(browser, served, hash_: str, width: int = 390, standalone: bool = False, remembered: str | None = None, ui: str = "old/") -> None:
    """The sentinel first (its storage emptied, then `remembered` as the last view when given), then sala at `hash_`;
    the page is ready (the list rendered, the record made). `ui` is the page's path prefix: "old/" the old page, "" the v3 page."""
    global ON_V3
    ON_V3 = ui == "" and not browser.old   # a test marked old_page opens the old page for "/" too
    if ON_V3:   # the v3 sidebar lists the sessions only with Advanced on
        urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT",
                                                      headers={"Content-Type": "application/json"}), timeout=10).read()
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(PIDS, BOARD)})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": width <= 760})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
    if standalone:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STANDALONE})
    browser.send("Page.navigate", {"url": served["url"] + SENTINEL})
    assert wait_for(browser, f"location.pathname === {json.dumps(SENTINEL)}")
    browser.evaluate(f"localStorage.clear(); sessionStorage.clear(); {('localStorage.setItem(%s, %s);' % (json.dumps(LAST), json.dumps(remembered))) if remembered else ''} ''")
    browser.send("Page.navigate", {"url": f"{served['url']}/{ui}{hash_}"})
    assert wait_for(browser, ready())
    # READY holds before the load event can have fired (under CPU load the document may still be 'interactive'), and a hash
    # set from outside before the load completes is a replace, not a push (HTML "navigate": a document not completely loaded
    # makes the navigation a replace): it would overwrite the launch entry the history assertions count on
    assert wait_for(browser, "document.readyState === 'complete'", 15.0), \
        "the page's load did not finish: a hash set before it replaces the launch entry instead of pushing one"
    settle(browser)


def settle(browser) -> None:
    assert wait_for(browser, SETTLED, 5.0), browser.evaluate(PAGE)
    browser.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def reload(browser, extra: str = "") -> None:
    """Reload the page and wait for the NEW document, drawn (READY) and satisfying `extra`. `Page.reload` returns as the reload is
    started, not done: until the new document replaces it, the old one still answers READY, so a bare wait for READY can pass on the
    old page, and a step taken meanwhile (a spy installed, a tap) is lost with it, or lands on a new page whose script has not wired
    its controls yet. browser.reload marks the old document first (window.__stale) and also waits for the new one to be loaded
    and past its first walk over the history."""
    browser.reload(f"{ready()} && ({extra})" if extra else ready())


def view_of(url: str) -> str:
    """The view a history entry's address names, in the page's "#..." form (static/address.js). No entry of sala's keeps a "#" in its
    address."""
    assert "#" not in url, url
    path = urlsplit(url).path[1:].removeprefix("old/")   # the old page is served under /old/
    for head, form in (("s/", "#s="), ("lane/", "#lane=")):
        if path.startswith(head):
            return form + path[len(head):]
    return {"": "", "overview": "#sessions"}.get(path, "#" + path)


def hist(browser) -> dict:
    """The page (PAGE) with the tab's history: `entries` the views (view_of) of sala's entries after the sentinel (the Forward
    entries a Back leaves included, until a push truncates them), `past` those up to the current one, `i` the position
    (0 the first), `left` when the tab is on the sentinel."""
    h = browser.send("Page.getNavigationHistory")
    urls = [e["url"] for e in h["entries"]]
    s = max(i for i, u in enumerate(urls) if u.endswith(SENTINEL))
    got = browser.evaluate(PAGE)
    if got["sala"] and got["selected"] == FAKE and not got["msgs"]:   # the fake session's chat arrives over the stream: wait for it
        wait_for(browser, "document.querySelectorAll('#chat > .msg').length >= 1", 10.0)
        got = browser.evaluate(PAGE)
    got["entries"] = [view_of(u) for u in urls[s + 1:]]
    got["i"] = h["currentIndex"] - s - 1
    got["past"] = got["entries"][:got["i"] + 1]
    got["left"] = h["currentIndex"] == s
    return got


def travel(browser, n: int) -> dict:
    """history.go(n), waited for (the traversal is asynchronous), then settled."""
    before = browser.send("Page.getNavigationHistory")["currentIndex"]
    browser.evaluate(f"history.go({n}); ''")
    end = time.time() + 5
    while time.time() < end:
        try:   # a traversal to another document has a moment with no active page to ask
            if browser.send("Page.getNavigationHistory")["currentIndex"] == before + n and browser.evaluate("true"):
                break
        except RuntimeError:
            pass
        time.sleep(0.02)
    else:
        raise AssertionError(f"history.go({n}) did not move from {before}: {hist(browser)}")
    settle(browser)
    return hist(browser)

back = lambda browser: travel(browser, -1)  # noqa: E731

forward = lambda browser: travel(browser, 1)  # noqa: E731


def tap_at(browser, x: float, y: float) -> None:
    for t in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": "left", "clickCount": 1})
    settle(browser)

SIDE_IN = "document.getElementById('sidebar').getBoundingClientRect().left === 0"

SIDE_OUT = "document.getElementById('sidebar').getBoundingClientRect().right <= 0"


def mouse_to(browser, x: float, y: float) -> None:
    browser.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})


def wide_side(browser, sel: str) -> None:
    """On a wide window the sidebar is over the page and closed: a target in it is reached the way a person
    does, the pointer on the left edge brings it in; a target elsewhere with the pointer away from it, so the sidebar is
    not over the target (a sidebar pinned by a click stays, and is the test's own business)."""
    if ON_V3 or not browser.evaluate("innerWidth > 760"):   # the v3 sidebar is docked beside the page on a wide window: nothing to bring in
        return
    if browser.evaluate(f"!!document.querySelector({json.dumps(sel)}).closest('#sidebar')"):
        mouse_to(browser, 3, 400)
        assert wait_for(browser, SIDE_IN, 5.0), sel
    elif not browser.evaluate("document.body.classList.contains('side-pin')"):
        mouse_to(browser, browser.evaluate("innerWidth") - 3, 400)
        assert wait_for(browser, SIDE_OUT, 5.0), sel


def tap(browser, sel: str) -> None:
    """A real click (DevTools Input, user activation) at the element's centre."""
    wide_side(browser, sel)
    box =browser.evaluate(f"""(() => {{ const e = document.querySelector({json.dumps(sel)}); e.scrollIntoView({{ block: "nearest" }});
      const r = e.getBoundingClientRect(); return {{ x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height, vis: getComputedStyle(e).display !== "none" }}; }})()""")
    assert box["w"] > 0 and box["h"] > 0 and box["vis"], (sel, box)
    tap_at(browser, box["x"], box["y"])


def row(name: str) -> str:
    return f"{RAIL}[href='s/{name}']" if ON_V3 else f"#session-list .sess[href='old/s/{name}']"


def in_session(h: dict, name: str) -> None:
    assert h["sala"] and h["hash"] == f"#s={name}" and h["selected"] == name and not h["overview"], h
    assert not h["drawer"], h
    if name == FAKE:
        assert h["msgs"] >= 1, h   # the chat is there, not an empty pane


def on_overview(h: dict) -> None:
    assert h["sala"] and h["hash"] == "#sessions" and h["overview"] and h["selected"] is None, h
