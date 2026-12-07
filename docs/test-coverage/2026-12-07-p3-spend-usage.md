### `web/tests/test_spend_cards.py`, `test_spend_limit.py`, `test_unrated_usage.py`, the refusal-record test file of the API lane (`web/tests/test_*_refusal.py`), `test_card_figures_proportional.py`: ported, nothing removed (Mon Dec 7th 2026)

The lane cards, the spend cards, the API card's list-price line and the page of a lane are the same markup, script and style on `/` as on the old page: v3 draws none of them differently (no v3 file touches `#q-cards`, `.c-card`, `.s-card`, `#ld-usage`, `.ur-card` or the digit styles). What differs is only which pieces `/` shows without the Advanced switch: the lane page (`#lane=...`), the card's "Details ›" link to it and the Overview tabs' counts (`.ov-n`) are Advanced's (`v3-advanced.js`). The tests that reach one of them now save Advanced on first (`adv(page())` from `helpers_lane_dormant.py`). Every old-page marker is dropped, and no test was deleted or narrowed.

Changes that are not just the dropped marker:
- `test_the_aws_platform_details_page_keeps_the_models_and_the_sessions`: a running session's link in the details page is `s/aws-big` on `/`, where the old page wrote `old/s/aws-big`. The names, dollars and shares are asserted as before.
- `test_the_other_lane_and_the_details_page_have_no_strip` (`test_spend_limit.py`): the lane page is opened with Advanced on; the helper `open_card` takes a `details` flag for it, the other strip tests open `/` as before.
- `test_unrated_usage.py` and `test_card_figures_proportional.py`: the tests that open `#lane=api` or `#lane=bedrock`, or read `.ov-n`, open `/` through a small wrapper that saves Advanced on.
- the refusal-record test file: the two page tests open the lane page with Advanced on.

Not covered, and why: nothing is dropped. The note on each test that said "fails on v3 with a real assertion" was the missing Advanced switch (and the one `old/` link), not a missing feature.
