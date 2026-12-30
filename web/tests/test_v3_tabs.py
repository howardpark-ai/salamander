"""The phone's tab bar (static/v3-rail.js, v3-rail.css), the part that needs no browser (test_v3_tabs_ui.py holds the rest). The address is invented.

Held:
  - the script builds #v3-tabs in the main column with a Chat tab, an Overview tab and a Jobs tab (only for an account that has the Jobs row) that take the
    Screens' own addresses, and a Board tab only when the page has the Board link (#v3-board), with that link's address; none for Pages;
  - the open tab is marked with aria-current, for Chat, Overview and Jobs and never for the Board (another page);
  - the bar is not drawn by its base rule and is drawn (flex) only inside the 760 px phone rule; the hiding of the
    drawer's Chat and Overview entries is in that rule too (the bar has no search icon any more); the bar is out of the flow of nothing (it is in the column: no fixed position), keeps the
    home indicator's room, and is not drawn while the composer has the focus;
  - the bar's label, the three tab words and the search word are in both string tables, the Korean as escapes;
  - the rules stay on the scale (test_look_scale.py holds the weights and the grid) and v3-bar.css, which may hold no at-rule, got none.

What a wrong answer costs: a phone with no way to the Overview, a bar over the composer while typing, a Board tab that goes nowhere."""

from __future__ import annotations

import re

import pytest

from sala_web import app as A
from test_i18n import EN, KO
from helpers_v3_shell import app_client, visits  # noqa: F401  (visits: the autouse fixture that keeps visits off this box)

RAIL_JS = A.STATIC / "v3-rail.js"
RAIL_CSS = A.STATIC / "v3-rail.css"
BOARD = "https://board.example.test"


def code(path) -> str:
    return re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)


def phone_rule(css: str) -> str:
    """The text inside the `@media (max-width: 760px)` block that holds the tab bar."""
    for m in re.finditer(r"@media \(max-width: 760px\) \{", css):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
        block = css[m.end():i - 1]
        if "#v3-tabs" in block:
            return block
    raise AssertionError("no 760 px rule holds the tab bar")


def test_the_script_builds_the_bar_in_the_main_column_with_the_screens_addresses():
    js = code(RAIL_JS)
    assert 'id: "v3-tabs"' in js and '$("#main")' in js and "mainCol.append(tabs)" in js
    assert re.search(r'tabOf\("ui\.hdr\.chat", "chat", L\.chat\.getAttribute\("href"\)\)', js)
    assert re.search(r'L\.overview \? tabOf\("common\.overview", "overview", L\.overview\.getAttribute\("href"\)\)'
                     r' : tabOf\("ui\.ov\.agents", "agents", L\.agents\.getAttribute\("href"\)\)', js), \
        "an account with no Overview has the Agents tab in its place"
    assert 'tabChat.setAttribute("href", chatHref)' in js, "Chat follows the chat session's own view like the Screens' entry"


def test_the_board_tab_has_the_bars_link_address_and_exists_only_with_that_link():
    js = code(RAIL_JS)
    assert re.search(r'if \(boardLink && boardLink\.getAttribute\("href"\)\) tabs\.append\(tabOf\("v3\.bar\.board", "board", inShell\(boardLink\.getAttribute\("href"\)\)\)\)', js)
    assert 'const boardLink = $("#v3-board")' in js, "no address of its own: the tab reads the server's Board link"
    assert not re.search(r"https?://", js)


def test_the_jobs_page_has_its_own_tab_between_overview_and_the_board_and_pages_have_none():
    js = code(RAIL_JS)
    tabs = re.findall(r"tabOf\(\"([^\"]+)\"", js)
    assert tabs == ["ui.hdr.chat", "common.overview", "ui.ov.agents", "jobs.tab", "v3.bar.board"], tabs
    assert re.search(r'tabOf\("jobs\.tab", "jobs", L\.jobs\.getAttribute\("href"\)\)', js), "the Jobs row's own address"
    assert re.search(r"L\.jobs \?", js), "an account with no Jobs row has no Jobs tab"
    assert js.index('tabOf("common.overview"') < js.index('tabOf("jobs.tab"') < js.index('tabOf("v3.bar.board"'), "Chat, Overview, Jobs, Board"
    assert not re.search(r"tabOf\([^)]*(pages|schedules)", js, flags=re.I)


def test_the_open_tab_is_marked_for_chat_overview_and_jobs_and_the_board_only_while_its_page_is_in_the_shell():
    js = code(RAIL_JS)
    assert re.search(r'for \(const a of \[tabChat, tabOvw, tabJobs\]\.filter\(Boolean\)\) \{ if \(a\.id === "v3-tab-" \+ on\) a\.setAttribute\("aria-current", "page"\)', js)
    assert 'if (here.startsWith("#board=") && !atRunners) tabBoard.setAttribute("aria-current", "page")' in js, "marked only for the board's page shown in the shell's frame, never for a board on another origin; the runners page marks its own entry"


def test_the_bar_is_drawn_in_the_phone_rule_only():
    css = code(RAIL_CSS)
    phone = phone_rule(css)
    outside = css.replace(phone, "")
    assert re.search(r'#v3-tabs \{ display: none; \}', outside)
    assert not re.search(r"#v3-tabs[^{]*\{[^}]*display:\s*flex", outside)
    assert re.search(r'#v3-tabs \{[^}]*display: flex', phone)
    assert "v3-bar-search" not in css and "v3-bar-search" not in RAIL_JS.read_text(), "the bar has no search icon: the drawer's box is the way to Search"
    for kept in ("#sidebar #v3-go-chat", "#sidebar #v3-go-overview", "#sidebar #v3-screens"):
        assert kept not in phone, f"the drawer holds both groups whole: {kept} is not taken out"


def test_the_bar_is_in_the_columns_flow_keeps_the_home_indicator_and_hides_with_the_soft_keyboard_up():
    phone = phone_rule(code(RAIL_CSS))
    rule = re.search(r'#v3-tabs \{([^}]*)\}', phone).group(1)
    assert not re.search(r"position:\s*(fixed|absolute|sticky)", rule)
    assert "env(safe-area-inset-bottom)" in rule
    assert re.search(r'html\[data-ui="v3"\]\.kbd-shown #v3-tabs \{ display: none; \}', phone)
    assert "focus-within" not in phone, "the editor's focus alone does not hide the bar: Back closes the keyboard and leaves the focus"
    assert re.search(r"\.v3-tab \{[^}]*min-height: 48px", phone), "a tap target of 48 px, Android's least (iOS's is 44)"


def test_the_open_tab_is_drawn_apart_without_colour_alone():
    phone = phone_rule(code(RAIL_CSS))
    active = re.search(r'\.v3-tab\[aria-current="page"\] \{([^}]*)\}', phone).group(1)
    assert "font-weight: 600" in active and "background" in active


def test_the_bar_is_in_no_at_rule_of_the_bar_sheet():
    assert "@" not in code(A.STATIC / "v3-bar.css")


@pytest.mark.parametrize("key", ["v3.rail.tabs", "ui.hdr.chat", "common.overview", "jobs.tab", "v3.bar.board", "common.search"])
def test_every_word_is_in_both_tables_and_the_korean_is_escaped(key):
    assert EN[key].strip() and KO[key].strip() and EN[key] != KO[key]
    assert re.search(r"[^\x00-\x7f]", (A.STATIC / "i18n-ko.js").read_text()) is None


def test_the_page_has_the_board_link_the_tab_reads_only_when_the_address_is_set(tmp_path, monkeypatch):
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-config"))
    monkeypatch.delenv("SALA_BOARD_URL", raising=False)
    client = app_client(tmp_path)
    assert 'id="v3-board"' not in client.get("/").text
    monkeypatch.setenv("SALA_BOARD_URL", BOARD)
    assert f'<a id="v3-board" class="v3-board" href="{BOARD}"' in client.get("/").text
