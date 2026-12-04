### The v3 Overview's Board cell shows every name whole: `web/tests/test_v3_overview_board_cell_ui.py` +1 test (4 runs, browser) (Fri Dec 4th 2026)

The cause of the request: the Agents table (Advanced on, `/v3/overview`) gave the Board column a tenth of the table, 89 px at 1280 px, and cut `stackshot-dev` (it needs 124 px) and `example + stackshot-dev` (192 px) with an ellipsis. The column is now 17 % of the table (151 px at 1280 px; the Name, Model, Effort and Lane columns give up 3, 2, 1 and 1 points) and in the table (not in a card) the board name wraps (`white-space: normal; overflow-wrap: anywhere`, two lines at most, on `.sp-board`, `sessions.css`), so a joined name takes two lines and a narrow table breaks a name last instead of cutting it; the two-line cap keeps a very long name from making a row tall. The 390 px card is unchanged.

New:
  - `test_v3_overview_board_cell_ui.py::test_every_board_name_is_whole_in_the_advanced_overview_table` (8 asserts, run at 1280 x 800 and 390 x 844, light and dark; headless Chromium, CI; the fetch of `api/overview` replaced by four rows whose boards are `example`, `stackshot-dev`, `example + stackshot-dev` and `none`): the four names are the cells' text; each cell is drawn and inside its row; its `scrollWidth` is at most its `clientWidth` and its text is not cut; no other cell of the row is cut by the wider column; the box is folded to cards at 390 px and a table at 1280 px. It fails on the previous stylesheet (`scroll` 124 against `client` 89 at 1280 px, both schemes) and passes now.

Pin changed: `test_surface_icons.py` (the width list, now 18, 8, 10, 12, 14, 9, 12, 17, still summing to 100).

Not covered, and why: the lane page's table takes the same widths from the same rule and is not measured separately; a board name wider than the cell at a narrow desktop width (761 to 1000 px) is broken by `overflow-wrap`, not measured per width.

Counts are `ast.Assert` nodes inside each test function's own body (helpers it calls are not counted).
