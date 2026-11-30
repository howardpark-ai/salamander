### `web/tests/test_usage_explorer.py` (new, 11) and `web/tests/test_usage_explorer_ui.py` (new, 19): the Usage analysis tab's Explorer view (Sat Nov 7th 2026)

What it is: the Explorer view compares any two things side by side and lists the replies behind a row (`web/README.md`, *Usage analysis*; `usage.py` `reply_list`, `GET /api/usage/replies`,
`static/usage-explorer.js`, `static/usage-explorer.css`). Kept because the owner reads dollars off it, so a wrong answer costs two sides that do not add up to the Report, an A swapped with a B,
a filter that narrows one side and not the other, a break-down whose rows do not sum to the side, a tap whose replies are not those of that row and side, a list that is not capped or does not say
how many there are in all, a flat-plan figure that counts as billed or lacks its *not billed*, a prompt or token count leaving a transcript or reaching the page, a view that reads the server while
it is not on screen, markup built from a name, and, on a phone, a page that scrolls sideways or a control too small to hit. Every transcript, registry and state file is a fake in a temporary folder.

`test_usage_explorer.py` (no browser): the replies of a week newest first with KST times and their dollars adding up to the rows of the Report; a filter on each of day, lane, model, project, agent
and folder; the cap and `limit` with the total and dollars of everything that matched; the weeks and a reply counted once; a model with no price at $0; no text and no token count in a record; a second
count opening no transcript; the route (a bad `week` or `limit` a 400, a repeated name as alternatives); `pending` after a restart until a count has run; a failed count answering with an error in words.

`test_usage_explorer_ui.py` (headless Chromium, else skipped), at 1280 px and 390 px: the markup, the two files and the hook into `usage.js`; the view opening from the views control, reading once and
nothing while another view is on screen; the default comparison (the two costliest lanes, the flat plan *not billed*, billed per use, the change of B against A, the Report's notes, no token word);
each of Model and Agent compared with both sides adding up to their columns; the compared dimension leaving the break-down and the filters; Day choosing the two latest days; A and B changed and a
*none* side; a Where filter narrowing both sides and *Clear filters*; Week compared and the week filter; a tap on a row listing the replies for A and for B (newest first, dollars, *not billed*) and
closing on a second tap; the list capped at 200 with its total; a failed read of the replies and a retry; a failed read of the usage keeping the last figures; the table's sort; a registry name staying
text; Reload; no console error; no sideways scroll, the two side cards side by side and every control 44 px on a phone. Set `SALA_USAGE_SHOTS` to leave a screenshot of each width.

Flaky once, and what the helper says now (`test_a_long_list_is_capped_at_200_and_says_how_many_there_are_in_all`, through `warm` in `test_usage_ui.py`, which every Usage browser test calls to make the first count): in one merge-queue run the count was still running after the 100 reads, about 10 s, that `warm` allowed, while it takes about 0.2 s on a quiet machine, and the cause of the stall is not found (not reproduced in repeats under load). `warm` now waits on a 60 s deadline and, when that runs out, its failure says how long it waited, how many reads it made and the last answer, so a slow count and a stuck one tell apart. What the tests hold is unchanged.

Changed: `test_usage_ui.py` asserts Explorer is built (it no longer says *coming next*).

Not covered, and why: the real transcripts of a production machine (the counts are the Report's), a physical phone (the width is emulated), and how the wording reads to a person (by eye).
