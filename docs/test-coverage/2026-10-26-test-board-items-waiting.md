### `web/tests/test_board_items_waiting.py` 4 → 6, `test_board_items_ui.py` follows (Mon Oct 26th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The open items view used to list on hold first and then waiting; it now shows 'needs your call' first. The sheet (`renderSheet` in `app.js`) shows Needs your call (waiting on the user, not held), In progress, Waiting
on others (the old Waiting) and On hold, each with a header and its count and an empty one left out; "Can no longer end" is untouched
and sits between In progress and Waiting on others. The data is the same (`held`, `wait`, `mover`, `waiting`, `expected_by`): no change
in `board.py` or the API. A wrong answer here is a decision hidden under another header, or a parked item listed as needing the user's call.
Kept: every row's text, tags and wait line, the red and quiet counts, the chip's label, the AA contrast of the wait lines, the
older stackshot falling back to `held` (now under On hold). Changed: the sheet test is the four-group order on the nine-item fixture
(one on the user, two in progress, one failed, three waiting by expected-by, two on hold with the dated one first and the undated last)
and its group list; the solo-quiet case and the older-stackshot case follow with the new headers; `test_board_items_ui.py`'s sheet
check expects Needs your call / In progress / On hold for the three-item fixture; `test_foryou_hidden.py`'s "the list starts with no empty
slot" now means the first group header, not the first item. New: a held item is only ever under On hold (held
and also marked waiting on the user; a `hold` wait that is not `held`), Needs your call keeping only the unheld one, counts in the headers,
no empty group drawn; and a session with only held items has only the On hold group. Not checked: how the extra headers read on
a phone (the sheet is 80 % of the screen at most and scrolls inside itself, as before).
