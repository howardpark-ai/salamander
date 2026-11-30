### The accent and the links are the icons' orange, running stays blue: `web/tests/test_theme_contrast.py` +38 pairs, +1 test, 166 in all (Wed Nov 4th 2026)

The page's accent and links were stackshot's blue; they are the app icons' orange now (`#a34a14` light, `#f0a06a` dark; `--accent-text` white on the light one, the panel's dark on the dark one), and a
running runner on the Machines tab keeps a blue of its own (`--run`, `#1f5bc4` light, `#7fb0ff` dark). A wrong answer is a link, a ring or a count whose orange reads under 4.5:1 on a surface (the
tightest is the selected row in the light theme), words on an orange fill that cannot be read, a running runner that turned orange (a status mistaken for an action), or a `--run` that is the accent
or a lane's blue. Kept: the accent, the link and `--run` as text on every page surface and the selected row, in both themes (30 pairs, the link's one new), the accent and `--run` on their own 12% tints (8), 158 measured pairs in all, and
`--accent-text` on `--accent` as before; the accent, link, accent-text and `--run` values spot-checked in both themes; `--run` a blue (its blue channel the largest) and neither the accent nor a
lane's blue; the three Machines rules (the Running tile, the dot, the word) reading `--run` and neither `--accent` nor `--link`; the token sets of the two themes still equal (so `--run` is in both).
Changed: the front-badge test no longer demands that `--call` differs from the accent in the dark theme (the two are the same `#f0a06a` there; in the light theme they still differ), and the palette
spot check holds the new values. The browser tests that measure computed colours (unread count, header badges, lane pill, board items, For you, shell drawer, Machines, overview columns, chat links)
were run unchanged and pass. Not covered, and why: that orange reads as an action and blue as a status to a person (by eye), and an orange accent next to the
orange front badge and metered lane (told apart by place and shape, not by colour).

Update (Sat Nov 7th 2026): the `--run` token and the checks above that name it (its text pairs and 12% tint, the blue test, the three Machines rules) left with the Machines tab's runners section; the accent and link checks stay.
