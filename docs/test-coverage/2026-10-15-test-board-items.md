### `web/tests/test_board_items.py` and `web/tests/test_board_items_ui.py`: new, 13 and 9 (Thu Oct 15th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The page shows each live session's open stackshot items and marks the sessions with something waiting on the owner
(`web/README.md`, *Board items*). Neither of the rule's losses applies to a read-only view, so the checks kept here
guard the one thing a wrong answer costs: the owner acting on the page's word about their queue. A missing red count is a decision they do not know is theirs; a count on the wrong session, or one that counts a held item, sends them into a session that has nothing for them; a wrong link sends them to the wrong item. Every check protects one of those or the
token. Server (`test_board_items.py`, a fake fetch, no real board: `conftest.py` points the token and URL settings at
missing files for every test): the waiting rule (`decision` in `needs` and not held; a held item is never waiting
whatever its `needs`; `external` is not the owner), the item's page from its shown id (`board#N` → `/items/N`,
a temporary id as its dashed form, an old `sN` as it is) and the order waiting first, held last; the
first start answers at once and fills in for the live sessions, one round per minute however many pages poll, a
restart serves the saved answer and refreshes once, a fresh saved answer asks nobody; the state file is 0600 and
holds no token and no server address; a missing token or URL file gives its plain message and makes no request; a
401, an unreachable server and an unexpected answer carry no secret in their message and keep the last answer; one
session's failing read keeps that session's last answer and marks the round `partial`; at most 4 reads in flight;
`STACKSHOT_URL` wins over the file and a non-URL is refused; the request goes to `/client/items?key=<name>` with the
bearer header. Page (`test_board_items_ui.py`, headless Chromium, the three APIs stubbed): the chip sits after the
name and outside the fold (markup and the `FOLD` list parsed); the sidebar rows carry no board count (a later change
removed it: the rows show the unread reply count, `test_unread_count.py` below; the board count lives on the header chip
and the Overview); a tap on the chip opens that session's sheet (the address and the sidebar unchanged) with the rows in order,
each the item's page in a new tab with `noopener`, the tags saying whose move it is, the held one under its line, 44 px
rows, a bottom sheet inside the screen on a phone that scrolls inside itself with 40 items, Escape and the scrim
closing it and the focus going back; the chip at 320, 390, 760, 1000, 1100 and 1280 px beside a whole name, inside the
header, no sideways scroll, the icon and the count alone at every width (43 px; the words in its accessible name and
tooltip) and nothing folded from 1000 px, as without it (`test_header_fold.py` also holds a short name with four badges
folding Reload at 996 px with the chip, nothing without it, since the toggle left the fold), a popover under it at 1280 px and the bottom
sheet at 390 px, hidden in the Overview; the 60-character name folds everything with the chip whole beside it and is cut only at a phone's width; the Overview's
count on the waiting session only, opening its sheet with the table's page scroll unchanged at 390 and 1280 px;
WCAG AA (4.5:1, opaque) for the chip, both strong and quiet, and the tags in both themes; the first paint
not moving when the board's answer lands (every row's box and the header's the same before and after) and a failed
poll leaving the markers; one request on load and one a minute. Not checked: a real phone, the access proxy in front, the production service, a live stackshot answer.

Added on Thu Oct 22nd 2026 (the Waiting group; 2 checks in `test_board_items.py`, 4 in the new
`test_board_items_waiting.py`; two assertions of `test_board_items_ui.py` reworded). The sheet's "On hold" group became one
group "Waiting" built from stackshot's one rule for an item that waits, and a wrong list is what costs here: an
item handed to another session shown as this session's work, a late one not looking late, or the owner's red count moving.
Server: `mover`, `wait`, `expected_by`, `overdue` and `step` pass through as they come (a fractional epoch cut to whole
seconds), "waiting on the owner" is `mover.kind == "owner"` and not an item that waits `via` another (not counted twice), an
older answer without a mover keeps the `needs` rule and its exact old shape, and malformed fields (a string mover, an
unknown kind or wait, a boolean, a negative step) are dropped and over-long names cut. Page (`test_board_items_waiting.py`,
headless Chromium): the sheet's order (the session's own items, "Can no longer end" apart, then Waiting by expected-by with
the undated item last, no "On hold" group); a hold or an idle item the session moves itself stays active; each row's line
(whom or what, `via`, the kind of wait in words, the time in the `SALA_TZ` zone (local time when unset), no time invented for an undated one); "overdue" as a word
on the row for the late ones only; the red count and tag staying the owner's alone; the chip naming the other waiting rows; the
quiet count leaving the Waiting rows out and a session with only Waiting rows having none; AA contrast of the new tag and
line in both themes; and an older stackshot (no new fields) falling back to `held`. Not checked: a real stackshot answer
with the fields (its shapes were read, not called), and the choices a reader could take the other way: a failed wait of the
session's own sits under "Can no longer end", not among its active items.
