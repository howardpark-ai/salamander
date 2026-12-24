"""The title bar's stylesheet rules on the old page's stylesheet (style.css, still served; read as text, no browser):

- the phone rule (under 400 px) is the exact complement of the centred layout's query, and the centred grid it measures on is the base grid;
- the colour tokens of the role badges exist for both themes.

The v3 page draws no header (v3-bar.js); its bar is held by test_v3_bar_ui.py, and its sidebar (docked, folded, the phone drawer) by
test_v3_sidebar_ui.py. The old page's browser checks of the name staying centred while the sidebar docked and peeked went with that header
(docs/test-coverage/2026-12-08-p3-old-2d.md). The ⋯ menu itself is test_header_menu.py's.
"""

from __future__ import annotations

import re

from sala_web.app import STATIC

CSS = (STATIC / "style.css").read_text()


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
    assert "#shell-top .pill.role-front {" in CSS and "#shell-top .pill.role-background {" in CSS
    assert "var(--accent-solid, var(--call)) 12%" in CSS.split("#shell-top .pill.role-front {", 1)[1].split("}", 1)[0]   # front is the orange (--call, or the solid orange the color tool sets), not the accent's blue

