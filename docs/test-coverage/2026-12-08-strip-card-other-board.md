### A card of another board in the chat strip opens that board's item, not the home board's item of the same number (Tue Dec 8th 2026)

The defect: in the chat strip's first list and in the lines of the second list, a card whose id names another board (`pier#926`) opened the item sheet with the home board's item of the same number. The server sends such a row with an id, a subject, an address and a board, but no reference. `chatWaitRow` in `app.js` set the row's reference only when the server sent one or the id was a letter id, so the sheet asked `api/v3/item/926` with no `?ref=`, and the server read the home board.

The fix, in `chatWaitRow`: a row with no reference whose id is `<name>#<number>` takes that id as its reference. The older home form `board#<number>` keeps no reference and is read by its number, as before. The home board's own `<name>#<number>` card carries its own name as the reference, and the server asks the home board for that id.

The answer frame in the sheet (`chatanswer.js` `attach`) was found by the item's number only, and the sheet passes a reference now, so it would have found none for a card that carries one. A key that names a board (`pier#7`) now matches the row of exactly that id; a bare number matches as before.

Tests:
- `test_v3_item_ui.py::test_a_card_of_another_board_opens_that_boards_item_and_a_card_of_the_home_board_its_own` (browser, runs in GitHub CI): a first-list row with id `demo-dev#926` makes the sheet request `api/v3/item/926?ref=demo-dev%23926`; the home board's `demo#5` asks with `?ref=demo%235`.
- `test_same_number_item_refs.py::test_a_row_with_only_the_board_id_opens_its_own_board_when_the_page_sends_that_id_as_the_reference`: the real route with that reference reads the other board's item for `demo-dev#77` and the home board's for `demo#77`, and asks only the matching board.
- The item sheet's stand-in in `test_v3_item_ui.py` now accepts `?ref=` and records it, and the history-entry check expects the reference, because the world's `demo#5` row now carries one. The failed-read test uses a 502 answer: a 404 on a read made with a reference is the sheet's "not on this board" line by design.

Not held: the sheet for a home card whose configured home name differs from the name its board knows itself by; that name is the one the server already writes into the ids.
