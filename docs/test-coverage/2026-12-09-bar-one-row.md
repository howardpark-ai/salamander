### The top bar is one row on a phone (Wed Dec 9th 2026)

With Advanced on, a phone up to 640 px wide drew the bar as two rows: the drawer's button, the label and the buttons in the first, the tabs alone in the second. The bar is now one row at every phone width, Advanced off or on. No server change.

**What moved**

1. `static/v3-rail.css`, the block for up to 640 px: the Advanced-only two-row rules are gone. The tabs' column loses its 196 px minimum (`minmax(0, 1fr)`), the tabs take 3 px of padding and gap and 12 px type, the On it tab may shrink, the session's label is not drawn, and under 401 px the tabs' chevrons are not drawn. Desktop (above 640 px) is unchanged, and so is the open list: it spans the bar under the tab row.
2. `web/readme/060-addresses.md`: the sentence about the two rows.
3. `web/tests/test_v3_strip_centered_ui.py`: the squeezed first tab is 90 px (it was 110), since at 110 the words no longer wrap on a phone.

**Tests.** `web/tests/test_v3_bar_one_row_ui.py` (browser):
- at 360, 390 and 412 px, English and Korean, Advanced off and on, light and dark, with a count of 10: the bar is at most 46 px high, does not scroll sideways, both tabs sit on the top row, every tab and button is inside the bar, at least 36 px each way, and no two overlap; the tab words are the same in both languages;
- at 360 and 412 px, a tap on each tab opens its list under the 44 px row, as wide as the bar, and a second tap closes it;
- at 360 px with a fourth 36 px button added to the buttons' group, the row still holds, in both languages, Advanced off and on.

**Not covered.** The narrowest widths were measured by a sweep (320 to 430 px) that is not kept: one row with the three buttons holds from 320 px, with four from 360 px in English (350 px fails) and 340 px in Korean. A count of three digits in the first tab is not held at 360 px with four buttons.
