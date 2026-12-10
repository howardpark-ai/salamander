### `tests/jobalert.sh` changed: a failed scheduled job is run once more before it is reported (Thu Dec 10th 2026)

The path guarded: a failure is never reported at all, and a job that must not run twice is run twice. A stub `systemd-run` logs the argv it was given and the
suite runs the command after `--` as the timer would; the stub `systemctl start` runs the job, refuses, or answers 0 without running it. The checks: a first
failure posts nothing, marks `retrying` and schedules `alert retry <unit>` 5 minutes later; the timer starts the unit once; a second failure posts
`job-failed` in the same words as before and schedules nothing more; a success while retrying posts nothing; a retry that cannot be started, or that exits 0
without running the job, posts the failure; so does `sala watch --job-retries` for a retry with no outcome after 15 minutes (not while the unit runs, until
6 hours), once, and again at the next run when the post did not go. Posted at the first failure: exit status 78 from `ExecStart=` or `ExecStartPre=`, a
system unit, a unit that is not `Type=oneshot`, a `systemd-run` that fails or is missing, no active sweep timer, a `job-flow.tsv` line with `0` (by the unit's
name, bare name or timer name), a table that cannot be read, and a table with any malformed line. The rest of the suite runs with a table that gives every unit
`0`.
Not covered by the suite: a real user manager. Run once by hand with throwaway user units and a stub client, the delay shortened with
`SALA_JOB_RETRY_DELAY`: a retry skipped by `ConditionPathExists=`, `ExecCondition=`, `AssertPathExists=` or `StartLimitBurst=1` posted the failure; a stopped
retry timer was posted by `watch --job-retries`; a job the table names by `NAME.timer` or `NAME`, or a table typed with spaces, ran once and posted at once;
so did a unit whose `ExecStartPre=` exits 78.
