### `web/tests/test_shell_drawer.py`: 4 tests removed, 2 narrowed (Mon Dec 7th 2026)

The file drove the Shell drawer on the old page. The drawer itself (its frame, key row, dock, height, Ctrl+`, open state) is the same markup and script on `/`, so those tests now run there. What the old page drew around the Shell button is not on `/`: the old header folded the button into its **⋯** menu on a narrow screen, and drew it with a word and a title; v3 keeps one icon-only button in its bar at every width (`v3-bar.js`, `v3-bar.css`; `test_v3_bar.py` and `test_v3_bar_ui.py` already hold its place, its 36 px square with a 44 px tap area, its aria-label and the missing title). Nothing was added to v3 for the removed tests.

Removed tests (v3 lacks each feature):
- `test_the_shell_row_in_the_menu_opens_and_closes_the_drawer`: on a 320 px phone the old page moved the Shell button into the **⋯** menu as a row (the first item to fold), the row opened and closed the drawer and showed its open state, closing the sheet from inside gave the focus back to **⋯**, and the button went back to the bar when the window grew. v3 never moves the button into the menu.
- `test_the_shell_button_stays_in_the_bar_where_there_is_no_menu`: the old page folded the button on a session but kept it in the bar on the Overview and the New session page, which hide **⋯**. v3 has no fold, so there is nothing to keep out of it.
- `test_a_layout_pass_keeps_the_focus_on_the_shell_button`: the old header's layout pass (`layoutHeader`) used to re-insert Shell, Reload and the badge and so blur a focused Shell button; the test held that the pass moves a node only when it is out of place. v3 moves the button once into its bar and never again (`test_v3_advanced_ui.py` holds that it stays the same element).
- `test_the_folded_shell_row_from_the_keyboard_leaves_the_focus_on_the_menu_button`: a keyboard press on the folded Shell row closed the menu and sent the focus back to **⋯**; a mouse click left it alone. v3 has no folded row.

Narrowed tests (the rest of each test runs on `/`):
- `test_the_button_is_on_every_page_and_nothing_loads_before_it_is_used`: no longer asserts that the button is a 44 px square on a phone with no word, inside the old `#top` bar. v3 draws a 36 px square with a 44 px tap area, held by `test_v3_bar_ui.py`.
- `test_a_wide_screen_docks_the_drawer_under_the_composer`: no longer asserts that the button shows the word "Shell" on a wide screen and has the title "Shell on <machine> (Ctrl+`)". v3's button is icon only and its title is taken off on purpose (`v3-bar.js`).

### `web/tests/test_terminal_ctrl_v.py`, `test_terminal_drag_copy.py`, `test_terminal_osc52.py`, `test_terminal_shell_font.py`, `test_timing_debug.py`: ported, nothing removed

The Terminal tab, the Shell drawer and the full-size terminal page are the same code on `/`. The tests open the Terminal tab through v3's own menu (`#menu-view .tab`, which shows with Advanced on) instead of the old header's `#top .tab`.

Not covered, and why: the Shell button folding into a menu on a phone, because v3 does not have it; that is on the list of omissions told to the owner when `/old` is removed.

The recorder test in `test_timing_debug.py` no longer asserts that `manifest.webmanifest` is among the logged resources: the default page declares the manifest link, but its request does not show up in the recorder's resource log, so the assertion cannot hold there. The other four expected resources are still asserted.
