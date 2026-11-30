### `web/tests/test_sidebar_fixed_head.py`: new, 6 (Sat Oct 24th 2026)

The toggle and the "salamander" header are one fixed block at the top left, so the hover view is nearly the pinned view.
Headless Chromium at 1280 px, real mouse events. Held, closed vs peeking vs pinned, in the dark theme, in the light theme and with a session open: the
toggle's, the header's, the icon's and the words' boxes equal within 0.5 px; the header's text "salamander : <name>" the same in
all three (the "sala" once seen pinned is not drawn by anything now); both `position: fixed`, the toggle the element at its own centre;
the toggle's tooltip "Show sidebar" / "Hide sidebar" and `aria-expanded`; the title bar's first content clear of the block and not
covered in closed and peek (it is the element at its own point, left of it at 280 or more), a peek not moving the page, a pinned
sidebar still docking (the bar at 280, content right of it) and the bar's content at the same x closed and docked; the peek's panel
equal to the pinned one (box, background, border, the New session, Overview, list and "Show all sessions" rows, scroll, padding) with
a shadow only on the peek; the header transparent; the pointer on the header's words peeks nothing, on the toggle it does; the block
following the title bar down by the update banner's height and back; a phone at 390 px: toggle in the title bar, header in the
drawer, neither fixed, the words on one line before the close button, no room kept for the block. `test_header_fold.py` and `test_board_items_ui.py` follow too: the title bar now keeps 296 px at its left for the fixed block while the sidebar is not docked and the toggle is no longer in the bar's row, so the width that has the room the old 762 px had is 996 px (996 - 296 - 16 = 684 = 762 - 32 - the old in-bar toggle's 46). `test_sidebar_hover.py` follows
(the toggle does not move when docked; the bar's children exclude the fixed toggle; the stylesheet check looks for the fixed block).
Not checked: how it looks next to other apps' sidebars, the page's webfont (the block's reserved width has
31 px to spare on the fallback font), a window between 761 and about 900 px with a long session name (the header folds as before,
with 296 px kept on the left), a real touch screen wider than 760 px, the shadow's looks.
