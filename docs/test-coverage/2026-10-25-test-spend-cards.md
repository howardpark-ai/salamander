### `web/tests/test_spend_cards.py`: 32 → 33 (bedrock too, Sun Oct 25th 2026)

The bedrock card on the Overview drops By model and Sessions, as the aws platform card did, and both
AWS cards also drop "No sessions have used this lane yet." (`SPEND_BRIEF_LANES` in `sessions.js`, `spendCard`; a lane with no usage
is the figure, its estimate and the "updated" foot). Each lane's details page keeps the lists and the line. The quiet card before
the first count follows: a brief card's blank sentence line is gone, so the answered card is no shorter than its placeholder
(`test_credit.py`'s cold-restart no-shift check holds). In `test_spend_cards.py`: the bedrock Overview card is asserted as aws
platform's was (figure and estimate, no lists, no "more" link, "By model" and "Sessions" not in its text); a new test has the
bedrock details page keep its model and its session; the zero-usage test now expects no sentence on either Overview card and the
sentence on each lane's details page; the top-five test became "the Overview lists no sessions and the details page lists all
seven" (the Overview's "and K more ›" has no lane that draws it now; `SPEND_TOP` stays for a lane left out of the brief list);
the width test asserts no lists on either Overview card (the details-page width test already lists seven sessions for each lane).
Not checked: how the two shorter cards look next to each other on a screen.
