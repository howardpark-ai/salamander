"""The open session's work at /v3 (the third stage of the second page): a spinner above the composer instead of the header's cue.

What is held:
  - the page at /v3 loads the stage's script and sheet, after v3.js and before app.js; the page at `/` loads neither; every rule of the sheet is
    under html[data-ui="v3"]; the label's key is in both tables (no browser);
  - in a headless Chromium (skipped where none is installed; GitHub CI runs it): a busy session has one visible spinner, `role="status"`,
    `aria-live="polite"`, labelled from the table; idle and waiting have none; the header's status badge is not drawn and the dot's busy colour is
    not applied; the spinner is between the thread and the composer and does not move when the thread scrolls; it appears within a second of the
    status event; reduced motion draws no animation; the composer stays at the bottom of the viewport when the viewport shrinks by 300 px (the soft
    keyboard); the old page at `/` is as before (its own spinner in the thread, the header's cues).

The thread's scroll box is #chat-pane (#chat is the column inside it). The status is changed the way the session's own file changes it: the file the
fixture writes is rewritten and the page reads it (loadSessions), which is what the 10-second refresh does. All names are invented.

Not held here: the Your move tab keeping a waiting item (this stage does not touch the strip, and the fixture world has no board), the soft keyboard
of an installed phone app (the shrink is emulated), and the request and long-task counts of a busy open page against `/` (a count over 60 s is the probe's,
tests/v3_probe.py, which the stage's PR comment records)."""

from __future__ import annotations

import json
import re

import pytest

from conftest import CHAT_READY
from test_board_items_ui import wait_for
from test_i18n import EN, KO
from test_v3_shell import INDEX, app_client, visits  # noqa: F401  (visits is an autouse fixture)

FRONT = {"name": "demo", "role": "front", "lane": "subscription-1", "status": "busy"}
CSS = INDEX.parent / "v3-work.css"
SPINNER = "document.querySelectorAll('#v3-work').length"


# ---- no browser ----

def test_v3_loads_the_script_and_the_sheet_and_the_old_page_does_not(tmp_path):
    client = app_client(tmp_path)
    new, old = client.get("/v3").text, client.get("/old/").text
    assert 'href="static/v3-work.css' in new and 'src="static/v3-work.js' in new
    assert new.index("static/v3.js") < new.index("static/v3-work.js") < new.index("static/app.js")
    assert "v3-work" not in old and 'data-ui="v3"' not in old


def _blocks(css: str):
    """(selector, body) of each style rule in `css`, the ones inside @media included, @keyframes left out."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    i, out = 0, []
    while i < len(css):
        j = css.find("{", i)
        if j < 0:
            break
        head = css[i:j].strip()
        depth, k = 1, j + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        body = css[j + 1:k - 1]
        if head.startswith("@media"):
            out += _blocks(body)
        elif not head.startswith("@"):
            out.append((head, body))
        i = k
    return out


def test_every_rule_of_the_sheet_is_under_the_v3_scope():
    rules = _blocks(CSS.read_text())
    assert len(rules) >= 6
    for head, _ in rules:
        for sel in head.split(","):
            assert sel.strip().startswith('html[data-ui="v3"]'), sel


def test_the_label_is_in_both_tables_and_the_script_names_it():
    assert EN["v3.work.label"] and KO["v3.work.label"]
    assert '"v3.work.label"' in (INDEX.parent / "v3-work.js").read_text()


# ---- the browser ----

def set_status(served, browser, status: str) -> None:
    """The session's file says `status`, and the page reads it now."""
    for f in (served["settings"].claude_dir / "sessions").glob("*.json"):
        d = json.loads(f.read_text())
        d["status"] = status
        f.write_text(json.dumps(d))
    browser.evaluate("loadSessions().then(() => 1)")


def open_v3(browser, served, width: int = 390, height: int = 844, path: str = "/v3/s/demo", dark: bool = False) -> None:
    browser.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 700})
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
    browser.send("Page.navigate", {"url": f"{served['url']}{path}"})
    browser.wait_ready(CHAT_READY)


BOX = """(() => {
  const b = (s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return { t: r.top, b: r.bottom, l: r.left, r: r.right, h: r.height }; };
  return { work: b('#v3-work'), spin: b('#v3-work .v3-work-spin'), composer: b('#composer'), pane: b('#chat-pane'), innerH: innerHeight };
})()"""

PHONE_AND_DESKTOP = [pytest.param((390, 844), id="phone"), pytest.param((1280, 800), id="desktop")]
SCHEMES = [pytest.param(False, id="light"), pytest.param(True, id="dark")]


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("size", PHONE_AND_DESKTOP)
@pytest.mark.parametrize("dark", SCHEMES)
def test_a_busy_session_has_one_polite_labelled_spinner_on_the_composers_top_edge(served, browser, size, dark):
    open_v3(browser, served, *size, dark=dark)
    assert wait_for(browser, SPINNER + " === 1", 10.0)
    got = browser.evaluate("""(() => { const n = document.querySelector('#v3-work'), cs = getComputedStyle(n);
      return { role: n.getAttribute('role'), live: n.getAttribute('aria-live'), label: n.getAttribute('aria-label'), display: cs.display,
               shown: n.getClientRects().length > 0, spinners: document.querySelectorAll('#v3-work .v3-work-spin').length,
               own: document.querySelectorAll('#chat > .inflight').length && getComputedStyle(document.querySelector('#chat > .inflight')).display }; })()""")
    assert got["role"] == "status" and got["live"] == "polite" and got["label"] == EN["v3.work.label"], got
    assert got["shown"] and got["display"] != "none" and got["spinners"] == 1, got
    assert got["own"] in (0, "none"), got   # the page's own spinner in the thread is not drawn beside it
    box = browser.evaluate(BOX)
    assert 0 <= box["composer"]["t"] - box["work"]["b"] <= 8, box   # touches the composer
    assert box["work"]["t"] >= box["pane"]["b"] - 1, box             # the thread's scroll box is above it
    assert box["work"]["h"] > 0 and box["spin"]["t"] >= box["work"]["t"] and box["spin"]["b"] <= box["work"]["b"] + 0.5, box


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("then", ["idle", "waiting"])
def test_an_idle_or_waiting_session_has_no_spinner(served, browser, then):
    open_v3(browser, served)
    assert wait_for(browser, SPINNER + " === 1", 10.0)
    set_status(served, browser, then)
    assert wait_for(browser, SPINNER + " === 0", 1.0), then   # within one status event
    set_status(served, browser, "busy")
    assert wait_for(browser, SPINNER + " === 1", 5.0)         # and it comes back
    set_status(served, browser, then)
    assert wait_for(browser, SPINNER + " === 0", 1.0)


@pytest.mark.parametrize("served", [dict(FRONT, status="waiting")], indirect=True)
def test_a_session_that_waits_for_the_reader_opens_with_no_spinner(served, browser):
    open_v3(browser, served)
    assert browser.evaluate("state.current && state.current.status") == "waiting"
    assert browser.evaluate(SPINNER) == 0


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_spinner_shows_within_a_second_of_the_status_event(served, browser):
    open_v3(browser, served)
    set_status(served, browser, "idle")
    assert wait_for(browser, SPINNER + " === 0", 5.0)
    # the session's file says busy; time from the page reading it (the status event: loadSessions ends in updateHeader) to the spinner
    for f in (served["settings"].claude_dir / "sessions").glob("*.json"):
        f.write_text(json.dumps({**json.loads(f.read_text()), "status": "busy"}))
    ms = browser.evaluate("""(async () => {
      const at = performance.now();
      await loadSessions();
      while (!document.getElementById('v3-work') && performance.now() - at < 3000) await new Promise((r) => setTimeout(r, 10));
      return document.getElementById('v3-work') ? performance.now() - at : null; })()""")
    assert ms is not None and ms < 1000, ms


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("size", PHONE_AND_DESKTOP)
def test_the_header_cues_for_the_work_are_not_drawn(served, browser, size):
    open_v3(browser, served, *size)
    assert wait_for(browser, SPINNER + " === 1", 10.0)
    got = browser.evaluate("""(() => { const s = document.getElementById('top-status'), dot = document.querySelector('#title .dot');
      const probe = document.createElement('i'); probe.style.background = 'var(--busy)'; document.body.append(probe);
      const busy = getComputedStyle(probe).backgroundColor; probe.remove();
      return { statusDisplay: getComputedStyle(s).display, pill: s.querySelectorAll('.pill.busy').length, dotClass: dot.className, dotBg: getComputedStyle(dot).backgroundColor, busy,
               dotShadow: getComputedStyle(dot).boxShadow }; })()""")
    assert got["statusDisplay"] == "none", got
    assert got["dotBg"] != got["busy"] and got["dotShadow"] == "none", got


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("size", PHONE_AND_DESKTOP)
def test_the_spinner_does_not_move_when_the_thread_scrolls(served, browser, size):
    open_v3(browser, served, *size)
    assert wait_for(browser, SPINNER + " === 1", 10.0)
    # a thread taller than its box, so there is room to scroll
    browser.evaluate("(() => { const s = document.createElement('div'); s.id = 'v3-test-spacer'; s.style.height = '2400px'; document.getElementById('chat').prepend(s); return 1; })()")
    pane = "document.getElementById('chat-pane')"
    browser.evaluate(f"{pane}.scrollTop = {pane}.scrollHeight; 1")
    bottom = browser.evaluate(BOX)
    top_at = browser.evaluate(f"({pane}.scrollTop = 0, {pane}.scrollTop)")
    assert top_at == 0 and bottom["work"] is not None
    top = browser.evaluate(BOX)
    mid = browser.evaluate(f"({pane}.scrollTop += 500, {pane}.scrollTop)")
    assert mid > 0
    scrolled = browser.evaluate(BOX)
    for other in (top, scrolled):
        assert abs(other["work"]["t"] - bottom["work"]["t"]) <= 1 and abs(other["work"]["b"] - bottom["work"]["b"]) <= 1, (bottom, other)
        assert abs(other["composer"]["t"] - bottom["composer"]["t"]) <= 1, (bottom, other)


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_reduced_motion_draws_a_still_dot_and_otherwise_it_turns(served, browser):
    open_v3(browser, served)
    assert wait_for(browser, SPINNER + " === 1", 10.0)
    anim = "getComputedStyle(document.querySelector('#v3-work .v3-work-spin')).animationName"
    assert browser.evaluate(anim) == "v3-work-spin"
    browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
    assert wait_for(browser, anim + " === 'none'", 5.0)
    box = browser.evaluate(BOX)
    assert box["spin"]["h"] > 0 and abs(box["composer"]["t"] - box["work"]["b"]) <= 8, box   # still there, still on the edge


@pytest.mark.parametrize("served", [FRONT], indirect=True)
@pytest.mark.parametrize("size", PHONE_AND_DESKTOP)
def test_the_composer_stays_at_the_bottom_when_the_viewport_shrinks_by_300_px(served, browser, size):
    open_v3(browser, served, *size)
    assert wait_for(browser, SPINNER + " === 1", 10.0)
    before = browser.evaluate(BOX)
    assert abs(before["composer"]["b"] - before["innerH"]) <= 1, before
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1] - 300, "deviceScaleFactor": 1, "mobile": size[0] < 700})
    assert wait_for(browser, f"innerHeight === {size[1] - 300}", 5.0)
    assert wait_for(browser, "Math.abs(document.getElementById('composer').getBoundingClientRect().bottom - innerHeight) <= 1", 5.0), browser.evaluate(BOX)
    after = browser.evaluate(BOX)
    assert after["pane"]["b"] <= after["work"]["t"] + 1 and abs(after["composer"]["t"] - after["work"]["b"]) <= 8, after   # the thread above, the spinner on the edge


@pytest.mark.parametrize("served", [FRONT], indirect=True)
def test_the_old_page_is_as_before(served, browser):
    open_v3(browser, served, path="/old/s/demo")
    assert wait_for(browser, "!!document.querySelector('#chat > .inflight .spinner')", 10.0)
    got = browser.evaluate("""({ ui: document.documentElement.dataset.ui || null, own: getComputedStyle(document.querySelector('#chat > .inflight')).display,
      status: getComputedStyle(document.getElementById('top-status')).display, work: document.querySelectorAll('#v3-work').length,
      script: !!document.querySelector('script[src*="v3-work"]'), badge: document.querySelectorAll('#top-status .pill.busy').length })""")
    assert got["ui"] == "old" and got["own"] != "none" and got["status"] != "none" and got["work"] == 0 and not got["script"] and got["badge"] == 1, got
