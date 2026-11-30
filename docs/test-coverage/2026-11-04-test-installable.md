### The app icons are stackshot's recipe: `web/tests/test_installable.py` (+6), `web/tests/test_theme_contrast.py` (1 changed, 1 new) (Wed Nov 4th 2026)

The app icons were a white `>_` on the sala orange; they are stackshot's now: its dark tile (`#1f1f21`) with its orange (`#f0a06a`) as the `>_` glyph, at stackshot's heavy line (4 of 32). A wrong answer
is an icon that is not the pair of stackshot's (the old orange or white left in a PNG or a tab icon), a launcher icon with a transparent corner where it must be opaque, or a glyph whose
underscore runs into the chevron at 16 px. Kept (`test_installable.py`, the PNGs decoded with the standard library alone, since Pillow is not a dependency): the generator's two constants read from
`tools/make_icons.py` are `#1f1f21` and `#f0a06a`; each of the four icons has the stated size, opaque corners for the two full-bleed ones (the maskable and Apple's) and transparent corners for the two
rounded ones, the tile colour at an interior pixel above the glyph, and a few percent of its pixels near `#f0a06a`; both inline tab icons hold the generator's tile and glyph colours and the stroke weight of 4.
Changed (`test_theme_contrast.py`): the old-palette check no longer lets `#d97757` stand in the two pages (the tab icons do not hold it any more), and now also looks for each old colour as it is written
inside a data URI (`%23d97757`); new, the two tab icons each hold the tile and the stroke colour and no white stroke. Not covered, and why: how the glyph looks at 16 and 20 px (judged on a contact sheet
by eye: the underscore starts at x=18, not 17, so the heavier line leaves a gap), and a launcher's own mask (the maskable icon's safe zone is by construction in the generator).
