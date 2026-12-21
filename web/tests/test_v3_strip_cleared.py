"""The cleared top strip and the lower tab bar of a phone, the part that needs no browser (test_v3_strip_cleared_ui.py holds the rest). Static files only.

Held:
  - the bottom bar's tabs are 48 px high (Android's least tap target, iOS's is 44), the bar is 57 CSS px (48 + two 4 px margins + the 1 px border) and 81 with a 24 px
    home-indicator inset, and the inset is counted once: the bar pads it, the composer above the bar does not;
  - the phone rule hides the strip's tabs, the Reload button and the Shell button, and has no search icon; the wide layout is not changed by it;
  - v3-rail.js builds the drawer's "On it" row, and a "Your move" row only where the bar has no Board tab; the rows open the strip's lists through chatOpenList;
  - v3-menu.js builds the popup's Shell and Reload rows; they are drawn on a phone only;
  - the new label is in both string tables, the Korean as escapes.

What a wrong answer costs: a bar taller than the platforms' own, a phone with no way to the On it list, Shell or Reload."""

from __future__ import annotations

import re

from sala_web import app as A
from test_i18n import EN, KO
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)

S = A.STATIC


def code(name: str) -> str:
    return re.sub(r"/\*.*?\*/", "", (S / name).read_text(), flags=re.S)


def phone_block(css: str) -> str:
    i = css.rindex("@media (max-width: 760px)")   # the last one: the tab bar's own block
    depth, j = 0, css.index("{", i)
    for k in range(j, len(css)):
        depth += {"{": 1, "}": -1}.get(css[k], 0)
        if depth == 0:
            return css[j + 1:k]
    raise AssertionError("no end of the phone block")


def test_the_tab_is_48_px_so_the_bar_is_57_px_and_81_with_a_24_px_inset():
    phone = phone_block(code("v3-rail.css"))
    tab = int(re.search(r"\.v3-tab \{[^}]*min-height: (\d+)px", phone).group(1))
    margin = int(re.search(r"\.v3-tab \{[^}]*margin: (\d+)px", phone).group(1))
    assert tab == 48 and tab >= 48, "Android's least tap target (iOS: 44)"
    assert tab + 2 * margin + 1 == 57
    assert tab + 2 * margin + 1 + 24 == 81


def test_the_inset_is_counted_once_the_bar_pads_it_and_the_composer_above_the_bar_does_not_while_the_keyboard_is_down():
    phone = phone_block(code("v3-rail.css"))
    assert "env(safe-area-inset-bottom)" in re.search(r"#v3-tabs \{([^}]*)\}", phone).group(1)
    rule = re.search(r'html\[data-ui="v3"\]:not\(\.kbd-shown\) #main:has\(> #v3-tabs\) #composer \{([^}]*)\}', phone)
    assert rule and "focus-within" not in rule.group(0), "the keyboard decides, not the editor's focus: after Back the bar is drawn again with the focus left"
    assert "safe-area-inset-bottom" not in rule.group(1) and "padding-bottom: calc(10px)" in rule.group(1)


def test_the_phone_rule_hides_the_strips_tabs_reload_and_shell_and_keeps_the_list_panels():
    phone = phone_block(code("v3-rail.css"))
    hide = re.search(r"([^{}]*#chat-strip-wait \.wait-tabs[^{}]*)\{ display: none; \}", phone)
    assert hide and "#menu-reload" in hide.group(1) and "#shell-btn" in hide.group(1), "the three are hidden in one rule of the phone block"
    assert ".wait[role" not in hide.group(1), "the lists are still the strip's panels"
    assert "v3-bar-search" not in code("v3-rail.css") + code("v3-bar.css") + code("v3-rail.js")


def test_on_it_is_a_count_on_the_chat_entry_and_your_move_a_row_only_without_a_board_tab():
    js = code("v3-rail.js")
    assert 'id: "v3-nav-onit"' in js and 'waitRow("v3-nav-onit"' not in js and 'id: "v3-nav-move"' in js
    assert "top.append(onitRow.b)" in js, "the On it count is in the Chat entry's block, not a row of its own"
    assert re.search(r"if \(!hasBoardTab\) waits\.append\(moveRow\.b\)", js)
    assert "waits.append(onitRow" not in js and "onitRow.b)" not in re.search(r'id: "v3-waits"[^)]*\)', js).group(0)
    assert re.search(r"closeDrawer\(\)[^}]*setTimeout\([^}]*chatOpenList\(key\)", js, re.S), "the drawer shuts, then the list opens after the same press"
    assert "function chatOpenList" in code("app.js") and "SalaV3Waits.paint" in code("app.js")


def test_the_waits_are_drawn_on_a_phone_only():
    css = code("v3-rail.css")
    phone = phone_block(css)
    assert re.search(r'#sidebar #v3-waits \{ display: none; \}', css.replace(phone, ""))
    assert re.search(r'#sidebar #v3-waits \{ display: flex; \}', phone)


def test_the_popup_rows_press_the_pages_own_buttons_and_are_drawn_on_a_phone_only():
    js = code("v3-menu.js")
    assert 'toolRow("v3-acc-shell"' in js and 'toolRow("v3-acc-reload"' in js
    assert re.search(r"@media \(min-width: 761px\)[^}]*#v3-sec-tools \{ display: none; \}", code("v3-menu.css"))
    assert "v3-shell-row" not in code("v3-bar.js") + code("v3-bar.css") + (S / "index.html").read_text()


def test_the_new_label_is_in_both_tables_and_the_korean_is_escaped():
    assert EN["v3.side.onit"] == "Waiting for an answer" and KO["v3.side.onit"] != EN["v3.side.onit"]
    assert re.search(r'"v3\.side\.onit": "(\\u[0-9a-f]{4}| )+"', (S / "i18n-ko.js").read_text())
