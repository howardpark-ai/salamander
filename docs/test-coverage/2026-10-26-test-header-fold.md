### `web/tests/test_header_fold.py` 5 → 6 cases, `web/tests/test_board_items_ui.py` follows (Mon Oct 26th 2026)

'Thinking and tool calls' was sometimes inside the ⋯ menu and sometimes in the session header; it is now in the ⋯ menu at
all times. The `.top-toggle` is no longer in the header's fold: its markup is in `#top-tools`, `layoutHeader` never moves it, `FOLD` is
`[reload, meta, tabs]` and the ⋯ button always shows (`app.js`, `index.html`). Kept in `test_header_fold.py`, at ten widths with a 60-character
and a short name: the name whole while anything else is in the bar, every pill whole, what left the bar is in the menu and nothing else in the
fold order, a wider header never folds more, no sideways scroll, the menu opening inside the page with Escape and an outside click closing it,
the tabs, Reload and the toggle working from the menu, the pref kept over a reload. Changed: the toggle is asserted in the menu and never in the
bar at every width (and not visible while the menu is closed); the ⋯ button is asserted visible at every width instead of "exactly while
something is folded"; the menu check also requires the toggle to be in view when it opens; the fold counts are out of three, not four (long
name: 3 at 996 and 320 px, fewer at 1600; short name at 320 px: 3). The short-name widths moved because the header has the toggle's room back:
without the chip nothing folds at 996 px (it was Reload and the toggle) and Reload folds first at 900 px; with the chip (43 px) Reload folds at
996 px. Those numbers are the same strength as before (partial fold with the badges and tabs whole), at the width where it now happens.
`test_board_items_ui.py`: its header probe measures the fold set without the toggle, `FOLD` as parsed from `app.js` has three entries, the
long name folds three. New test (short name, 1600, 996 and 390 px): the toggle is in the menu and not in the bar, the button shows, the bar's
other items stay inline at 1600; opened, the toggle is a 32 px row inside the menu; a click flips it with the menu staying open; Space on the
focused box flips it back; the pref `showTools` is saved. Not checked: a phone (touch targets are the same row as before: 32 px high, the
whole label tappable), and how the menu with its toggle row first looks on a desktop.
