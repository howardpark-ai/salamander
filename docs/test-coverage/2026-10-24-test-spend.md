### `web/tests/test_spend.py` and `web/tests/test_spend_cards.py`: new, 43 and 31 (Sat Oct 24th 2026)

The Overview's cards for the `aws-platform` lane and the `bedrock` lane: the month's spend as an ESTIMATE AT
LIST PRICES, with the models and the sessions on the lane and each one's share. No AWS usage or cost API exists, so the figure is our
own count: `message.usage` of the Claude Code transcripts times the list price of the model (`sala_web/spend.py`, the rates copied from
the vendor's price list), per session and lane, over the UTC calendar month. `GET /api/spend`, cached like the quota and credit answers
(`swr.py`), incremental per transcript file. Every figure is worded "Estimate at list prices"; a lane that cannot be counted says so on
the card.

`test_spend.py` (43, no browser; transcripts, `lanes.log` and the registry are built in a temporary folder, and the amounts are worked
out by hand): model ids normalised (Bedrock-style `anthropic.claude-…-v1:0`, a region prefix, a date suffix, `[1m]`); the price of each
token kind with the two cache tiers apart (Opus 1M of each kind is $37.20; a Sonnet reply of 1000/2000/3000/4000/500 is $0.0244); an old
row with only `cache_creation_input_tokens` is five-minute; a streamed reply that appears on several lines is counted once at the
largest of each field ($0.0192 + $0.0244 = $0.0436); a copied reply in a subagent or fork counts once; subagent transcripts count for
their session; the UTC month boundary (a reply at 23:59:59.999 on Sep 30th is out, one at 00:00:00.000 on Oct 1st is in, and at 23:30 UTC on Oct 31st the
month is still October, which is already Nov 1st in a zone east of UTC) and the rollover that restarts the cache; a model with no price is listed with its replies, never a silent $0; only the sessions that were on an AWS lane
are read at all and files older than the month are skipped; nothing but numbers, model ids and session ids or names is kept or returned
(a planted text in a message is in neither the cache nor the answer). Lane attribution: a message belongs to the lane the session was on
when it was written, from sala's `lanes.log` (the first change's old lane, a `default` change read as the default of that time, a rename
across its old and new name, `(default)` as a placeholder); a session with no record is on its current lane for all its messages; a live
process on an AWS lane is the truth for a session sala never recorded (and is remembered, so the figures survive its end); a session on
subscription-1 is never remembered; a session named in the record whose transcript is not found is said, not dropped. The incremental scan: a second
count reads only the appended bytes, a line still being written is read when whole, a replaced or shrunk file is read again from the
start, a broken cache is ignored. Unreadable records give a plain sentence and missing ones are just empty. The endpoint: pending until
the first count, then served; a restart serves the saved answer at once; it never raises and says what it could not count; a failed
refresh keeps the last figures with the error; a dormant lane is one line; `configured` comes from `sala lane --json`, unknown when the
table cannot be read; counted every five minutes, a failure tried again after one.

`test_spend_cards.py` (10 state tests and 21 width tests, headless Chromium): a lane with spend shows the month as `$x.xx`, the line
"Estimate at list prices since <day>", a model row and a session row each with their amount and share, a live session linked to its page
and one not running muted; a configured lane with no usage is Active with $0.00; the Overview lists the top five and says "and 2 more ›"
to the details page, which lists all; the `lane/aws-platform` details page draws the card and its own sessions table; a lane not set up
says "Not set up on this machine." with the "Not configured" chip; a dormant lane is a head and one line; unpriced models and sessions
whose transcript was not found are said in plain words; a count that cannot be made says so on the card and recovers on the next ask;
before the first count the card is quiet (the same lines, blank, at the height of an answered card, so nothing below it moves); a
failed request keeps the figures and says so. Widths 390, 760, 1024, 1280, 1400, 1600 and 1920 px, on the Overview and on each lane's
details page: no label, amount, share or link wraps or is cut, a long session name (47 characters) gives way with an ellipsis on one
line and no row is wider than its card, the other cards still hold. The width check fails when a session name is allowed to wrap
(tried at 390 px).

Existing suites changed with it, all because the Overview now has five cards and the details page of the two AWS lanes a spend card:
`test_credit.py` (placeholders and answered cards counted without the spend cards; five cards), `test_lane_cards_nowrap.py` (7 chips
on the extreme answers, 5 cards on the drawn ones), `test_lane_chip_baseline.py` (7 heads; the pending stub also holds back
`api/spend`), `test_lane_details.py` (the Details link on all five cards; the not-set-up AWS lanes show the spend card's "Not set up on
this machine." instead of "No usage check is made for this lane."; two tests renamed), `test_new_session.py` (the scope label is
"Bedrock" now). `conftest.py` gained an autouse fixture that points the sala command setting at a missing path, so no test runs the installed sala.

Not checked: the model strings of a Bedrock or aws-platform reply as served (the id normalisation follows the documented shapes), the AWS bill against the estimate, the fast-mode and web-search surcharges
(not priced), the lag between a lane being recorded and the session being relaunched on it (the replies of that gap are counted on the
earlier lane), the first scan of a very large set of transcripts, and the lane status `sala lane --json` gives in production.
