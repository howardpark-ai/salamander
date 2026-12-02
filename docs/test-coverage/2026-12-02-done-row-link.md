### A done line's result link on the board's host: validated at `--link`, and an item link opens the item sheet (Wed Dec 2nd 2026)

Why: done lines whose `--link` was an address on the board's host opened a new tab that answered "not found" when the viewer was not signed in to that board; a mistyped path there was accepted without a word.

New (`tests/motion.sh`, `web/tests/test_chat_motion_done.py` no browser, `web/tests/test_v3_strip_ui.py` a headless Chromium, CI only):
  - `tests/motion.sh`: `done --link` takes a board item or canvas address (the four path forms, a trailing slash allowed) and any path on another host; it refuses `/board/item/42`, `/board/canvas/abc`, `/items/`, `/board/items/42/../x`, the bare host and a query with exit 2, naming the accepted forms.
  - `test_chat_motion_done.py` (the taken and refused lists): the CLI's rule and the page's reader agree on the same board forms (the board host set by the setting `SALA_STACKSHOT_WEB`, a placeholder host in the tests), a host that only contains the board's name in a later label or in its name, a query, an anchor, a `..` and an upper-case host.
  - `test_a_done_line_with_a_board_item_link_opens_the_item_sheet_and_keeps_its_arrow`: a done line with `/board/items/N` or `/items/N/` has a title button with key N (a press raises `v3:open-item` once, opens no window); its arrow keeps the address with `target=_blank`; a canvas link and another host keep the plain title; a line with a board item keeps its item button.

Not covered: the item sheet's own answer for a board the viewer is not in (the sheet reads by the number alone, through sala's sign-in).
