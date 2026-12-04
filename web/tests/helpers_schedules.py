"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json
from datetime import datetime, timedelta
from sala_web import schedules as SCH
from zoneinfo import ZoneInfo

DXB_ZONE = ZoneInfo("Asia/Dubai")

DXB_NOW = datetime.now(DXB_ZONE)

TODAY = DXB_NOW.date()


def _at(day_offset: int, hh: int, mm: int) -> dict:
    d = datetime(TODAY.year, TODAY.month, TODAY.day, hh, mm, tzinfo=DXB_ZONE) + timedelta(days=day_offset)
    return SCH.zone_time(d.timestamp())


def _job(name, project, *, lane="none", desc="", plain="every day at 09:00", nxt=None, last=None, flags=(), state="ok", rtext="success"):
    return {"scope": "user", "name": name + ".timer", "service": name + ".service", "description": name + " — " + desc,
            "summary": desc, "project": project,
            "runs": {"command": "bash", "script": f"~/config-repo/bin/{name}.sh", "line": f"bash ~/config-repo/bin/{name}.sh"},
            "schedule": ["OnCalendar=*-*-* 00:00:00"], "plain": plain, "next": nxt or _at(0, 23, 30), "last": last,
            "result": {"state": state, "text": rtext}, "lane": lane, "lane_note": None,
            "links": {"script": "https://github.com/a/b/blob/main/x.sh", "service": "https://github.com/a/b/blob/main/y.service",
                      "timer": "https://github.com/a/b/blob/main/y.timer"},
            "rendered": {}, "unit_files": {"service": "", "timer": ""}, "flags": [{"code": c, "text": f"{c} because"} for c in flags]}

# the seven jobs, given in no particular order; the projects are the Agents tab's Project labels
FAKE = {
    "generated": SCH.zone_time(DXB_NOW.timestamp()), "timezone": "Asia/Dubai", "cron": [], "scopes": {"user": True, "system": True},
    "timers": [
        _job("sala-watch", "projects/demo", lane="subscription-1", desc="Run the watchdog: the queue, the heals and the post-boot report", plain="every 2 min", last=_at(-1, 8, 15)),
        _job("relay-cache", "projects/misc", lane="none", desc="Relay cache: board items and session links", plain="every 5 min", nxt=_at(1, 8, 15), last=_at(0, 0, 5), state="running", rtext="running now"),
        _job("dusk-run", "projects/shed", lane="api", desc="Nightly cleanup cycle", flags=("not-git",)),
        _job("mint-filters", "projects/misc", desc="Encrypted copy of the state folder", plain="every Sunday at 04:40", state="never", rtext="not yet run since boot"),
        _job("wind-probe", "projects/misc", desc="One probe of the test link and name lookup", plain="every minute, at :07", last=_at(0, 0, 1), state="failed", rtext="failed: exit status 1"),
        _job("alpha-feed-watch", "beta/docs", lane="api", desc="Watch the demo feed"),
        _job("mystery", None, lane=None, desc="A job with no project", flags=("no-lane", "no-project"), last=_at(-9, 5, 17)),
    ],
}

FAKE["counts"] = {"timers": len(FAKE["timers"]), "cron": 0, "packaged": 20, "flagged": 2, "byReason": {"no-lane": 1, "not-git": 1, "no-project": 1}}

STUB = """(() => {
  const d = %s, real = window.fetch.bind(window);
  window.__scFetches = 0;
  window.fetch = (url, opts) => String(url).startsWith("api/schedules")
    ? (window.__scFetches++, Promise.resolve(new Response(JSON.stringify(d), { headers: { "Content-Type": "application/json" } })))
    : real(url, opts);
})();""" % json.dumps(FAKE)

WAIT_ROWS = """new Promise((res) => { const t0 = Date.now(); (function poll() {
  const n = document.querySelectorAll("#sc-body .sc-row").length;
  if (n === %d || Date.now() - t0 > 15000) res(n); else setTimeout(poll, 100);
})(); })""" % len(FAKE["timers"])

WIDE = {"width": 1280, "height": 1600, "deviceScaleFactor": 1, "mobile": False}


def open_page(served, browser, hash_: str, wide: bool = False, tag: str = "") -> None:
    browser.send("Page.enable")
    if not getattr(browser, "_sc_stub", False):
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STUB})
        browser._sc_stub = True
    browser.open(f"{served['url']}/?t={tag}{hash_}", dark=True)
    if wide:
        browser.send("Emulation.setDeviceMetricsOverride", WIDE)


def open_schedules(served, browser, wide: bool = False, tag: str = "") -> None:
    open_page(served, browser, "#schedules", wide=wide, tag=tag)
    assert browser.evaluate(WAIT_ROWS) == len(FAKE["timers"])
