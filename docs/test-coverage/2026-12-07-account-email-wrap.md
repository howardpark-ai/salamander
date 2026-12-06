### A long signed-in address wraps and is shown whole: `web/tests/test_account_ui.py` (Mon Dec 7th 2026)

The path guarded: the Account section of the menu cut a long address with an ellipsis at phone width, so the end of the address, the part that tells two accounts apart, was hidden.
Held: `test_a_long_address_is_shown_whole_wrapping_and_the_menu_stays_in_the_window` (it replaces the test that held the ellipsis) checks at 390 px that the address element holds the whole text, is not cut (no horizontal overflow of the element, no `text-overflow: ellipsis`), is taller than one line, has the full address as its title, and that the menu, the page and every row stay inside the window with no sideways scroll. The short-address tests keep the three rows, the 44 px row height and the tip button as before.
Not covered, and why: how the wrapped row looks (a browser screenshot was looked at by hand, no pixel test); a break position, because `overflow-wrap: anywhere` picks it by the width.
