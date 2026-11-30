### The Harness page's Details shows when a rule last fired, its owner and the evidence: `web/tests/test_harness.py` new, 4; `web/tests/test_harness_ui.py` new, 3 (one at two widths and two palettes; browser) (Mon Nov 30th 2026)

The path guarded: the owner opens a row's Details to judge whether a rule is really enforced. A page that showed a misfire count of 0 as nothing, drew a blank label for a field the file did not give, turned a null time into text, or lost the evidence for an id would mislead that judgment.

Held (`test_harness.py`, no browser): the sample's first row carries `last_fired`, `misfire_count`, `owner`, `enforced_by` and `link_evidence` through, a `0` count stays `0`, and a row without them gets null, null, null, an empty list and an empty object; wrong shapes (a number as the owner, a text as the list, a negative or boolean count, a list item that is not text, a non-text evidence value) give those same empty values and never an error; both lists are capped at 50; the file is still read only, with the 2 MB cap.
Held (`test_harness_ui.py`, a headless Chromium; GitHub CI runs it): a row's Details lists the five fields after the six virtues, with the evidence under its id, and shows a `0` count; a row without them shows no label for them; the Korean page words the labels; the text holds 4.5:1 in the light and the dark palette.

Not covered, and why: the real catalog file in CI (it lives outside this repo).
