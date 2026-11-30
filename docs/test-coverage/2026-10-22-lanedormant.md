### `tests/lanedormant.sh` and `web/tests/test_lane_dormant.py`: new (Thu Oct 22nd 2026)
The dormant record (docs/lanes.md, *The dormant record*). `lanedormant.sh` (about 100 checks, ~45 s): the record (absent is active, one
row per lane, set once with the first reason and since standing, sdk read as api, a lane id from the table needs nothing, the
day (in the `SALA_TZ` zone) with its ordinal, no temp file, concurrent writers lose nothing, one `lanes.log` line per change); the verbs by hand
(`lane dormant --reason`, `lane active`, `--dry-run` writing nothing byte for byte, the table's dormant line and the note on a
session still on it, the usage line); the refusals (`lane <lane> <session>`, `--all`, `default`, `--rescue`, `spawn --lane`, a
dormant default; spawn's list leaves the lane out; `lane_out` and `lanes_working`); the signals (a login lane signed in without a subscription, signed out, a saved `refused` usage answer — an older one and a 429 are no signal; a login lane signed in on a lower plan than it expects; the `limit-billing.jsonl` fixture on api and sdk panes, since = the stop's first error, an old stop not a signal after `lane active
api`); one post per episode (plain words, the count, "moving them is your call", none while no session is on the
lane, a new episode posts again); the daily look (not before a day, a login lane back by itself with a log line, still wrong stays
dormant, a hand-set lane held, the API lane never back without `lane active api`, no key file or network involved). The web file
(13, headless Chromium for the four page checks): the record read (sdk as api, odd lines skipped), a dormant lane's quota entry
with the plan from the sign-in file (none when it is unreadable), nothing asked and nothing cached, asked again when active, the API card without an Admin API call, a 403 saved as
`errorKind: refused` with the back-off, the form's lanes and a 400 for a dormant one, and the Overview card at 390 px
(the pill as an active card has it (the plan name is the details page's), a "dormant" chip in the head and "No seat since Mon Jan 5th" under it, no bars, an active lane a full card; the
API card with its two pills, no Billing link). The status chip on each card (Fri Oct 23rd 2026; a pill in the lane label's style, lower case): active
green, dormant filled grey, not configured an outline (a lane with no sign-in file, an API lane with no Admin API key), an
expired sign-in still active, the chip left of `Details ›` and the pair kept together at 320 px, the line under a dormant head
the reason as a sentence and the day ("Usage check refused since Tue Jan 6th", "No credit on the API key since …"), and the
server's two "not configured" words held to the page's list. Not checked: the live sign-in output without a subscription, the usage endpoint's status for it, a real Slack post, how the chip looks (no one has seen it in a browser).
