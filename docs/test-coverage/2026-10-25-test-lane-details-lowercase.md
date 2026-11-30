### `web/tests/test_lane_details_lowercase.py`: new, 6 tests (7 cases), and words changed in `test_lane_details.py` (Sun Oct 25th 2026)

The 'Details' link keeps the plain text colour, not the colour of the lane
label. A lane's details page names the lane with the labels' words (`LANE_LABEL`), not the lane table's own label, and says its
Status in lower case. Headless Chromium: a bedrock page is titled `bedrock` + `bedrock lane` (tab and header `Lane bedrock`) with
`not configured`; an aws-platform page `aws-platform lane` (no "Claude Platform on AWS" in the title) and the tab `Lane aws-platform`;
subscription-1 `active` and subscription-2 `dormant`; the Details links' aria labels name the lower-case lane; on all seven Overview cards, in the light
and the dark theme, the link's computed colour is the card's plain text colour, not the lane label's, with no underline at rest; the
stylesheet still holds the hover underline and the focus ring. `test_lane_details.py` assertions moved to the new words
(the lower-case lane names, `active`, `dormant`, `not configured`). Not checked: the hover and focus states drawn (the
rules are checked as text), the sentence "Not available just now" (not a status word, left as it is).
