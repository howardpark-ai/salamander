### `web/tests/test_foryou_hidden.py`: new, 2; `web/tests/test_foryou_ui.py`: changed (Sun Oct 25th 2026)

*The page side of this entry was removed Thu Nov 5th 2026 with the item count button (the entry at the end of this file). The server side stays.*

The "for you" section is hidden on the page until its design is settled. The page hides the section behind one flag, `FOR_YOU_HIDDEN` in `app.js` (true): `renderForYou` draws
nothing, `loadForYou` reads nothing, the chip has no `fy-new` dot and its label drops "N new for you" (the rest of it stays), and the
sheet starts with the session's own items. `loadForYou`, `api/for-you`, `foryou.py` and `test_foryou.py` are untouched. What a wrong
result costs: the hidden section back on the page, a gap or a stray header where it was, or a dot that says something waits
that cannot be opened. Checked (`test_foryou_hidden.py`, headless Chromium, the real app against stackshot's fake holding four
entries that would otherwise show): the sheet has no `.fy` section and no "For you" text, its first child is an item row, the three
items are as before, the chip class is `bchip strong` with no dot and its label is exactly "3 open board items, 1 waiting on you,
1 waiting on others: open the list", a redraw of the sheet and the chip brings nothing back, the page never reads `api/for-you` and the
fake sees no call to stackshot's for-you routes, and the server route still answers with the entries (so unhiding is one flag).
`test_foryou_ui.py` is kept whole: each test flips the flag on the loaded page (`unhide`) and reads the list, so the feature stays
tested. Not checked: the flag's value in a build other than this one (the production page is the file as served), and the sidebar and
overview, which never showed For you.
