### `tests/jobalert.sh` changed: a failed scheduled job is run once more before it is reported (Thu Dec 10th 2026)

The path guarded: a job that fails once and passes on the next try opens a report nobody needed, and a job that must not run twice is run twice. A stub `systemd-run` logs the argv it was given and the
suite runs the command after `--` as the timer would. The checks: a first failure posts nothing, marks `retrying` and schedules `alert retry <unit>` 5 minutes later with one log line; the timer starts the unit once;
a second failure posts `job-failed` in the same words as before and schedules nothing more; a success while retrying removes the marker, posts nothing and makes a later timer start nothing; a success after a posted
failure posts `job-ok`; a retry that cannot be started posts the failure. Posted at the first failure, each with the reason in the log: exit status 78, a system unit, a unit that is not `Type=oneshot`, a
`systemd-run` that fails or is missing, a `job-flow.tsv` line with `0`, and a table that cannot be read (a folder, a link to nothing, bytes that are not UTF-8). The table: the first match wins, no match means one retry,
a malformed line is skipped with a warning. The rest of the suite runs with a table that gives every unit `0`.
Not covered by the suite: a real user manager firing the transient timer (run once by hand with throwaway units and a stub client, the delay shortened with `SALA_JOB_RETRY_DELAY`: a unit that always fails ran twice
and posted once, one that passes the second time posted nothing, one that exits 78 ran once and posted at once).
