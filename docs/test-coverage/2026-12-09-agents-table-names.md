### The Agents table shows the whole agent name (Wed Dec 9th 2026)

The Overview's Agents table (and the lane page's table of sessions) was laid out fixed, with the name column 18 % of the box, so a name such as `example-project-engineer-2` was cut with an ellipsis while the other columns had empty room. The name's tooltip was the project alone.

**What moved**

1. `web/src/sala_web/static/sessions.css`: `table-layout: auto`. Every column but the first is `width: 1%` with nowrap text (as narrow as its widest cell); the Agent column has no width and takes the rest, and its cell (and only it) wraps normally, so a name too long for the room takes a second line at a hyphen (never mid-piece) before the table folds. The Board cell is no longer clamped to two lines: it is as wide as its name up to 120 px and a joined name wraps at its " + " inside that. The table stays as wide as its box while the other columns and the name's longest piece fit; only where they do not, `fitTable` folds the rows into cards as before; the phone layout is unchanged.
2. `web/src/sala_web/static/sessions.js` (`sessionRow`): the role is a `sp-role` span (so it can be capped); the name's `title` is the whole name, then the project on a second line (`name\nscope/project`, or `name\nunregistered`). The project is shown nowhere else in the row.
3. `web/readme/030-sidebar.md`: the table's layout, the tooltip and the Board column's width.

A role, model, lane or board longer than any real one is cut with an ellipsis at 80, 100, 100 and 120 px (its title says it whole; a joined board name wraps at its " + " inside its 120 px, so it shows whole) so that one pasted id cannot fold a desktop table; the side padding of a cell is 4 px at 1000 px and under (it was 8).

**Tests**
- `web/tests/test_agents_table_names_ui.py` (new, browser, CI): at 960 px and 1280 px, with a realistic model, effort, lane and board, the table is not folded and the whole name is present and not clipped; the same with the sidebar docked; the name column is at least as wide as its longest unbreakable piece plus padding and each other column is as wide as its widest cell or header text plus padding (6 px slack at most); a second agent with a 39-character name of short hyphen-separated words is whole (text present, cell and link not clipped, title starts with the name) at the same three widths; the title is `name\nexample/plain-project`; at 390 px the row is a card, nothing ends outside the box and nothing scrolls sideways. Two source checks: the stylesheet lays the table out by content, and the title line in `sessionRow`.
- `web/tests/test_agents_groups.py` (1 changed, source check) and `web/tests/test_agents_groups_ui.py` (1 changed, browser): the title is now name, newline, project.

`web/tests/test_agents_no_sideways_scroll.py` (unchanged) holds the long-cell rows at 1920 to 1024 px as a table.

**Not covered.** A real zoomed browser: 960 px stands in for a 1440 px window at 150 % zoom. A name's longest hyphen-free piece, or other columns, too wide for the box still fold the table into cards (as for any long cell) instead of cutting the name.
