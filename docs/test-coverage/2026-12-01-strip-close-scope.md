### A press inside the open strip panel's whole box does not close it: `web/tests/test_chat_onit.py` +1 (node), `web/tests/test_chat_onit_ui.py` +1 (browser), `web/tests/test_v3_strip_ui.py` +1 (browser) (Tue Dec 1st 2026)

The cause: `shouldCloseStrip` judged a press by its target alone (inside the pinned element or not). On /v3 the strip sits beside Reload and the menu button, so the open panel's box reads as the bar's whole width, but the part of it under the buttons belongs to the thread in the DOM, and a press there closed the list. The check now also compares the press position with the panel's rendered rectangle (its rows, header, tabs and empty space; on /v3 the bar's width).

New (`test_chat_onit.py`, node, no browser): a press with a position inside the panel's rectangle, on a target outside the pinned element, keeps the list; one below it closes; on /v3 a press under the bar's buttons level with the list keeps it and one below the list closes; a click with no position (a script's `click()`) is judged by its target alone, as before.

New (`test_chat_onit_ui.py`, `test_v3_strip_ui.py`, headless Chromium at phone and desktop sizes, CI only): a real mouse press at the right end, the left end and the bottom edge of the open panel keeps it (on /v3 also under the bar's buttons level with the list); a press in the chat area just below it closes it.

Not covered, and why: a touch tap on a real phone (the browser's synthetic mouse press stands in for it).
