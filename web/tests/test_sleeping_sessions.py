"""Sleeping sessions in the page (sleep stage 3): a session sala put to sleep (its claude ended on purpose, its tmux session, pane and
pane-map row stay, a marker file named by its conversation id says `<ISO-Z time> <name>`) shows as "sleeping" everywhere the page lists
sessions, never as a dead or crashed one. Opening it shows its conversation and does not wake it; a message, or its Wake button, does
(web/tests/test_sleeper_transcript.py).

What a wrong answer costs here: a sleeper that looks dead or idle (the owner recycles or retires a session that is only asleep), a sleeper
missing from the sidebar or the Overview (he cannot find the way to wake it), a stale marker listed as a session (a row nobody can open),
a sleeper listed beside the live session of the same conversation (two rows for one session while a wake is in flight), a wake that is
queued for a name that is awake or for a name the page never listed, or a wake asked without the owner's own words (the queue refuses
a plain shell's wake). Held here:

- `read_sleeping_sessions`: a marker plus a pane-map row is a Session (pid 0, status "sleeping", the marker's time); a marker with no
  pane-map row (stale), a bad name, a conversation or name a live session already has, a dotfile, and no marker at all give none;
- the JSON the page reads (`api/sessions`, `api/overview`) carries `sleeping` on a sleeper and on nothing else, the live rows unchanged;
- `POST /api/wake`: queues `sala op wake --only NAME --from sala-web --words "<owner>, via the sala web page: …"` for a sleeper (202 with the
  op id), says `awake` (200, nothing queued) for a name that is not asleep, answers sala's refusal (409), refuses a bad body (400) and
  never runs sala for a name it did not list;
- the page: the sleeping state in the sidebar and the Overview (a hollow dot, the word, the time in the page's zone), and the Wake button asks
  api/wake once and follows the operation (headless Chromium when installed; `sala` is a stand-in script that records its argv).
`sala` here is always a stand-in script in tmp_path; nothing runs the real one."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request

import pytest
from starlette.testclient import TestClient

from sala_web import sessions as S
from sala_web import spawn as SP
from sala_web.app import STATIC, create_app
from sala_web.config import Settings
from i18n_node import prelude
from helpers_board_items_ui import wait_for
from helpers_sleeping_sessions import (
    live_row,
    LIVE_UUID,
    NAME,
    no_tmux_names,
    OP,
    open_page,
    settings_for,
    LIST_ROW,
    LIST_READY,
    SIDEBAR_ROW,
    SINCE,
    SLEEP_UUID,
    slept,
    Wake,
    wake,
)

OTHER_UUID = "a1b2c3d4-0000-4000-8000-000000000001"
ROOT = STATIC.parent.parent.parent         # web/
README = (ROOT / "README.md").read_text()
APP_JS = (STATIC / "app.js").read_text()
NODE = shutil.which("node")


# ── the reading ────────────────────────────────────────────────────────────────────────────────────────────
def test_a_marker_with_a_pane_map_row_is_a_sleeping_session(tmp_path, wake):
    wake.sleeper()
    out = S.read_sleeping_sessions(settings_for(tmp_path, wake), [])
    assert [(s.pid, s.name, s.status, s.sleeping, s.session_id, s.cwd) for s in out] == \
        [(0, NAME, "sleeping", SINCE, SLEEP_UUID, "/w/work-a")]
    j = out[0].to_json()
    assert j["sleeping"] == SINCE and j["status"] == "sleeping" and j["pid"] == 0


def test_what_is_not_a_session_is_not_listed(tmp_path, wake):
    wake.sleeper(uuid=OTHER_UUID, name="stale-one", mapped=False)               # a marker whose pane is gone
    wake.sleeper(uuid="b" * 8 + "-0000-4000-8000-000000000002", name="Bad Name!")   # a name the page never takes
    (wake.state / "sleeping" / ".tmp-write").write_text(f"{SINCE} dotfile\n")   # sala's half-written file
    (wake.state / "sleeping" / "empty-name").write_text(f"{SINCE}\n")
    assert S.read_sleeping_sessions(settings_for(tmp_path, wake), []) == []


def test_a_conversation_or_a_name_a_live_session_has_is_not_listed_twice(tmp_path, wake):
    wake.sleeper()                                    # asleep: SLEEP_UUID, NAME
    wake.sleeper(uuid=OTHER_UUID, name="demo-other")
    live = [live_row(os.getpid(), NAME, "11111111-0000-4000-8000-000000000003")]            # a wake in flight: the same name, live
    s = settings_for(tmp_path, wake, live)
    names = [x.name for x in S.read_sleeping_sessions(s, S.read_live_sessions(s))]
    assert names == ["demo-other"]
    live = [live_row(os.getpid(), "renamed-live", SLEEP_UUID)]                              # the same conversation, live under another name
    s = settings_for(tmp_path, wake, live)
    names = [x.name for x in S.read_sleeping_sessions(s, S.read_live_sessions(s))]
    assert names == ["demo-other"]


def test_no_marker_directory_lists_nothing(tmp_path, wake):
    (wake.state / "sleeping").rmdir()
    assert S.read_sleeping_sessions(settings_for(tmp_path, wake), []) == []


# ── the JSON the page reads ─────────────────────────────────────────────────────────────────────────────────
def test_api_sessions_and_overview_list_a_sleeper_and_leave_a_live_row_alone(tmp_path, wake):
    wake.sleeper()
    s = settings_for(tmp_path, wake, [live_row(os.getpid(), "demo-live", LIVE_UUID)])
    c = TestClient(create_app(s))
    rows = {r["name"]: r for sc in c.get("/api/sessions").json()["scopes"] for g in sc["groups"] for r in g["sessions"]}
    assert set(rows) == {NAME, "demo-live"}
    assert rows[NAME]["sleeping"] == SINCE and rows[NAME]["status"] == "sleeping" and rows[NAME]["pid"] == 0
    assert "sleeping" not in rows["demo-live"] and rows["demo-live"]["status"] == "idle"
    ov = {r["name"]: r for r in c.get("/api/overview").json()["sessions"]}
    assert ov[NAME]["sleeping"] == SINCE and ov[NAME]["status"] == "sleeping"
    assert "sleeping" not in ov["demo-live"]


def test_a_sleeper_has_no_process_to_open_read_or_send_to(tmp_path, wake):
    wake.sleeper()
    c = TestClient(create_app(settings_for(tmp_path, wake)))
    assert c.get("/api/s/0/transcript").status_code == 404
    assert c.post("/api/s/0/send", json={"text": "hi"}).status_code == 404


# ── POST /api/wake ──────────────────────────────────────────────────────────────────────────────────────────
WORDS_RE = re.compile(r"^Rowan, via the sala web page: opened the sleeping session demo-sleeper, "
                      r"\d\d:\d\d (Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} \d{1,2}(st|nd|rd|th) \+04$")


def test_wake_queues_the_verb_with_the_owners_words(tmp_path, wake):
    wake.sleeper()
    r = TestClient(create_app(settings_for(tmp_path, wake))).post("/api/wake", json={"name": NAME})
    assert r.status_code == 202, r.text
    assert r.json()["ok"] is True and r.json()["op"] == OP and r.json()["name"] == NAME
    (argv,) = wake.records()
    assert argv[:6] == ["op", "wake", "--only", NAME, "--from", "sala-web"] and argv[6] == "--words" and len(argv) == 8
    assert WORDS_RE.match(argv[7]), argv[7]


def test_wake_of_a_name_that_is_not_asleep_queues_nothing(tmp_path, wake):
    wake.sleeper()
    c = TestClient(create_app(settings_for(tmp_path, wake, [live_row(os.getpid(), "demo-live", LIVE_UUID)])))
    for name in ("demo-live", "no-such-session"):
        r = c.post("/api/wake", json={"name": name})
        assert r.status_code == 200 and r.json() == {"ok": True, "code": "awake", "name": name}
    assert wake.records() == []                       # sala was never run


def test_wake_says_awake_when_sala_says_not_sleeping(tmp_path, wake):
    wake.sleeper()
    wake.mode("awake")                                # it woke between the page's list and the click
    r = TestClient(create_app(settings_for(tmp_path, wake))).post("/api/wake", json={"name": NAME})
    assert r.status_code == 200 and r.json()["code"] == "awake"


def test_wake_passes_on_a_refusal_and_an_odd_answer(tmp_path, wake):
    wake.sleeper()
    c = TestClient(create_app(settings_for(tmp_path, wake)))
    wake.mode("refused")
    r = c.post("/api/wake", json={"name": NAME})
    assert r.status_code == 409 and r.json()["ok"] is False and "words are not the owner's" in r.json()["error"]
    wake.mode("odd")
    r = c.post("/api/wake", json={"name": NAME})
    assert r.status_code == 502 and r.json()["ok"] is False


@pytest.mark.parametrize("body", [{}, {"name": 7}, {"name": ""}, {"name": "-rf"}, {"name": "a b"}, ["demo"]])
def test_wake_refuses_a_body_that_is_no_session_name(tmp_path, wake, body):
    wake.sleeper()
    r = TestClient(create_app(settings_for(tmp_path, wake))).post("/api/wake", json=body)
    assert r.status_code == 400
    assert wake.records() == []


def test_wake_argv_and_words_shape():
    assert SP.wake_argv(["sala"], "n", "w") == ["sala", "op", "wake", "--only", "n", "--from", "sala-web", "--words", "w"]
    assert SP.parse_wake(0, f"queued op {OP}: wake x\n", "", "x")[0] == 202
    assert SP.parse_wake(0, "x: not sleeping, nothing to wake\n", "", "x") == (200, {"ok": True, "code": "awake", "name": "x"})
    assert SP.parse_wake(4, "", "no\n", "x")[0] == 409


# ── the page's own text ─────────────────────────────────────────────────────────────────────────────────────
def test_the_readme_and_the_app_name_the_wake_route():
    assert "POST /api/wake" in README
    assert 'Route("/api/wake"' in (STATIC.parent / "app.py").read_text()
    assert 'nsPost("api/wake"' in APP_JS
    assert "sleeping" in README


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_the_sleep_time_is_written_in_the_pages_zone_never_utc():
    """static/shared.js `sleptAt`: the marker's ISO-Z time in the zone api/config told (KST, say), the zone's label after it, and "" for a word that is no time."""
    shared = (STATIC / "shared.js").read_text()
    zone_js = shared[shared.index("const zone = {"):shared.index('// "5 min ago" for a time t (epoch ms)')]
    body = """
const out = {};
applyZone({ timezone: "Asia/Seoul", tzLabel: "KST", tzOffsetMin: 540 });
out.kst = sleptAt("2026-11-22T06:10:00Z");
applyZone({ timezone: "Asia/Dubai", tzLabel: "+04", tzOffsetMin: 240 });
out.dubai = sleptAt("2026-11-22T06:10:00Z");
out.bad = sleptAt("not a time");
out.empty = sleptAt("");
console.log(JSON.stringify(out));
"""
    script = prelude("en") + "\n" + zone_js + "\n" + body
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "TZ": "America/Los_Angeles"}
    out = json.loads(subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, check=True, timeout=30, env=env).stdout)
    assert "15:10" in out["kst"] and out["kst"].endswith("KST") and "Sun" in out["kst"] and "Nov 22" in out["kst"], out
    assert "10:10" in out["dubai"] and out["dubai"].endswith("+04"), out
    assert out["bad"] == "" and out["empty"] == ""


@pytest.fixture
def slept_shown(slept):
    """The same, with the side panel's "Show sleeping sessions" box checked (it is off by default, and then the list leaves a sleeper out: test_hide_sleeping.py)."""
    req = urllib.request.Request(slept["url"] + "/api/prefs", data=json.dumps({"showSleeping": True}).encode(), method="PUT",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        assert r.status == 200
    return slept


def test_the_session_list_marks_a_sleeper_sleeping_and_a_live_session_not(slept_shown, advanced, browser):
    """v3's list of every session is the Session list (#list, Advanced): a sleeper's row has the hollow dot and its muted class, a live one neither."""
    slept = slept_shown
    open_page(browser, slept, "#list")
    assert wait_for(browser, LIST_ROW % json.dumps(NAME) + " !== null")
    row = browser.evaluate(LIST_ROW % json.dumps(NAME))
    assert "sleeping" in row["dot"].split() and row["asleep"] is True, row
    live = browser.evaluate(LIST_ROW % json.dumps(slept["name"]))
    assert "sleeping" not in live["dot"].split() and live["asleep"] is False, live


@pytest.mark.old_page  # fails on v3: its Session list rows carry no "sleeping" word and no "asleep since" tip (the time is in the sleeper's own band)
def test_the_sidebar_says_sleeping_and_since_when_on_a_sleeper_row(slept_shown, browser):
    slept = slept_shown
    open_page(browser, slept, ready=LIST_READY)
    assert wait_for(browser, SIDEBAR_ROW % json.dumps(NAME) + " !== null")
    row = browser.evaluate(SIDEBAR_ROW % json.dumps(NAME))
    assert row["tag"] == "sleeping"
    assert re.search(r"asleep since .*\+04", row["title"]), row["title"]             # the page's zone (Dubai in the tests), never UTC or the box's
    assert "10:10" in row["title"]                                                   # 06:10Z is 10:10 at +04
    live = browser.evaluate(SIDEBAR_ROW % json.dumps(slept["name"]))
    assert "sleeping" not in live["dot"].split() and live["tag"] == ""


def test_the_overview_row_says_sleeping_and_no_time(slept, advanced, browser):
    """The Agents row says only "sleeping" (the time it went to sleep is in the sleeper's own band, and a longer status would widen the table: web/tests/test_table_width.py)."""
    open_page(browser, slept, "#sessions")
    assert wait_for(browser, "[...document.querySelectorAll('#sp-table tr')].some(r => /sleeping/.test(r.textContent))", 15.0)
    cells = browser.evaluate("[...document.querySelectorAll('#sp-table tr')].find(r => /sleeping/.test(r.textContent)).children.length && "
                             "[...[...document.querySelectorAll('#sp-table tr')].find(r => /sleeping/.test(r.textContent)).children].map(c => c.textContent.trim())")
    assert cells[0] == NAME and cells[3] == "sleeping", cells                      # the status cell is the one word
    assert "since" not in "".join(cells) and "10:10" not in "".join(cells), cells
    assert "version unknown" not in "".join(cells), cells


def test_opening_a_sleeper_asks_nothing_and_its_wake_button_asks_once_and_follows_it(slept_shown, wake, browser):
    slept = slept_shown
    wake.mode("queued")
    wake.op("queued")
    open_page(browser, slept)
    assert wait_for(browser, "state.byName.has(%s)" % json.dumps(NAME))
    browser.evaluate("selectSession(%s, { force: true })" % json.dumps(NAME))
    assert wait_for(browser, "document.querySelector('#sleep-band .wake-btn') !== null", 15.0)
    time.sleep(2.5)                                                                   # more than one poll of the list
    assert wake.wakes() == []                                                       # opening it woke nothing
    browser.evaluate("document.querySelector('#sleep-band .wake-btn').click()")
    assert wait_for(browser, "/queued|Waking/.test(document.querySelector('#sleep-band').textContent)", 15.0)
    end = time.time() + 15                                                            # the line says "Waking" before the POST is answered
    while not wake.wakes() and time.time() < end:
        time.sleep(0.1)
    assert [a[:4] for a in wake.wakes()] == [["op", "wake", "--only", NAME]]         # asked once, however many polls
    time.sleep(2.5)                                                                   # more than one poll of the list and of the operation
    assert len(wake.wakes()) == 1
    # a wake that fails shows its words and a button to try again
    wake.op("stuck", "pane gone")
    assert wait_for(browser, "document.querySelector('#sleep-band .wake-btn') !== null && document.querySelector('#sleep-band').classList.contains('failed')", 20.0)
    assert "pane gone" in browser.evaluate("document.querySelector('#sleep-band').textContent")
    # the session is awake: its marker is gone, the next list drops the sleeping entry and the page stops following
    wake.wake_up()
    browser.evaluate("loadSessions()")
    assert wait_for(browser, "!waking.has(%s)" % json.dumps(NAME), 20.0)


def test_a_queued_wake_draws_no_stray_text_in_the_sleep_band(slept_shown, browser):
    """While a wake is queued or waking, the band has no Wake button, and the button's empty slot must not print the text "null"."""
    slept = slept_shown
    open_page(browser, slept)
    assert wait_for(browser, "state.byName.has(%s)" % json.dumps(NAME))
    browser.evaluate("selectSession(%s, { force: true })" % json.dumps(NAME))
    assert wait_for(browser, "document.querySelector('#sleep-band .wake-btn') !== null", 15.0)
    out = browser.evaluate(
        "(() => { waking.set(%s, { state: 'queued', op: '', error: '', since: Date.now() });"
        " paintSleeping(state.byName.get(%s));"
        " const band = document.querySelector('#sleep-band');"
        " return { text: band.textContent, stray: [...band.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim() !== '').map(n => n.textContent),"
        " button: band.querySelectorAll('.wake-btn').length, line: band.querySelector('.wake-line') ? band.querySelector('.wake-line').textContent : null }; })()"
        % (json.dumps(NAME), json.dumps(NAME)))
    assert "null" not in out["text"], out
    assert out["stray"] == [], out
    assert out["button"] == 0, out
    assert out["line"], out

