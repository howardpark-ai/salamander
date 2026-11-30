### `web/tests/test_lane_status_pill.py`: new, 6 (Sat Oct 24th 2026)

On the Overview, 'Active' and 'Dormant' are a label like the lane labels (active green,
dormant gray), and every label of this type is all lowercase ('bedrock', 'aws platform'). The status chip is now a pill of the label's own class family (`sp-pill lane-chip lane-chip-<state>`, no dot),
and `LANE_LABEL` says "bedrock" and "aws-platform". Headless Chromium, the seven cards drawn from the extreme answers of
`test_lane_cards_nowrap.py` (all three states, the bedrock and aws-platform lanes), at 1280 and 390 px, light and dark: the chip has the
label's classes and draws like it (size, weight, family, height, radius, border width and style), every label and chip is lower case
("active", "dormant", "not configured"; "bedrock" and "aws-platform" among the labels), active is green with a tinted fill, dormant a
grey with a tinted fill, not configured a grey with no fill and a 1px border, each holds 4.5:1 against its fill over what is under it,
the head is one row (at most 24 px) with the chip left of "Details ›". A bedrock details page at both widths shows the lower-case
pill in its title and the chip in its usage card, and the tab title is "Lane bedrock". Other tests changed with the words: the
chip texts, the pill lists (`.sp-pill:not(.lane-chip)`), the New session form's lane options, the dot checks (no dot any more).
Not checked: a phone, a font other than the page's webfont. (The details page's Status box and title, left
capitalised here, were lowered in the next entry.)
