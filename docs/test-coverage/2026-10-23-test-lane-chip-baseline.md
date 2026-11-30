### `web/tests/test_lane_chip_baseline.py`: new, 20 (Fri Oct 23rd 2026)

On the Overview, 'Active' and 'Dormant' and 'Details' did not line up. The chip's words were 12px and "Details ›" 13px with different line boxes, so the two sat on different baselines
whenever the loaded font's metrics rounded apart. They were first made the same size (13px); the chip is now a pill in the lane
label's own style (12px, its words lower case, no dot) and is held to the label's size, weight and family, with the link (13px, 18px
line height) and the label on the chip's baseline within 0.5 px. Headless Chromium, geometry only: at 390,
760, 1024, 1280 and 1600 px, the baseline of each text is the bottom of a zero-size inline-block set in its line (the words are
wrapped for the measurement and put back at once; a range's top plus the canvas ascent was tried and rejected, since Blink rounds the
ascent and it read the old, differing sizes as aligned). Asserted for each chip state, on the page's own cards: active, dormant
(filled) and not configured (outline) on the cards drawn from the extreme answers of `test_lane_cards_nowrap.py` (a stale "as of", the
widest figures, a spend card), the invisible stand-in before the first answer (fetches that never answer, so the placeholder cards), and
the lane details page of subscription-1 and api, where the card's own "Details ›" is removed and the chip must sit on the pill's baseline. Per
head: chip and link have the same weight and family, and the chip the label's size; their baselines agree within 0.5 px; the pill's too; the head's children
share one row and the head is at most 24 px high; a head's baseline sits at the same distance from its top in every state (no state
shifts the head). The pending chip is `visibility: hidden`. Fails on the 12px-against-13px stylesheet of the first version. Not checked: a font other
than the page's webfont (a phone's fallback font differs; the equal size and line height hold the two together
whichever it is, but only the test runner's font was measured), a phone, how the pill's smaller 12px word sits against the 13px pair
beyond the 0.5 px measured.
