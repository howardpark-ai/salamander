"""The title bar's layout on the old page (what stays here runs on the page under /old/, where the header is drawn):

- the name's block stays centred on the window while the sidebar docks, peeks and closes, and moves right only as far as it must to
  clear the fixed sidebar block, never over the cluster;
- the phone rule (under 400 px) is the exact complement of the centred layout's query, and the centred grid it measures on is the base grid;
- the colour tokens of the role badges exist for both themes.

The v3 page draws no header (v3-bar.js); its bar is held by test_v3_bar_ui.py. The ⋯ menu itself is test_header_menu.py's.
Runs in a headless Chromium when one is installed (conftest.py: `served`, `browser`), else skipped.
"""

from __future__ import annotations

import re
import time

import pytest

from sala_web.app import STATIC
from helpers_back_button import FAKE
from helpers_board_items_ui import wait_for
from test_sidebar_hover import OPEN, click_button, move, open_wide

CSS = (STATIC / "style.css").read_text()
NAME = "board-main"
SESSION = {"name": NAME, "role": "front", "lane": "subscription-1", "status": "busy"}   # busy: the status badge "working" is in the bar


def centre(b: dict) -> float:
    return (b["l"] + b["r"]) / 2


LONG_NAME = "gamma-harbor-crate-sorting-and-shelf-labeling-march-2031-rn"


PHONE_QUERY = "@media not all and (min-width: 400px)"


def phone_block() -> str:
    """The text of style.css's phone block (the media rule that left-aligns the name), braces matched."""
    start = CSS.index("@media", CSS.index("a narrow phone (under 400 px"))
    depth = 0
    for j in range(CSS.index("{", start), len(CSS)):
        depth += {"{": 1, "}": -1}.get(CSS[j], 0)
        if depth == 0:
            return CSS[start:j + 1]
    raise AssertionError("unbalanced phone block")


def test_the_phone_rule_is_the_exact_complement_of_400_px_so_no_width_falls_between_the_two_layouts():
    """style.css: under browser zoom the viewport is fractional in CSS px (1000 px at 251% is 398.4, at 250% it is 400); a
    `max-width: 399px` block matched 399 px and below and the centred layout began at `min-width: 400px`, so 399.01 to 399.99 px
    had the centred one, whose name is cut on a phone. The phone block's query is `not all and (min-width: 400px)`, the
    complement of the other. (A fractional viewport cannot be set through DevTools: the metrics override takes whole pixels and an
    iframe's width is snapped to whole pixels, so this one is read from the stylesheet.)"""
    assert "@media (max-width: 399px)" not in CSS and "@media (max-width:399px)" not in CSS
    assert phone_block().startswith(PHONE_QUERY), phone_block()[:80]


def test_the_centred_template_in_the_phone_block_is_the_base_one():
    """The fold measures on the centred grid under 400 px (`#title.fold-centred`), so its columns must be the base `#title` rule's: the
    same text, or the fold would decide on another layout than the one the page shows at 400 px."""
    base = re.search(r"^#title \{[^}]*?grid-template-columns: ([^;]+);", CSS, re.M).group(1)
    folded = re.search(r"#title\.fold-centred \{ grid-template-columns: ([^;]+);", phone_block()).group(1)
    assert base == folded, (base, folded)


def test_the_colour_tokens_exist_for_both_themes():
    light, rest = CSS.split("@media (prefers-color-scheme: dark)", 1)
    media, theme = rest.split(':root[data-theme="dark"]', 1)
    for tok in ("--role-front-text", "--role-back", "--role-back-text"):
        assert tok in light and tok in media and tok in theme, tok
    assert "#top .pill.role-front {" in CSS and "#top .pill.role-background {" in CSS
    assert "var(--accent-solid, var(--call)) 12%" in CSS.split("#top .pill.role-front {", 1)[1].split("}", 1)[0]   # front is the orange (--call, or the solid orange the color tool sets), not the accent's blue


STATES = r"""(() => { const r = (s) => document.querySelector(s).getBoundingClientRect(), who = r("#title .who");
  const cl = r("#top-end"), sb = r("#sidebar"), hit = document.elementFromPoint(100, 25);
  return { body: [...document.body.classList].filter((c) => c.startsWith("side-")).sort(), who: { l: who.left, r: who.right },
           cut: document.querySelector("#title .name").scrollWidth > document.querySelector("#title .name").clientWidth,
           cluster: { l: cl.left }, sidebarRight: sb.right, win: innerWidth,
           // the title's grid must not eat clicks meant for what is under it (the docked sidebar and the fixed block over it)
           hit: !!hit && !!hit.closest("#sidebar, .side-head, #side-open") }; })()"""


def sidebar_states(browser) -> dict:
    """The title's measurements with the sidebar closed, peeking and docked (as test_sidebar_fixed_head.py reaches them)."""
    out = {"closed": browser.evaluate(STATES)}
    move(browser, 3, 400)
    assert wait_for(browser, OPEN, 5.0)
    time.sleep(0.35)
    out["peek"] = browser.evaluate(STATES)
    click_button(browser)
    assert wait_for(browser, "document.getElementById('main').getBoundingClientRect().left === 280", 5.0)
    move(browser, 1000, 500)
    time.sleep(0.3)
    out["docked"] = browser.evaluate(STATES)
    assert out["docked"]["body"] == ["side-pin"], out
    return out


@pytest.mark.parametrize("served", [SESSION], indirect=True)
def test_the_name_stays_put_when_the_sidebar_opens_or_closes_on_a_wide_window(served, browser):
    """The name is centred on the WINDOW, not on the main pane, so docking the sidebar
    (which makes the pane 280 px narrower) does not move it; a peek, which overlays, does not either."""
    open_wide(browser, served, f"#s={FAKE}", width=1400)
    st = sidebar_states(browser)
    for state, got in st.items():
        assert abs(centre(got["who"]) - 700) <= 1.5, (state, got["who"])
        assert not got["cut"] and got["who"]["l"] >= 296 - 0.5 and got["who"]["r"] <= got["cluster"]["l"], (state, got)
    assert abs(centre(st["closed"]["who"]) - centre(st["docked"]["who"])) <= 1, st
    # the part of the title that went back under the docked sidebar lets clicks through to it
    assert st["docked"]["hit"] is True, st["docked"]


@pytest.mark.parametrize("served", [SESSION], indirect=True)
def test_on_a_narrow_window_the_name_moves_only_as_far_as_it_must_to_clear_the_sidebar(served, browser):
    """A 60-character name at 1000 px, between the sidebar (docked, or the block that stays over it) and the cluster: centring
    it on the window would put it under the sidebar, so it moves right until it clears it (its left edge one gap, 12 px,
    after the 296 px the block keeps) and no further; it is the same with the sidebar closed or peeking, and the cluster is
    never overlapped."""
    open_wide(browser, served, f"#s={FAKE}", width=1000)
    browser.evaluate(f"document.querySelector('#title .name').textContent = {LONG_NAME!r}; layoutHeader(); ''")
    st = sidebar_states(browser)
    for state, got in st.items():
        assert 296 - 0.5 <= got["who"]["l"] <= 296 + 12 + 1, (state, got)            # cleared the block, by no more than the gap
        assert centre(got["who"]) > 500 + 1.5, (state, got["who"])                      # it did have to move (right)
        assert got["who"]["r"] <= got["cluster"]["l"] + 0.5, (state, got)               # never over the cluster
        assert got["who"]["l"] >= got["sidebarRight"] - 0.5 or state != "docked", (state, got)
    assert abs(centre(st["closed"]["who"]) - centre(st["docked"]["who"])) <= 1, st
