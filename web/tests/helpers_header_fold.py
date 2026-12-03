"""Helpers that other web test files import, moved here from the test file that first defined them."""


MEASURE = r"""
(() => {
  const q = (s) => document.querySelector(s);
  const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height }; };
  const top = q("#top"), end = q("#top-end"), menu = q("#top-tools"), btn = q("#top-menu-btn"), name = q("#title .name");
  const els = { shell: q("#shell-btn"), reload: q("#menu-reload"), status: q("#top-status"), tools: q(".top-toggle"), tabs: q("#top .tabs"), session: q("#menu-session"), view: q("#menu-view") };
  const items = {};
  for (const [k, e] of Object.entries(els)) {
    const b = box(e);
    items[k] = { inBar: end.contains(e), inMenu: menu.contains(e), visible: !!(b.w && b.h), box: b };
  }
  const pills = [...document.querySelectorAll("#top .pill")].map((p) => ({ text: p.textContent, box: box(p), inBar: end.contains(p), inMenu: menu.contains(p) }));
  return { width: innerWidth, top: box(top), items, pills, folded: headerFolded,
           name: { text: name.textContent, box: box(name), cut: name.scrollWidth > name.clientWidth },
           btn: { visible: !!btn.getBoundingClientRect().width, hidden: btn.hidden, expanded: btn.getAttribute("aria-expanded"), box: box(btn) },
           menuOpen: document.body.classList.contains("top-menu-open"), menuShown: getComputedStyle(menu).display !== "none", menuBox: box(menu),
           docScroll: document.documentElement.scrollWidth, mainScroll: q("#main").scrollWidth, mainClient: q("#main").clientWidth };
})()
"""


def inside(inner: dict, outer: dict, tol: float = 0.5) -> bool:
    return (inner["l"] >= outer["l"] - tol and inner["r"] <= outer["r"] + tol
            and inner["t"] >= outer["t"] - tol and inner["b"] <= outer["b"] + tol)


def set_width(browser, w: int) -> dict:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": 844, "deviceScaleFactor": 1, "mobile": w <= 760})
    browser.evaluate("new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")  # the ResizeObserver has run
    got = browser.evaluate(MEASURE)
    assert got["width"] == w, got
    return got
