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

# The history checks need a link to a session that is a tap away on every view: the phone's drawer, a docked sidebar. The page's
# sidebar lists no session (the Overview's table does), so the test puts its own links there: plain <a href="s/name">, which the
# page's own link handler opens, hiding the drawer first as the sidebar's entries do
PEERS = "#t-peers a"
LINKS = """document.addEventListener("DOMContentLoaded", () => {
  const side = document.getElementById("sidebar"); if (!side || document.getElementById("t-peers")) return;   // open_app twice: this script is registered twice
  const box = document.createElement("nav"); box.id = "t-peers"; box.style.cssText = "flex:none";
  for (const name of %s) {
    const a = document.createElement("a"); a.href = "s/" + encodeURIComponent(name); a.textContent = name; a.style.cssText = "display:block;line-height:44px";
    a.addEventListener("click", (e) => { if (!(e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0)) setDrawer(false); });
    box.append(a);
  }
  side.insertBefore(box, side.querySelector(":scope > #v3-side-foot"));
});""" % json.dumps(list(NAMES))

# the sessions read (the list, where the view reads it), no layers of an earlier page still being walked back over (a reload with layers), the test's links in the sidebar,
# and the Overview's late scripts in (app.js SalaLate): until then a step changes the address at once and draws its view
# only when they arrive
READY = """typeof nav !== 'undefined' && !!nav.cur && nav.reload === 0 && !window.SalaLate?.waiting() && state.listRead === true && (!listWanted() || state.byName.size >= %d)
  && document.querySelectorAll('%s').length === %d""" % (len(NAMES), PEERS, len(NAMES))


# no history step in flight, and the drawer not mid-slide (.18 s; a tap meanwhile would land on it)
SETTLED = """typeof nav === 'undefined' || (!nav.busy && nav.pending === null && nav.reload === 0
  && (() => { const r = document.getElementById("sidebar").getBoundingClientRect();
              return innerWidth > 760 || (document.body.classList.contains("side-open") ? r.left === 0 : r.right <= 0); })())"""

PAGE = """(() => typeof nav === 'undefined' ? { sala: false, href: location.href, hash: location.hash, len: history.length } : {
  sala: true, href: location.href, hash: SalaAddress.here(), len: history.length, state: history.state && history.state.sala,
  overview: document.body.classList.contains("overview-open"), selected: state.selected,
  drawer: document.body.classList.contains("side-open"), newOpen: ns.open, msgs: document.querySelectorAll("#chat > .msg").length,
  name: document.querySelector("#title .name").textContent, tab: state.tab, phone: phoneOrApp(),
  active: document.activeElement && (document.activeElement.id || document.activeElement.className) })()"""


def open_app(browser, served, hash_: str, width: int = 390, standalone: bool = False, remembered: str | None = None) -> None:
    """The sentinel first (its storage emptied, then `remembered` as the last view when given), then sala at `hash_`;
    the page is ready (the list rendered, the record made). The page is v3, served at the root."""
    # Advanced on: the Overview's Agents tab and the Pages entry
    urllib.request.urlopen(urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps({"v3Advanced": True}).encode(), method="PUT",
                                                  headers={"Content-Type": "application/json"}), timeout=10).read()
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub(PIDS, BOARD)})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": LINKS})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": width <= 760})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
    if standalone:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STANDALONE})
    browser.send("Page.navigate", {"url": served["url"] + SENTINEL})
    assert wait_for(browser, f"location.pathname === {json.dumps(SENTINEL)}")
    browser.evaluate(f"localStorage.clear(); sessionStorage.clear(); {('localStorage.setItem(%s, %s);' % (json.dumps(LAST), json.dumps(remembered))) if remembered else ''} ''")
    browser.send("Page.navigate", {"url": f"{served['url']}/{hash_}"})
    assert wait_for(browser, READY)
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
    browser.reload(f"{READY} && ({extra})" if extra else READY)


def view_of(url: str) -> str:
    """The view a history entry's address names, in the page's "#..." form (static/address.js). No entry of sala's keeps a "#" in its
    address."""
    assert "#" not in url, url
    path = urlsplit(url).path[1:]
    for head, form in (("s/", "#s="), ("lane/", "#lane=")):
        if path.startswith(head):
            return form + path[len(head):]
    return {"": "", "agents": "#sessions"}.get(path, "#" + path)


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


NAVIGATED = "Inspected target navigated or closed"


def once_more_if_navigated(fn):
    """Run fn(); when DevTools answers `Inspected target navigated or closed` (the call raced a navigation or traversal that was
    still replacing the document), run it once more on the new document. Only that error text is retried, and only once: any other
    error, and the same error twice, surfaces as it is."""
    try:
        return fn()
    except RuntimeError as e:
        if NAVIGATED not in str(e):
            raise
    return fn()


def travel(browser, n: int) -> dict:
    """history.go(n), waited for (the traversal is asynchronous), then settled."""
    before = browser.send("Page.getNavigationHistory")["currentIndex"]
    # a traversal onto another document can replace this one before the reply to this call is sent (DevTools: "Inspected target
    # navigated or closed", which happens on a loaded runner): the loop below is what proves the traversal happened
    browser.evaluate_navigating(f"history.go({n}); ''")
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
    # the traversal can still be replacing the document here: settle and read again on the new one if that raced (retried once, see above)
    once_more_if_navigated(lambda: settle(browser))
    return once_more_if_navigated(lambda: hist(browser))

back = lambda browser: travel(browser, -1)  # noqa: E731

forward = lambda browser: travel(browser, 1)  # noqa: E731


def tap_at(browser, x: float, y: float) -> None:
    for t in ("mousePressed", "mouseReleased"):
        browser.send("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": "left", "clickCount": 1})
    settle(browser)


def tap(browser, sel: str) -> None:
    """A real click (DevTools Input, user activation) at the element's centre. The sidebar's Overview entry is the tab bar's Overview tab where the bar is drawn (a phone)."""
    if sel == "#sidebar a.v3-nav[href='overview']" and browser.evaluate("getComputedStyle(document.getElementById('v3-tabs')).display !== 'none'"):
        sel = "#v3-tab-overview"
        if browser.evaluate("document.body.classList.contains('side-open')"):   # the drawer is over the bar: it closes first, as a tap on one of its entries would close it
            browser.evaluate("closeDrawer(); ''")
            settle(browser)
    box =browser.evaluate(f"""(() => {{ const e = document.querySelector({json.dumps(sel)}); e.scrollIntoView({{ block: "nearest" }});
      const r = e.getBoundingClientRect(); return {{ x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height, vis: getComputedStyle(e).display !== "none" }}; }})()""")
    assert box["w"] > 0 and box["h"] > 0 and box["vis"], (sel, box)
    tap_at(browser, box["x"], box["y"])


def row(name: str) -> str:
    return f"{PEERS}[href='s/{name}']"


def in_session(h: dict, name: str) -> None:
    assert h["sala"] and h["hash"] == f"#s={name}" and h["selected"] == name and not h["overview"], h
    assert not h["drawer"], h
    if name == FAKE:
        assert h["msgs"] >= 1, h   # the chat is there, not an empty pane


def on_overview(h: dict) -> None:
    assert h["sala"] and h["hash"] in ("#overview", "#sessions") and h["overview"] and h["selected"] is None, h
