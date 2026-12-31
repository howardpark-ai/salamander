"""The rows of /overview and /jobs are on screen before any script file has run, and the app leaves them where they are when it takes the page over.

A headless Chromium (skipped when none is installed): the request for every script file at the end of the body is held back, so only the files in the head and
what is written into the page can have drawn. All names are invented."""

from __future__ import annotations

import base64
import json
import re
import time
import urllib.request

import pytest

from helpers_board_items_ui import wait_for
from helpers_chat_session_view_ui import DESKTOP, PHONE
from helpers_overview_columns import row
from helpers_v3_bar_ui import put_advanced
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web.app import STATIC
from test_first_load_ui import KO_WORDS, RAW_KEYS, STILL_KOREAN
from test_jobs_page_ui import STUB as JOBS, rows_of
from test_overview_columns import ROWS as AGENT_STUB_ROWS, STUB as AGENTS
from test_pull_refresh_ui import COUNT_FETCHES, drag, pull

AGENT_ROWS = "#sp-table tbody tr"
MIDDLE = (900, 800)   # a wide screen narrow enough for the sidebar to start folded
# the first rows of a moment: what each says it is (its first cell, or a job's key) and its box. The Agents table's "Loading…" line is no row
ROWS_JS = """(selector) => [...document.querySelectorAll(selector)]
  .filter((e) => !e.querySelector('.sp-empty') && e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })).slice(0, 8).map((e) => { const r = e.getBoundingClientRect();
  return [e.dataset.key || e.children[0].textContent.trim(), Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; })"""
# every different arrangement the rows had in a frame, from the first frame that had any: a later frame with none of them on screen is one of them
FRAMES_JS = """window.__frames = [];
(function look() { const now = JSON.stringify((%s)(%s));
  if ((now !== '[]' || window.__frames.length) && window.__frames[window.__frames.length - 1] !== now) window.__frames.push(now);
  requestAnimationFrame(look); })();"""
# every button, box, list and row of the view but its links: each is pressed, typed in and changed. How many there were, and what of the view answered
PRESS_JS = """((view) => { const pane = document.getElementById(view + '-pane'), before = pane.innerHTML, answered = [];
  window.__calls = [];
  const real = window.fetch;
  window.fetch = (url, opts) => { window.__calls.push(String(url)); return real(url, opts); };
  const all = [...pane.querySelectorAll('button, input, select, tbody tr, .jb-pr')];
  for (const e of all) {
    const was = pane.innerHTML;
    if (e.matches('input[type="search"]')) e.value = 'nothing';
    for (const type of ['pointerdown', 'mousedown', 'keydown', 'input', 'change']) e.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
    e.click();
    if (pane.innerHTML !== was) answered.push(e.outerHTML.slice(0, 90));
  }
  return { pressed: all.length, answered, calls: window.__calls, same: pane.innerHTML === before }; })('%s')"""
BODY_SCRIPTS = re.findall(r'<script src="static/([^"?]+)\?', (STATIC / "index.html").read_text().split("<body>")[1])


def save(served, **prefs):
    req = urllib.request.Request(served["url"] + "/api/prefs", data=json.dumps(prefs).encode(), method="PUT", headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=10).read()


def open_held(browser, served, view, size, scripts=BODY_SCRIPTS, stub=None):
    """The page with the body's script files held back (`scripts`: only these): what is on screen was drawn by what the page holds itself."""
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": stub or (AGENTS if view == "overview" else JOBS)})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": FRAMES_JS % (ROWS_JS, json.dumps(selector(view)))})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": f"*/static/{name}\\?*"} for name in scripts]})
    browser.send("Page.navigate", {"url": served["url"] + "/" + address(view)})


def address(view):
    """The page the rows of `view` are drawn on: the sessions table (the view "overview" in the marks) is on Agents."""
    return "agents" if view == "overview" else view


def release(browser, view):
    browser.send("Fetch.disable")   # the held requests go on
    browser.wait_ready(f"performance.getEntriesByName('{view}:painted').length === 1")


def rows(browser, view):
    return browser.evaluate(f"({ROWS_JS})({json.dumps(selector(view))})")


def selector(view):
    return AGENT_ROWS if view == "overview" else f"{rows_of(DESKTOP)}, {rows_of(PHONE)}"   # the pane's own width picks the table or the list


def heads(browser, view):
    """The column names over the rows, in the page's language."""
    table = "#sp-table" if view == "overview" else "#jb-sections"
    return browser.evaluate(f"[...document.querySelectorAll('{table} thead')].slice(0, 1).map((e) => e.textContent)")


@pytest.mark.parametrize("size", [DESKTOP, MIDDLE, PHONE])
@pytest.mark.parametrize("view, group, advanced, lang", [("overview", "", True, "en"), ("overview", "lane", True, "en"), ("overview", "", True, "ko"),
                                                         ("jobs", "", True, "en"), ("jobs", "", False, "en"), ("jobs", "", True, "ko")])
def test_the_rows_show_before_any_script_file_runs_and_stay_where_they_are(served, browser, view, group, advanced, lang, size):
    put_advanced(served, advanced)
    save(served, agentsGroup=group, lang=lang)
    open_held(browser, served, view, size)
    try:
        assert wait_for(browser, f"performance.getEntriesByName('{view}:rows').length === 1", 20.0), browser.evaluate("document.body && document.body.className")
        assert browser.evaluate("typeof loadSessions === 'undefined' && performance.getEntriesByName('app.js start').length === 0"), "the app has not run"
        early = rows(browser, view)
        assert early and early[0][3] > 0 and early[0][4] > 0, early
        assert size != PHONE or early[0][2] < size[1], ("on a phone's first screen", early)
        named = heads(browser, view)
    finally:
        release(browser, view)
    browser.settle()
    seen = [json.loads(f) for f in browser.evaluate("window.__frames")]
    assert seen == [early], "no frame has the rows moved or changed as the app takes the page over"
    assert rows(browser, view) == early and heads(browser, view) == named
    assert browser.evaluate("document.querySelector('link[href*=\"pretendard\"]') === null"), "a first visit puts no web font under the drawn page"
    marks = browser.evaluate(f"['{view}:rows', 'app.js start', '{view}:painted'].map((n) => performance.getEntriesByName(n).map((e) => e.startTime))")
    assert [len(m) for m in marks] == [1, 1, 1] and marks[0] < marks[1] < marks[2], marks


# sessions that differ in lane, status and role, so that each way of grouping them makes several groups
MIXED_ROWS = [row(f"s-{n}", "claude-opus-5-5", "high") | {"lane": lane, "status": status, "role": role} for n, (lane, status, role) in enumerate(
    [("subscription-1", "idle", "front"), ("subscription-2", "working", "builder"), ("api", "needs input", "front"),
     ("bedrock", "idle", "builder"), ("subscription-2", "idle", "front")])]
MIXED = AGENTS.replace(json.dumps(AGENT_STUB_ROWS), json.dumps(MIXED_ROWS))
LANE_ORDER = ["bedrock", "subscription-2", "subscription-1", "api", "aws-platform"]   # not the order the cards have by default
CARDS_JS = "[...document.querySelectorAll('#q-cards > .q-card')].map((c) => (/\\blane-([\\w-]+)/.exec(c.className) || [])[1] || '')"
GROUPS_JS = "[...document.querySelectorAll('#sp-table button[data-gkey]')].map((b) => [b.dataset.gkey, b.getAttribute('aria-expanded')])"
# the links to a lane's page
LINKS_JS = "[...document.querySelectorAll('#q-cards a, #sp-table a[href*=lane]')].map((a) => a.getAttribute('href'))"
# answers the sessions only once every script before app.js has run (the last of them sets this): the first rows are then drawn with those scripts in
SLOW = """(() => { const real = window.fetch.bind(window);
  window.fetch = (u, o) => String(u).startsWith('api/overview') ? new Promise((done) => (function wait() {
    window.SalaV3Advanced ? done(real(u, o)) : setTimeout(wait, 20); })()) : real(u, o); })();"""
# the browser's own saved choices, the ones the first rows read: the sidebar folded (a wide screen opens it by default), and the web font had before
STORED_JS = "localStorage.setItem('sala-v3-side', 'folded'); localStorage.setItem('sala.font', '1');"


def complaints(browser):
    """What the page threw and did not catch, and what it warned of or logged as an error."""
    browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
    out = []
    for e in browser.events:
        p = e.get("params", {})
        if e.get("method") == "Runtime.exceptionThrown":
            out.append(p["exceptionDetails"].get("exception", {}).get("description") or p["exceptionDetails"].get("text"))
        elif e.get("method") == "Runtime.consoleAPICalled" and p.get("type") in ("warning", "error"):
            out.append(" ".join(str(a.get("description") or a.get("value")) for a in p["args"]))
    return out


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
@pytest.mark.parametrize("group, folded, lang", [("", [], "en"), ("lane", ["lane:subscription-2"], "en"),
                                                 ("status", ["status:idle"], "ko"), ("role", ["role:front"], "en")])
@pytest.mark.parametrize("scripts", [BODY_SCRIPTS, ["app.js"]], ids=["no-script", "all-but-app"])
def test_the_first_rows_follow_every_saved_choice(served, browser, scripts, group, folded, lang, size):
    put_advanced(served, True)
    save(served, laneOrder=LANE_ORDER, agentsGroup=group, agentsFolded=folded, lang=lang)
    browser.send("Runtime.enable")
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": [CDN + "*"]})   # the saved web font is not to be had here
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": STORED_JS})
    open_held(browser, served, "overview", size, scripts=scripts, stub=MIXED if scripts == BODY_SCRIPTS else MIXED + SLOW)
    try:
        assert wait_for(browser, "performance.getEntriesByName('overview:rows').length === 1", 20.0), complaints(browser)
        assert browser.evaluate("performance.getEntriesByName('app.js start').length === 0"), "the app has not run"
        early, cards, groups = rows(browser, "overview"), browser.evaluate(CARDS_JS), browser.evaluate(GROUPS_JS)
        assert early
        links = browser.evaluate(LINKS_JS)
        saved = [lane for lane in LANE_ORDER if lane in cards]
        assert len(saved) >= 4 and cards[:len(saved)] == saved, ("the lane cards in the saved order", cards)
        assert [key for key, open_ in groups if open_ == "false"] == folded, groups
        if group == "lane":
            keys = [key.split(":", 1)[1] for key, _ in groups]
            assert keys == [lane for lane in LANE_ORDER if lane in keys], ("the lane groups in the cards' order", keys)
        assert bool(groups) == bool(group), groups
        assert browser.evaluate("[document.documentElement.lang, document.documentElement.getAttribute('data-v3-side')]") == [lang, "folded"]
    finally:
        release(browser, "overview")
    browser.settle()
    assert [json.loads(f) for f in browser.evaluate("window.__frames")] == [early], "no frame has the rows moved or changed as the app takes the page over"
    assert [lane for lane in browser.evaluate(CARDS_JS) if lane in cards] == cards, "the cards stay in their order"
    assert browser.evaluate(GROUPS_JS) == groups
    assert browser.evaluate(LINKS_JS) == links, "a lane's link to its page is there from the first rows on"
    assert complaints(browser) == []


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_no_script_reads_what_app_js_has_not_defined_yet(served, browser, size):
    """With app.js held: nothing is thrown, not even something a script catches for itself."""
    put_advanced(served, True)
    save(served, laneOrder=LANE_ORDER)
    browser.send("Debugger.enable")
    browser.send("Debugger.setPauseOnExceptions", {"state": "all"})
    open_held(browser, served, "overview", size, scripts=["app.js"])
    thrown, end = [], time.time() + 6
    try:
        while time.time() < end:
            browser.send("Browser.getVersion")
            for e in [e for e in browser.events if e.get("method") == "Debugger.paused"]:
                browser.events.remove(e)
                thrown.append(e["params"].get("data", {}).get("description"))
                browser.send("Debugger.resume")
            time.sleep(0.05)
    finally:
        browser.send("Debugger.disable")   # lets the page go on, if a throw holds it
        browser.send("Fetch.disable")
    assert [t for t in thrown if "ReferenceError" in str(t)] == []


@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_a_failure_to_draw_the_first_rows_is_warned_of_and_the_app_draws_them(served, browser, view):
    put_advanced(served, True)
    browser.send("Runtime.enable")
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """(() => { const real = Element.prototype.setAttribute;
      Element.prototype.setAttribute = function (name, value) {
        if (name === 'data-v3-side' && !window.__threw) { window.__threw = true; throw new Error('made to fail'); }
        return real.call(this, name, value); }; })();"""})
    open_held(browser, served, view, DESKTOP)
    try:
        assert wait_for(browser, "!!window.__threw", 20.0)
        browser.evaluate("new Promise((res) => setTimeout(res, 500))")
        warned = complaints(browser)
        assert len(warned) == 1 and f"the first rows of /{view} were not drawn" in warned[0] and "made to fail" in warned[0], warned
    finally:
        release(browser, view)
    browser.settle()
    assert rows(browser, view), "the app draws them"


@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_a_korean_page_needs_no_request_for_its_words(served, browser, view):
    put_advanced(served, True)
    save(served, lang="ko")
    browser.send("Network.enable")
    browser.send("Network.setBlockedURLs", {"urls": [KO_WORDS]})
    browser.open(served["url"] + "/" + address(view))
    browser.wait_ready(f"performance.getEntriesByName('{view}:painted').length === 1")
    browser.settle()
    assert browser.evaluate("!!window.SALA_I18N_KO") and browser.evaluate(STILL_KOREAN)
    assert browser.evaluate(RAW_KEYS) == []


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
def test_rows_grouped_by_project_wait_for_the_app(served, browser, size):
    """Their grouping needs app.js: nothing is drawn ungrouped first."""
    put_advanced(served, True)
    save(served, agentsGroup="project")
    open_held(browser, served, "overview", size)
    try:
        assert wait_for(browser, "!!window.SalaFirstRows", 20.0)
        browser.evaluate("new Promise((res) => setTimeout(res, 1500))")
        assert rows(browser, "overview") == [] and browser.evaluate("performance.getEntriesByName('overview:rows').length") == 0
        assert not browser.evaluate("document.body.classList.contains('overview-open')"), "and no empty pane is shown"
    finally:
        release(browser, "overview")
    assert rows(browser, "overview"), "the app draws them grouped"


@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_a_page_scrolled_before_the_app_runs_stays_where_it_was(served, browser, view):
    put_advanced(served, True)
    open_held(browser, served, view, PHONE)
    pane = f"document.getElementById('{view}-pane')"
    try:
        assert wait_for(browser, f"performance.getEntriesByName('{view}:rows').length === 1", 20.0)
        scrolled = browser.evaluate(f"{pane}.scrollTop = 60, {pane}.scrollTop")
        assert scrolled > 0
    finally:
        release(browser, view)
    browser.settle()
    assert browser.evaluate(f"{pane}.scrollTop") == scrolled


@pytest.mark.parametrize("size", [DESKTOP, PHONE])
@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_nothing_in_the_view_answers_until_the_app_is_in(served, browser, view, size):
    """What a press would run is app.js's, and a switch would send its change: the rows are no controls before it, though a link is followed."""
    put_advanced(served, True)
    open_held(browser, served, view, size)
    try:
        assert wait_for(browser, f"performance.getEntriesByName('{view}:rows').length === 1", 20.0)
        early = rows(browser, view)
        got = browser.evaluate(PRESS_JS % view)
        assert got["pressed"] > 5, got
        assert got["answered"] == [] and got["calls"] == [] and got["same"], got
        assert rows(browser, view) == early
        if view == "overview":
            assert browser.evaluate("""(() => { let followed = false;
              addEventListener('click', (e) => { followed = !e.defaultPrevented; e.preventDefault(); }, { once: true });
              document.querySelector('#sp-table tbody a[href]').click();
              return followed; })()"""), "a row's link is followed as a link"
    finally:
        release(browser, view)
    browser.settle()
    if view == "overview":
        browser.evaluate("document.querySelector('#sp-table th button').click(); ''")
        assert browser.evaluate("document.querySelector('#sp-table th').getAttribute('aria-sort')") == "ascending", "the app is in: a press answers"
    else:
        opens = "document.querySelector('#jb-sections .jb-chev, #jb-sections .jb-pn')"
        browser.evaluate(f"{opens}.click(); ''")
        assert browser.evaluate(f"{opens}.getAttribute('aria-expanded')") == "true", "the app is in: a press answers"
    assert "apiFetch" not in browser.evaluate(f"document.getElementById('{view}-pane').textContent")


@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_a_pull_before_the_app_is_in_does_nothing(served, browser, view):
    """v3-pull.js is in before app.js and listens on the panes, and what it would read is app.js's. The finger still scrolls, and a pull reads once the app is in."""
    put_advanced(served, True)
    open_held(browser, served, view, PHONE, scripts=["app.js"])
    pane = f"document.getElementById('{view}-pane')"
    idle = "document.getElementById('v3-pull').hidden"
    try:
        browser.touch()
        assert wait_for(browser, f"performance.getEntriesByName('{view}:rows').length === 1 && !!document.getElementById('v3-pull')", 20.0)
        pull(browser, f"#{view}-pane")
        assert browser.evaluate(idle), browser.evaluate(f"{pane}.textContent.slice(0, 200)")
        if view == "overview":   # a pull that starts on a row's link
            drag(browser, *browser.evaluate("(() => { const r = document.querySelector('#sp-table tbody a[href]').getBoundingClientRect(); return [r.left + 4, r.top + r.height / 2]; })()"), dy=240)
            assert browser.evaluate(idle), "from a link"
        assert "apiFetch" not in browser.evaluate(f"{pane}.textContent") and browser.evaluate(f"{pane}.scrollTop") == 0
        drag(browser, PHONE[0] / 2, PHONE[1] * 0.7, dy=-300)
        assert wait_for(browser, f"{pane}.scrollTop > 0", 5.0), "a finger still scrolls"
    finally:
        release(browser, view)
    browser.settle()
    time.sleep(1.0)   # a scroll the drag left moving
    browser.evaluate(f"{pane}.scrollTop = 0; " + COUNT_FETCHES)
    pull(browser, f"#{view}-pane")
    assert wait_for(browser, f"window.__f.some((u) => u.includes('api/{view}'))", 5.0), "the app is in: a pull reads"


@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_no_rows_are_drawn_for_a_browser_the_api_refuses(served, browser, view):
    """A sign-in that ended between the page and its reads: nothing is drawn from a refusal."""
    put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """(() => { const real = window.fetch.bind(window);
      window.fetch = (u, o) => String(u).startsWith('api/') ? Promise.resolve(new Response('owner only', { status: 403 })) : real(u, o); })();"""})
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": f"*/static/{name}\\?*"} for name in BODY_SCRIPTS]})
    browser.send("Page.navigate", {"url": served["url"] + "/" + address(view)})
    try:
        assert wait_for(browser, "!!window.SalaFirstRows", 20.0)
        browser.evaluate("new Promise((res) => setTimeout(res, 1500))")
        assert rows(browser, view) == [] and browser.evaluate(f"performance.getEntriesByName('{view}:rows').length") == 0
    finally:
        browser.send("Fetch.disable")


@pytest.mark.parametrize("comes", [True, False])
@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_a_browser_that_has_had_the_web_font_waits_a_moment_for_it_before_the_rows(served, browser, view, comes):
    """So their text does not change under the eye once they show; a font that does not come does not hold them."""
    put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """localStorage.setItem('sala.font', '1');
      Object.defineProperty(window, 'SalaFont', { set: () => {}, get: () => %s });
      document.fonts.load = (font, text) => { window.__font = { font, drawn: (%s)(%s).length, chars: text.length }; return Promise.resolve([]); };"""
                  % ("Promise.resolve()" if comes else "new Promise(() => {})", ROWS_JS, json.dumps(selector(view)))})
    open_held(browser, served, view, PHONE)
    try:
        assert wait_for(browser, f"performance.getEntriesByName('{view}:rows').length === 1", 20.0)
        assert rows(browser, view) and browser.evaluate("!!document.querySelector('link[href*=pretendard]')"), "asked for at once, not after the load"
        asked = browser.evaluate("window.__font || null")
        if comes:
            assert asked["drawn"] == 0 and "Pretendard" in asked["font"] and asked["chars"] > 0, asked
        else:
            assert asked is None
    finally:
        release(browser, view)


@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_nothing_is_drawn_ahead_of_an_app_that_has_already_arrived(served, browser, view):
    """A repeat visit, the scripts from the cache: the app draws the rows in a moment, and drawing them twice would only hold it back. Here a script before
    app.js is held and the API answers late."""
    put_advanced(served, True)
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": AGENTS if view == "overview" else JOBS})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": """(() => { const real = window.fetch.bind(window);
      window.fetch = (u, o) => String(u).startsWith('api/') ? new Promise((res) => setTimeout(res, 1500)).then(() => real(u, o)) : real(u, o); })();"""})
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": "*/static/v3-rail.js\\?*"}]})
    browser.send("Page.navigate", {"url": served["url"] + "/" + address(view)})
    try:
        assert wait_for(browser, "!!window.SalaFirstRows && performance.getEntriesByType('resource').some((e) => e.name.includes('/static/app.js?'))", 20.0)
        browser.evaluate("new Promise((res) => setTimeout(res, 3000))")
        assert rows(browser, view) == [] and browser.evaluate(f"performance.getEntriesByName('{view}:rows').length") == 0
    finally:
        release(browser, view)
    assert rows(browser, view), "the app draws them"


# The web font, late. The CDN is answered here: the stylesheet at once, with a face of the page's own name whose file is D2Coding set at 130%
# (far wider and taller than any machine's face, so a swap under a drawn page moves it), and the file's bytes when the test lets them go.
CDN = "https://cdn.jsdelivr.net/"
LATE_CSS = ("@font-face{font-family:'Pretendard Variable';font-display:swap;font-weight:45 920;size-adjust:130%;"
            "src:url(../../../packages/late.woff2) format('woff2')}")
SHIFT_JS = """window.__shift = 0;
new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__shift += e.value; }).observe({ type: 'layout-shift', buffered: true });"""
WEB_FACE_IN = "[...document.fonts].some((f) => f.family.includes('Pretendard') && f.status === 'loaded')"


def answer_cdn(browser, files: list[str], hold: bool) -> None:
    """Answer what the page has asked of the CDN since the last call; with `hold`, a font file is not answered yet (its request's id goes to `files`)."""
    browser.send("Browser.getVersion")   # reads what the browser has sent so far, events included
    for e in [e for e in browser.events if e.get("method") == "Fetch.requestPaused"]:
        browser.events.remove(e)
        rid, url = e["params"]["requestId"], e["params"]["request"]["url"]
        if url.endswith(".css"):
            fulfil(browser, rid, LATE_CSS.encode(), "text/css")
        elif hold:
            files.append(rid)
        else:
            fulfil(browser, rid, (STATIC / "fonts" / "D2Coding-Regular.woff2").read_bytes(), "font/woff2")


def fulfil(browser, rid: str, body: bytes, kind: str) -> None:
    browser.send("Fetch.fulfillRequest", {"requestId": rid, "responseCode": 200, "body": base64.b64encode(body).decode(),
                                          "responseHeaders": [{"name": "Content-Type", "value": kind}, {"name": "Access-Control-Allow-Origin", "value": "*"}]})


def answer_until(browser, files: list[str], hold: bool, expr: str) -> bool:
    end = time.time() + 20
    while time.time() < end:
        answer_cdn(browser, files, hold)
        if browser.evaluate(expr) and (files or not hold):
            return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("size", [DESKTOP, PHONE])
@pytest.mark.parametrize("view", ["overview", "jobs"])
def test_a_web_font_that_comes_late_moves_nothing_on_a_first_visit_and_is_used_on_the_next(served, browser, view, size, lang):
    put_advanced(served, True)
    save(served, lang=lang)
    browser.fallback_face()   # no face from the test browser's own store: it is the CDN's here
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": AGENTS if view == "overview" else JOBS})
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": SHIFT_JS})
    browser.width, browser.height = size
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.send("Fetch.enable", {"patterns": [{"urlPattern": CDN + "*"}]})
    held: list[str] = []
    try:
        browser.send("Page.navigate", {"url": served["url"] + "/" + address(view)})
        assert answer_until(browser, held, True, f"performance.getEntriesByName('{view}:painted').length === 1"), ("the font was never asked for", held)
        browser.evaluate("new Promise((res) => setTimeout(res, 1500))")   # the page's own drawing is over
        before = browser.evaluate("window.__shift")
        assert rows(browser, view)
        for rid in held:
            fulfil(browser, rid, (STATIC / "fonts" / "D2Coding-Regular.woff2").read_bytes(), "font/woff2")
        browser.evaluate("document.fonts.ready.then(() => new Promise((res) => setTimeout(res, 500)))")
        moved = browser.evaluate("window.__shift") - before
        assert moved < 0.01, f"the late font moved the drawn page: {moved:.3f}"
        assert wait_for(browser, "localStorage.getItem('sala.font') === '1'"), "the next visit is told the browser has the face"
        browser.send("Page.reload")
        assert answer_until(browser, held, False, f"performance.getEntriesByName('{view}:painted').length === 1 && {WEB_FACE_IN}"), "the next visit draws with it"
    finally:
        browser.send("Fetch.disable")
