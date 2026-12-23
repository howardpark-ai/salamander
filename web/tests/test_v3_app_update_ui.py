"""The sidebar in a headless Chromium (skipped when none is installed; GitHub CI runs it): inside the Android app a `window.SalaAppBridge`
(state(), check(), install(); synchronous, returning strings) lets the foot draw the app's update row (#v3-app-update) above the version rows, which are above the account row (the account row is the very bottom of the panel).
The tests give the page a fake bridge before its scripts run. No bridge, no row; the row shows the app's text (a Korean default when the app sent
none) and, when the app names an action, a button that calls install(); the state is read when the drawer opens and about every second while an
update is under way or just after a tap or an opening check (the app changes state late), and no longer once it settles or the drawer is shut.
All names are invented."""

from __future__ import annotations

import json
import stat

import pytest

from conftest import CHAT_READY, advanced_on

PLAIN = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 salaapp/0.5.3"
FRONT = {"name": "demo", "role": "front", "lane": "subscription-1", "status": "idle"}
ROW = "document.getElementById('v3-app-update')"

# the fake bridge: window.__b.st is what state() answers (an object, or a raw string in .raw); .calls counts each method
FAKE = """(() => {
  const b = window.__b = { st: %s, raw: null, calls: { state: 0, check: 0, install: 0 }, onInstall: null, onCheck: null };
  window.SalaAppBridge = {
    state() { b.calls.state++; return b.raw !== null ? b.raw : JSON.stringify(b.st); },
    check() { b.calls.check++; if (b.onCheck) b.onCheck(b); return "ok"; },
    install() { b.calls.install++; if (b.onInstall) b.onInstall(b); return "ok"; },
  };
})();"""


def state(update: str, **kw) -> dict:
    return {"version": "0.5.3", "code": 14, "update": update, "latest": "0.5.4", "percent": -1, "text": "", "action": "", **kw}


@pytest.fixture(autouse=True)
def sala_that_prints_a_version(tmp_path, monkeypatch):
    stub = tmp_path / "sala-version"
    stub.write_text("#!/bin/sh\n[ \"$1\" = \"--version\" ] && echo 'sala v0.1.0-39-g30121e9'\n")
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("SALA_WEB_SALA_CMD", str(stub))


def open_page(browser, served, st: dict | None, drawer: bool = True) -> None:
    """The page with a fake bridge answering `st` (None: no bridge at all), the phone's drawer open or not."""
    browser.send("Emulation.setUserAgentOverride", {"userAgent": PLAIN})
    browser.send("Page.enable")
    if st is not None:
        browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": FAKE % json.dumps(st)})
    advanced_on(served)
    browser.open(f"{served['url']}/v3/s/demo")
    browser.wait_ready(CHAT_READY)
    browser.wait_ready("document.querySelectorAll('#v3-side-foot .v3-version').length >= 1")
    if drawer:
        browser.evaluate("setDrawer(true)")


def wait_ms(browser, ms: int) -> None:
    browser.evaluate(f"new Promise((r) => setTimeout(r, {ms}))")


def row(browser) -> dict | None:
    return browser.evaluate(f"""(() => {{ const r = {ROW}; if (!r) return null; const b = r.querySelector('button');
      return {{ text: r.querySelector('span').textContent, button: b && !b.hidden ? b.textContent : null, kind: r.dataset.update }}; }})()""")


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_no_bridge_draws_no_row(served, browser):
    open_page(browser, served, None)
    wait_ms(browser, 300)
    assert browser.evaluate(f"({{ row: !!{ROW}, app: !!document.getElementById('v3-app-version') }})") == {"row": False, "app": True}


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_update_none_draws_no_row_and_still_checks_once(served, browser):
    open_page(browser, served, state("none"))
    wait_ms(browser, 300)
    got = browser.evaluate(f"({{ row: !!{ROW}, calls: window.__b.calls }})")
    assert got["row"] is False and got["calls"]["check"] == 1 and got["calls"]["state"] >= 1, got


# (state, the exact text the row must show or None when the page's own default text is wanted, the button, a fragment the default text must hold)
CASES = [
    (state("available", action="Update"), None, "Update", "0.5.4"),
    (state("available", text="Update available 0.5.4", action="Get"), "Update available 0.5.4", "Get", None),
    (state("checking"), None, None, ""),
    (state("downloading", percent=42), None, None, "42%"),
    (state("downloading", percent=42, text="Downloading 42%", action="Cancel"), "Downloading 42%", "Cancel", None),
    (state("verifying"), None, None, ""),
    (state("permission", action="Grant permission"), None, "Grant permission", ""),
    (state("installing"), None, None, ""),
    (state("failed", text="Download failed", action="Try again"), "Download failed", "Try again", None),
]


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("st,text,button,fragment", CASES, ids=[f"{c[0]['update']}-{i}" for i, c in enumerate(CASES)])
def test_each_state_draws_its_text_and_button(served, browser, st, text, button, fragment):
    open_page(browser, served, st)
    browser.wait_ready(f"!!{ROW}")
    got = row(browser)
    assert got["button"] == button and got["kind"] == st["update"], got
    if text is not None:
        assert got["text"] == text, got
    else:   # the app sent no text: the page draws its own default, which is not empty and names the version or percent
        assert got["text"].strip() and "undefined" not in got["text"] and fragment in got["text"], got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_row_sits_above_the_version_rows_and_the_account_row_and_is_tappable_at_phone_width(served, browser):
    open_page(browser, served, state("available", action="Update"))
    browser.wait_ready(f"!!{ROW}")
    browser.wait_ready("document.getElementById('sidebar').getBoundingClientRect().left >= 0")   # the drawer has slid in
    got = browser.evaluate(f"""(() => {{ const r = {ROW}, b = r.querySelector('button'), v = document.getElementById('v3-app-version'), a = document.getElementById('v3-acc-row'), n = document.getElementById('v3-version');
      const box = (e) => e.getBoundingClientRect(); const rb = box(r), bb = box(b), vb = box(v), ab = box(a);
      return {{ below: rb.bottom <= vb.top + 0.5 && vb.bottom <= ab.top + 0.5 && (!n || (rb.bottom <= box(n).top + 0.5 && box(n).bottom <= vb.top + 0.5)), btnH: bb.height, rowH: rb.height, inside: rb.left >= 0 && rb.right <= innerWidth && bb.right <= rb.right + 0.5,
        scroll: document.documentElement.scrollWidth <= innerWidth, bg: getComputedStyle(b).backgroundColor, fg: getComputedStyle(b).color,
        accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() }}; }})()""")
    assert got["below"] and got["inside"] and got["scroll"], got
    assert got["btnH"] >= 44 and got["rowH"] >= 44, got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("dark", [True, False])
def test_the_available_accent_reads_in_both_themes(served, browser, dark):
    browser.send("Emulation.setUserAgentOverride", {"userAgent": PLAIN})
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": FAKE % json.dumps(state("available", action="Update"))})
    advanced_on(served)
    browser.open(f"{served['url']}/v3/s/demo", dark=dark)
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
    browser.wait_ready(CHAT_READY)
    browser.wait_ready("document.querySelectorAll('#v3-side-foot .v3-version').length >= 1")
    browser.evaluate("setDrawer(true)")
    browser.wait_ready(f"!!{ROW}")
    got = browser.evaluate(f"""(() => {{
      const lum = (c) => {{ const [r, g, b] = c.match(/[0-9.]+/g).slice(0, 3).map(Number).map((v) => {{ v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }}); return 0.2126 * r + 0.7152 * g + 0.0722 * b; }};
      const ratio = (a, b) => {{ const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }};
      const r = {ROW}, b = r.querySelector('button'), side = getComputedStyle(document.getElementById('sidebar')).backgroundColor;
      return {{ text: ratio(getComputedStyle(r).color, side), button: ratio(getComputedStyle(b).color, getComputedStyle(b).backgroundColor) }}; }})()""")
    assert got["text"] >= 4.5 and got["button"] >= 4.5, got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_button_calls_install_and_the_row_follows_the_new_state(served, browser):
    open_page(browser, served, state("available", action="Update"))
    browser.wait_ready(f"!!{ROW}")
    browser.evaluate("window.__b.onInstall = (b) => { b.st = %s; }" % json.dumps(state("downloading", percent=3, text="Downloading 3%")))
    browser.evaluate(f"{ROW}.querySelector('button').click()")
    browser.wait_ready(f"{ROW}.querySelector('span').textContent === 'Downloading 3%'")
    got = browser.evaluate("window.__b.calls")
    assert got["install"] == 1, got
    assert row(browser)["button"] is None


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_polling_runs_while_an_update_is_under_way_and_stops_when_it_settles(served, browser):
    open_page(browser, served, state("downloading", percent=10))
    browser.wait_ready(f"!!{ROW}")
    before = browser.evaluate("window.__b.calls.state")
    wait_ms(browser, 2600)
    after = browser.evaluate("window.__b.calls.state")
    assert after - before >= 2, (before, after)
    browser.evaluate("window.__b.st = %s" % json.dumps(state("downloading", percent=77, text="Downloading 77%")))
    browser.wait_ready(f"{ROW}.querySelector('span').textContent === 'Downloading 77%'")
    browser.evaluate("window.__b.st = %s" % json.dumps(state("available", action="Update")))
    browser.wait_ready(f"{ROW} && {ROW}.dataset.update === 'available'")
    settled = browser.evaluate("window.__b.calls.state")
    wait_ms(browser, 2500)
    assert browser.evaluate("window.__b.calls.state") == settled


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_polling_stops_when_the_drawer_is_shut_and_restarts_with_one_check_per_opening(served, browser):
    open_page(browser, served, state("installing"))
    browser.wait_ready(f"!!{ROW}")
    browser.evaluate("setDrawer(false)")
    wait_ms(browser, 300)
    shut = browser.evaluate("window.__b.calls.state")
    wait_ms(browser, 2500)
    assert browser.evaluate("window.__b.calls.state") == shut
    browser.evaluate("setDrawer(true)")
    browser.wait_ready("window.__b.calls.check === 2")
    assert browser.evaluate("window.__b.calls.state") > shut


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_a_closed_drawer_reads_nothing(served, browser):
    open_page(browser, served, state("available", action="Update"), drawer=False)
    wait_ms(browser, 1500)
    got = browser.evaluate(f"({{ row: !!{ROW}, calls: window.__b.calls }})")
    assert got["row"] is False and got["calls"] == {"state": 0, "check": 0, "install": 0}, got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("raw", ["", "not json", "null", json.dumps({"update": "exploding"}), json.dumps({"update": "available", "text": "<img src=x onerror=window.pwned=1>"})])
def test_an_odd_answer_breaks_nothing_and_injects_nothing(served, browser, raw):
    open_page(browser, served, state("none"))
    browser.evaluate("window.__b.raw = %s" % json.dumps(raw))
    browser.evaluate("setDrawer(false)")
    wait_ms(browser, 100)
    browser.evaluate("setDrawer(true)")
    wait_ms(browser, 500)
    got = browser.evaluate(f"({{ imgs: document.querySelectorAll('#v3-side-foot img').length, pwned: !!window.pwned, text: {ROW} ? {ROW}.textContent : null }})")
    assert got["imgs"] == 0 and got["pwned"] is False, got
    if "img" in raw:
        assert got["text"] == "<img src=x onerror=window.pwned=1>"
    else:
        assert got["text"] is None


def late(st: dict) -> str:
    """A fake hook for an app that takes the call on its own thread: the new state is there only a moment after the call returned."""
    return "(b) => { setTimeout(() => { b.st = %s; }, 400); }" % json.dumps(st)


# what the app can report after a tap, in the words it has always had: ready to install and canceled are "available", refused is "failed"
LATE = {
    "downloading": state("downloading", percent=3, text="Downloading 3%"),
    "installing": state("installing", text="Installing", action="Check"),
    "ready": state("available", text="Ready to install", action="Install"),
    "canceled": state("available", text="Canceled", action="Update"),
    "failed": state("failed", text="Download failed", action="Try again"),
    "refused": state("failed", text="Install refused", action="Try again"),
}


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("new", list(LATE.values()), ids=list(LATE))
def test_the_row_shows_a_state_the_app_takes_after_the_tap_returned(served, browser, new):
    open_page(browser, served, state("available", text="Update available", action="Update"))
    browser.wait_ready(f"!!{ROW}")
    wait_ms(browser, 3500)   # past the reading that follows the opening check
    browser.evaluate("window.__b.onInstall = %s" % late(new))
    browser.evaluate(f"{ROW}.querySelector('button').click()")
    wait_ms(browser, 1500)
    assert row(browser) == {"text": new["text"], "button": new["action"] or None, "kind": new["update"]}


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_row_appears_when_the_opening_check_answers_after_it_returned(served, browser):
    open_page(browser, served, state("none"), drawer=False)
    browser.evaluate("window.__b.onCheck = %s" % late(state("available", text="Update available", action="Update")))
    browser.evaluate("setDrawer(true)")
    wait_ms(browser, 1500)
    assert row(browser) == {"text": "Update available", "button": "Update", "kind": "available"}
