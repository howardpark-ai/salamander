### The item sheet's canvas card keeps the item's board: `web/tests/test_item_board_paths.py` +7 cases, `web/tests/test_v3_item_ui.py` +2 cases (browser) (Sat Dec 5th 2026)

The loss it guards: the sheet's canvas cards always built `mockup/<n>`, so a card of another board's item (`demo-dev#444`) opened the home board's canvas of that number. The server already forwards `/mockup/<board>/<n>` to a listed board's own address (`test_item_board_paths.py`, Dec 4th); the card never asked for it. Now `GET /api/v3/item/<n>?ref=...` answers an item of a listed other board with its name in `board` (home items have no such key, so their answer is the eleven fields as before), and the card (`card` in `v3-item.js`, `linkCard` in `app.js`) builds `mockup/<board>/<n>` from it. The name comes from the server, not from the reference, because a letter id (`s444`) carries no board name and the home board's own `demo#444` must stay `mockup/<n>` (the forward 404s a name that is not in the boards file).

New (`test_item_board_paths.py`, two stand-in boards and a boards file; invented names):
  - the item answer's `board` for `demo-dev#444`, `demo-dev#s444`, a bare `s444` the boards file gives to the dev board (all `demo-dev`), and none for `demo#444`, no reference, and `s444` with `home=1`; for a named board `/mockup/<that name>/12` is a 302 to the dev board's own canvas;
  - a copy answered from memory and a stale copy (the board down after 60 s) still name the board, and the second read made no request.

New (`test_v3_item_ui.py`, a headless Chromium, CI only): an item opened with a reference whose answer names `demo-dev` has a canvas card `mockup/demo-dev/12`; the same item answered with no `board` has `mockup/12`; the other canvas link, off this site, is as the board wrote it in both.

Mutations (each fails its test): `_on` in `itempanel.py` returning `dict(item)` for every route fails the first group; `card(c, item.board)` back to `card(c)` in `paint` (`v3-item.js`) fails the first browser case; dropping `c.board + "/"` in `linkCard` (`app.js`) fails it too; adding `board` to a home item's answer fails the `("board" in ...)` line.

Not covered, and why: the browser cases did not run here (GitHub CI runs them); only their collection was checked. The chat strip's own link cards (`/mockup/<n>` links of the chat) are the home board's and unchanged.
