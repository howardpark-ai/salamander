### The top bar is one row on a phone (Wed Dec 9th 2026)

With Advanced on, a phone up to 640 px wide drew the bar as two rows: the drawer's button, the label and the buttons in the first, the tabs alone in the second. The bar is now one row at every phone width, Advanced off or on, and on a phone the Shell button is an entry of the menu. No server change.

**What moved**

1. `static/v3-rail.css`, the block for up to 640 px: the Advanced-only two-row rules are gone. The tabs' column loses its 196 px minimum (`minmax(0, 1fr)`), the tabs take 4 px of padding and gap and 12 px type, a tab's words and count are one line (a face too wide for the room ends in an ellipsis, so the bar never grows taller), and the On it tab may shrink. The session's label is not drawn beside the tabs (no room: at 360 px the tabs leave the two buttons 28 px to spare); a bar with no tabs draws it as before. Desktop (above 640 px) is unchanged, and so is the open list: it spans the bar under the tab row. A tab clips what passes its box, and up to 360 px the tabs' chevrons are not drawn (a long name or count leaves them no room at 320 px).
2. On a phone the Shell button leaves the bar and the menu has a Shell entry: `static/index.html` holds the entry (`#v3-shell-row`, in its own section at the top of the menu, the Shell button's own word and icon, label key `common.shell`), `static/v3-bar.js` wires a press on it to close the menu and press the bar's button, so the one handler and its drawer are the page's own, and `static/v3-bar.css` draws it and keeps the section `display: none` by default and hides the emptied View heading with Advanced off. `static/v3-rail.css` (where the phone query lives) hides the button and shows the entry up to 640 px only, so from 641 px the menu has no second Shell. The overview and the New session page keep the button on the bar.
3. `web/readme/060-addresses.md`: the sentence about the two rows and the Shell entry.
4. `web/tests/test_v3_strip_centered_ui.py`: the squeezed first tab (90 px) is asserted one line on a phone (the words are cut with an ellipsis) and still wrapped on a desktop; the centring assertions are unchanged.
4b. `web/tests/test_v3_bar.py`: the page's id set takes the two ids of the Shell entry. `web/tests/test_v3_bar_ui.py` and `web/tests/test_v3_bar_icons_centered_ui.py`: on a phone the row is tabs, Reload, the menu button and the Shell button is not drawn; the desktop assertions are unchanged. `web/tests/test_v3_menu_ui.py`: the Shell-button-on-the-bar test runs at desktop width (the phone entry is held by test_v3_bar_one_row_ui.py). `web/tests/test_shell_drawer.py`: the every-page test starts at 1100 px, since on a phone the chat page holds the button in the menu.
5. `web/tests/test_wait_sheet_full_width_ui.py`: with Advanced on and a strip drawn, the label is now asserted not drawn up to 640 px (it was asserted drawn at every width); the rest of that test is unchanged.

**Tests.** `web/tests/test_v3_bar_one_row_ui.py` (browser):
- at 360, 390 and 412 px, English and Korean, Advanced off and on, light and dark, with a count of 10: the bar is at most 46 px high, does not scroll sideways, both tabs sit on the top row, every tab and button is inside the bar, at least 36 px each way, and no two overlap; the tab words are the same in both languages;
- the same, in the dark, with a count of 99 and of 123 in both tabs: the bar is still at most 46 px high and each tab is one line;
- at 360 and 412 px, a tap on each tab opens its list under the 44 px row, as wide as the bar, and a second tap closes it;
- at 360 px with a 44 px call button added to the buttons' group, the row still holds, in both languages, Advanced off and on;
- at 360, 390 and 412 px, Advanced off and on, light and dark: the bar has no Shell button, the menu opens under the bar with one Shell entry (at least 44 px high, named by its word, no stray title under it with Advanced off), a press on it opens the drawer and closes the menu, and the sheet's own button closes the drawer; in Korean the entry has the Shell button's word; Tab from the menu's button reaches the entry, Escape closes the menu, Enter on the entry opens the drawer;
- at 641, 800 and 1280 px the Shell button is in the bar, the menu has no Shell entry, and the button opens and closes the drawer; at 640 px the button is not in the bar, and on the overview it is;
- a bar with no tabs draws the session's label inside the bar at 360 and 412 px.

**Narrowest width of one row** (a sweep from 412 px down in 2 px steps, not kept; the bar at most 46 px and no tab word cut by the ellipsis), Advanced on, English and Korean, with a count of 10, 99 and 123 in both tabs:
- with the two buttons (Reload and the menu's): 316, 326, 336 px in English; 298, 308, 318 px in Korean;
- with a 44 px call button as a third: 360, 370, 380 px in English; 342, 352, 362 px in Korean. So a call button fits at 360 px with a count of 10 in English and in Korean up to 99, and a longer count ends in an ellipsis there.
Advanced off was not swept again; its row is the Advanced-on row less the drawer's button, and the tests above run at 360, 390 and 412 px in both.

**Not covered.** Not run on a real phone. Without the 12 px type and the small padding the row broke at 357 px (measured with two buttons, English, before the words were made one line). A face 10% wider than the page's own is covered by `test_wait_sheet_full_width_ui.py` (the words end in an ellipsis there, the bar stays one row).
