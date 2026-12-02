### The Harness page shows a Korean summary line on rule rows: `web/tests/test_harness.py` new, 1; `web/tests/test_harness_ui.py` new, 2 (one at two widths and two palettes; browser) (Tue Dec 1st 2026)

Why: a rule row that carries a Korean summary line (`rule_ko`) must show it as the row's main line with the English rule under it, smaller. A page that dropped the key, showed the Korean line as the small one, hid the English rule, wrote a line for a row with none, or overflowed at 390 px would mislead the owner who reads the rules in Korean.

Held (`test_harness.py`, no browser): `rule_ko` is passed through as trimmed text, and a null, empty, missing or non-text value is `None`; the sample file has one string, one null and one code row without the key.
Held (`test_harness_ui.py`, a headless Chromium; GitHub CI runs it): a row with a Korean line shows it first at the larger size and the English rule under it at the smaller size; both hold 4.5:1 in the light and the dark palette; at 390 px a long Korean line wraps inside the window and the page never scrolls sideways; a row with a null or empty line, and a code row without the key, show the English rule alone as before; the chips still filter by strength with such rows present.
The chips filter on `is_code` and strength only (the page has no text search), so no search over the Korean line exists to test.
