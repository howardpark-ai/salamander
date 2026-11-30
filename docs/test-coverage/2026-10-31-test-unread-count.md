### `web/tests/test_unread_count.py`: new, 38 (replaces `test_unread_chip.py`, the sidebar's unread reply count, Sat Oct 31st 2026)

A front agent's sidebar row shows a filled orange count of the replies it has written since it was last
opened, in place of the row's board count and the "New" chip. A wrong count costs a session opened for nothing, or a
reply never seen. Held on the server: the scan counts a turn once, by the line that ends it (`stop_reason` not `tool_use`,
so narration between tool calls is not a reply), stops at the first reply not newer than the read marker, widens its window only
while every reply seen is newer and stops at 10; a session that is not idle counts only lines that say they ended, so a running
turn is not counted; the marker is moved up by `POST /api/read` and never down, a first sight counts as read, and the count clears
after it; only a front agent counts (a background agent, a session with another role or none always gets 0), and a line
that has not said it ended is not counted for a session that is busy, waiting or a shell; `/api/sessions` carries an integer `unread_count` and `unread` as `count > 0`. In a headless Chromium
(`/api/sessions` stubbed): the count on a front row (3), none on a row at 0, 9+ above nine with the label "More than 9 unread
replies", the `aria-label` reading "3 unread replies in <session>", the order dot, label, ⋯, count with the count at the row's far
right, the pill's size and weight, filled in both themes, white on `--accent` with a contrast of at least 3:1 in both themes (the
mockup's colours reach 3.12:1 dark and 3.90:1 light, below AA's 4.5:1, which is why the bar is the 3:1 of a UI
component), no row height change, opening a session clearing its count and posting its name to `/api/read` (also on leaving it, and
for a reply that landed while it is open), a folded project or scope header showing the total of the sessions inside (9+ above
nine) and none once expanded, no `.bmark` or `.newchip` left on a row, and the README text naming the cap and the scan. The
other board tests follow the row losing its board mark (`test_board_items_ui.py`, `test_board_items_waiting.py`,
`test_sidebar_count_right.py`, `test_back_button.py`: they open the sheet from the header chip or `openSheet`). Not checked: how it
reads on a phone, and a transcript so far behind that 10 replies lie past 16 MB (the count is then a floor).
