### `tests/limitwatch.sh`: new, 26 (Tue Oct 13th 2026); 41 with the lanes (the same day)

The usage limit can stop every API call with nobody told, and the panes it leaves idle on an unhandled message stay idle.
Accounts and lanes on a machine stop and come back separately, so the watch judges each pane and posts in groups; the partial
stop, a pane stopped later in the same stop and a group's lift each have a check. The checks guard what loses a turn or tells
the owner nothing: the stop and the lift each posted once (a post that never goes is the failure; one on every tick is noise
that hides it), a per-model limit and an error younger than `SALA_LIMIT_CONFIRM` not posted; each pane on the error told once,
and never a busy pane (a message mid-turn), a pane that moved on, one told already or one whose error came after the lift (a
session still limited would be told on every tick); only sala's oneshot units that failed during the stop re-run, once (never
watch itself, a long-running unit or one outside sala's names); both knobs off do nothing. The reset's and the stop's times are
checked because the owner reads them to plan; the rest of the posts' wording is not. `sala alert`: posted in the shape, its exit
codes, which a calling check reads, and a URL in the headline: after the closing `*` with none beside it (Slack took the `*`
into the link), two URLs in order, a URL inside or glued to a `*` moved out, a `*` headline with a clear URL and a headline with
no URL left as before. `sala alert --help` and `-h` (the first argument only): the usage on stdout, exit 0, nothing posted, no alert log line and no notify command needed, also with more arguments; `--` first lets a headline start with `-` (even `--help`) and posts it, with no headline after it exit 2; `-h failed`, `--helpful` and a later `--help` are still headlines or lines and post as before; the usage line and exit 2 for no argument.

With the lanes (which lane each pane is on, and exactly which limit is hit), the suite was rewritten around seven panes on three
lanes, read from each fake's environment as production reads /proc. What a first draft of the post got wrong is what the checks
hold: the limit's name and login on every line (a pane on one lane's 5-hour limit is not "the usage limit"), a pane's "since" as
this episode's first error when an older error is still in its tail and the lane worked in between, and a pane relaunched on
another lane lifted as "moved" and told at once rather than "went on by itself". The lift reasons each have a check because each
is a different thing for the owner to do (nothing, wait for the reset, top up the key); a model's weekly limit not lifted by
another model's success guards the one wrong tell that would repeat on every tick. A headless job that hit the limit unseen is
named by what started it — the unit whose WorkingDirectory is its cwd, the unit whose last run or journal lines are at the
error's time (resolved when first seen and remembered), else the folder in plain words — posted once per starter per episode,
dropped when the unit later re-ran successfully (a briefing that sala re-ran: the first draft of the post called it stopped),
and never a gone pane's transcript: the ways it would either spam, mislead or stay silent. The API lane's 429 is pinned to the
documented shape the code matches; its credit error (`billing_error`, "Credit balance is too low";
`tests/fixtures/limit-billing.jsonl`) and the weekly limit (`tests/fixtures/limit-weekly.jsonl`) are fixtures in the CLI's shape.
The checks added with them hold what a later post got wrong: panes relaunched from the api lane onto a subscription lane, with
an earlier credit error still in their tails and their api stop forgotten while they had no process, were posted as a
subscription lane stopped and "lifted early" minutes later. Now the lane of an error is the error's: a credit record on a
subscription pane is lifted "moved to the subscription lane" (its stop remembered or not), a stopped pane with no process while
a relaunch holds the recycle lock keeps its stop, a pane relaunched on the api lane itself stays stopped since its episode's
first error, and a final sweep over every post, message and log line of the run asserts that no login lane is ever paired with an
API kind. The wording is checked where the owner reads it: "API credit ran out", "out of API credit since …", "API credit had
run out for them since …", "API credit was added", "the weekly limit reset at …".

The sweep pulls no checkout on a machine: the payload sent to a machine runs no git, so no sweep reaches a checkout
(`tests/smoke.sh`, above); the driving machine never runs the payload on itself (`fleet_hosts` drops its own hostname).
