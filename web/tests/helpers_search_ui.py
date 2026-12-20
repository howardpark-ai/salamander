"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
import time
from datetime import datetime, timezone
from sala_web import transcript as TR

from conftest import NAME, SID, advanced_on, transcript_file

STUB = """(() => {
  window.__searchCalls = [];
  const real = window.fetch.bind(window);
  window.fetch = (url, opts) => {
    const u = String(url);
    if (u.startsWith("api/search")) window.__searchCalls.push(u);
    if (u.startsWith("api/schedules")) return Promise.resolve(new Response(JSON.stringify({ generated: null, timezone: "", timers: [], cron: [],
      counts: { timers: 0, cron: 0, flagged: 0, byReason: {}, packaged: 0 }, scopes: { user: true, system: true } }), { headers: { "Content-Type": "application/json" } }));
    return real(url, opts);
  };
})();"""

LOOSE_SID = "44444444-0000-4000-8000-000000000001"

ROW = "f0000000-0000-4000-8000-00000000000a"

XSS = '<img src=x onerror="window.__pwned=1"> zebra <script>window.__pwned=2</script>'


def iso(ago_s: float) -> str:
    return datetime.fromtimestamp(time.time() - ago_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def entry(kind: str, content, ago_s: float, uuid: str) -> str:
    return json.dumps({"type": kind, "uuid": uuid, "timestamp": iso(ago_s), "message": {"role": kind, "content": content}}) + "\n"


def prepare(served) -> None:
    """The registry, the fake session's fresh entries, and an unregistered transcript. Advanced is on: the address of a session is its name there."""
    advanced_on(served)
    st = served["settings"].sala_state_dir
    st.mkdir(parents=True, exist_ok=True)
    (st / "sessions.json").write_text(json.dumps({"schema": 1, "sessions": {ROW: {
        "id": ROW, "name": NAME, "role": "front", "state": "live", "transcripts": [{"id": SID, "why": "add"}]}}}))
    with open(transcript_file(served), "a", encoding="utf-8") as f:
        f.write(entry("user", [{"type": "text", "text": "zebra question"}], 1800, "u-zq"))
        f.write(entry("assistant", [{"type": "text", "text": "the zebra answer"}], 1700, "a-za"))
        f.write(entry("assistant", [{"type": "tool_use", "id": "t9", "name": "Bash", "input": {"command": "echo zebra"}}], 1600, "a-zt"))
        f.write(entry("user", [{"type": "tool_result", "tool_use_id": "t9", "content": "zebra output"}], 1500, "u-zo"))
        f.write(entry("assistant", [{"type": "text", "text": XSS}], 1400, "a-xss"))
    loose = served["settings"].claude_dir / "projects" / TR.project_slug("/srv/demo/other") / f"{LOOSE_SID}.jsonl"
    loose.parent.mkdir(parents=True)
    loose.write_text(entry("assistant", [{"type": "text", "text": "a zebra from a headless run"}], 1300, "l-1"))

READY = """typeof state !== "undefined" && state.byName.has(%s) && !!document.querySelector("#side-q")""" % json.dumps(NAME)

# Enter in the box opens a new tab (the target of test_enter_in_the_box_opens_the_results_in_a_new_tab...): every other test here is about the
# results page, so unless it asks for `popups` the page answers window.open with null, a browser that blocks the tab, and the search runs in place
NO_POPUPS = "window.open = () => null;"

# a window.open that records its calls and then opens for real
SPY_OPEN = """(() => { const real = window.open.bind(window); window.__opens = [];
  window.open = (...a) => { window.__opens.push(a); return real(...a); }; })();"""

# the installed app emulated where the page asks (test_back_button.py: DevTools cannot emulate display-mode)
STANDALONE = """(() => { const real = window.matchMedia.bind(window);
  window.matchMedia = (q) => { const m = real(q); if (!/display-mode:\\s*standalone/.test(q)) return m;
    return new Proxy(m, { get: (t, k) => (k === "matches" ? true : typeof t[k] === "function" ? t[k].bind(t) : t[k]) }); }; })();"""


def open_page(served, browser, hash_: str = "#sessions", width: int = 1280, prepared: bool = False, popups: bool = False, standalone: bool = False) -> None:
    if not prepared:
        prepare(served)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SPY_OPEN if popups else NO_POPUPS})
    if standalone:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STANDALONE})
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 844, "deviceScaleFactor": 1, "mobile": width <= 760})
    browser.send("Page.navigate", {"url": f"{served['url']}/{hash_}"})
    wait(browser, READY, "the page and its session list")


def wait(browser, expr: str, what: str, ms: int = 15000):
    v = browser.evaluate("""new Promise((res) => { const t0 = Date.now(); (function poll() {
      let v; try { v = (%s); } catch (e) { v = null; }
      if (v || Date.now() - t0 > %d) res(v || null); else setTimeout(poll, 100); })(); })""" % (expr, ms))
    assert v, what
    return v


def page_targets(browser) -> dict:
    return {t["targetId"]: t for t in browser.call("Target.getTargets")["targetInfos"] if t["type"] == "page"}
