### `tests/autorecycle.sh`: 81 → 56

Kept: what launches and when. Nothing for 0 board items or a failing command; one recycle at once on a busy box; its
unit's `KillMode=process` (the driver must outlive the unit, or a recycle dies mid-relaunch) and lock settings; requests
recorded, cancelled, served once, expired; the hourly limit; no recycle with the map frozen; the cued recycle run for
real (the busy pane skipped, then relaunched by its retry worker); the CLI auto-update (the update at once with
`--no-recycle`, one relaunch per version, its unit and lock; a box the update unit found offline gets its try back and is
launched again on the next run, a real attempt keeps it, a retry run posts nothing of a box that stays offline);
`update --no-recycle` (no relaunch, no wait for the lock).

Dropped:
- the posts' trigger and requester wording, the update post's shape, "watch posts nothing for either".
- the log lines: hourly limit, expiry, the auto-update and relaunch lines, "no idle wait logged" (the launch count
  already shows it).
- `--when-idle --list`'s display, the usage line, the request's "cued at the next run" text.
- `SALA_RELAUNCH_KIND=auto/update` on the launch lines: it changes only the words a waiting pane is told.
- `provision --help`, the other launches' unit names: config echoes and trivia.

Kept from the provision sets: the relaunch of a box that answers ssh again, once per `SALA_RETRY_EVERY`. It counts launches of
`provision --no-recycle`, which proves an automatic provision never recycles the fleet.

Added after the cut (Mon Oct 12th): served ids the board reports cleared. The real `post_recycle_hook` runs a
stub command; a command that fails hands over nothing, a report naming `none` changes nothing, a report naming `s1, s2`
drops s1 from the served ids and keeps s2, which does not recycle again; s1 flagged again then recycles once.
The board's cached answer from before the clear is asked again (without that, a stale listing still naming s1 recycled
the box once more). `<id>@<epoch>` tokens: a new set time for the same id recycles, the same token does not, a bare id in
the report clears the token. On main a served id was never counted again, so one item, flagged again for a new change
two hours after its auto-recycle, waited for the owner's cue. One check reads the post's text (the id shown without its
`@<epoch>`): the epoch is a machine field, and a post naming it would read as an unknown item.
