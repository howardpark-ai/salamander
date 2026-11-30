### `web/tests/test_sheet_lists.py`: new, 8 (the sheet shows stackshot's three lists, Fri Oct 30th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The sala ui did not use the same item status as stackshot. The items sheet had five groups of its own; it now has
stackshot's home page lists, Your move, Agents at work and Waiting, in that order, and one function (`boardListOf` in `shared.js`) says
which an item is in: the row's `list` when it is one of the three, else its `state`, else Waiting. A wrong answer here is a decision
for the owner hidden under Waiting, or an item the board calls theirs shown as an agent's. Kept: every row's text, tags and wait line, the
header chip's red for Your move. Held: in node every state's list, a missing or unknown state (and prototype keys such as
`constructor`) in Waiting, `list` over `state`, an unknown `list` falling back to the state, the order within a list and the count; in a
headless Chromium the three titled groups in order with each item where its `list` or `state` puts it, a list with no item having no
group, and the chip and the sheet counting Your move alike. `test_board_items.py` +2 (`state` and `list` pass through `board.py`; a
malformed one is dropped, a long `state` cut) and +1 more (a verifying item's `wait` of `end` passes through, with its date and overdue).
`test_board_items_waiting.py` +1 (a verifying item in Waiting shows *verifying: end date* with its date and the overdue tag, whoever's
move it is) and is rewritten to the three lists (held items and failed
waits are Waiting rows, a Waiting row shows its wait line and overdue tag whoever's move it is, the session's own saying only the kind and date; an older stackshot that sends neither `state` nor `list` puts everything in Waiting, bar an item with `waiting` true, which is Your move); `test_board_items_ui.py`, `test_foryou_hidden.py`
and `test_header_fold.py` follow with the new group titles, chip label and a `state` on their stub items. Not checked: how it reads
on a phone, and the sidebar row's count, which a later change removes.
