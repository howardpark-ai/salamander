"""The /v3 page's advanced gate (v3-advanced.js), what needs no browser (the browser's side is test_v3_advanced_ui.py).

What is held:
  - the gate is ONE table (GATE, between the `gate-table` markers): this file runs it under node and reads what it says for every view and every state of the
    switch; the rows name pieces of the page that exist; no style sheet hides what the table takes out (absent is not in the page, not hidden);
  - the script is in the page at /v3 only, after the choice script and before app.js; the old page has no trace of it and no new line;
  - app.js asks the gate in its own router and reads no v3 mark of its own for it (the one `dataset.ui` read stays one);
  - the Search request: the server's `scope` field (`all`: every agent a box can name; `front`: front agents only; none: what an absent box has always
    meant), and the page's box: on /v3 the background agents' box starts ticked, on the old page it does not;
  - every word the script and the table name is in both tables, and the Korean file is still ASCII.

What a wrong answer costs: a fleet page a daily reader can still open, an element left in the page that the daily look says is not there, or a change to the
old page the owner uses every day. All names are invented."""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from sala_web import app as A
from sala_web import search as SR
from test_i18n import EN, KO
from test_search import tree  # noqa: F401  (the fixture api builds on)
from test_search_api import api  # noqa: F401  (the fixture: a small tree of fake transcripts behind the real app)
from helpers_v3_shell import NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

ADV_JS = A.STATIC / "v3-advanced.js"
APP_JS = A.STATIC / "app.js"
SEARCH_JS = A.STATIC / "search.js"
HTML = A.STATIC / "index.html"


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def table_program(body: str) -> str:
    src = ADV_JS.read_text()
    m = re.search(r"// <gate-table>[^\n]*\n([\s\S]*?)// </gate-table>", src)
    assert m, "the marked block is gone"
    return m.group(1) + "\n" + body


def run(body: str):
    out = subprocess.run([NODE, "-e", table_program(body)], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


VIEWS = ["#sessions", "#s=ada", "#s=a%2Fb", "#machines", "#usage", "#lane=api", "#new", "#side=item%2338", "#search?q=x", "#harness", "#sessions-x"]


@needs_node
def test_the_table_says_which_views_close_with_the_switch_off_and_which_with_it_on():
    got = run("const r = {}; for (const v of %s) r[v] = [false, true, undefined, 'yes'].map((on) => { const c = closed(v, on); return c && c.name; }); console.log(JSON.stringify(r));" % json.dumps(VIEWS))
    off = lambda v: got[v][0]  # noqa: E731
    on = lambda v: got[v][1]  # noqa: E731
    for v, name in (("#machines", "machines-view"), ("#usage", "usage-view"), ("#lane=api", "lane-view"), ("#new", "new-view"), ("#side=item%2338", "side-view")):
        assert off(v) == name and on(v) is None, (v, got[v])   # with no owner given (any other account) the usage analysis closes like the rest
    for v in ("#sessions", "#s=ada", "#s=a%2Fb", "#search?q=x", "#harness", "#sessions-x"):
        assert off(v) is None and on(v) is None, (v, got[v])
    # only a switch that is exactly on shows a row: a missing or odd value is the daily look
    for v in ("#machines", "#usage", "#lane=api", "#new"):
        assert got[v][2] and got[v][3], (v, got[v])


@needs_node
def test_the_usage_analysis_is_the_one_piece_the_owner_keeps_with_advanced_off():
    rows = {r["name"]: r for r in run("console.log(JSON.stringify(GATE));")}
    assert {n for n, r in rows.items() if r["when"] == "owner"} == {"usage-reload", "usage-panel", "usage-view", "usage-row", "overview-view",
                                                                        "lane-cards"}   # the lane cards are an admin's, on or off as before
    assert {n for n, r in rows.items() if r["when"] == "agents"} == {"agents-row", "agents-view"}
    for n in ("machines-row", "machines-reload", "agents-table", "machines-panel"):
        assert rows[n]["when"] == "advanced", n
    # (on, owner) -> is the row shown
    got = run("const r = {}; for (const row of GATE) r[row.name] = [[false, true], [true, true], [false, false], [true, false], [false, 'yes'], [undefined, undefined]].map(([on, o]) => shown(row, on, o)); console.log(JSON.stringify(r));")
    want = {"owner": [True, True, False, True, False, False], "agents": [False, True, True, True, True, True],
            "advanced": [False, True, False, True, False, False]}
    for n, row in rows.items():
        assert got[n] == want[row["when"]], (n, got[n])
    # the views: the usage address opens for the owner with Advanced off, the other fleet views do not
    u = run("const r = {}; for (const v of ['#usage', '#machines', '#lane=api']) r[v] = [[false, true], [false, false]].map(([on, o]) => { const c = closed(v, on, o); return c && c.name; }); console.log(JSON.stringify(r));")
    assert u == {"#usage": [None, "usage-view"], "#machines": ["machines-view", "machines-view"], "#lane=api": ["lane-view", "lane-view"]}, u


@needs_node
def test_the_overview_and_the_agents_page_send_on_who_has_nothing_there():
    # (on, owner, admin) -> where each of the two addresses goes; None: it is drawn
    got = run("const r = {}; for (const v of ['#overview', '#sessions'])"
              " r[v] = [[false, true, true], [true, true, true], [false, false, true], [true, true, false], [false, true, false]]"
              ".map((a) => { const c = closed(v, ...a); return c && c.to; }); console.log(JSON.stringify(r));")
    assert got == {"#overview": [None, None, "#sessions", "#sessions", "#sessions"],
                   "#sessions": ["#overview", None, None, None, None]}, got


@needs_node
def test_the_table_is_data_names_are_one_each_and_every_row_has_a_kind_and_a_state():
    rows = run("console.log(JSON.stringify(GATE));")
    names = [r["name"] for r in rows]
    assert len(names) == len(set(names)) and len(rows) >= 15, names
    for r in rows:
        assert r["kind"] in ("element", "view") and r["when"] in ("advanced", "owner", "agents", "never") and r["at"], r
    assert {r["name"] for r in rows if r["kind"] == "view"} >= {"machines-view", "usage-view", "lane-view", "new-view", "side-view"}
    assert {r["name"] for r in rows if r["kind"] == "element"} >= {"terminal-tab", "session-facts", "agents-table", "agents-row",
                                                                        "machines-row", "machines-panel", "usage-panel"}


@needs_node
def test_every_element_row_names_a_piece_the_page_or_the_menus_script_makes():
    rows = run("console.log(JSON.stringify(GATE));")
    pool = HTML.read_text() + (A.STATIC / "v3-menu.js").read_text() + (A.STATIC / "v3-rail.js").read_text() + ADV_JS.read_text()
    for r in (r for r in rows if r["kind"] == "element"):
        for sel in (r["at"], r.get("into")):
            if not sel:
                continue
            token = re.findall(r"[#.]([A-Za-z0-9_-]+)", sel)[-1]
            assert token in pool, (r["name"], sel)


def test_no_style_sheet_hides_what_the_table_takes_out():
    for name in ("v3-bar.css", "v3-menu.css", "v3.css", "v3-rail.css"):
        css = re.sub(r"/\*.*?\*/", "", (A.STATIC / name).read_text(), flags=re.S)
        for sel in ("#menu-session", "#menu-view .tabs", "#ov-agents", "#ov-machines", "#ov-usage"):
            hits = [m for m in re.findall(r"([^{}]+)\{([^{}]*)\}", css) if sel in m[0] and re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|height\s*:\s*0", m[1])]
            assert not hits, (name, sel, hits)


def test_the_script_is_in_the_page_at_v3_only_after_the_choice_script_and_before_app_js(client):
    page = client.get("/v3").text
    assert page.index("static/v3-choice.js") < page.index("static/v3-advanced.js") < page.index("static/app.js")
    assert client.get("/static/v3-advanced.js").status_code == 200


@needs_node
def test_the_script_passes_node_check_and_loads_nothing_before_it_is_asked_and_changes_no_prefs():
    subprocess.run([NODE, "--check", str(ADV_JS)], check=True, capture_output=True)
    src = re.sub(r"/\*.*?\*/", "", ADV_JS.read_text(), flags=re.S)
    assert "cloneNode" not in src, "an element is moved and put back, never cloned"
    assert not re.search(r"\.hidden\s*=\s*(?!false)|style\.display|classList\.add\(.hidden", src.replace("line.hidden = false", "")), "nothing is hidden by a style"
    assert "savePrefs(" not in src and "api/prefs" not in src, "the switch is the menu's; the gate only follows it"


def test_app_js_asks_the_gate_in_route_and_reads_no_v3_mark_for_it():
    src = APP_JS.read_text()
    body = src[src.index("function route()"):]
    body = body[:body.index("\n}\n")]
    assert "SalaV3Advanced.route(" in body and "navWrite(" in body, "route asks the gate first and writes the address it answers over the one it was given"
    assert len(re.findall(r"dataset\.ui", src)) == 1, "app.js reads the page's v3 mark in one place only"


def test_sessions_js_hands_the_rows_it_loaded_to_the_fleet_line_and_asks_for_nothing_more():
    src = (A.STATIC / "sessions.js").read_text()
    assert "SalaV3Advanced.fleet(rows)" in src and "const rows = agentsShown() ? allRows() : liveSessions()" in src
    adv = re.sub(r"/\*.*?\*/", "", ADV_JS.read_text(), flags=re.S)
    assert not re.search(r"apiFetch\(|XMLHttpRequest|new EventSource", adv), "the fleet line is drawn from rows already loaded"
    assert len(re.findall(r"\bfetch\b", adv)) <= 3, "the only fetch the script touches is the search wrapper"


# ── what the gate leaves behind ───────────────────────────────────────────────
SESSIONS_JS = A.STATIC / "sessions.js"


def node_json(program: str):
    return json.loads(subprocess.run([NODE, "-e", program], check=True, capture_output=True, text=True).stdout)


@needs_node
def test_the_overview_s_note_line_is_not_drawn_when_the_agents_panel_is_out_of_the_page():
    """#sp-note sits in #ov-agents, which the gate takes out with Advanced off: load() must still reach render() and laneRender() (the fleet line, the count)."""
    src = SESSIONS_JS.read_text()
    m = re.search(r"function renderNote\(\) \{[\s\S]*?\n\}\n", src)
    assert m, "renderNote is gone"
    got = node_json(
        "const tl = (k) => k; const sp = { note: { key: 'ov.err.roles', vars: {} } };\n"
        "const document = { getElementById: (id) => null };\n"
        + m.group(0) + "\nlet err = null; try { renderNote(); } catch (e) { err = String(e); } console.log(JSON.stringify({ err }));")
    assert got == {"err": None}, got
    got = node_json(
        "const tl = (k) => 'text:' + k; const sp = { note: { key: 'ov.err.roles', vars: {}, bad: true } };\n"
        "const n = { className: '', textContent: '' }; const document = { getElementById: (id) => id === 'sp-note' ? n : null };\n"
        + m.group(0) + "\nrenderNote(); console.log(JSON.stringify(n));")
    assert got == {"className": "sp-note error", "textContent": "text:ov.err.roles"}, "with the panel in the page the line is drawn as it was"


def leave_program(body: str) -> str:
    src = ADV_JS.read_text()
    m = re.search(r"// <leave-closed>[^\n]*\n([\s\S]*?)// </leave-closed>", src)
    assert m, "the marked block is gone"
    return table_program("const calls = [];\n" + m.group(1) + "\n" + body)


@needs_node
def test_with_advanced_off_a_shown_terminal_tab_returns_to_the_chat_and_with_it_on_it_stays():
    prog = ("const state = { tab: 'terminal' }; const shell = { open: false }; const setTab = (t) => { calls.push(['tab', t]); state.tab = t; }; const setShell = () => {};\n"
            "const r = {}; for (const on of [false, true]) { calls.length = 0; state.tab = 'terminal'; leaveClosed(on); r[on] = [state.tab, calls.length]; }\n"
            "state.tab = 'chat'; calls.length = 0; leaveClosed(false); r.chat = calls.length; console.log(JSON.stringify(r));")
    got = node_json(leave_program(prog))
    assert got == {"false": ["chat", 1], "true": ["terminal", 0], "chat": 0}, got


@needs_node
def test_with_advanced_off_an_open_shell_drawer_is_left_alone_the_shell_is_not_gated():
    prog = ("const state = { tab: 'chat' }; const shell = { open: true }; const setTab = () => {};\n"
            "const setShell = (open, remember) => { calls.push([open, remember]); shell.open = open; };\n"
            "leaveClosed(false); console.log(JSON.stringify({ open: shell.open, calls }));")
    got = node_json(leave_program(prog))
    assert got == {"open": True, "calls": []}, got


@needs_node
def test_no_gate_row_names_the_shell_button_or_its_drawer():
    names = " ".join(r["name"] for r in run("console.log(JSON.stringify(GATE));"))
    assert "shell" not in names, names
    src = re.sub(r"/\*.*?\*/", "", ADV_JS.read_text(), flags=re.S)
    assert "#shell-btn" not in src and "#shell-drawer" not in src and "v3-shell-row" not in src


def test_the_gate_leaves_a_closed_tab_from_sync_while_its_buttons_are_still_in_the_page():
    src = ADV_JS.read_text()
    sync = src[src.index("function sync()"):src.index("// the address a closed view")]
    assert sync.index("leaveClosed(now)") < sync.index("for (const row of GATE)"), "the tab closes before it is taken out"
    assert sync.index("leaveClosed(now)") > sync.index("applied = now;")
    assert sync.index("leaveClosed(now)") < sync.index("if (first) return;"), "also on the first draw"


# ── the Search scope ──────────────────────────────────────────────────────────
def test_the_scope_names_the_agent_boxes_a_request_leaves_out():
    for cat in SR.AGENT_CATS:
        assert SR.agent_default("all", cat) is True and SR.agent_default(None, cat) is True and SR.agent_default("odd", cat) is True, cat
        assert SR.agent_default("front", cat) is (cat == "front"), cat


def test_a_search_with_scope_all_holds_the_background_agents_and_the_old_default_is_unchanged(api):  # noqa: F811
    client, _ = api
    ids = lambda **p: {x["uuid"] for x in client.get("/api/search", params={"q": "needle", **p}).json()["results"]}  # noqa: E731
    assert ids(scope="all") == {"m", "b", "s", "old"}
    assert ids() == {"m", "b", "s", "old"}, "no scope: what an absent box has always meant"
    assert ids(scope="front") == {"m", "old"}
    assert ids(scope="front", back="1") == {"m", "b", "old"}, "an explicit box wins over the scope"
    assert ids(scope="all", back="0") == {"m", "s", "old"}


def test_the_page_s_box_ticks_the_background_agents_on_v3_only():
    src = SEARCH_JS.read_text()
    m = re.search(r"const DEFAULT_ON = new Set\(([^\n]*)\);", src)
    assert m and 'dataset.ui === "v3" ? ["front", "back", "messages"] : ["front", "messages"]' in m.group(1), m and m.group(1)
    assert 'const DEFAULT_ON' in src and src.count("dataset.ui") == 1


# ── the words ─────────────────────────────────────────────────────────────────
def test_every_word_the_script_names_is_in_both_tables_and_the_korean_is_escaped():
    src = ADV_JS.read_text()
    keys = {"v3.fleet.normal", "v3.fleet.blocked"}
    for k in keys:
        assert f'"{k}"' in src, k
        assert (k in EN or f"{k}.other" in EN) and (k in KO or f"{k}.other" in KO), k
    assert EN["v3.fleet.blocked.one"] != EN["v3.fleet.blocked.other"] and "{n}" in EN["v3.fleet.blocked.one"] and "{n}" in KO["v3.fleet.blocked.other"]
    for k in ("v3.fleet.normal",):
        assert EN[k].strip() and KO[k].strip() and EN[k] != KO[k], k
    assert re.search(r"[^\x00-\x7f]", (A.STATIC / "i18n-ko.js").read_text()) is None
