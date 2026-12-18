"""The sidebar's one account row and its one popup (static/v3-menu.js, v3-menu.css, v3-advanced.js, v3.css), the part that needs no browser
(test_v3_account_row_ui.py holds the rest).

Held, in the sources as they are:
  - the sidebar's foot holds ONE account row (#v3-acc-row) and the popup it opens (#v3-acc-pop) is one element, in the body; the theme button, the language switch, the
    Notifications switch, the Advanced switch, the display name and the account links are rows of that popup, so the foot has no separate View or Settings or Account
    section of its own and the page has no second place that draws one of them;
  - the popup closes on a press outside it and on Escape, and the row says it has a popup (aria-haspopup, aria-expanded);
  - the Fleet tools group is a section of the foot, above the row, not one placed after a popup section;
  - the version lines and the app's update row (v3.js) stay in the foot, outside the popup, ordered above the row;
  - the row's name is in both word tables, the Korean written as escapes.

What a wrong answer costs: a control back in two places (the page's old state), or a version line that vanishes with the popup."""

from __future__ import annotations

import re

from sala_web import app as A
from test_i18n import EN, KO

MENU_JS = (A.STATIC / "v3-menu.js").read_text(encoding="utf-8")
ADV_JS = (A.STATIC / "v3-advanced.js").read_text(encoding="utf-8")
V3_JS = (A.STATIC / "v3.js").read_text(encoding="utf-8")
V3_CSS = (A.STATIC / "v3.css").read_text(encoding="utf-8")
MENU_CSS = (A.STATIC / "v3-menu.css").read_text(encoding="utf-8")


def code(src: str) -> str:
    """The script without its comments, so a word in a comment is never taken for code."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", src)


MENU_CODE = code(MENU_JS)


def test_one_account_row_and_one_popup_are_built():
    assert len(re.findall(r'id:\s*"v3-acc-row"', MENU_CODE)) == 1
    assert len(re.findall(r'id:\s*"v3-acc-pop"', MENU_CODE)) == 1
    assert 'document.body.append(pop, tip)' in MENU_CODE   # the popup is in the body: the sidebar clips what is inside it


def test_the_foot_holds_the_row_and_none_of_the_old_separate_sections():
    # what the foot used to be given one by one is now in the popup
    assert "foot.append(row)" in MENU_CODE
    for old in ("foot.append(sAccount", "foot.append(sView", "foot.append(sSettings", "foot.append(sAdvanced", "const sView", 'section("view"'):
        assert old not in MENU_CODE, old
    assert "pop.append(sAccount)" in MENU_CODE and "pop.append(sSettings)" in MENU_CODE and "pop.append(sAdvanced)" in MENU_CODE and "pop.append(sOut)" in MENU_CODE
    # the controls themselves are drawn once, in the popup's sections: theme and language in Settings, sign out in its own, the switch after Settings
    assert MENU_CODE.count("themeRow") == 2 and "themeRow, colorRow" in MENU_CODE
    assert 'section("signout", null, accOut)' in MENU_CODE
    assert 'section("account", null, accId, accName, accNone, accSwitch)' in MENU_CODE
    # the circle with the letter is the row's, not a row of the account section
    assert "accId.append(accMail)" in MENU_CODE and "accDot, rowLabel, chev" in MENU_CODE


def test_the_popup_opens_on_the_row_and_closes_outside_and_on_escape():
    assert '"aria-haspopup": "dialog"' in MENU_CODE and '"aria-expanded": "false"' in MENU_CODE
    assert 'row.addEventListener("click", () => (pop.hidden ? openPop() : closePop()))' in MENU_CODE
    assert re.search(r'document\.addEventListener\("click", \(e\) => \{ if \(!pop\.hidden && !pop\.contains\(e\.target\) && !row\.contains\(e\.target\)[^\n]*closePop\(\); \}, true\);', MENU_CODE)
    esc = MENU_CODE[MENU_CODE.index('document.addEventListener("keydown", (e) => {\n    if (e.key !== "Escape" || e.isComposing || pop.hidden'):]
    assert "closePop(true)" in esc.split("window.addEventListener")[0]
    # it opens upward from the row (or from the version lines above it), and from the folded rail's avatar to the right of the rail
    assert "vh - top" in MENU_CODE and "pop.style.bottom" in MENU_CODE
    assert "r.right + 8" in MENU_CODE and 'getAttribute("data-v3-side") === "folded"' in MENU_CODE


def test_focus_leaving_the_popup_and_the_row_closes_it_and_returns_to_the_row():
    assert 'pop.addEventListener("focusout", leaves)' in MENU_CODE and 'row.addEventListener("focusout", leaves)' in MENU_CODE
    line = next(l for l in MENU_CODE.splitlines() if "const leaves" in l)
    # only a focus that lands outside the popup, the row and the tip counts; a null target (the window losing focus) leaves it as it is
    assert "e.relatedTarget" in line and "to &&" in line
    for inside in ("pop.contains(to)", "row.contains(to)", "tip.contains(to)"):
        assert "!" + inside in line, inside
    assert "closePop(true)" in line


def test_the_old_foot_rules_for_the_moved_controls_are_gone():
    for old in ("#sidebar .v3-side-foot .v3-acc-dot", "#sidebar .v3-side-foot .v3-acc-id {", "#sidebar .v3-side-foot .v3-color"):
        assert old not in MENU_CSS, old
    assert "#v3-acc-pop" in MENU_CSS and ".v3-acc-row" in MENU_CSS
    # the popup carries every rule the moved controls had under the menu and the sidebar
    for ctl in (".v3-theme-btn", ".v3-lang .side-lang", ".v3-switch", ".v3-tip-btn", ".v3-acc-name-btn"):
        assert re.search(r"is\(#top-tools, #sidebar, #v3-acc-pop[^)]*\) " + re.escape(ctl), MENU_CSS), ctl


def test_the_fleet_tools_are_a_section_of_the_foot_above_the_row():
    assert 'foot.prepend(el("section", { class: "menu-sec v3-sec", id: "v3-sec-fleet"' in ADV_JS
    assert "after.after(" not in ADV_JS


def test_the_version_lines_and_the_update_row_stay_in_the_foot_outside_the_popup():
    assert "v3-acc-pop" not in code(V3_JS)
    assert V3_JS.count('getElementById("v3-side-foot")') >= 3
    order = lambda css, sel: int(re.search(re.escape(sel) + r"\s*\{[^}]*?order:\s*(\d+)", css).group(1))
    row = order(MENU_CSS, ".v3-acc-row")
    assert order(V3_CSS, ".v3-version") < row and order(V3_CSS, ".v3-version.v3-app-version") > order(V3_CSS, ".v3-version")
    assert order(V3_CSS, ".v3-version.v3-app-version") < row   # the version lines are above the account row, the app's version under the sala version
    assert order(V3_CSS, ".v3-app-update") < order(V3_CSS, ".v3-version")   # and the app's update row above them


def test_the_rows_name_is_in_both_tables_and_the_korean_is_escaped():
    assert EN["v3.menu.accountRow"] and KO["v3.menu.accountRow"]
    raw = (A.STATIC / "i18n-ko.js").read_text(encoding="utf-8")
    line = next(l for l in raw.splitlines() if '"v3.menu.accountRow"' in l)
    assert "\\u" in line and line.isascii()   # the Korean is written as escapes: the line holds no character outside ASCII
