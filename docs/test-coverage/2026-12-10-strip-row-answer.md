### The strip's rows answer in the row again: `chatanswer.js`, `v3-rail.css` (Thu Dec 10th 2026)

A row of Your move shows an arrow that opens the board's answer frame (the options, the note box) under the row. The rows showed only the item's number and title because the board writes an item's link as `<site root>/?item=<board name>/<id>` since Dec 7th, and `SalaAnswerFrame.address` knew only `.../items/<n>`: no row had an address, so none was built with an arrow or a frame. Separately, up to 360 px the rule that hides the tabs' chevrons also hid the row's own arrow.

**What changed**

1. `address()` reads the `?item=<board name>/<id>` link: the item page is `<origin>/<board name>/items/<id>` and its frame is that page's `answer-frame`.
2. The 360 px rule of `v3-rail.css` hides the chevrons of the tabs (`.wait-tab .chev`) only.

**Tests**

- `web/tests/test_chat_answer.py` (node): `address()` gives the item page under the board's name for the new link (with an encoded id and a query beside it) and nothing for a link with no board name, an id with a slash, another query key or another page.
- `web/tests/test_strip_row_answer_ui.py` (new, browser): on the overview, the search page and the chat view, at 320, 360, 390, 412 and 1280 px, light and dark, a row with the board's new link has a drawn arrow inside the window and not covered, a row of another address has none; a tap opens a frame whose address is `<origin>/<board name>/items/<id>/answer-frame` and a second tap shuts it.

**Not covered.** The 44 px finger target of the arrow is held by `test_chat_answer_ui.py` on a touch screen, not by the new file. What the board's frame shows is the board's own (its tests).
