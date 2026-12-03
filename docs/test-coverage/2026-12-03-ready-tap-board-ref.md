### The turn a tap on a "Reply ready" row sends names its item with its board: `web/tests/test_chat_ready_tap.py` (+13 collected tests), `web/tests/test_chat_ready_tap_hidden.py` (+3 test functions) (Thu Dec 3rd 2026)

The cause: PR 483 made an item reference carry its board from the strip to the item view (`demo#2386`, `demo-dev#s441`), but the ready-tap turn named only the line's text, so the session that answered the tap was never told which board's item the row stands for. The turn is now `[ready-tap] <time> ready · <reference> · <line>` and a second line of English (the reference is the row's `item.ref` when it has one, else its `item.id`, as the row draws it; a line that names no item has no reference part). The page's `readyTapText(line, when, ref)` makes it and `outbox.ready_tap_line` / `ready_tap_ref` / `ready_tap_names` read it. The turn without the reference (a page open from before) and the older Korean-word turn are still read, still hidden by the chat (`isReadyTapText` is unchanged: any turn that starts with the tag) and still match a ready row. What the tap does and shows is unchanged.

New (`test_chat_ready_tap.py`, the real app with the fake pane; every existing assertion is unchanged):
  - the server reads the reference and the line of all four shapes (home-board item, dev item, no reference, the older Korean shape): 4 collected tests;
  - a tap with each qualified turn is typed as it came, queued, and the line leaves when the turn is read: 2 collected tests;
  - 8 lookalikes are refused with 400 and nothing is typed or removed (a bare number as the reference, `demo#` with no number, no separator, a space inside the board name, a wrong ready word, an extra line, a wrong tail, two references): 8 collected tests;
  - the page's `readyTapText` with a home-board reference, a dev reference and none gives the text the server reads back (node): 1 test.

New (`test_chat_ready_tap_hidden.py`, node, no browser):
  - the qualified turn is a tap (`isReadyTapText` true for both qualified turns, the shape without the reference and the older one; false for the bare "reference and line" with no tag), has no Hangul, and `renderMessage` draws nothing for any of the four;
  - the pending turn of a tap with a qualified text is the empty hidden node, as the older shapes' is;
  - the fullmatch: both references and lines are read, the shape without the reference and the older shape give no reference and the same line, five non-shapes give none, and five lookalike reference parts (`2386 · `, `demo# · `, `de mo#2386 · `, `demo#2386 ` with no separator, `demo#02386 · `) stay part of the line, which is then not the row's.

Pins changed: none. No assertion was loosened or deleted; the one call site in `app.py` that compared `ready_tap_line(text) != line` now calls `ready_tap_names(text, line)`, which also holds when a line itself starts with a reference and a middle dot.

Not covered, and why: the browser's tap on a row that has an item (the page's `m.item.ref || m.item.id` choice runs only there; CI's browser test `test_chat_ready_row_tap_ui.py` is unchanged and still passes the no-item case); a home-board letter id (`s9`) is sent as the row has it, since the page does not know the home board's name.
