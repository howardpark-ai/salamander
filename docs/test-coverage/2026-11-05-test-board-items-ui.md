### The item count button, its sheet and the Overview's red count are removed: `web/tests/test_board_items_ui.py` rewritten (7), four files deleted (Thu Nov 5th 2026)

The item count button in the title bar, the items sheet it opens and the red count in the Overview's Agents
table (which opened the same sheet) are removed: open items are read on the board, not on this page. The New session form's board item picker reads the same data and stays (`api/board-items`, `board.py`,
`sdItemRows` in `app.js`); so do `foryou.py`, `/api/for-you*` and `test_foryou.py`, a stackshot interface whose page was inside the sheet. A wrong
answer is a leftover of the three on the page (a button with no sheet behind it, a count that opens nothing, a stylesheet rule or a history layer for a sheet
that is not there), a picker that lost its items with the sheet's code, or a header that folds Shell, Reload or the status badge for room a deleted button
no longer takes. Deleted with what they covered (`test_board_items_waiting.py`, 9 tests: the sheet's rows, waits and tags; `test_sheet_lists.py`, 8: the
three lists; `test_foryou_ui.py`, 12 and `test_foryou_hidden.py`, 2: the For you section and its hidden flag). Kept: `test_board_items.py` and `test_foryou.py`
(the server side, unchanged). New (`test_board_items_ui.py`, headless Chromium, 7 tests): the sources (markup, `app.js`, `sessions.js`, `shared.js`, the stylesheets) and the /v2 layer's rewrite of them hold none of the
button, sheet or count's names or classes; the one reader that stays (`loadBoard`, `sdItemRows`) is still in the script; a session with open items has no button in the title bar and its Agents table row no count, on `/` and `/v2/`; the sidebar rows carry no board count; the New session
picker still lists the items of the running sessions, newest number first, with the owner in brackets, and opens with them; and the page still asks for the board once a minute and not sooner. The module is still the shared harness
about 25 other browser tests import (`wait_for`, `stub`, the fakes). Changed: `test_back_button.py` (32 pass; the sheet-layer tests removed, the drawer's kept, an old
`{sheet: ...}` history entry read as no layer), `test_header_fold.py` (8), `test_header_hover.py` (7; the ⋯ menu alone), `test_header_layout.py` (38; the cluster
without the button, and the 360 px name room about 234 px, not 181), `test_new_session_page.py` (`placePopover` is gone), `test_v2_design.py` (the script pass
touches four anchors, not five). Also run, unchanged and passing: `test_v2_layer.py`, `test_v2_browser.py`, `test_theme_contrast.py`, `test_side_sessions.py` and the New session, sidebar,
header-menu, shell-drawer, search, unread-count, project-group and parked-session browser tests. Not covered, and why: how the bar looks without the button on a real
phone (judged on 360 and 390 px screenshots), and the unused `--waiting-text` colour variables, kept because `test_theme_contrast.py` still
measures them.
