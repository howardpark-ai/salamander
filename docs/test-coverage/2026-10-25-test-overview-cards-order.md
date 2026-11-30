### `web/tests/test_overview_cards_order.py`: new, 8 (Sun Oct 25th 2026); `test_spend_cards.py` 31 → 32, `test_lane_cards_nowrap.py` follows

Active cards come first, three cards fit in one row, and the aws platform card is shorter, with no by-model list or sessions. The Overview's
cards are sorted by the state the card's own chip says: active, then dormant, then not configured, each group in the order the
cards are drawn (subscription-1, subscription-2, api, aws-platform, bedrock); a card is at least 312 px wide (it was 400 px, two to a row) with a
smaller padding and label column; the aws platform card on the Overview no longer draws By model, Sessions or "and K more"
(bedrock's keeps them, and the aws platform details page keeps both). Headless Chromium, the real app over fake sign-in files.
Held: with subscription-1 and api dormant and aws-platform not set up the order is subscription-2, bedrock, subscription-1, api, aws-platform; with every lane active
the order is the old one; a lane that turns dormant (the record changes, the page refreshes) drops to the end of the cards; the grid
has three tracks and three cards in the first row at 1920, 1400 and 1024 px, two at 760 and one at 390, no sideways scroll, and a
card no wider than 360 px at three columns. In `test_spend_cards.py`: the aws platform Overview card has no lists, no "more" link and
the words "By model" and "Sessions" are not in its text, while the bedrock card still has both lists; the aws platform details
page keeps its two models and its sessions (a new test); at each width the long-lists measurement runs on a bedrock card (the
same long data is given to both lanes) and the details page of each lane still lists seven sessions. `test_lane_cards_nowrap.py`
expects three cards in the first row from 1024 px (it expected two), two at 760 px and one below. Not checked: how the three
columns look to a person, bedrock's Overview card losing its lists too (at first only aws platform's did).
