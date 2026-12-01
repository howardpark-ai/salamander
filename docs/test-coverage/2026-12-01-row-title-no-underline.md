### A row's title in the chat panel has no underline: `web/tests/test_row_title_no_underline.py` (no browser), new (Tue Dec 1st 2026)

Why: in the chat page's Your move / In progress panel, a row's title is a link and was drawn with a line under it; the line was noise next to the number and the since text. A row's title is now drawn with no line, at rest and on hover, and the title of a row opened under the strip (`chatanswer.css`) the same. The title stays a link (inherited colour, pointer cursor, same node). The result link of a done line keeps its line.

Held (no browser, the stylesheets' text): `.wait-subj .wait-link` and its hover are set to no text decoration, after the panel's general `.wait-link` rule so they win; the general rule still underlines the other links of the panel; the opened row's title rule has no underline and keeps `color: inherit`. `test_chat_answer_ui.py` (browser) now expects the computed line of an opened row's title to be `none`.

Not covered, and why: the drawn result in a browser for the strip's own rows (the stylesheet text is held, and GitHub CI runs the browser tests); the /v3 strip's title button, which keeps its own hover underline (`v3-strip.css`, a separate page).
