"""The /v3 page's rail (static/v3-rail.js, v3-rail.css), the part that needs no browser (test_v3_rail_ui.py holds the rest). Names are invented.

Held:
  - the model of the rail, run under node from the marked block of the script: the front agent is the chat session's row and comes first, the other
    sessions follow in the order the list has them, a session is never in both, no chat session means no front row and every session is an other,
    and the advanced look (`other`) holds only with the switch on and a session open that is not the front agent;
  - the page at /v3 loads the script after the menu's and before app.js and the sheet after the menu's, the page at `/` loads neither, both files
    are served, and the page's sidebar markup is the old page's (the rail is drawn into it by script);
  - every rule of the sheet sits under html[data-ui="v3"], the media queries' too; the sheet sets the colours of what is new for the light and the
    dark scheme and for a choice made in the menu; nothing is drawn by a hover alone for the tooltip;
  - `node --check` passes; the script binds no hover or focus listener, has no drag handle, no fork and no grouping by project;
  - app.js hands the drawing to the rail on /v3 and draws the old list as it did on `/` (the guard is one line, before the old list is touched);
  - every word the script names is in both tables, the Korean written as escapes.

What a wrong answer costs: a rail that puts a session twice or none, a style that changes the page the owner uses every day."""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from sala_web import app as A
from test_i18n import EN, KO
from helpers_v3_shell import NODE, app_client, needs_node, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

RAIL_JS = A.STATIC / "v3-rail.js"
RAIL_CSS = A.STATIC / "v3-rail.css"
APP_JS = A.STATIC / "app.js"


@pytest.fixture
def client(tmp_path):
    return app_client(tmp_path)


def run_model(sessions, chat, selected, on, shown=None):
    """railModel(...) from the script's marked block, run in node; its answer as JSON (rows by name)."""
    src = RAIL_JS.read_text()
    m = re.search(r"// <rail-words>[^\n]*\n([\s\S]*?)// </rail-words>", src)
    assert m, "the marked block is gone"
    prog = (m.group(1) + "\nconst a = JSON.parse(process.argv[1]);\n"
            "const m = railModel(a.sessions, a.chat, a.selected, a.on, a.shown);\n"
            "console.log(JSON.stringify({ on: m.on, front: m.front && m.front.name, frontName: m.frontName, others: m.others.map((s) => s.name), other: m.other }));\n")
    out = subprocess.run([NODE, "-e", prog, json.dumps({"sessions": sessions, "chat": chat, "selected": selected, "on": on, "shown": shown})],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


FLEET = [{"name": n} for n in ("peer-1", "front-1", "peer-2", "peer-3")]
CHAT = {"configured": True, "session": "front-1", "name": "Ada"}


@needs_node
def test_the_front_agent_is_first_by_its_display_name_and_the_others_keep_the_lists_order():
    m = run_model(FLEET, CHAT, "front-1", True)
    assert m["front"] == "front-1" and m["frontName"] == "Ada"
    assert m["others"] == ["peer-1", "peer-2", "peer-3"]


@needs_node
@pytest.mark.parametrize("chat", [None, {"configured": False, "session": "front-1", "name": "Ada"}, {"configured": True, "session": "gone", "name": "Ada"}],
                         ids=["no-answer", "not-configured", "not-live"])
def test_with_no_live_front_agent_every_session_is_an_other(chat):
    m = run_model(FLEET, chat, "peer-1", True)
    assert m["front"] is None and m["frontName"] == "" and m["others"] == ["peer-1", "front-1", "peer-2", "peer-3"]


@needs_node
def test_the_others_come_from_the_shown_list_and_the_front_agent_from_the_whole_one():
    shown = [{"name": "peer-3"}, {"name": "peer-1"}]   # what the old sidebar shows: peer-2 is hidden (a background or sleeping session)
    m = run_model(FLEET, CHAT, "peer-1", True, shown)
    assert m["front"] == "front-1" and m["others"] == ["peer-3", "peer-1"]
    m = run_model(FLEET, CHAT, "front-1", True, [])
    assert m["front"] == "front-1" and m["others"] == []


@needs_node
def test_a_front_agent_with_no_display_name_shows_its_own_name():
    m = run_model(FLEET, {"configured": True, "session": "front-1", "name": ""}, None, True)
    assert m["front"] == "front-1" and m["frontName"] == "front-1"


@needs_node
@pytest.mark.parametrize("selected,on,other", [("peer-2", True, True), ("front-1", True, False), (None, True, False), ("peer-2", False, False), ("front-1", False, False)],
                         ids=["other-open", "front-open", "no-view", "off-other", "off-front"])
def test_the_advanced_look_is_the_switch_on_and_a_session_that_is_not_the_front_agent_open(selected, on, other):
    m = run_model(FLEET, CHAT, selected, on)
    assert m["on"] is on and m["other"] is other


@needs_node
def test_no_session_is_in_both_the_front_row_and_the_group():
    m = run_model(FLEET, CHAT, None, True)
    assert sorted([m["front"], *m["others"]]) == sorted(s["name"] for s in FLEET)


def test_the_page_at_v3_loads_the_script_after_the_menus_and_before_app_js_and_the_old_page_loads_neither(client):
    page = client.get("/v3").text
    for a, b in (("static/v3-menu.js", "static/v3-rail.js"), ("static/v3-rail.js", "static/app.js")):
        assert page.index(a) < page.index(b), (a, b)
    assert page.index("static/v3-menu.css") < page.index("static/v3-rail.css")
    for path in ("/old/", "/old/s/x", "/old/overview"):
        old = client.get(path).text
        assert "v3-rail" not in old and "data-v3-advanced" not in old, path
    for name in ("v3-rail.js", "v3-rail.css"):
        assert client.get("/static/" + name).status_code == 200, name


def test_the_rail_is_drawn_into_the_sidebar_the_markup_holds():
    html = (A.STATIC / "index.html").read_text()
    assert html.count('<aside id="sidebar">') == 1 and 'id="v3-rail"' not in html, "the rail is made by the script, in the page's own sidebar"


def test_every_rule_of_the_sheet_sits_under_the_v3_attribute_the_media_query_s_too():
    css = re.sub(r"/\*.*?\*/", "", RAIL_CSS.read_text(), flags=re.S)
    flat = re.sub(r"@media[^{]*\{", "", css)
    flat = re.sub(r"\}\s*\}", "}", flat)
    rules = re.findall(r"([^{}]+)\{[^{}]*\}", flat)
    assert rules and "@media" not in flat and len(rules) > 30
    for selectors in rules:
        for s in selectors.split(","):
            assert s.strip().startswith('html[data-ui="v3"]'), s.strip()
    assert not [r for r in rules if "v3-rail-tip" in r and ":hover" in r], "nothing of the tooltip is drawn by a hover"


def test_the_sheet_sets_the_colours_it_adds_for_both_schemes_and_a_choice_made_in_the_menu():
    css = re.sub(r"/\*.*?\*/", "", RAIL_CSS.read_text(), flags=re.S)
    light = re.search(r'html\[data-ui="v3"\]\s*\{([^}]*)\}', css).group(1)
    dark = re.search(r'prefers-color-scheme: dark\)\s*\{\s*html\[data-ui="v3"\]:not\(\[data-theme="light"\]\)\s*\{([^}]*)\}', css).group(1)
    chosen = re.search(r'html\[data-ui="v3"\]\[data-theme="dark"\]\s*\{([^}]*)\}', css).group(1)
    names = set(re.findall(r"(--v3r-[a-z-]+):", light))
    assert len(names) >= 10
    assert names == set(re.findall(r"(--v3r-[a-z-]+):", dark)) == set(re.findall(r"(--v3r-[a-z-]+):", chosen))
    assert dark.replace(" ", "") == chosen.replace(" ", ""), "the system's dark and the chosen dark are one palette"
    used = set(re.findall(r"var\((--v3r-[a-z-]+)\)", css))
    assert used <= names, used - names


@needs_node
def test_the_script_passes_node_check_and_has_no_hover_focus_drag_fork_or_project_grouping():
    subprocess.run([NODE, "--check", str(RAIL_JS)], check=True, capture_output=True)
    src = re.sub(r"/\*.*?\*/", "", RAIL_JS.read_text(), flags=re.S)
    assert not re.search(r"mouseover|mouseenter|pointerenter|pointerover|pointerdown|\"focus\"|'focus'|focusin|draggable|dragstart|canFork|rowMenu|fork|\.group\b|scopes|showAll|unreadOnly", src)
    assert not re.search(r"\"title\"|data-i18n-title", src), "no native title: it opens on a hover"


def test_app_js_gives_the_drawing_to_the_rail_on_v3_before_it_touches_the_old_list():
    src = APP_JS.read_text()
    body = src[src.index("function renderSidebar()"):]
    body = body[:body.index("\n}\n")]
    guard = body.index("if (window.SalaV3Rail)")
    assert guard < body.index('$("#session-list")') and guard < body.index("nav.replaceChildren"), "the guard is before the old list is touched"
    assert "SalaV3Rail.paint()" in body[guard:guard + 200] and "return;" in body[guard:guard + 250]
    assert "dataset.ui" not in body, "app.js reads the page's v3 mark in one place only (test_v3_bar.py); the rail is known by its own object"


def test_every_word_the_script_names_is_in_both_tables_and_the_korean_is_escaped():
    keys = set(re.findall(r"""["']((?:v3\.rail|v3\.work|app\.unread|ui)\.[A-Za-z0-9_.]*[A-Za-z0-9_])["']""", RAIL_JS.read_text()))
    assert {"v3.rail.open", "v3.rail.others", "v3.rail.sessions", "v3.rail.tip", "v3.work.label", "app.unread.count", "ui.explain"} <= keys, keys
    for k in keys:
        assert (k in EN or f"{k}.other" in EN) and (k in KO or f"{k}.other" in KO), k
    for k in (k for k in keys if k.startswith("v3.rail.")):
        assert EN[k].strip() and KO[k].strip() and EN[k] != KO[k], k
    assert re.search(r"[^\x00-\x7f]", (A.STATIC / "i18n-ko.js").read_text()) is None


def test_the_rail_takes_its_others_from_the_pages_own_list_with_the_toggles_at_their_defaults_and_copies_no_rule():
    app = APP_JS.read_text()
    line = [l for l in app.splitlines() if l.startswith("const railSessions = ")]
    assert line and "visibleSessions({ sessions: [...state.byName.values()] }, {})" in line[0], line
    assert "p.showAll || !hiddenFromList(s)" in app and "sleepersKept(" in app[app.index("const visibleSessions"):app.index("const railSessions")]
    js = RAIL_JS.read_text()
    assert "railSessions()" in js and not re.search(r"hiddenFromList|HIDDEN_ROLES|\"slack\"|\"back\"|sleeping", re.sub(r"//[^\n]*|/\*.*?\*/", "", js, flags=re.S).replace("s.sleeping !== undefined", ""))
