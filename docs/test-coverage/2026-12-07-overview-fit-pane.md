### `web/src/sala_web/static/index.html`, `sessions.css`: the Overview fits its pane (Mon Dec 7th 2026)

What: the v3 Overview's lane cards stay three to a row from 980 px (was 900 px), and the four tabs take 2 px a side of padding (was 4) at 340 px and under (3 px was off the 4 px grid of `test_look_scale.py`, which allows 0 to 2 px or a multiple of 4; that test is unchanged).

Why: `#overview-pane` clips what is wider than itself. From 900 px `index.html` forced three columns (`repeat(3, minmax(0, 1fr)) !important`, over the 312 px floor in `sessions.css`), and at 900 px the pane's inside is 825 px, so a card was 254 px and its head (label, status chip and "Details ›", all `flex: none`, one line on purpose) was 255 px wide at most: the head's right end went past the card, and with a wide chip past the pane's edge. At 320 px the four tabs were 1 px wider than the pane (306 against 305).

Kept: the head stays one line and never shrinks; three to a row from a width where the widest head fits (1280 px and up look as before); two to a row below that, from the 312 px floor.

Test: `web/tests/test_overview_fits_pane.py` opens `/` with Advanced on and the seven cards of `test_lane_cards_nowrap.py` (widest chips), at 320, 600, 900, 980 and 1280 px. It holds the pane's scrollWidth <= clientWidth, no card head wider than its box (above 320 px), and no `.q-head-end`, "Details ›", card, tab bar or tab past the pane's inner right edge.

Verified (headless Chromium): on origin/main the test fails at 320 px (pane 306 > 305, the Usage tab) and at 900 px (heads end 15 to 20 px past their box); with the change all five widths pass. `test_lane_cards_nowrap.py`, `test_overview_cards_order.py` and ten more lane, card and Overview files pass (182 passed), and a second batch of 14 files (181 passed). `tests/suitemap.sh --check` is ok.

Open: at 320 px the widest chip ("Not configured") is still about 20 px past a one-column card's head; not part of this change. `test_agents_no_sideways_scroll.py` times out in the test box's Chromium (plain, by-status, by-lane), the same on origin/main.
