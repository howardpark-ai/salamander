### `web/tests/test_lane_cards_nowrap.py`: new, 48 (Fri Oct 23rd 2026)

The lane cards' lines no longer break: at about 1400 px, narrow cards in a row made labels such as "Current session"
wrap, a reset time get cut and a card's chip and "Details ›" fall to a second line. A card is now at least 400 px (two
to a row on a wide screen, one column at 760 px and below), the head never wraps (the pills, chip and link keep their size; the plan name and the
"as of" time, the two that can give way, are cut with an ellipsis), the quota rows' label column is 156 px in every row (the bars
start at the same place) and the label does not wrap. the Overview card's head drops the plan name; the details page keeps it (`opts.plan`). Headless Chromium, geometry only: at 390, 760, 1024, 1280, 1400,
1600 and 1920 px, no label, reset time, percent, chip or link wraps (every client rect of its text nodes on one line), none is
clipped (scrollWidth), none leaves its card, the head's children share one row and stay inside it, a bar is at least 40 px, the page
does not scroll sideways; on the Overview cards as drawn (four limits, the widest reset texts "Resets Wed 12:00 PM" and "Resets Sat Jan
10 12:00 PM"), on cards drawn from extreme answers served through a stub of fetch (a stale answer's "as of", a saved answer with a
failed check, a lane with no sign-in, a dormant lane with a hand-set reason, a spend card with an estimate and the widest figures,
and a dormant API card), and on the details page of subscription-1, subscription-2 and api; two to a row at 1024 and wider, one column at 760 and below;
the plan name is on no Overview card and is on the details page (active and dormant). The same checks fail on the old stylesheet
(5 widths of the Overview, the extremes, the API details page at 390). The dormant line's reason (node, the page's own functions
cut out of sessions.js): a trailing "(who, day)" goes once ("Quota paused (Sam, Mon Jan 5th)" reads "Quota paused"), a
fixed reason code still maps, a parenthesis inside the sentence stays, only the last of two goes, an empty or
parenthesis-only reason reads as no reason; the card says "Quota paused since Mon Jan 5th" and "Usage check refused
since Sun Jan 4th". Existing suites changed with it: `test_credit.py` (no plan beside the pills; two cards to a row at 1280),
`test_lane_dormant.py` (the head is the pill; the text no longer has the plan), `test_lane_details.py` (the plan on the details
page). Not checked: how it looks at a width between the tested ones, a label longer than any the server sends today (it would be
cut with no ellipsis in the label column), a phone, a stale or failed answer from the usage endpoint.

Follow-up (Tue Oct 27th 2026): the label column was 150 px and the date form moved with the day ("now + 8 days" read "Sat Jan 10 12:00 PM"
one week and "Wed Jan 14 12:00 PM" the next, 151.8 px, cut), so tests failed whenever the day changed the form. The widest date form
is pinned: a fixed reset (Wed May 30th 2035, 10:44 AM in the test's zone) drawn as "Resets Wed May 30 10:44 AM" (161.3 px at 12 px in DejaVu Sans, the
widest part of each measured on its own), asserted to be on the page. The column is 164 px, the row's gaps 8 px and its bar least 32 px
(a 312 px card holds the row: 164 + 67 for "100% used" + 16 + 35), the phone layout keeps its 12 px gap.
