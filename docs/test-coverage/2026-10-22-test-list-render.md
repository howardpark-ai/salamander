### `web/tests/test_list_render.py`: new, 6 (Thu Oct 22nd 2026)

A numbered list drew with uneven indents: item 6 and items 11 to 13 flush left as lines, items 7 to 10 indented as a list.
Cause (found with the vendored marked 12.0.2 in node): CommonMark lets a list interrupt a paragraph only at "1.", so a run
starting at 6 or 11 right under a prose line stays paragraph text. `mdPrep` (shared.js) now puts a blank line before such an
item. What the checks keep guards a reply that is mangled the other way: a list or a number rewritten that was fine. Kept:
the cause as a canary (marked alone still makes the paragraph, so a marked that fixes it makes `mdPrep` redundant and this
says so); a run under prose, under a bold line, with ")" marks, and the failing shape (6 to 10 one list, 11 to 13 another) becoming lists with the right `start`; and, unchanged to the byte, a list at 1, a loose list, sub-bullets, a lazy
line inside an item, a line after a bullet (still joined to it, the CommonMark continuation; the choice is recorded in the
test), an item below a list item or an indented line, items inside a backtick or tilde fence and the line after a fence,
dates at a line's start ("2026. 10. 16.", "16. 10. 2026."), a lone number with no neighbour, numbers mid-sentence, "7.5", a
missing space after the dot, and text with no numbered line. The page part renders the shape in a headless Chromium
(skipped without one): no number left in paragraph text, every `<ol>` indented alike, a fence's numbers intact. Five of the
six fail on the old code. Not checked: a real phone, a reply longer than the headless page holds, non-ASCII text (the rule looks only at the line's start).
