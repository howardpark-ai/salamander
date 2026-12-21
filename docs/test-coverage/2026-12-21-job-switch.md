### A job can be switched off and on, and the jobs of both machines are listed (Mon Dec 21st 2026)

Before: a scheduled job could only be stopped by hand with systemctl, and a reboot started it again. Now `sala job off NAME` stops the timer and keeps it stopped across a reboot, `sala job on NAME` starts it, each change is one line in the state folder's `job-switch.log`, and the web has `GET /api/jobs` (both machines) and `POST /api/jobs/NAME/switch`.

**What moved**

1. `lib/unitjob.py`, `lib/job.sh`: the verbs, the state column of `job list`, the clean-up in `job remove`.
2. `web/src/sala_web/jobs.py`, `routes_jobs.py`: the rows, the read-only ssh read of the other machine, the two routes.

**What the tests keep**

1. `tests/jobs.sh`: the state change, the marker and drop-in that outlive a reboot, no `disable`, links intact, the log line, idempotence (nothing logged twice), who (flag, session name, shell user), the refusals (unknown job, system scope, bad name), a failed stop or start undone and not logged, `remove` clearing what `off` left. A stub systemctl and temporary folders: no real unit is touched.
2. The web job-board test: rows and last result, both machines in one answer, an unreachable, unreadable or unset second machine, the ssh command being read-only, the cache, owner-only on both routes, on and off recording the signed-in owner, idempotence, an unknown job (no ssh), a bad body, the POST guards, `GET /api/schedules` unchanged.

**What it drops**

A real systemd reboot and a real ssh to a second machine: both are stubbed, the second by a fake command runner.
