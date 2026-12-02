### A done line's result link on stackshot's host: validated at `--link`, and an item link opens the item sheet (Wed Dec 2nd 2026)

Why: done lines whose `--link` was a stackshot address opened a new tab that answered "not found" when the viewer was not signed in to that board; a mistyped path there was accepted without a word.

New (`tests/motion.sh`, `web/tests/test_chat_motion_done.py` no browser, `web/tests/test_v3_strip_ui.py` a headless Chromium, CI only):
  - `tests/motion.sh`: `done --link` takes `https://stackshot.howardpark.ai/<board>/items/N`, `/<board>/canvas/N`, `/items/N` and `/canvas/N/` and any path on another host; it refuses `/howard/item/2327`, `/howard/canvas/abc`, `/items/`, `/howard/items/2327/../x`, the bare host and a query with exit 2, naming the accepted forms.
  - `test_chat_motion_done.py` (the taken and refused lists): the CLI's rule and the page's reader agree on the same stackshot forms, a host that only starts with `stackshot.howardpark.ai`, a query, an anchor, a `..` and an upper-case host.
  - `test_a_done_line_with_a_stackshot_item_link_opens_the_item_sheet_and_keeps_its_arrow`: a done line with `/howard/items/N` or `/items/N/` has a title button with key N (a press raises `v3:open-item` once, opens no window); its arrow keeps the address with `target=_blank`; a canvas link and another host keep the plain title; a line with a board item keeps its item button.

Not covered: the item sheet's own answer for a board the viewer is not in (the sheet reads by the number alone, through sala's sign-in).
