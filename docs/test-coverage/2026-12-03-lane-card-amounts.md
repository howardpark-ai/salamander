### The lane cards' amounts sit in one right-aligned column: `web/tests/test_lane_card_amounts_ui.py` (new, 4; browser) and `web/tests/test_card_figures_proportional.py` (changed) (Thu Dec 3rd 2026)

The cause: on the aws-platform, bedrock and API cards each amount (`.c-v`) sat right after its label (`.c-k`) in a flex row, so "This week $4.28" and "This month to date $699.26" started their amounts at different x positions. Each row now spreads label and amount to the two ends (`justify-content: space-between`), and the amount is set in tabular digits (`#q-cards .c-v`), so its right edge is the card's inner right edge on every row and the digits line up. The Ultra card's percent used (`.q-pct`) was already flush right in the same edge. The details page's figures keep proportional digits.

New (`test_lane_card_amounts_ui.py`, a headless Chromium, CI only; cards drawn from stubbed answers):
  - `test_every_amount_of_every_lane_card_ends_at_its_cards_right_edge` (2: 1280 and 390 px): every amount and percent ends within 1 px of its card's inner right edge, every row of a card ends at one x, and no amount overlaps its label.
  - `test_the_amounts_are_tabular_and_the_page_does_not_scroll_sideways` (2: 1280 and 390 px): the computed `font-variant-numeric` is tabular and the text is right-aligned; the page does not scroll sideways.

Changed (`test_card_figures_proportional.py`): the Overview cards' amounts moved from the proportional list to the tabular list; the "no gaps between digits" check now measures the details page's figure, which stays proportional.

Not covered, and why: the dark theme (the change adds no color, so the geometry is the same); a label that wraps on a card narrower than 312 px (a card is never narrower, and `test_lane_cards_nowrap.py` holds labels to one line).
