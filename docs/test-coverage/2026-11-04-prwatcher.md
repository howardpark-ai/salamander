### `tests/prwatcher.sh`: new, 41 (Wed Nov 4th 2026)

The PR-watcher cleanup job (`lib/pr_watcher_cleanup.py`, `systemd/sala-pr-watcher-cleanup.{service,timer}`, *PR-watcher cleanup* in `docs/units.md`). Kept because the job
DELETES things on the signed-in Claude account on a timer: a task deleted that was not finished (a recurring routine, a watcher whose pull request is still open, another
account's task), a creator asked twice, or a pass that deletes on the strength of a failed lookup would cost work that cannot be got back. `tests/prwatcher_scenario.py`
runs the job as its own command in a locked temporary folder (removed on every exit, pass or fail) against a fake API (a local http server on 127.0.0.1 serving the task
list in two pages, the sessions and the delete), a fake `gh` that answers a pull request's state from a file and a fake message command that logs what it was asked to
send; the clock is injected (`SALA_PRWATCH_NOW`), so 24 h costs nothing. Checked: a fired-and-off task of an archived, a missing, a not-connected and an unnamed session is deleted
at once with a log line carrying the id, session, pull request and reason in the `SALA_TZ` zone (local time when unset), and nobody is messaged; a second pass finds nothing; the requests carry the bearer, the beta header and
the organization, and the token is in no log, state file or output; a live creator is asked once (the message names the task and says when it goes anyway), nothing is deleted
at an hour or at a minute short of 24 h, nothing is asked twice, and the task goes just past 24 h from the ask; a creator that deletes it first leaves no call and no record; a
message that cannot be delivered is tried again next pass and, never delivered, the deletion comes 24 h after the task was first seen done; a not-yet-fired task with a merged, a closed or a
merged-and-closed pull request, or an archived session, goes, and one with an open pull request (alone or beside a merged one) stays unlogged; an active task is untouched; a task switched off
that never fired and another account's task are left alone and said once (the next pass adds no line); a recurring routine and a one-time task that names no pull request are not even logged;
a failed list, a failed session lookup, a pull request GitHub cannot answer for and a failed delete each leave their task and exit 1 while the others go on (and the failed delete is tried again next pass);
a delete answered 404 counts as done; a list in two pages is read whole; `--dry-run` deletes, asks and writes nothing; an expired token or no sign-in touches nothing and calls no API;
`--only` looks at just the named task; an unknown flag or a bad `--only` is usage, exit 2; the job leaves nothing in `TMPDIR`. Not checked: the real API, the message reaching a real cloud session through stackshot, systemd running the unit.
