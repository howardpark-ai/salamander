### `web/tests/test_new_session_column.py`: new, 9 (one column and the project list's handle, Sat Oct 24th 2026)

The New session page on the board (`web/README.md`, *New session*) is one column with a scrolling project list: the two
columns of an earlier layout became one centered column about 760 px wide, the project list six rows tall with its own scroll, a drag handle
on its corner, and the height it is dragged to kept in the browser (`localStorage` `sala.ns.list-h`). What a wrong answer costs: two
columns back, with the name and Create far from the project picked; a column wider than a reading line or pinned to the left; a
list so tall that Create falls off the screen or so short that projects cannot be told apart; a missing or unreachable handle; a
stray stored value that makes a zero-height list, or a browser that refuses its storage taking the page down. Headless Chromium,
`FakeStackshot` behind the app, 18 rows in the scope. The scope chips' row, the filter box, the list, the role, the name, the
mandate, the folded details and Create share one left edge and width (a list at most 760 px, the same room each side of it in the
pane at 1280, and at 1920), in that order top to bottom; a phone's column fills the width with a gutter of 16 to 24 px and no
sideways scroll; the list is 250 px (six rows) at 1280 and at 390, scrolls inside itself with 16 rows or more so the last row
scrolls fully into its box, keeps its height when scrolled, and has the same height in a scope with few rows; the handle exists
(computed `resize: vertical`, `overflow-y: auto`, `min-height` 130 px) and a real press, move and release on the corner over
DevTools `Input` events makes the list taller, stores the height (within 2 px of the box), stops at three rows when pulled the
other way, and a click on a row stores nothing; the corner point is the list's own (not a row, not under the scrollbar) and the
hint beside the Project label shows on a desktop; a stored height is applied on load, eleven bad values (`abc`, empty, `-300`,
`12.5e2`, `50`, `129`, `0`, `NaN`, `Infinity`, a leading space, `400px`) leave the default, and 5000 is cut to the screen (800 - 120)
with Create still on it; with `Storage.prototype` and `window.localStorage` throwing on every call, the page opens, the list is the
default height, a drag, a pick, a scope chip and a typed name raise no error; an ordinary create at 1280 x 800 (an existing
project picked, a mandate typed) leaves the form, the document and Create inside the screen with no scroll at all; a phone scrolls
to Create, and its foot is not pinned (`position: static`). Not checked: a real phone's touch (a browser that has no resize
handle on touch keeps the six-row list), the handle's look in each browser (Chromium's own grip is checked by eye).
