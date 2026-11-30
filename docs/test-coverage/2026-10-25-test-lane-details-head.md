### `web/tests/test_lane_details_head.py`: new, 8 tests (12 cases); `test_lane_details.py` and `test_lane_details_lowercase.py` follow (Sun Oct 25th 2026)

A lane's details page has no whole card for the status. The Status
section and its card are gone; the status is the Overview card's own pill (`laneChip`) in the page head, right after the lane's name
and before "N live sessions", and a dormant or not-configured lane has its note as one plain line under the head. Record and Usage
share a row on a wide screen. Headless Chromium over the stand-in sala of `test_lane_details.py`, at 1280 and 390 px. Held: no
`#ld-status` or "Status" heading in the page or its code, and none on a live page; the head's order is label, name, pill, count, the
pill next to the name and centred on it, the head wrapping neither the pill away from the name nor the page sideways; the pill has
the card chip's classes and computes the same size, weight, family, height, radius, border, colour and fill as the chip in the usage
card of the same page, for active (green), dormant (grey with a tint) and not configured (grey outline, no fill); the line is under
the head and above the sections, plain (no border, no fill, 13 px), the exact words for dormant and not configured, empty and taking
no room for an active lane; an unreadable record leaves no pill and keeps "Not available just now" as the line; an unknown lane has
no pill and "sala does not know this lane."; Record and Usage in one row at 1280 px (also on the api, bedrock and aws-platform pages,
which keep their spend cards) and one above the other at 390 px; no sideways scroll at either. In `test_lane_details.py` and
`test_lane_details_lowercase.py` the Status-box assertions became pill and line assertions (`chip`, `line`). Not checked: how it
looks, a phone, the order Record-then-Usage (kept from before) against Usage-then-Record.
