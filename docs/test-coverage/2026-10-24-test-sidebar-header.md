### `web/tests/test_sidebar_header.py`: new, 4 (Sat Oct 24th 2026)

The sidebar's header read as a loose "sala" text alone; it now reads "salamander : <name>" with the sala icon
(the one used for the favicon and the installed app). The sidebar's top header is now the installed app's icon (`icon-192.png`, an
`<img>` with `alt=""` and width and height 20, so nothing shifts while it loads) and the words on one line. Held: the markup (the
`<img>` and the exact text; the page `<title>`, the update banner and the manifest still "sala"; the icon file is served), and in
headless Chromium the header pinned open at 1280 px, peeking at 1280 px (the narrowest case: 280 px less the 52 px the header leaves
for the toggle, fixed over it, and 8 px on the right), and the drawer at 390 px: the icon loaded and 20 x 20, the text exactly
"salamander : <name>" with one line top for its text, icon and text on one row, nothing cut (the line and the header do not
overflow, the page does not scroll sideways), both inside the sidebar, the words clear of the drawer's close button and of the
toggle, and at least 6 px to spare for a wider font. The words are 14px and the wide header's right padding 8px for
the peeking case, which had 3 px to spare at 15px. `test_name.py` now expects the new header text. Not checked: a phone, the
page's webfont (the headless run has the fallback font; the 6 px of spare room is the allowance for the difference), a
screen reader reading the header (the icon is decorative).
