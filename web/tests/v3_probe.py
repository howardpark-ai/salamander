"""The /v3 probe: opens a URL in a headless Chromium at a phone (390 x 844, touch, mobile metrics) and at a desktop (1280 x 800), in light and
dark, and records for each of the four runs:

  - a screenshot (a file in `out`);
  - the JSON of the DOM predicates the caller names (a JS expression that returns a value: element boxes, display, text);
  - the request log: how many requests each URL got in the first `idle_s` seconds after the page was ready (resource timing);
  - the page's marks (`performance.getEntriesByType("mark")`; the page writes `sessions:painted`), the first paint as that mark's time and the
    median of `loads` loads with the CPU slowed `cpu`-fold, the layout shifts (sum of `layout-shift` entries over the load and `shift_s` more
    seconds) and the long tasks (over 50 ms) of the first load.

It is a helper a test imports (`probe`, `run_matrix`, `PREDICATES`) and a command a person runs:

    uv run python tests/v3_probe.py https://<host>/v3 --out /tmp/probe --wait "document.querySelectorAll('#chat > .msg').length >= 1"

It reads the page and writes nothing to it (no tap, no typing) unless a predicate does, so it may run against the deployed page. The checks a stage
makes of the numbers (a pass predicate names them) are the caller's: this prints and returns them.
"""

from __future__ import annotations

import argparse
import base64
import json
import statistics
import sys
import time
from pathlib import Path

SIZES = {"phone": (390, 844, True), "desktop": (1280, 800, False)}
SCHEMES = ("light", "dark")

# put in the page before its own scripts: layout shifts, long tasks and resources, kept as the page makes them
RECORDER = """(() => {
  window.__v3 = { shifts: [], longTasks: [], resources: [] };
  const watch = (type, into, map) => { try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__v3[into].push(map(e)); })
    .observe({ type, buffered: true }); } catch (e) { /* not supported */ } };
  watch("layout-shift", "shifts", (e) => ({ at: e.startTime, value: e.value, input: e.hadRecentInput }));
  watch("longtask", "longTasks", (e) => ({ at: e.startTime, ms: e.duration }));
  watch("resource", "resources", (e) => ({ at: e.startTime, url: e.name }));
})();"""

# the predicates of the stage that made this probe (the version line); a stage names its own
PREDICATES = {
    "pr1-version-line": r"""(async () => {
  const q = (s) => document.querySelector(s);
  const menu = q("#v3-side-foot");   // the version is the last row of the sidebar's foot above the account row (the open drawer on a phone)
  if (innerWidth <= 760 && !document.body.classList.contains("side-open")) { const o = q("#v3-rail-open"); if (o) o.click(); }
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  document.getAnimations().forEach((a) => a.finish());
  const rows = menu ? [...menu.querySelectorAll(".v3-version")] : [];
  const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom }; };
  const last = menu ? [...menu.children].filter((e) => e.getClientRects().length && e.id !== "v3-acc-row").map((e) => box(e).b) : [];
  return { ui: document.documentElement.dataset.ui || null, chat: document.querySelectorAll("#chat > .msg").length,
           rows: rows.length, text: rows[0] ? rows[0].textContent : null, box: rows[0] ? box(rows[0]) : null,
           foot: rows[0] ? box(rows[0]).b >= Math.max(...last) - 0.5 && box(rows[0]).b <= box(q("#v3-acc-row")).t + 0.5 : null,
           inside: rows[0] ? box(rows[0]).r <= innerWidth && box(rows[0]).b <= innerHeight : null,
           scrollW: document.documentElement.scrollWidth, innerW: innerWidth, v3Script: !!q('script[src*="v3"]') };
})()""",
}


def _wait(browser, expr: str, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if browser.evaluate(expr):
                return True
        except RuntimeError:
            pass   # a document a navigation replaces
        time.sleep(0.2)
    return False


def _setup(browser, width: int, height: int, mobile: bool, scheme: str, cpu: float) -> None:
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": mobile})
    browser.send("Emulation.setTouchEmulationEnabled", {"enabled": mobile})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    browser.send("Emulation.setCPUThrottlingRate", {"rate": cpu})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": RECORDER})


def _first_paint(browser, url: str, ready: str, timeout: float) -> float | None:
    """The `sessions:painted` mark's time (ms from navigation start) of one load, None when the page never wrote it."""
    browser.send("Page.navigate", {"url": "about:blank"})
    time.sleep(0.2)
    browser.send("Page.navigate", {"url": url})
    if not _wait(browser, ready, timeout):
        return None
    return browser.evaluate("(performance.getEntriesByName('sessions:painted')[0] || {}).startTime ?? null")


def probe(browser, url: str, name: str, *, out: Path, predicates: dict[str, str], ready: str = "document.readyState === 'complete'",
          size: str = "phone", scheme: str = "light", cpu: float = 4.0, loads: int = 5, idle_s: float = 60.0, shift_s: float = 10.0,
          timeout: float = 60.0) -> dict:
    """One run: `url` at `size` in `scheme`. `ready` is the JS condition that says the page is drawn (the caller's: the stage names it)."""
    width, height, mobile = SIZES[size]
    _setup(browser, width, height, mobile, scheme, cpu)
    paints = [p for p in (_first_paint(browser, url, ready, timeout) for _ in range(loads)) if p is not None]
    ok = _wait(browser, ready, timeout)
    t0 = browser.evaluate("performance.now()") if ok else 0
    time.sleep(max(shift_s, idle_s))
    shot = out / f"{name}-{size}-{scheme}.png"
    shot.write_bytes(base64.b64decode(browser.send("Page.captureScreenshot", {"format": "png"})["data"]))
    log = browser.evaluate("window.__v3")
    marks = browser.evaluate("performance.getEntriesByType('mark').map((m) => ({ name: m.name, at: Math.round(m.startTime) }))")
    counts: dict[str, int] = {}
    for r in log["resources"]:
        if r["at"] >= t0 and r["at"] <= t0 + idle_s * 1000:
            counts[r["url"]] = counts.get(r["url"], 0) + 1
    return {
        "name": name, "url": url, "size": size, "scheme": scheme, "screenshot": str(shot),
        "predicates": {k: browser.evaluate(js) for k, js in predicates.items()},
        "firstPaintMs": {"median": statistics.median(paints) if paints else None, "loads": paints, "cpu": cpu},
        "requests": {"idleSeconds": idle_s, "perUrl": counts, "total": sum(counts.values())},
        "layoutShift": round(sum(s["value"] for s in log["shifts"] if not s["input"]), 4),
        "longTasks": {"count": len(log["longTasks"]), "ms": [round(t["ms"]) for t in log["longTasks"]]},
        "marks": marks,
    }


def run_matrix(browser_factory, url: str, name: str, *, out: Path, predicates: dict[str, str], **kw) -> list[dict]:
    """The four runs (phone and desktop, light and dark), each in a page of its own (`browser_factory()` makes one and `.close()` ends it)."""
    out.mkdir(parents=True, exist_ok=True)
    runs = []
    for size in SIZES:
        for scheme in SCHEMES:
            b = browser_factory()
            try:
                runs.append(probe(b, url, name, out=out, predicates=predicates, size=size, scheme=scheme, **kw))
            finally:
                b.close()
    return runs


def main(argv: list[str] | None = None) -> int:
    from conftest import CDP, chromium_binary   # the tests' own browser driver

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("url")
    ap.add_argument("--out", type=Path, required=True, help="the folder for the screenshots (made if it is missing)")
    ap.add_argument("--name", default="probe")
    ap.add_argument("--wait", default="document.readyState === 'complete'", help="JS condition that says the page is drawn")
    ap.add_argument("--predicate", action="append", default=[], metavar="NAME=JS", help="a JS expression to evaluate on the page (repeatable)")
    ap.add_argument("--builtin", action="append", default=[], choices=sorted(PREDICATES), help="a predicate set kept in this file")
    ap.add_argument("--loads", type=int, default=5)
    ap.add_argument("--idle", type=float, default=60.0)
    a = ap.parse_args(argv)
    binary = chromium_binary()
    if not binary:
        print("no headless Chromium on this machine", file=sys.stderr)
        return 2
    preds = {k: PREDICATES[k] for k in a.builtin} | dict(p.split("=", 1) for p in a.predicate)
    runs = run_matrix(lambda: CDP(binary, 390, 844, outside=True), a.url, a.name, out=a.out, predicates=preds, ready=a.wait, loads=a.loads, idle_s=a.idle)
    print(json.dumps(runs, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
