### The Agents table shows the whole agent name (Wed Dec 9th 2026)

The Overview's Agents table (and the lane page's table of sessions) was laid out fixed, with the name column 18 % of the box, so a name such as `example-project-engineer-2` was cut with an ellipsis while the other columns had empty room. The name's tooltip was the project alone.

**What moved**

1. `web/src/sala_web/static/sessions.css`: `table-layout: auto`. Every column but the first is `width: 1%` with nowrap text (as narrow as its widest cell); the Agent column has no width and takes the rest. The Board cell no longer wraps or clamps to two lines (it is one line like the others). Where the columns together are wider than the box, `fitTable` folds the rows into cards as before; the phone layout is unchanged.
2. `web/src/sala_web/static/sessions.js` (`sessionRow`): the name's `title` is the whole name, then the project on a second line (`name\nscope/project`, or `name\nunregistered`). The project is shown nowhere else in the row.
3. `web/readme/030-sidebar.md`: the table's layout, the tooltip and the Board column's width.

**Tests**
- `web/tests/test_agents_table_names_ui.py` (new, browser, CI): a 26-character name is not cut at 960 px and 1280 px; the table is still a table there; the role column has no slack and the name column takes the rest; the title is `name\nexample/plain-project`; at 390 px the row is a card, nothing ends outside the box and nothing scrolls sideways. Two source checks: the stylesheet lays the table out by content, and the title line in `sessionRow`.
- `web/tests/test_agents_groups.py` (1 changed, source check) and `web/tests/test_agents_groups_ui.py` (1 changed, browser): the title is now name, newline, project.

**Not covered.** A real zoomed browser: 960 px stands in for a 1440 px window at 150 % zoom. A name long enough that the columns no longer fit folds the table into cards (as for any long cell) instead of cutting the name.
