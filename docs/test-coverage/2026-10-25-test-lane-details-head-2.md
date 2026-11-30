### `web/tests/test_lane_details_head.py`: 8 → 9 tests (Sun Oct 25th 2026)

The Usage card on a lane's details page no longer draws the status chip in its own head (the
duplicate noted); the page head's pill beside the lane's name (`laneHead`) is the one. The details page asks for
the card with `page: true` (`quotaCard`, `creditCard`, `spendCard`, `dormantCard`), so `headEnd` returns nothing: no chip, no "Details ›"
(the page used to remove the link afterwards and leave an empty `.q-head-end` behind) and no empty stand-in; the API card's Billing link
now takes the auto margin itself. The Overview's cards are untouched. New test (1280 and 390 px, lanes subscription-1, subscription-2 dormant, api, bedrock
and aws-platform not configured): the page head has exactly one `.lane-chip`, the card has none, no `.q-head-end`, no `.q-details` and no
empty child in its head, its lane label pills stay, the page does not scroll sideways, and the Overview's cards (5 or more) each still
have exactly one chip and one "Details ›"; a dormant lane keeps its one line under the head and an unreadable record keeps its line with
no pill. Existing tests changed: `test_lane_details.py` (the card's chips are `[]`, no head end, no empty head child, one pill in the page
head, on subscription-1, api, dormant and both not-configured lanes), `test_lane_details_head.py` (the pill is compared with the lane label's box,
not the card's), `test_lane_status_pill.py` and `test_spend_cards.py` (their "details card is ready" waits no longer wait for the card's
chip). Not checked: how the shorter head looks on a screen.
