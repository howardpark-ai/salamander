"""`sala view-door`'s samples in a headless Chromium (skipped when none is installed): each card, chip and page whose data the door refuses is drawn through
the door, at a phone's width and a desktop's, with the SAMPLE mark on screen.

The app is the real one (`served`, one fake session) and the door is the real one in front of it (lib/view-door.py on loopback). The last test holds the other
side: the same reads made of sala-web itself carry no sample. All names are invented.
"""

from __future__ import annotations

import contextlib
import http.server
import importlib.util
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import CHAT_READY, NAME
from helpers_sleeping_sessions import NAME as SLEEPER
from helpers_sleeping_sessions import slept, wake  # noqa: F401  (fixtures)
from test_credit import wait_for

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("view_door_for_ui", ROOT / "lib" / "view-door.py")
VD = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VD)

# v3 draws the lane cards, the Machines and Usage views and the New session form only with Advanced on
ADVANCED = pytest.mark.usefixtures("advanced")

WIDTHS = [(390, 844), (1280, 800)]
IDS = ["phone", "desktop"]


@pytest.fixture
def door(served, tmp_path, monkeypatch, request):
    """The door's address, in front of the served app. Samples on, unless the test is parametrized otherwise (indirect)."""
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    port = int(served["url"].rsplit(":", 1)[1])
    d = VD.Door(("tcp", ("127.0.0.1", port)), None, VD.Log(str(tmp_path / "door-state")), samples=getattr(request, "param", True))
    thread = threading.Thread(target=d.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    with contextlib.closing(d.socket):
        yield f"http://127.0.0.1:{d.port}"
        d.shutdown()


def open_at(browser, url: str, size: tuple) -> None:
    browser.width, browser.height = size
    browser.send("Page.enable")
    browser.send("Emulation.setDeviceMetricsOverride", {"width": size[0], "height": size[1], "deviceScaleFactor": 1, "mobile": size[0] < 700})
    browser.open(url, dark=True)


def sees(browser, selector: str, words: str, timeout: float = 30.0) -> None:
    """An element of `selector` is drawn (it has a box) and holds `words`."""
    expr = (f"[...document.querySelectorAll({json.dumps(selector)})].some((n) => n.getClientRects().length > 0 && "
            f"(n.textContent + ' ' + (n.value || '')).includes({json.dumps(words)}))")
    assert wait_for(browser, expr, timeout), (selector, words, browser.evaluate(
        f"(document.querySelector({json.dumps(selector)}) || document.body).textContent.slice(0, 600)"))


@ADVANCED
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_bedrock_key_card_and_its_chip(door, browser, size):
    open_at(browser, f"{door}/#sessions", size)
    if size[0] <= 760:
        sees(browser, "#q-chips .q-chip", "SAMPLE key")
        browser.evaluate("document.getElementById('q-strip').click(); ''")
    sees(browser, "#q-cards .bk-card", "SAMPLE key")
    sees(browser, "#q-cards .bk-card", "SAMPLE model A")


@ADVANCED
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_cards_of_a_session(door, browser, size):
    """The choice card, the login card and the usage-limit card. The last two have only the page's own words: the door marks them."""
    open_at(browser, f"{door}/#s={NAME}", size)
    browser.wait_ready(CHAT_READY)
    sees(browser, ".q-card", "SAMPLE question")
    assert wait_for(browser, "[...document.querySelectorAll('.q-card.lc-card')].filter((n) => n.getClientRects().length && getComputedStyle(n, '::after').content === '\"SAMPLE\"').length === 2", 30.0), \
        browser.evaluate("[...document.querySelectorAll('.q-card')].map((n) => n.className + ': ' + n.textContent.slice(0, 80))")


@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_a_sleeping_session_s_waiting_message(slept, advanced, door, browser, size):
    """A live session's waiting messages come with its stream, which is real; a sleeping session's are a read the door refuses."""
    open_at(browser, f"{door}/#s={SLEEPER}", size)
    sees(browser, "#chat > .msg.local", "SAMPLE: a waiting message")


@ADVANCED
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
@pytest.mark.parametrize("path, selector, words", [
    ("/lane/subscription-1", "#overview-pane", "SAMPLE provider"),
    ("/machines", "#mc-grid .mc-card", "SAMPLE box-one"),
    ("/#machines", "#mc-grid .mc-card", "SAMPLE box-two"),
    ("/harness", "#harness-pane", "SAMPLE rule 1"),
    ("/search?q=demo", "body", "SAMPLE agent 1"),
], ids=["lane", "machines-page", "machines-tab", "harness", "search"])
def test_the_pages_and_tabs(door, browser, size, path, selector, words):
    open_at(browser, door + path, size)
    sees(browser, selector, words)


@ADVANCED
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_new_session_form(door, browser, size):
    open_at(browser, f"{door}/new", size)
    sees(browser, "#ns-projects .ns-opt", "SAMPLE project one")
    assert wait_for(browser, "[...document.querySelector('#ns-lane').options].some((o) => o.value === 'sample-lane')", 30.0)


JOBS = {"machines": [{"machine": "box-a", "state": "ok"}], "groups": [], "jobs": [
    {"name": "nightly-backup", "group": None, "use": "Copies a folder", "use_ko": "", "machine": "box-a", "machines": ["box-a"], "board": "", "state": "on", "switchable": False,
     "lane": "api", "owner": "demo", "schedule": "every day at 03:00", "plain_parts": None, "next": None, "last": None}]}
# the job list is made up here (this box has none); each job's runs are asked of the door
JOB_LIST = """(() => { const real = window.fetch.bind(window);
  window.fetch = (url, opts) => /^api\\/jobs(\\?|$)/.test(String(url)) ? Promise.resolve(new Response(%s, { headers: { "Content-Type": "application/json" } })) : real(url, opts); })();"""


@ADVANCED
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_a_jobs_runs(door, browser, size):
    browser.send("Page.enable")
    browser.send("Page.addScriptToEvaluateOnNewDocument", {"source": JOB_LIST % json.dumps(json.dumps(JOBS))})
    open_at(browser, f"{door}/jobs/nightly-backup", size)
    sees(browser, "#jobs-pane", "SAMPLE: an invented run")


@ADVANCED
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_profile_sheet(door, browser, size, monkeypatch):
    monkeypatch.setenv("SALA_CHAT_SESSION", NAME)
    open_at(browser, f"{door}/chat", size)
    face = "document.querySelector('#v3-pill-face-btn')"
    assert wait_for(browser, f"!!{face} && !{face}.hidden", 30.0)
    browser.evaluate(f"{face}.click(); ''")
    assert wait_for(browser, "document.getElementById('v3-profile-name')?.value === 'SAMPLE name'", 30.0)


@ADVANCED
def test_the_saved_color_combinations(door, browser):
    open_at(browser, f"{door}/#sessions", (1280, 800))
    assert wait_for(browser, "!!document.getElementById('ct-btn')", 30.0)
    browser.evaluate("document.getElementById('ct-btn').click(); ''")
    assert wait_for(browser, "(document.getElementById('ct-saved')?.textContent || '').includes('SAMPLE combo one')", 30.0)


@ADVANCED
def test_the_replies_behind_a_usage_figure(served, door, browser):
    from test_usage_ui import click, fake_replies, wait, warm
    fake_replies(served)
    warm(served)
    open_at(browser, f"{door}/#usage", (1280, 800))
    wait(browser, 'document.querySelectorAll("#us-tbody tr[data-k]").length > 0', "the Report's table")
    click(browser, '#us-views [data-v="explorer"]')
    wait(browser, 'document.querySelectorAll("#ex-tbody tr[data-k]").length > 0', "the Explorer's table")
    browser.evaluate("document.querySelector('#ex-tbody tr[data-k]').click(); ''")
    sees(browser, "#ex-replies", "SAMPLE agent")


def test_sala_web_itself_serves_no_sample(served):
    """The reads the door samples, made of the app as a signed-in page makes them: not one answer holds a sample."""
    assert VD.SAMPLES.DATA
    asked = ["/api/bedrock-key", "/api/s/1/dialog", "/api/s/1/logincard", "/api/s/1/usagecard", f"/api/outbox/{NAME}", "/api/lanes/subscription-1", "/api/machines",
             "/api/harness", "/api/usage/replies", "/api/schedules/nightly-backup/runs", "/api/search?q=demo", "/api/profile", "/api/colors/combos",
             "/api/spawn/options", "/api/spawn/projects", "/api/spawn/suggest", "/api/spawn/item?id=1", f"/api/avatar/{NAME}", "/api/config", "/machines", "/harness"]
    for path in asked:
        try:
            with urllib.request.urlopen(served["url"] + path, timeout=30) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            body = e.read()
        assert b"SAMPLE" not in body and b"view-door-sample" not in body, path
    for source in (ROOT / "web" / "src").rglob("*.py"):
        assert "view_door_samples" not in source.read_text(), source


class _Ttyd(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def real_ttyd(served):
    """A terminal at its own address, named by this server's api/config: a sample render must never ask it for anything."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Ttyd)
    server.asked = []
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    was = served["settings"].terminal_url
    object.__setattr__(served["settings"], "terminal_url", f"http://127.0.0.1:{server.server_address[1]}/?arg=")
    try:
        yield server
    finally:
        object.__setattr__(served["settings"], "terminal_url", was)
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_shell_drawer_and_its_paste_box(real_ttyd, door, browser, tmp_path, size):
    open_at(browser, f"{door}/sample-shell", size)
    sees(browser, "#shell-drawer .shell-chip", "SAMPLE")
    sees(browser, "#shell-drawer .shell-paste textarea", "")
    assert wait_for(browser, "((document.querySelector('#shell-term iframe') || {}).contentDocument?.body?.textContent || '')"
                             ".includes('invented text, not a real shell')", 30)
    assert wait_for(browser, "upd.configSeen === true", 30)
    assert browser.evaluate("state.terminalUrl") == "tty/?arg="
    browser.evaluate("checkVersion().then(() => { window.__reread = true; }); ''")   # api/config read again: the names and the address stay the sample's
    assert wait_for(browser, "window.__reread === true", 30)
    assert browser.evaluate("state.terminalUrl + ' ' + state.host + ' ' + state.shellSession") == "tty/?arg= SAMPLE sample-shell"
    rows = [json.loads(x) for f in (tmp_path / "door-state" / "view-door").glob("*.jsonl") for x in f.read_text().splitlines()]
    terminal = [(r["path"], r["decision"]) for r in rows if r.get("path", "").startswith(("/tty", "/api/shell", "/terminal"))]
    assert terminal and set(terminal) == {("/tty/", "sample")}, terminal
    assert real_ttyd.asked == []
    # no clipboard is read: the drawer's own stub says no, whatever the browser would have said
    assert browser.evaluate("navigator.clipboard.readText().then(() => 'read', (e) => e.message)") == "SAMPLE"


def test_the_drawers_own_answer_is_for_opening_the_shell_alone(door, browser):
    """Every other request of that page goes to the door as it is: a read gets sala-web's answer and a write is refused."""
    open_at(browser, f"{door}/sample-shell", WIDTHS[1])
    sees(browser, "#shell-drawer .shell-chip", "SAMPLE")
    assert browser.evaluate("apiFetch('api/config').then((r) => r.json()).then((d) => 'version' in d)") is True
    assert browser.evaluate("apiFetch('api/shell/keys', { method: 'POST' }).then((r) => r.status)") == 403


def test_every_sample_page_points_its_terminal_at_the_stand_in(real_ttyd, door, browser):
    open_at(browser, f"{door}/overview", WIDTHS[1])
    assert wait_for(browser, "typeof upd !== 'undefined' && upd.configSeen === true", 30)
    assert browser.evaluate("state.terminalUrl") == "tty/?arg="
    browser.evaluate("checkVersion().then(() => { window.__reread = true; }); ''")   # api/config read again: the address stays
    assert wait_for(browser, "window.__reread === true", 30)
    assert browser.evaluate("state.terminalUrl") == "tty/?arg="
    assert real_ttyd.asked == []


@ADVANCED
@pytest.mark.parametrize("door, decision", [(True, "sample"), (False, "refuse")], ids=["samples", "no-samples"], indirect=["door"])
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_terminal_tab_asks_the_door_and_never_the_terminal(real_ttyd, door, decision, browser, tmp_path, size):
    """This machine's terminal is at its own address: with samples the tab draws the stand-in, without them the door refuses the frame."""
    open_at(browser, f"{door}/s/{NAME}", size)
    browser.wait_ready(CHAT_READY)
    assert wait_for(browser, "upd.configSeen === true", 30)
    browser.evaluate("""document.querySelector('[data-tab="terminal"]').click(); ''""")
    assert wait_for(browser, "!!document.querySelector('#terminal-pane iframe')", 30)

    def asked() -> set:
        rows = [json.loads(x) for f in (tmp_path / "door-state" / "view-door").glob("*.jsonl") for x in f.read_text().splitlines()]
        return {(r["path"], r["decision"]) for r in rows if r.get("path", "").startswith("/tty")}

    deadline = time.monotonic() + 30
    while not asked() and not real_ttyd.asked and time.monotonic() < deadline:
        time.sleep(0.05)
    assert real_ttyd.asked == []
    assert asked() == {("/tty/", decision)}


@ADVANCED
@pytest.mark.parametrize("door", [True, False], ids=["samples", "no-samples"], indirect=True)
@pytest.mark.parametrize("size", WIDTHS, ids=IDS)
def test_the_terminal_stays_on_the_door_when_the_apps_script_loads_late(real_ttyd, door, browser, monkeypatch, size):
    """The page asks again for a script that failed (index.html's first script), so app.js runs after the scripts that follow it."""
    serve, failed = VD.Handler.serve, []

    def fail_once(handler):
        if not failed and handler.path.startswith("/static/app.js"):
            failed.append(handler.path)
            handler.refuse_with(503, "test")
            return
        serve(handler)

    monkeypatch.setattr(VD.Handler, "serve", fail_once)
    open_at(browser, f"{door}/s/{NAME}", size)
    assert wait_for(browser, "typeof upd !== 'undefined' && upd.configSeen === true && !!state.current", 30)
    assert failed
    browser.evaluate("""document.querySelector('[data-tab="terminal"]').click(); ''""")
    assert wait_for(browser, "!!document.querySelector('#terminal-pane iframe')", 30)
    assert browser.evaluate("document.querySelector('#terminal-pane iframe').getAttribute('src')").startswith("tty/?arg=")
    assert real_ttyd.asked == []


@pytest.mark.parametrize("door", [True, False], ids=["samples", "no-samples"], indirect=True)
def test_the_apps_own_stream_reaches_the_render_line_by_line(real_ttyd, door):
    """The door forwards an event stream in whole lines, each as it arrives. sala-web sends a render no document on it, so no address."""
    with urllib.request.urlopen(f"{door}/api/stream?watch=config", timeout=30) as stream:
        for line in stream:
            if b'"topic": "config"' in line:
                break
    assert json.loads(line.removeprefix(b"data:")) == {"topic": "config"}
