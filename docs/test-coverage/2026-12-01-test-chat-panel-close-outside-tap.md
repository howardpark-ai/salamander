### A tap outside the open list of the chat strip closes it: `web/tests/test_chat_onit.py` +1 (node), `web/tests/test_chat_onit_ui.py` +1 (browser), `web/tests/test_v3_item_ui.py` +1 (browser) (Tue Dec 1st 2026)

The cause: the open list of the strip (Your move, On it) stayed open until the reader pressed a tab or the chevron, and covered the thread while they read it.

New (`test_chat_onit.py`, node, no browser): `shouldCloseStrip(target, pin, open)` is true only for a list that is open, a target outside the pinned part, and a target still in the page; false for a target inside, for a closed list, for a target a redraw has just taken out of the page, and for a missing target or pinned part.

New (`test_chat_onit_ui.py`, a headless Chromium at both sizes, CI only): a wheel scroll over the thread leaves the list open; a click on the other tab switches lists and a click on the open panel keeps it; a click in the thread closes it; the chevron then opens it again.

Not covered, and why: a touch drag on a real phone (a drag makes no click event in the browser, so the wheel scroll stands in for it); the tap on a reply row followed by a tap on the composer, which closes the list by design.

Changed to the new behaviour (a press in the chat area outside the pinned bar closes the list): `test_chat_onit_ui.py` `test_the_help_line_shuts_on_a_press_elsewhere_on_escape_and_with_its_list` now expects the list to close with the help box on a press in the thread or the page and to stay open on a press on a row or the line, and reopens the list before each next step.

The item sheet is not the chat area. New (`test_v3_item_ui.py`, browser, CI only): the list is open, a row's sheet is opened, the sheet's Back button is pressed, and the list is still open. `shouldCloseStrip` also gets a node case for a target inside `#v3-item` (false). The Back-button close test of that file is unchanged, with its focus back on the title.
