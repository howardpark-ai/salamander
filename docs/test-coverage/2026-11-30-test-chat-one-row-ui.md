### Each line of the "On it" and "Your move" strips is two rows: `web/tests/test_chat_one_row_ui.py` (browser) +1, rewritten; `test_chat_onit_ui.py`, `test_chat_wait_pin_ui.py`, `test_chat_answer_ui.py` and `test_chat_session_view.py` follow (Mon Nov 30th 2026)

The cause: one row held the number, the title, the "new" tag and the time, so on a phone the number could be cut and the tag and the number stood at different heights.

Kept (`test_chat_one_row_ui.py`, a headless Chromium at 390x844 and 1280x800, CI only): every line of both tabs has one height, 13px/20px, the number label (12px) before the title, the title alone on the second row under everything of the first, flush left, and the arrow centred between the two rows; the done mark, result and buttons are whole on the first row; a long title is cut with an ellipsis on its row. New, at 390 px in the dark and the light palette: the number and the "new" tag (and the since text of an "On it" line) have the same vertical centre within 1 px, the number is not cut, and a long title ends in an ellipsis.

Changed: `test_chat_onit_ui.py` reads the time above the title (not beside it) and the touch rows as 20 px plus the 44 px title row; `test_chat_wait_pin_ui.py` reads the "new" tag after the number on the first row and the title on the second; `test_chat_answer_ui.py` allows the two-row height; `test_chat_session_view.py` reads the new style rules (a grid of two rows, the number never wrapped, the tag a cell of the first row).

Not covered, and why: the 44 px reach of a done line's buttons overlaps the top of its title row (the buttons keep their invisible 44 px box over it, as before; the title keeps its own padding below).
